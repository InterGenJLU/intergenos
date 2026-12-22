"""The TRACKER-anchor gate must write outward only for a real promotion.

WHY THIS TEST EXISTS (measured 2026-08-24, in this repository)
--------------------------------------------------------------
A proof harness for an unrelated change created a throwaway clone of this
repository, gave it a LOCAL BARE REMOTE, and pushed ``master`` at it to
exercise a different gate.  The push was entirely local and entirely
disposable.  The pre-push chain's anchor gate does not agree: it fires on the
ref name alone (``refs/heads/master``), resolves the private repository by an
absolute path that has nothing to do with the remote being pushed to, and
COMMITTED AND PUSHED a TRACKER anchor line into the real private repository —
recording a promotion that never happened.  A correcting commit was needed to
undo it.

Two mechanism defects were in that one event:

1.  The gate could not tell a real promotion from a test push, because the
    hook never read the remote it was pushing to.  git hands a pre-push hook
    the remote NAME as ``$1`` and the remote URL as ``$2``; the hook read
    neither.  The remote NAME is not the answer either — a throwaway clone is
    free to call its local bare remote "origin".  Only the URL identifies the
    real publication target.

2.  The anchor commit carried a hard-coded co-author trailer naming a model
    that may not be the one running.  A trailer is a disclosure of who did the
    work; a hard-coded one asserts something the script cannot know.

Both are outward, hard-to-reverse writes, so both fail CLOSED here: an
unrecognised remote does not anchor, and an unstated author does not commit.

WHAT IS ASSERTED
----------------
* the URL matcher accepts every spelling of the real public origin and rejects
  local paths, ``file://`` URLs, lookalike hosts, the private repository, and
  the empty string;
* the pre-push hook captures its own ``$2`` and routes the anchor decision
  through the matcher;
* ``anchor-tracker.sh`` refuses, loudly and by a named reason, when the
  co-author environment variable is unset or malformed, and uses it when set;
* ``anchor-tracker.sh --dry-run`` changes nothing in either repository;
* ``anchor-tracker.sh`` pushes only to the private repository's own URL: a
  private remote with any push URL that is not that repository, in any
  spelling, is refused before anything is written (the dry run included), and
  every spelling of the private repository is accepted;
* a real anchor run pushes through an ssh stand-in that serves the private
  repository's URL from a local bare repository, and lands there;
* a refused anchor push shows the refusal's reason on the anchor step's
  standard error, whichever stream the refusing hook wrote it to;
* the anchor step says "already at" only when the private repository at home
  holds the anchor: after a refused commit or push the line already stands in
  the file, and the next try must not end as a success.

Every check below runs the REAL scripts as subprocesses.  Nothing here is a
re-implementation of the logic under test.
"""

import os
import shlex
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path


def _repo_root() -> Path:
    out = subprocess.run(
        ["git", "rev-parse", "--show-toplevel"],
        capture_output=True, text=True, check=True,
        cwd=Path(__file__).resolve().parent,
    )
    return Path(out.stdout.strip())


REPO = _repo_root()
MATCHER = REPO / "scripts" / "anchor-remote-is-public-origin.sh"
TRACKER_SH = REPO / "scripts" / "anchor-tracker.sh"
PRE_PUSH = REPO / ".githooks" / "pre-push"

# The environment variable the anchor commit's co-author trailer is read from.
# Named here so a rename cannot pass silently: this constant and the script's
# own header must agree.
COAUTHOR_ENV = "INTERGENOS_COMMIT_COAUTHOR"

# The owner/repository half of the one publication target. Used to build the
# accepted URLs and, by extension, the near-misses that must be refused.
_ORIGIN_PATH = "InterGenJLU/intergenos"


def _ledger_filename() -> str:
    """The ledger file anchor-tracker.sh edits, read from the script itself.

    Hard-coding the name here would duplicate a constant across a boundary and
    let a rename pass silently: the test would build one file while the script
    looked for another, and every check below would fail for an unrelated
    reason.  Reading it from the script keeps the two in step.
    """
    for line in TRACKER_SH.read_text().splitlines():
        stripped = line.strip()
        if stripped.startswith("TRACKER=") and "PRIVATE_REPO" in stripped:
            value = stripped.split("=", 1)[1].strip().strip('"')
            name = value.rsplit("/", 1)[-1]
            if name:
                return name
    raise AssertionError(
        "could not read the ledger filename out of %s — the assignment this "
        "test reads it from has changed shape" % TRACKER_SH
    )


LEDGER_FILENAME = _ledger_filename()


def _public_origin() -> str:
    """host/owner/repository of the public origin, read from the matcher.

    The private repository sits beside it, on the same host and under the same
    owner, so its URL below is built from this and from the repository name
    anchor-tracker.sh states, rather than written out here: a rename reaches
    this file from the script that holds the value.
    """
    for line in MATCHER.read_text().splitlines():
        stripped = line.strip()
        if stripped.startswith("readonly PUBLIC_ORIGIN="):
            value = stripped.split("=", 1)[1].strip().strip('"')
            if value.count("/") == 2:
                return value
    raise AssertionError(
        "could not read PUBLIC_ORIGIN out of %s — the assignment this test "
        "reads it from has changed shape" % MATCHER
    )


def _private_repo_dirname() -> str:
    """The private repository's name, read from anchor-tracker.sh."""
    for line in TRACKER_SH.read_text().splitlines():
        stripped = line.strip()
        if stripped.startswith("PRIVATE_REPO_DIRNAME="):
            value = stripped.split("=", 1)[1].strip().strip('"')
            if value:
                return value
    raise AssertionError(
        "could not read PRIVATE_REPO_DIRNAME out of %s — the assignment this "
        "test reads it from has changed shape" % TRACKER_SH
    )


_HOST, _OWNER, _PUBLIC_NAME = _public_origin().split("/")
_PRIVATE_NAME = _private_repo_dirname()

# The private repository's URL: the one push target the anchor step accepts.
PRIVATE_URL = "git@%s:%s/%s.git" % (_HOST, _OWNER, _PRIVATE_NAME)
# The one spelling the ssh stand-in below serves: host/owner/repository with
# any .git dropped, case folded.
_PRIVATE_KEY = ("%s/%s/%s" % (_HOST, _OWNER, _PRIVATE_NAME)).lower()

# The ssh program every push and fetch in this file runs (GIT_SSH_COMMAND, with
# GIT_SSH_VARIANT=simple, so git calls it as: <program> <host> <command>). It
# opens no connection: it serves ONE repository of ONE host from a local bare
# repository, refuses every other host, path and service, and logs each call.
_SSH_STAND_IN = '''\
import shlex
import subprocess
import sys

bare, served, log = sys.argv[1], sys.argv[2], sys.argv[3]
host, command = sys.argv[-2], sys.argv[-1]
words = shlex.split(command)
service = words[0] if len(words) == 2 else ""
path = words[1].strip("/") if len(words) == 2 else ""
if path.endswith(".git"):
    path = path[:-len(".git")]
hostname = host.rsplit("@", 1)[-1].lower()
served_host = served.split("/", 1)[0]
if hostname == "ssh." + served_host:
    hostname = served_host
key = (hostname + "/" + path).lower()
with open(log, "a", encoding="utf-8") as f:
    if service in ("git-receive-pack", "git-upload-pack") and key == served:
        f.write("served %s %s\\n" % (service, key))
    else:
        f.write("refused %s %s\\n" % (host, command))
        sys.stderr.write("ssh stand-in: refused %s %r\\n" % (host, command))
        sys.exit(128)
sys.exit(subprocess.call(["git", service[len("git-"):], bare]))
'''


def _git(cwd, *args, env=None):
    return subprocess.run(
        ["git", *args], cwd=str(cwd), capture_output=True, text=True,
        check=True, env=env,
    )


def _scratch_env(home: Path, extra=None):
    """A subprocess environment that CANNOT reach the real private repository.

    HOME is redirected because anchor-tracker.sh's discovery chain falls back
    to a path under ``$HOME``.  A test that left the real HOME in place would
    be one bug away from writing to the real private repository — which is the
    exact accident this whole test file exists because of.
    """
    env = dict(os.environ)
    env["HOME"] = str(home)
    env["GIT_CONFIG_GLOBAL"] = str(home / ".gitconfig")
    env["GIT_CONFIG_SYSTEM"] = os.devnull
    env["GIT_AUTHOR_NAME"] = "Gate Test"
    env["GIT_AUTHOR_EMAIL"] = "gate-test@example.invalid"
    env["GIT_COMMITTER_NAME"] = "Gate Test"
    env["GIT_COMMITTER_EMAIL"] = "gate-test@example.invalid"
    env.pop(COAUTHOR_ENV, None)
    env.pop("INTERGENOS_PRIVATE_REPO", None)
    env.pop("INTERGENOS_PUBLIC_REPO", None)
    if extra:
        env.update(extra)
    return env


class TestRemoteUrlMatcher(unittest.TestCase):
    """The matcher decides, by URL, whether a push is a real promotion."""

    # Every spelling git will hand a hook for the real publication target.
    ACCEPT = [
        "git@github.com:InterGenJLU/intergenos.git",
        "git@github.com:InterGenJLU/intergenos",
        "https://github.com/InterGenJLU/intergenos.git",
        "https://github.com/InterGenJLU/intergenos",
        "ssh://git@github.com/InterGenJLU/intergenos.git",
        "git://github.com/InterGenJLU/intergenos.git",
        "https://github.com/InterGenJLU/intergenos/",
    ]

    # Each of these MUST NOT anchor.  The first two are the shape of the push
    # that caused the incident; the rest are near-misses a prefix or substring
    # test would wave through.
    REJECT = [
        "/home/someone/scratch/bare-public.git",
        "file:///tmp/bare-public.git",
        "../bare-public.git",
        # A repository whose path EXTENDS the real one. This is the near-miss a
        # prefix test waves through, so it is built from the accepted origin
        # plus a suffix rather than spelled out: what matters is the shape, and
        # deriving it says so exactly. Both URL forms, since the two normalise
        # by different paths.
        "git@github.com:" + _ORIGIN_PATH + "-sibling.git",
        "https://github.com/" + _ORIGIN_PATH + "-sibling.git",
        "git@github.com:SomeoneElse/intergenos.git",
        "git@gitlab.com:InterGenJLU/intergenos.git",
        "git@github.com.example.invalid:InterGenJLU/intergenos.git",
        "https://github.com.example.invalid/InterGenJLU/intergenos.git",
        "https://example.invalid/github.com/InterGenJLU/intergenos.git",
        "",
    ]

    def test_matcher_script_exists_and_is_executable(self):
        self.assertTrue(MATCHER.is_file(), f"{MATCHER} missing")
        self.assertTrue(
            MATCHER.stat().st_mode & 0o111,
            f"{MATCHER} is not executable — the hook invokes it directly",
        )

    def test_accepts_every_spelling_of_the_public_origin(self):
        for url in self.ACCEPT:
            with self.subTest(url=url):
                r = subprocess.run(
                    [str(MATCHER), url], capture_output=True, text=True,
                )
                self.assertEqual(
                    r.returncode, 0,
                    "the real publication target was not recognised: %r\n"
                    "stdout=%r stderr=%r" % (url, r.stdout, r.stderr),
                )

    def test_rejects_every_target_that_is_not_the_public_origin(self):
        for url in self.REJECT:
            with self.subTest(url=url):
                r = subprocess.run(
                    [str(MATCHER), url], capture_output=True, text=True,
                )
                self.assertNotEqual(
                    r.returncode, 0,
                    "a push target that is NOT the publication origin was "
                    "accepted, so the anchor would be written for it: %r\n"
                    "stdout=%r stderr=%r" % (url, r.stdout, r.stderr),
                )

    def test_missing_argument_is_an_invocation_error_not_a_match(self):
        """No argument must never read as "this is the origin".

        A refusal and an invocation error must be distinguishable, or a caller
        cannot tell "not the origin" from "I was called wrongly".
        """
        r = subprocess.run([str(MATCHER)], capture_output=True, text=True)
        self.assertEqual(
            r.returncode, 2,
            "calling the matcher with no URL should be invocation error 2, "
            "got rc=%d stdout=%r stderr=%r" % (r.returncode, r.stdout, r.stderr),
        )


class TestPrePushHookRoutesTheAnchorThroughTheMatcher(unittest.TestCase):
    """The hook must read the remote URL git gives it, and act on it."""

    def setUp(self):
        self.text = PRE_PUSH.read_text()

    def test_hook_captures_the_remote_url_positional_argument(self):
        self.assertRegex(
            self.text,
            r'PUSH_REMOTE_URL=\$\{2:-\}',
            "the pre-push hook does not capture $2 (the remote URL git passes "
            "it). Without it the anchor gate cannot tell a real promotion from "
            "a push at a throwaway remote.",
        )

    def test_hook_does_not_decide_by_remote_name(self):
        """The remote NAME is attacker-free but not evidence.

        Any clone may name any remote "origin"; the throwaway clone in the
        incident did exactly that. A decision keyed on $1 would still have
        written the anchor.
        """
        anchor_block = self.text.split("---- 10.")[-1]
        self.assertNotRegex(
            anchor_block,
            r'PUSH_REMOTE_NAME"?\s*=\s*"?origin',
            "the anchor gate compares the remote NAME against 'origin' — a "
            "throwaway clone can name a local bare remote 'origin', which is "
            "how the false anchor was written. Decide on the URL.",
        )

    def test_anchor_gate_invokes_the_matcher(self):
        anchor_block = self.text.split("---- 10.")[-1]
        self.assertIn(
            "anchor-remote-is-public-origin.sh", anchor_block,
            "the anchor gate does not consult the remote-URL matcher, so it "
            "still fires on the ref name alone",
        )

    def test_anchor_gate_reports_the_no_anchor_decision(self):
        """A gate that silently declines is indistinguishable from one that ran."""
        anchor_block = self.text.split("---- 10.")[-1]
        self.assertIn(
            "not the public origin", anchor_block,
            "the anchor gate does not print a line when it declines to "
            "anchor; a silent decline cannot be read back from a capture",
        )


class _TrackerHarness(unittest.TestCase):
    """Two throwaway repositories, the private one with a contained remote.

    The private repository's remote is the private repository's own URL, the
    one push target the anchor step accepts. Every ssh call goes to the stand-in
    above, which serves that URL from a LOCAL bare repository, and no other
    transport is allowed, so a real push in this test cannot leave the scratch
    tree.
    """

    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="anchor-gate-test-"))
        self.addCleanup(shutil.rmtree, self.tmp, ignore_errors=True)
        self.home = self.tmp / "home"
        self.home.mkdir()
        self.env = _scratch_env(self.home)

        # Throwaway public repository — one commit, so HEAD resolves.
        self.public = self.tmp / "public"
        self.public.mkdir()
        _git(self.public, "init", "-q", "-b", "master", env=self.env)
        (self.public / "README.md").write_text("scratch public repo\n")
        _git(self.public, "add", "README.md", env=self.env)
        _git(self.public, "commit", "-qm", "initial", env=self.env)
        self.public_head = _git(
            self.public, "rev-parse", "HEAD", env=self.env
        ).stdout.strip()
        self.public_short = _git(
            self.public, "rev-parse", "--short=8", "HEAD", env=self.env
        ).stdout.strip()

        # Throwaway private repository with an ANCHOR line. Its remote is the
        # private repository's URL, which the ssh stand-in serves from a LOCAL
        # bare repository.
        self.private_bare = self.tmp / "private-bare.git"
        _git(self.tmp, "init", "-q", "--bare", str(self.private_bare), env=self.env)
        self.ssh_log = self.tmp / "ssh-stand-in.log"
        stand_in = self.tmp / "ssh-stand-in.py"
        stand_in.write_text(_SSH_STAND_IN)
        self.env["GIT_SSH_COMMAND"] = " ".join(shlex.quote(part) for part in (
            sys.executable, str(stand_in), str(self.private_bare),
            _PRIVATE_KEY, str(self.ssh_log)))
        self.env["GIT_SSH_VARIANT"] = "simple"
        self.env["GIT_ALLOW_PROTOCOL"] = "ssh"
        self.private = self.tmp / "private"
        self.private.mkdir()
        _git(self.private, "init", "-q", "-b", "master", env=self.env)
        self.tracker = self.private / LEDGER_FILENAME
        self.tracker.write_text(
            "# scratch tracker\n\n"
            "<!-- ANCHOR: public-master HEAD deadbeef -->\n"
        )
        _git(self.private, "add", LEDGER_FILENAME, env=self.env)
        _git(self.private, "commit", "-qm", "initial", env=self.env)
        _git(self.private, "remote", "add", "origin", PRIVATE_URL, env=self.env)
        _git(self.private, "push", "-q", "-u", "origin", "master", env=self.env)
        self.private_head_before = _git(
            self.private, "rev-parse", "HEAD", env=self.env
        ).stdout.strip()

        self.env["INTERGENOS_PUBLIC_REPO"] = str(self.public)
        self.env["INTERGENOS_PRIVATE_REPO"] = str(self.private)

    def run_tracker(self, *args, coauthor=None, dry_run_env=False):
        env = dict(self.env)
        if coauthor is not None:
            env[COAUTHOR_ENV] = coauthor
        if dry_run_env:
            env["ANCHOR_TRACKER_DRY_RUN"] = "1"
        return subprocess.run(
            [str(TRACKER_SH), *args],
            capture_output=True, text=True, env=env, cwd=str(self.tmp),
        )

    def private_head(self):
        return _git(self.private, "rev-parse", "HEAD", env=self.env).stdout.strip()


class TestAnchorTrackerCoauthorTrailer(_TrackerHarness):
    def test_refuses_when_the_coauthor_variable_is_unset(self):
        r = self.run_tracker(self.public_head)
        self.assertNotEqual(
            r.returncode, 0,
            "the anchor commit was made with no stated co-author. The trailer "
            "is a disclosure of who did the work; a script that has not been "
            "told must refuse, not guess.\nstdout=%r stderr=%r"
            % (r.stdout, r.stderr),
        )
        self.assertIn(
            COAUTHOR_ENV, r.stdout + r.stderr,
            "the refusal does not name the variable that was unset, so the "
            "operator cannot act on it",
        )
        self.assertEqual(
            self.private_head(), self.private_head_before,
            "the private repository was committed to despite the refusal",
        )

    def test_refuses_a_malformed_coauthor_value(self):
        r = self.run_tracker(self.public_head, coauthor="not-a-trailer")
        self.assertNotEqual(
            r.returncode, 0,
            "a co-author value with no address was accepted and stamped into "
            "a commit trailer\nstdout=%r stderr=%r" % (r.stdout, r.stderr),
        )
        self.assertEqual(self.private_head(), self.private_head_before)

    def test_uses_the_stated_coauthor_and_no_other(self):
        stated = "Test Author <noreply@example.invalid>"
        r = self.run_tracker(self.public_head, coauthor=stated)
        self.assertEqual(
            r.returncode, 0,
            "the anchor did not advance with a valid co-author stated\n"
            "stdout=%r stderr=%r" % (r.stdout, r.stderr),
        )
        msg = _git(
            self.private, "log", "-1", "--format=%B", env=self.env
        ).stdout
        trailers = [
            line.strip() for line in msg.splitlines()
            if line.strip().lower().startswith("co-authored-by:")
        ]
        # Exactly one, and it is the stated author. Asserting the SHAPE rather
        # than the absence of one particular old literal is both stronger and
        # durable: it fails for any unstated author, not just the one that used
        # to be compiled in.
        self.assertEqual(
            len(trailers), 1,
            "the anchor commit should carry exactly one co-author trailer, "
            "got %d: %r" % (len(trailers), trailers),
        )
        self.assertEqual(
            trailers[0], "Co-Authored-By: " + stated,
            "the anchor commit's co-author is not the one that was stated",
        )
        # The push went to the private repository's URL and landed through the
        # stand-in: the private remote's master is the anchor commit.
        remote_master = _git(
            self.private_bare, "rev-parse", "refs/heads/master", env=self.env
        ).stdout.strip()
        self.assertEqual(
            remote_master, self.private_head(),
            "the anchor commit did not reach the private remote's master",
        )
        self.assertIn(
            "served git-receive-pack " + _PRIVATE_KEY, self.ssh_log.read_text(),
            "the anchor push did not go through the ssh stand-in to the "
            "private repository's URL",
        )

    def test_the_script_composes_the_trailer_from_a_variable(self):
        """No co-author line in the script may carry a name of its own.

        Checked structurally rather than against one known-bad literal: any
        trailer the script writes must interpolate the value it was given, so a
        different hard-coded name could not slip back in unnoticed.
        """
        body = TRACKER_SH.read_text()
        trailer_lines = [
            line for line in body.splitlines()
            if line.strip().lower().startswith("co-authored-by:")
        ]
        self.assertTrue(
            trailer_lines,
            "no co-author trailer line found in %s at all — the extraction "
            "found nothing, so this check would pass vacuously" % TRACKER_SH,
        )
        for line in trailer_lines:
            with self.subTest(line=line.strip()):
                self.assertIn(
                    "${COAUTHOR}", line,
                    "a co-author trailer in the script names an author of its "
                    "own instead of interpolating the stated one: %r"
                    % line.strip(),
                )
        self.assertIn(
            COAUTHOR_ENV, body,
            "the script does not read %s" % COAUTHOR_ENV,
        )


class TestAnchorTrackerDryRun(_TrackerHarness):
    def test_dry_run_changes_nothing_and_prints_what_it_would_do(self):
        r = self.run_tracker(
            "--dry-run", self.public_head,
            coauthor="Test Author <noreply@example.invalid>",
        )
        self.assertEqual(
            r.returncode, 0,
            "--dry-run is not accepted\nstdout=%r stderr=%r"
            % (r.stdout, r.stderr),
        )
        out = r.stdout + r.stderr
        self.assertIn(
            self.public_short, out,
            "the dry run does not print the anchor value it would write",
        )
        self.assertIn(
            str(self.private), out,
            "the dry run does not name the repository it would commit to",
        )
        self.assertEqual(
            self.private_head(), self.private_head_before,
            "--dry-run committed to the private repository",
        )
        self.assertIn(
            "deadbeef", self.tracker.read_text(),
            "--dry-run rewrote the ledger file on disk",
        )

    def test_environment_variable_rehearses_exactly_like_the_flag(self):
        """The gate cannot pass a flag, so the variable must do the same job.

        The pre-push gate invokes this script with a fixed argument list. If
        only the flag rehearsed, the gate itself could never be proved without
        a real outward write — which is the thing being guarded against.
        """
        env_run = self.run_tracker(
            self.public_head,
            coauthor="Test Author <noreply@example.invalid>",
            dry_run_env=True,
        )
        self.assertEqual(
            env_run.returncode, 0,
            "ANCHOR_TRACKER_DRY_RUN=1 was not honoured\nstdout=%r stderr=%r"
            % (env_run.stdout, env_run.stderr),
        )
        self.assertIn("DRY RUN", env_run.stdout + env_run.stderr)
        self.assertEqual(
            self.private_head(), self.private_head_before,
            "the environment rehearsal committed to the private repository",
        )

    def test_dry_run_still_refuses_without_a_stated_coauthor(self):
        """A rehearsal must refuse for the same reasons the real run would.

        A dry run that passes where the real run would refuse is a rehearsal
        of a different script.
        """
        r = self.run_tracker("--dry-run", self.public_head)
        self.assertNotEqual(
            r.returncode, 0,
            "--dry-run reported success for a run the real path would refuse\n"
            "stdout=%r stderr=%r" % (r.stdout, r.stderr),
        )
        # A bare "it exited non-zero" would pass VACUOUSLY before --dry-run
        # exists at all: today the flag is parsed as a revision and git dies
        # with "Needed a single revision", which is a different refusal for a
        # different reason. Pin the REASON so this can only pass once the
        # rehearsal path genuinely reaches the co-author check.
        self.assertIn(
            COAUTHOR_ENV, r.stdout + r.stderr,
            "--dry-run refused, but not for the stated-co-author reason; it "
            "refused before reaching that check\nstdout=%r stderr=%r"
            % (r.stdout, r.stderr),
        )


class TestAnchorTrackerStatesItsPushTarget(unittest.TestCase):
    def test_the_script_allows_the_url_this_file_builds(self):
        """The allow list and this file name one repository.

        This file builds the private repository's URL from the scripts that
        state its parts; anchor-tracker.sh states the URL it allows. Were the
        two to drift apart, the acceptance test below would fail without
        saying why, so their agreement is checked by name.
        """
        # The script builds the URL from the repository name it states once
        # (PRIVATE_REPO_DIRNAME), so that one reference is expanded here.
        stated = [
            line.strip().split("=", 1)[1].strip().strip('"')
            .replace("${PRIVATE_REPO_DIRNAME}", _PRIVATE_NAME)
            for line in TRACKER_SH.read_text().splitlines()
            if line.strip().startswith("PRIVATE_REPO_URL=")
        ]
        self.assertEqual(
            stated, [PRIVATE_URL],
            "anchor-tracker.sh should state exactly one PRIVATE_REPO_URL, the "
            "private repository's own, as the allow list for its push target",
        )


class TestAnchorTrackerPushesOnlyToThePrivateRepository(_TrackerHarness):
    """The anchor step's own push-target check stands alone.

    The private repository's pre-push hook refuses a push to any other place,
    but a clone whose hooks are not active has no such hook. So before it
    writes, the anchor step refuses a private remote with ANY push URL that is
    not the private repository's own, in whatever spelling, and the dry run
    applies the same check. Every case here is a dry run, so a refusal can only
    come from the check, never from a push that failed.
    """

    COAUTHOR = "Test Author <noreply@example.invalid>"

    def set_push_urls(self, *urls):
        # Exit 5 means there was no push URL to unset, which is fine here.
        subprocess.run(
            ["git", "config", "--unset-all", "remote.origin.pushurl"],
            cwd=str(self.private), capture_output=True, text=True,
            env=self.env,
        )
        for url in urls:
            _git(self.private, "config", "--add", "remote.origin.pushurl", url,
                 env=self.env)

    def dry_run(self):
        return self.run_tracker(
            "--dry-run", self.public_head, coauthor=self.COAUTHOR)

    def test_the_stand_in_serves_the_private_repository_and_nothing_else(self):
        """The fixture's premise, with a true positive and a true negative."""
        served = subprocess.run(
            ["git", "ls-remote", PRIVATE_URL],
            capture_output=True, text=True, env=self.env,
        )
        self.assertEqual(served.returncode, 0, served.stderr)
        self.assertIn("refs/heads/master", served.stdout)
        other = "git@%s:%s/%s-other.git" % (_HOST, _OWNER, _PRIVATE_NAME)
        refused = subprocess.run(
            ["git", "ls-remote", other],
            capture_output=True, text=True, env=self.env,
        )
        self.assertNotEqual(
            refused.returncode, 0,
            "the ssh stand-in served a repository it does not stand in for, "
            "so it cannot show where a push went",
        )
        log = self.ssh_log.read_text()
        self.assertIn("served git-upload-pack " + _PRIVATE_KEY, log)
        self.assertIn("refused", log)

    def test_refuses_every_push_url_that_is_not_the_private_repository(self):
        elsewhere = self.tmp / "elsewhere.git"
        not_private = [
            str(elsewhere),                                        # a local path
            elsewhere.as_uri(),                                    # a file URL
            "git@%s:%s/%s-wiki.git" % (_HOST, _OWNER, _PUBLIC_NAME),
            "git@%s:%s/%s-sibling.git" % (_HOST, _OWNER, _PRIVATE_NAME),
            "git@%s:SomeoneElse/%s.git" % (_HOST, _PRIVATE_NAME),
            "git@gitlab.com:%s/%s.git" % (_OWNER, _PRIVATE_NAME),
            "git@%s.example.invalid:%s/%s.git" % (_HOST, _OWNER, _PRIVATE_NAME),
        ]
        for url in not_private:
            with self.subTest(url=url):
                self.set_push_urls(url)
                r = self.dry_run()
                self.assertEqual(
                    r.returncode, 2,
                    "the anchor step accepted a push URL that is not the "
                    "private repository's: %r\nstdout=%r stderr=%r"
                    % (url, r.stdout, r.stderr),
                )
                self.assertIn("REFUSED by the push target check", r.stderr)
                self.assertIn(
                    url, r.stderr, "the refusal does not name the URL it refused")
        self.assertEqual(self.private_head(), self.private_head_before)

    def test_refuses_one_push_url_among_good_ones(self):
        """A push goes to every push URL, so every one is checked."""
        wiki = "git@%s:%s/%s-wiki.git" % (_HOST, _OWNER, _PUBLIC_NAME)
        self.set_push_urls(PRIVATE_URL, wiki)
        r = self.dry_run()
        self.assertEqual(
            r.returncode, 2, "stdout=%r stderr=%r" % (r.stdout, r.stderr))
        self.assertIn("REFUSED by the push target check", r.stderr)
        self.assertIn(wiki, r.stderr)

    def test_accepts_every_spelling_of_the_private_repository(self):
        spellings = [
            PRIVATE_URL,
            "git@%s:%s/%s" % (_HOST, _OWNER, _PRIVATE_NAME),
            "https://%s/%s/%s.git" % (_HOST, _OWNER, _PRIVATE_NAME),
            "ssh://git@%s/%s/%s.git" % (_HOST, _OWNER, _PRIVATE_NAME),
            "ssh://git@ssh.%s:443/%s/%s.git" % (_HOST, _OWNER, _PRIVATE_NAME),
            "git@%s:%s/%s.git" % (_HOST, _OWNER.lower(), _PRIVATE_NAME.upper()),
        ]
        for url in spellings:
            with self.subTest(url=url):
                self.set_push_urls(url)
                r = self.dry_run()
                self.assertEqual(
                    r.returncode, 0,
                    "a spelling of the private repository's URL was refused: "
                    "%r\nstdout=%r stderr=%r" % (url, r.stdout, r.stderr),
                )
                self.assertIn("DRY RUN", r.stdout)


class TestAnchorTrackerShowsWhyItsPushWasRefused(_TrackerHarness):
    """A refused private push says why, where the person pushing reads it.

    The anchor step used to discard both streams of its push, so a refusal
    showed only that the push had failed. git hands a pre-push hook's standard
    output to the push's standard output (measured on git 2.39), and the
    private repository's own hook prints its refusals there, so both streams
    of the push have to reach the person.
    """

    def test_a_refused_push_shows_its_reason(self):
        hooks = self.tmp / "private-hooks"
        hooks.mkdir()
        hook = hooks / "pre-push"
        hook.write_text(
            "#!/bin/sh\n"
            "echo 'refusal reason on standard output'\n"
            "echo 'refusal reason on standard error' >&2\n"
            "exit 1\n"
        )
        hook.chmod(0o755)
        _git(self.private, "config", "core.hooksPath", str(hooks), env=self.env)
        r = self.run_tracker(
            self.public_head, coauthor="Test Author <noreply@example.invalid>")
        self.assertEqual(
            r.returncode, 1,
            "a refused push did not fail the anchor step\nstdout=%r stderr=%r"
            % (r.stdout, r.stderr),
        )
        for reason in ("refusal reason on standard output",
                       "refusal reason on standard error"):
            with self.subTest(reason=reason):
                self.assertIn(
                    reason, r.stderr,
                    "the refused push's reason did not reach the anchor "
                    "step's standard error\nstdout=%r stderr=%r"
                    % (r.stdout, r.stderr),
                )
        remote_master = _git(
            self.private_bare, "rev-parse", "refs/heads/master", env=self.env
        ).stdout.strip()
        self.assertEqual(
            remote_master, self.private_head_before,
            "a refused push still reached the private remote",
        )


class TestAnchorTrackerSaysAlreadyOnlyWhenHomeHasIt(_TrackerHarness):
    """The line in the file is not the anchor at home.

    The anchor step writes the line, commits it and pushes it. When the commit
    or the push is refused the line stays in the file, so a second try of the
    same public push finds it there. That try used to say "already at", end 0
    and let the public push go on, with the anchor never at home. Each case
    here fails once for its own reason and is then tried again as it stands.
    """

    COAUTHOR = "Test Author <noreply@example.invalid>"

    def attempt(self):
        return self.run_tracker(self.public_head, coauthor=self.COAUTHOR)

    def home_line(self):
        return _git(
            self.private_bare, "show", "refs/heads/master:" + LEDGER_FILENAME,
            env=self.env,
        ).stdout

    def assert_second_try_is_no_success(self, first_code):
        first = self.attempt()
        self.assertEqual(
            first.returncode, first_code,
            "the case did not fail the first time the way it sets out to\n"
            "stdout=%r stderr=%r" % (first.stdout, first.stderr),
        )
        self.assertIn(
            self.public_short, self.tracker.read_text(),
            "the first try did not leave the line in the file, so the second "
            "one does not meet what this case is about",
        )
        second = self.attempt()
        self.assertNotIn(
            self.public_short, self.home_line(),
            "the anchor reached the private repository at home, so this case "
            "does not show a success said too early",
        )
        self.assertEqual(
            second.returncode, 1,
            "the second try ended %d although the anchor is not at home\n"
            "stdout=%r stderr=%r"
            % (second.returncode, second.stdout, second.stderr),
        )
        self.assertNotIn("already at", second.stdout + second.stderr)
        self.assertIn(
            "home does not show this commit", second.stderr,
            "the second try does not say what is missing",
        )
        self.assertIn(
            str(self.private), second.stderr,
            "the second try does not name the repository to look at",
        )

    def test_an_anchor_that_is_at_home_is_already_there(self):
        """The other side of the rule: a true "already at" stays a success."""
        first = self.attempt()
        self.assertEqual(
            first.returncode, 0,
            "stdout=%r stderr=%r" % (first.stdout, first.stderr))
        self.assertIn(self.public_short, self.home_line())
        head = self.private_head()
        second = self.attempt()
        self.assertEqual(
            second.returncode, 0,
            "stdout=%r stderr=%r" % (second.stdout, second.stderr))
        self.assertIn("already at", second.stdout)
        self.assertEqual(self.private_head(), head)

    def test_after_a_refused_push(self):
        hook = self.private_bare / "hooks" / "pre-receive"
        hook.parent.mkdir(exist_ok=True)
        hook.write_text("#!/bin/sh\necho 'no room' >&2\nexit 1\n")
        hook.chmod(0o755)
        self.assert_second_try_is_no_success(1)

    def test_after_a_push_from_a_clone_that_is_behind(self):
        other = self.tmp / "other"
        _git(self.tmp, "clone", "-q", PRIVATE_URL, str(other), env=self.env)
        (other / "note.txt").write_text("another machine pushed first\n")
        _git(other, "add", "note.txt", env=self.env)
        _git(other, "commit", "-qm", "another", env=self.env)
        _git(other, "push", "-q", "origin", "HEAD:master", env=self.env)
        self.assert_second_try_is_no_success(1)

    def test_after_a_refused_commit(self):
        hook = self.private / ".git" / "hooks" / "commit-msg"
        hook.parent.mkdir(exist_ok=True)
        hook.write_text("#!/bin/sh\necho 'the message is refused' >&2\nexit 1\n")
        hook.chmod(0o755)
        self.assert_second_try_is_no_success(1)

    def test_after_the_after_commit_check_refused(self):
        (self.private / "other.txt").write_text("staged by someone else\n")
        _git(self.private, "add", "other.txt", env=self.env)
        self.assert_second_try_is_no_success(2)

    def test_when_home_gives_no_answer(self):
        """No answer is not a yes: the anchor may be there, and nobody knows."""
        first = self.attempt()
        self.assertEqual(
            first.returncode, 0,
            "stdout=%r stderr=%r" % (first.stdout, first.stderr))
        self.env["GIT_SSH_COMMAND"] = "false"
        second = self.attempt()
        self.assertEqual(
            second.returncode, 1,
            "stdout=%r stderr=%r" % (second.stdout, second.stderr))
        self.assertNotIn("already at", second.stdout + second.stderr)
        self.assertIn("no answer", second.stderr)


if __name__ == "__main__":
    unittest.main()
