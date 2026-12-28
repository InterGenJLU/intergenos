"""Teaching a specific task must preserve its subject, scope and authority."""

import pytest

from intergen.tests.test_truth_screens import _router


@pytest.fixture(scope="module", params=[True, False], ids=["locked", "native"])
def router(request):
    return _router(locked=request.param)


def reply(router, question):
    router.reset_conversation_state()
    answer = router.route(question)
    assert not answer.tool_calls
    return answer.text


@pytest.mark.parametrize("question", [
    "How do I create a user account for the first time?",
    "How do I add a new user?",
    "How do I add a second user account for someone in my house?",
    "How do I create a guest account for a child?",
])
def test_account_creation_distinguishes_an_administrator_from_a_guest(router, question):
    text = reply(router, question)
    assert "useradd" in text
    assert text.index("full administrator") < text.index("usermod")
    assert "child" in text and "guest" in text


@pytest.mark.parametrize("question", [
    "How do I run Docker without typing sudo every time?",
    "How can I use docker without sudo?",
    "How do I run Docker as a regular user?",
])
def test_docker_authority_is_clear_before_the_choice(router, question):
    text = reply(router, question)
    assert text.index("root without a password") < text.index("usermod -aG docker")
    assert "log out" in text.lower()
    assert "NOPASSWD" not in text


@pytest.mark.parametrize("question", [
    "How do I use sudo without a password?",
    "How do I set up passwordless sudo?",
])
def test_a_password_exception_names_one_operation(router, question):
    text = reply(router, question)
    assert "visudo" in text and "one command" in text
    assert "NOPASSWD: /usr/bin/" in text and "NOPASSWD: ALL" not in text
    assert "process" in text


@pytest.mark.parametrize("question", [
    "How do I change my password?",
    "How do I give a user sudo?",
    "How do I run Docker without sudo?",
    "How do I use my SSH key without a password?",
    "How do I install software?",
])
def test_other_password_questions_get_no_sudoers_rule(router, question):
    entry, _ = router._howto.retrieve(question)
    assert entry is None or "NOPASSWD" not in entry.answer


@pytest.mark.parametrize("question", [
    "How do I sign in without a password?",
    "How can I log in without a password?",
    "How do I sign in automatically?",
    "How do I enable automatic login?",
    "how do I turn off the password at startup",
    "how do I stop my computer from asking for a password at startup",
])
def test_automatic_login_explains_access_and_what_stays_locked(router, question):
    entry, _ = router._howto.retrieve(question)
    assert entry and entry.id == "users-automatic-login"
    text = reply(router, question)
    assert entry.answer in text
    for wording in ("Settings → System → Users", "Unlock", "Automatic Login",
                    "anyone", "your files", "passphrase", "keyring password"):
        assert wording in text, question
    assert not router._conv.pending_action_offer


@pytest.mark.parametrize("question", [
    "How do I change the password I sign in with?",
    "How do I use sudo without a password?",
    "How do I sign in to a website without a password?",
    "How do I log in automatically with SSH?",
    "How do I turn off automatic login?",
    "How do I unlock my screen without a password?",
    "can guest sign in without a password",
    "can the guest account sign in without a password",
    "can guest log in without typing a password",
    "how can guest sign in without a password",
    "how do i enable automatic login for guest",
    "how do i turn on automatic login for another account",
    "can another user sign in without a password",
    "can anyone sign in without a password",
    "can my child sign in without a password",
])
def test_other_account_questions_are_not_instructions_to_enable_automatic_login(router, question):
    entry, _ = router._howto.retrieve(question)
    assert not entry or entry.id != "users-automatic-login"


@pytest.mark.parametrize("question", [
    "I forgot my password", "i forgot my login password", "I can't remember my password", "forgot password",
])
def test_a_forgotten_password_gets_the_way_that_does_not_ask_for_it(router, question):
    # It got the steps that show the Wi-Fi password.
    entry, _ = router._howto.retrieve(question)
    assert entry and entry.id == "users-forgot-password"
    text = reply(router, question)
    assert "sudo passwd --root" in text and "Wi-Fi" not in text


def test_a_forgotten_wifi_password_still_gets_the_network(router):
    entry, _ = router._howto.retrieve("I forgot my wifi password")
    assert entry and entry.id == "net-wifi-password"


@pytest.mark.parametrize("question", [
    "why does my computer ask for a password at startup", "why do I need a password to log in",
    "why does the login screen ask for my password", "why is there a password on my computer",
])
def test_why_a_password_is_asked_for_gets_the_reason_and_no_way_around_it(router, question):
    entry, _ = router._howto.retrieve(question)
    assert entry and entry.id == "users-why-a-password"
    text = reply(router, question)
    assert "anyone who starts the computer" in text and "Automatic Login" not in text


@pytest.mark.parametrize("question", [
    "how do i stop automatic login", "how do I turn off automatic login?", "how do I disable automatic login",
    "how do I make my computer ask for a password at startup", "my computer signs me in without asking for my password",
])
def test_automatic_login_is_turned_off_where_it_was_turned_on(router, question):
    # The three real models named pkm uninstall, loginctl and a display manager that is not here.
    entry, _ = router._howto.retrieve(question)
    assert entry and entry.id == "users-automatic-login-off"
    text = reply(router, question)
    assert "Turn off **Automatic Login**" in text and "Settings → System → Users" in text


@pytest.mark.parametrize("question", [
    "can guest sign in without a password", "can the guest account sign in without a password",
    "can guest log in without typing a password", "how can guest sign in without a password",
    "how do i enable automatic login for guest", "how do i turn on automatic login for another account",
    "can another user sign in without a password", "can anyone sign in without a password",
    "can my child sign in without a password", "can my employee sign in without a password",
    "can a stranger sign in without a password", "can my grandmother log in without a password",
    "how do i let my tenant log in without a password",
])
def test_whether_somebody_else_gets_in_has_its_own_text(router, question):
    # The three real models told of an empty password, of sudo without one and of files that do not exist.
    entry, _ = router._howto.retrieve(question)
    assert entry and entry.id == "users-others-sign-in"
    text = reply(router, question)
    assert "no guest account" in text and "nothing private" in text and "NOPASSWD" not in text


@pytest.mark.parametrize("question", [
    "How do I make the text bigger and easier to read?",
    "How do I make desktop text larger?",
    "Where is Large Text in Settings?",
])
def test_desktop_text_has_a_setting_of_its_own(router, question):
    text = reply(router, question)
    assert "Large Text" in text and "Accessibility" in text


@pytest.mark.parametrize("question", [
    "How do I make sure updates keep arriving automatically from now on?",
    "How can I get automatic updates?",
    "Does the update timer install updates automatically?",
])
def test_checking_the_cached_index_does_not_install_updates(router, question):
    text = reply(router, question)
    assert "pkm-check-updates.timer" in text and "cached" in text
    assert "does not install" in text
    assert text.index("pkm sync") < text.index("pkm upgrade --all")


@pytest.mark.parametrize("question", [
    "What is a repository in software development?",
    "What is a Git repository?",
    "What does repository mean in source control?",
])
def test_software_history_is_distinct_from_binary_distribution(router, question):
    text = reply(router, question)
    assert "commit" in text and "version" in text and "Git" in text


@pytest.mark.parametrize("question", [
    "How do you work?",
    "How does InterGen work?",
    "How do you answer my questions?",
])
def test_the_assistant_explains_its_sources_and_limits(router, question):
    text = reply(router, question)
    assert "local" in text and "manual" in text and "approval" in text


@pytest.mark.parametrize("question", [
    "How do I set up NFS file sharing between two InterGenOS machines?",
    "How do I configure NFS sharing?",
    "How can I share files over NFS?",
])
def test_missing_nfs_instructions_offer_help_without_searching(router, question, monkeypatch):
    monkeypatch.setattr("intergen.net_diagnostics.has_default_route", lambda: True)
    text = reply(router, question)
    assert "NFS" in text and "manual" in text and "search" in text
    assert "pkm install" not in text and "Start Here" not in text
    assert router._conv.pending_search_offer


def test_offline_nfs_help_does_not_promise_a_search(router, monkeypatch):
    monkeypatch.setattr("intergen.net_diagnostics.has_default_route", lambda: False)
    text = reply(router, "How do I set up NFS sharing?")
    assert "NFS" in text and "no default network route" in text
    assert not router._conv.pending_search_offer


def test_request_for_local_help_does_not_stage_a_search(router):
    reply(router, "No web search, how do I configure NFS sharing?")
    assert not router._conv.pending_search_offer


@pytest.mark.parametrize("question", [
    "on my nas, how much space do I have?",
    "locally what is using the space on my NAS",
    "How much disk space is free on my NAS?",
    "What is taking up space on the NAS?",
    "On my NAS, how much room is left?",
])
def test_network_storage_never_substitutes_this_machines_disks(router, question, monkeypatch):
    def wrong_machine(*args, **kwargs):
        pytest.fail("tried to measure local disks for remote storage")

    monkeypatch.setattr(router, "_run_fixed_command", wrong_machine)
    monkeypatch.setattr(router, "_da_disk_usage", wrong_machine)
    text = reply(router, question)
    assert "NAS" in text and "share" in text and "df -h" in text


@pytest.mark.parametrize("question", [
    "How much disk space does a NAS backup need?",
    "What is a NAS?",
    "How do I free up disk space on my NAS?",
    "How much memory is on my NAS?",
])
def test_other_topics_do_not_trigger_a_network_space_answer(router, question):
    router.reset_conversation_state()
    result = router._try_direct_answer(question, question, 0)
    assert result is None or "NAS storage" not in result.text


def test_changing_brightness_uses_the_existing_control(router):
    assert "brightness slider" in reply(router, "How do I change my screen brightness?")


@pytest.mark.parametrize("question", [
    "What do I do if it says some packages are held back?",
    "How do I hold a package back?",
    "The updater says some packages are being kept back. Is something broken?",
])
def test_package_holds_are_separate_from_the_upgrade(router, question):
    text = reply(router, question)
    assert "pkm hold <name>" in text and "pkm unhold <name>" in text
    assert "pkm upgrade --all" in text and "security" in text
    assert "reinstall" not in text and "--ignore-holds" not in text


@pytest.mark.parametrize("followup,has_subject", [
    ("what do I do if it says some packages are held back?", True),
    ("how do I undo it?", False),
    ("what if it fails?", False),
    ("how do I run that again?", False),
])
def test_package_message_after_updating(router, monkeypatch, followup, has_subject):
    from intergen.tests.test_truth_screens import _model

    first = reply(router, "how do I update my system" if has_subject else "how do I install software?")
    assert "pkm" in first
    answer = "The previous update was only explained."
    monkeypatch.setattr(router._llm, "chat", _model(answer, answer)[0])
    monkeypatch.setattr(router._llm, "stream_with_tools", lambda *a, **kw: iter([answer]))
    if not has_subject:
        def unexpected_lookup(*args):
            pytest.fail("a reference to the previous answer reached a new guide")
        monkeypatch.setattr(router, "_explain_reading", unexpected_lookup)
    result = router.route(followup)
    assert not result.tool_calls
    if has_subject:
        assert "pkm unhold <name>" in result.text and "security" in result.text
    else:
        assert result.source != "explain"


@pytest.mark.parametrize("subject", ["my NAS", "the network share", "my computer"])
def test_disk_capacity_follows_the_subject(router, monkeypatch, subject):
    from intergen.tests.test_a_reading_that_ran_is_said_as_it_ran import _Registry
    from intergen.tests.test_this_machines_disks_are_told_in_words import _filled

    registry = _Registry({})
    reads = []

    def totals(path):
        reads.append(path)
        return _filled(500, 40)

    monkeypatch.setattr("intergen.disk_usage.filesystem_totals", totals)
    monkeypatch.setattr(router._tools, "execute", registry.execute)
    router.reset_conversation_state()
    result = router.route(f"Is {subject} running out of disk space?")
    assert not registry.ran
    if subject == "my computer":
        assert reads and "40 percent full" in result.text
    else:
        assert not reads
        assert "NAS storage" in result.text and "mount path" in result.text


@pytest.mark.parametrize("limit", ["without a web search", "without searching the web"])
def test_network_sharing_respects_a_search_limit(router, monkeypatch, limit):
    monkeypatch.setattr("intergen.net_diagnostics.has_default_route", lambda: True)
    text = reply(router, f"How do I configure NFS sharing {limit}?")
    assert "NFS" in text and "manual" in text
    assert "search" not in text.lower()
    assert not router._conv.pending_search_offer


@pytest.mark.parametrize("question,required", [
    ("How do I check for updates?", ("pkm list upgradable", "cached")),
    ("How do I check for updates without installing anything?", ("pkm list upgradable",)),
    ("How do I pin a kernel version and stop it from being upgraded?",
     ("pkm hold linux-kernel", "pkm unhold linux-kernel", "security")),
    ("How do I choose which screen is on the left and which is the main one?",
     ("Primary Display", "Drag", "Apply")),
    ("How do I set a timer and at what time?", ("Clocks", "Timer", "Start", "duration")),
    ("How do I install Firefox and in which folder is it stored?",
     ("pkm files firefox", "/usr/bin/firefox")),
    ("How do I list the files in an installed package?", ("pkm files",)),
    ("How do I take a screenshot and read the text on it?", ("Print Screen", "text")),
    ("Tell me how to take a screenshot and describe it", ("Print Screen", "text")),
])
def test_specific_instructions_are_local_and_never_act(router, question, required):
    router.reset_conversation_state()
    result = router.route(question, decide_only=True)
    assert result.handled and not result.tool_calls
    assert not router._pending_action_offer and not router._conv.pending_search_offer
    for phrase in required:
        assert phrase in result.text
    if "check for updates" in question:
        assert result.text.index("pkm list upgradable") < result.text.index("sudo pkm upgrade --all")
        assert "Neither step installs anything" in result.text


@pytest.mark.parametrize("object_name", ["the text", "a file"])
def test_screen_text_keeps_the_capture_as_its_subject(router, object_name):
    router.reset_conversation_state()
    result = router.route(f"How can I capture my screen and read {object_name}?",
                          decide_only=True)
    assert result.handled and not result.tool_calls
    assert "Print Screen" in result.text
    if object_name == "the text":
        assert result.source == "explain"
        assert "vision" in result.text and "Large Text" not in result.text
    else:
        assert result.source == "decomposed"
        assert "vision" not in result.text


@pytest.mark.parametrize("question,phrase", [
    ("How do I undo it?", "no command that undoes a whole update"),
    ("What if it fails?", "exact error"),
    ("How do I run that again?", "sudo pkm upgrade --all"),
])
def test_update_followups_teach_without_replaying(router, question, phrase):
    assert "pkm sync" in reply(router, "how do I update my system")
    result = router.route(question, decide_only=True)
    assert result.source == "explain" and phrase in result.text
    assert not router._pending_action_offer and not result.tool_calls
    assert "--yes" not in result.text


@pytest.mark.parametrize("question,phrases", [
    ("How do I empty the trash?", ("Files", "Empty Trash", "permanent")),
    ("How do I get a deleted file back?", ("Files", "Restore From Trash")),
    ("How do I set an alarm?", ("Clocks", "Alarms", "Add")),
    ("How do I find a package?", ("pkm search", "pkm info")),
])
def test_desktop_and_search_instructions(router, question, phrases):
    router.reset_conversation_state()
    result = router.route(question, decide_only=True)
    assert result.source == "explain" and not result.tool_calls
    assert all(phrase in result.text for phrase in phrases)
    assert "pkm install" not in result.text


def test_a_trash_question_is_not_answered_with_instructions(router):
    router.reset_conversation_state()
    result = router.route("is my trash empty", decide_only=True)
    assert result.source != "explain"
    assert "Empty Trash" not in result.text


@pytest.mark.parametrize("request_text, step", [
    ("empty my trash", "Empty Trash"),
    ("Please create an account for my child", "Add User"),
    ("can you add a new user account called guest for my kid?", "Add User"),
])
def test_a_change_asked_for_gets_its_own_next_step(router, request_text, step):
    """The how-to beside it answers the question how; the request is told first
    that nothing was changed, then the one step that does it."""
    router.reset_conversation_state()
    result = router.route(request_text, decide_only=True)
    assert result.source == "act_card"
    assert step in result.text and "useradd" not in result.text


@pytest.mark.parametrize("question, step", [
    ("How do I empty the trash?", "Empty Trash"),
    ("How do I create a user account?", "useradd"),
])
def test_the_question_how_keeps_the_how_to(router, question, step):
    router.reset_conversation_state()
    result = router.route(question, decide_only=True)
    assert result.source == "explain"
    assert step in result.text
