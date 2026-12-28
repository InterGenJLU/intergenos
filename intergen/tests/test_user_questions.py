"""Exercise the whole question and the local evidence behind each answer."""

from types import SimpleNamespace

import pytest

from intergen.class_routes import account


class _Router:
    def _direct_answer_result(self, _typed, text, *_names, **_fields):
        return text


def _tell(route, question):
    return route.answer(_Router(), SimpleNamespace(user_input=question, t0=0.0), question)


@pytest.fixture
def local(tmp_path, monkeypatch):
    etc = tmp_path / "etc"
    etc.mkdir()
    (etc / "passwd").write_text("pat:x:1100:100::/home/pat:/bin/sh\nlee:x:1101:101::/home/lee:/bin/sh\n")
    (etc / "login.defs").write_text("UID_MIN 1000\nUID_MAX 60000\n")
    (etc / "group").write_text("staff:x:100:\naudio:x:102:pat\n")
    monkeypatch.setattr(account, "_ROOT", tmp_path)
    monkeypatch.setattr(account, "getuid", lambda: 1100)
    return etc


@pytest.mark.parametrize("question", (
    "who uses this computer", "who can log in to this pc", "who can sign in here", "what accounts exist on this pc", "which users have a login here",
    "who has a user account on my laptop", "list the users on this laptop",
))
def test_local_logins(local, question):
    answer = _tell(account, question)
    assert answer and "pat" in answer and "lee" in answer and "logged in" not in answer


@pytest.mark.parametrize("question", ("how many users are on this computer", "how many local accounts are there"))
def test_number_of_local_users(local, question):
    assert "2 regular local" in _tell(account, question)


@pytest.mark.parametrize("question", ("is there a guest account", "are there any guest accounts",
                                      "is there a guest login here", "does this pc have a guest user"))
def test_guest_name_does_not_prove_login_permission(local, question):
    path = local / "passwd"
    path.write_text(path.read_text() + "guest2:x:1200:1200::/home/guest2:/bin/sh\n")
    assert "no local account named" in _tell(account, question)
    path.write_text(path.read_text() + "guest:x:1201:1201::/home/guest:/bin/false\n")
    assert "lists a local account named" in _tell(account, question)
    path.write_text("bad row\n")
    assert "couldn't read" in _tell(account, question)


@pytest.mark.parametrize("question", (
    "what groups is my user in", "which groups does my user belong to",
    "what groups is this account a member of", "list the groups for this login",
))
def test_user_groups(local, question):
    answer = _tell(account, question)
    assert answer and "staff" in answer and "audio" in answer


@pytest.mark.parametrize("question", (
    "who uses this computer most", "how many users are signed in", "how many firefox accounts are there",
    "how do i enable the guest account", "which groups is this account in on my phone",
    "is the guest account enabled", "does this login have access to guest files",
))
def test_account_questions_keep_their_subject(question):
    assert _tell(account, question) is None


@pytest.mark.parametrize("question, limited", [
    ("who can log in to this pc", True), ("who else can sign in here", True), ("who uses this computer", False)])
def test_who_can_sign_in_is_more_than_who_has_an_account(monkeypatch, question, limited):
    monkeypatch.setattr(account.accounts, "local_users", lambda *_root, **_whose: ["alex", "sam"])
    told = _tell(account, question)
    assert "`alex` and `sam` have regular local accounts here" in told
    assert ("can be locked" in told) is limited
