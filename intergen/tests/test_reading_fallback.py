"""A usable inventory still takes precedence over the narrower local readings."""

import pytest

from intergen.class_routes import disks
from intergen.tests.test_security_posture_answers import _ask, _outputs, _router


@pytest.mark.parametrize(("question", "term"), (
    ("is my disk encrypted", "lsblk"),
    ("is my hard drive encrypted", "lsblk"),
    ("is the root filesystem encrypted", "lsblk"),
    ("do i have a firewall", "nftables"),
))
def test_unusable_output_is_never_reported_as_a_status(tmp_path, monkeypatch, question, term):
    monkeypatch.setattr(disks, "_ROOT", tmp_path, raising=False)
    result = _ask(_router(_outputs(lsblk="ok", active=("ok", True), enabled=("ok", True))), question)
    assert result and result.source == "direct_answer"
    assert term in result.text and "couldn't" in result.text


def test_the_full_probe_still_has_first_word(monkeypatch):
    def unexpected(*_args):
        pytest.fail("a successful drive listing needs no second reading")

    monkeypatch.setattr(disks, "encryption", unexpected, raising=False)
    assert "cryptroot" in _ask(_router(), "is my disk encrypted").text
    assert "firewall is on" in _ask(_router(), "do i have a firewall").text
