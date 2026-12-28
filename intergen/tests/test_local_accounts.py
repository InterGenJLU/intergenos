"""Exercise the whole question and the local evidence behind each answer."""

from types import SimpleNamespace

import pytest

from intergen import intents, tool_process
from intergen.class_routes import account
from intergen.router import ConversationRouter


class _Router:
    def _direct_answer_result(self, _typed, text, *_names, **_fields):
        return text


def _tell(route, question):
    return route.answer(_Router(), SimpleNamespace(user_input=question, t0=0.0), question)


_ME = "pat:x:1200:1200:Private Name:/home/pat:/bin/bash\n"
_OTHER = "lee:x:1201:1201::/home/lee:/bin/sh\n"
_GROUPS = "staff:x:1200:\nadm:x:4:pat\nwheel:x:10:lee,pat\n"


def _files(root, monkeypatch, users=_ME + _OTHER, groups=_GROUPS):
    etc = root / "etc"
    etc.mkdir()
    (etc / "login.defs").write_text("UID_MIN 1200\nUID_MAX 59999\n")
    (etc / "passwd").write_text(
        "system:x:1100:1100::/var/lib/system:/bin/sh\n"
        "nobody:x:65534:65534::/:/bin/false\n" + users)
    (etc / "group").write_text(groups)
    monkeypatch.setattr(account, "_ROOT", root, raising=False)
    monkeypatch.setattr(account, "getuid", lambda: 1200, raising=False)


@pytest.mark.parametrize("question", (
    "who has an account on this computer",
    "who else has an account here",
    "list local user accounts",
    "which users have accounts on this pc",
    "what accounts are on this machine",
))
def test_accounts_questions(monkeypatch, tmp_path, question):
    _files(tmp_path, monkeypatch)
    answer = _tell(account, question)
    assert answer and "lee" in answer and "system" not in answer and "nobody" not in answer
    assert "Private" not in answer and "/home" not in answer
    assert ("pat" in answer) == ("else" not in question)


@pytest.mark.parametrize("question", (
    "how do i add an account",
    "who is logged in right now",
    "who has an account on my server",
    "list my email accounts",
    "is my account locked",
))
def test_other_accounts_questions_stay_out(question):
    assert _tell(account, question) is None


@pytest.mark.parametrize("question", (
    "does this login have admin rights",
    "does this account have administrator privileges",
    "is this login an administrator",
    "does my login have admin access",
    "is this an admin account",
))
@pytest.mark.parametrize(("extra", "expected"), ((",10(wheel)", "Yes."), ("", "No.")))
def test_admin_questions(question, extra, expected):
    assert intents.own_account_arm(question) == ("admin", None)
    record = "uid=1200(pat) gid=1200(staff) groups=1200(staff),4(adm)" + extra
    summarize = ConversationRouter._summarize_own_account
    assert summarize(question, record) is None
    answer = summarize(question, tool_process.with_account_database_fact(record))
    assert answer.startswith(expected) and "wheel" in answer


@pytest.mark.parametrize("question", (
    "how do i become an administrator",
    "is alex an administrator",
    "am i an administrator on my server",
    "make me an admin",
    "is the administrator logged in",
    "does this login have admin rights on my other computer",
    "does this login have admin rights without a password",
    "how do i check if this login has admin rights",
    "does this login have admin rights in firefox",
    "does this login have admin rights and can you add another user",
))
def test_other_admin_questions_stay_out(question):
    assert intents.own_account_arm(question) is None
    assert _tell(account, question) is None


@pytest.mark.parametrize("question", (
    "what groups does this login belong to",
    "which groups is my account in",
    "what groups is this login in",
    "list the groups for my account",
    "which groups does my account belong to",
))
def test_groups_questions(monkeypatch, tmp_path, question):
    _files(tmp_path, monkeypatch)
    answer = _tell(account, question)
    assert answer and "staff" in answer and "adm" in answer and "wheel" in answer


@pytest.mark.parametrize("question", (
    "how do i join a group",
    "list the groups on my server",
    "what groups is alex in",
    "list my chat groups",
    "add me to a group",
))
def test_other_groups_questions_stay_out(question):
    assert _tell(account, question) is None


def test_one_account_and_no_other(tmp_path, monkeypatch):
    _files(tmp_path, monkeypatch, users=_ME)
    assert "pat" in _tell(account, "who has an account here")
    assert "no other" in _tell(account, "who else has an account here")


@pytest.mark.parametrize(("groups", "expected"), (
    ("adm:x:1200:pat\nwheel:x:4:patrick\n", "omitted"),
    ("wheel:x:1200:\n", "listed"),
    ("staff:x:1200:\n", "omitted"),
    ("adm:x:4:pat\n", "couldn't read"),
    ("staff:x:1200:\nbad\n", "couldn't read"),
    ("staff:x:1200:\nwheel:x:1:pat\nwheel:x:2:\n", "couldn't read"),
))
def test_group_membership_is_exact(tmp_path, monkeypatch, groups, expected):
    _files(tmp_path, monkeypatch, groups=groups)
    answer = _tell(account, "which groups is this login in")
    if expected == "couldn't read":
        assert expected in answer
    else:
        assert ("wheel" in answer) == (expected == "listed") and "couldn't read" not in answer


@pytest.mark.parametrize("missing", ("group", "passwd", "login.defs"))
def test_missing_file_never_becomes_an_empty_list(tmp_path, monkeypatch, missing):
    _files(tmp_path, monkeypatch)
    (tmp_path / "etc" / missing).unlink()
    query = "which groups is this login in" if missing == "group" else "who has an account here"
    answer = _tell(account, query)
    assert "couldn't read" in answer and ("Settings" in answer or "id" in answer)


def test_ambiguous_uid_and_bad_user_row(tmp_path, monkeypatch):
    _files(tmp_path, monkeypatch, users=_ME + _OTHER.replace(":1201:", ":1200:"))
    assert "couldn't read" in _tell(account, "what groups is this login in")
    (tmp_path / "etc/passwd").write_text(_ME + "bad row\n")
    assert "couldn't read" in _tell(account, "list local user accounts")


def test_no_local_reads_when_declined(monkeypatch):
    monkeypatch.setattr(_Router, "_turn_forbids_tools", True, raising=False)
    assert "ran nothing" in _tell(account, "list local user accounts")
