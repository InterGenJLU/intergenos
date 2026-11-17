"""The Vim check reports suite failures and has a noninteractive time bound."""
from pathlib import Path
import re
import subprocess


RECIPE = Path(__file__).resolve().parents[2] / "packages/core/vim/build.sh"


def run_check(tmp_path, mode, *, short_bound=False):
    commands = tmp_path / "commands"
    commands.mkdir()
    (tmp_path / "home").mkdir()
    (tmp_path / "runtime").mkdir(mode=0o700)
    testdir = tmp_path / "src/testdir"
    testdir.mkdir(parents=True)
    (testdir / "Make_all.mak").write_text("test_other\ntest_plugin_glvs\n")
    # The unavailable test account is the only external boundary replaced here.
    (commands / "chown").write_text("#!/bin/sh\nexit 0\n")
    (commands / "su").write_text(
        "#!/bin/sh\n"
        "if read unexpected; then echo INPUT_WAS_AVAILABLE; exit 90; fi\n"
        "echo STDIN_EOF\n"
        "case \"$SU_MODE\" in\n"
        "  sleep) exec /usr/bin/sleep 30 ;;\n"
        "  fail) echo 'suite stdout retained'; "
        "echo 'Found errors in Test_known_failure():' >src/testdir/test_result.log; exit 7 ;;\n"
        "  pass) echo 'Executed: 1 Tests'; echo 'Failed: 0 Tests' >src/testdir/test_result.log; exit 0 ;;\n"
        "esac\n"
    )
    for command in commands.iterdir():
        command.chmod(0o700)
    source = RECIPE.read_text()
    if short_bound:
        source, count = re.subn(
            r"(timeout --kill-after=10s )\d+s", r"\g<1>0.1s", source
        )
        assert count == 1, "the check has no explicit timeout"
    recipe = tmp_path / "build.sh"
    recipe.write_text(source)
    env = {
        "PATH": str(commands) + ":/usr/bin:/bin",
        "HOME": str(tmp_path / "home"),
        "LANG": "C",
        "XDG_RUNTIME_DIR": str(tmp_path / "runtime"),
        "SU_MODE": mode,
    }
    return subprocess.run(
        ["/usr/bin/bash", "-c", 'source "$1"; check', "check", str(recipe)],
        cwd=tmp_path, env=env, input="must not reach the suite\n",
        text=True, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, timeout=20,
    )


def test_suite_failure_is_returned_with_named_summary(tmp_path):
    result = run_check(tmp_path, "fail")
    assert result.returncode == 7, result.stdout
    assert "suite stdout retained" in result.stdout
    assert "Test_known_failure()" in result.stdout


def test_suite_input_is_eof_even_if_the_caller_supplies_data(tmp_path):
    result = run_check(tmp_path, "pass")
    assert result.returncode == 0, result.stdout
    assert "STDIN_EOF" in result.stdout
    assert "INPUT_WAS_AVAILABLE" not in result.stdout


def test_timeout_is_returned_and_its_log_is_kept(tmp_path):
    result = run_check(tmp_path, "sleep", short_bound=True)
    assert result.returncode == 124, result.stdout
    assert "STDIN_EOF" in result.stdout
    assert "exit 124" in result.stdout


def test_existing_exclusion_is_preserved(tmp_path):
    result = run_check(tmp_path, "pass")
    assert result.returncode == 0, result.stdout
    assert (tmp_path / "src/testdir/Make_all.mak").read_text() == "test_other\n"
