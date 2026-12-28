"""Exercise the whole question and the local evidence behind each answer."""

from types import SimpleNamespace

import pytest

from intergen.class_routes import attached_devices


class _Router:
    def _direct_answer_result(self, _typed, text, *_names, **_fields):
        return text


def _tell(route, question):
    return route.answer(_Router(), SimpleNamespace(user_input=question, t0=0.0), question)


@pytest.mark.parametrize("question", (
    "do i have a microphone",
    "is there a mic plugged in",
    "is my microphone connected",
    "does this laptop have a mic",
    "is a microphone detected",
))
def test_microphone_questions(monkeypatch, tmp_path, question):
    monkeypatch.setattr(attached_devices, "_ROOT", tmp_path, raising=False)
    answer = _tell(attached_devices, question)
    assert answer and "microphone" in answer and "Sound" in answer


@pytest.mark.parametrize("question", (
    "how do i plug in a mic",
    "is my microphone muted",
    "which microphone am i using",
    "does firefox have microphone access",
    "do i have a mic on my phone",
))
def test_other_microphone_questions_stay_out(question):
    assert _tell(attached_devices, question) is None


_CAPTURE = "00-00: Analog : Analog : playback 1 : capture 1\n"
_PIN = "  Pin Default 0xb7a60130: [{}] Mic at Oth Mobile-In\n"


@pytest.mark.parametrize(("pcm", "cards", "pins", "expected"), (
    ("", "", "", "no recording"),
    ("00-00: Mic : Mic : playback 1\n", "", "", "no recording"),
    (_CAPTURE, "", _PIN.format("Fixed"), "built-in microphone"),
    (_CAPTURE, "", _PIN.format("Jack"), "can't tell"),
    (_CAPTURE, "", "", "can't tell"),
    ("00-06: DMIC : DMIC : capture 1\n", "", "", "microphone input"),
    (_CAPTURE, " 0 [USB  ]: USB-Audio - USB Microphone\n", "", "USB microphone"),
    (_CAPTURE, " 1 [USB  ]: USB-Audio - USB Microphone\n", "", "can't tell"),
    (_CAPTURE, " 0 [USB  ]: USB-Audio - USB Line In\n", "", "can't tell"),
    ("bad row\n", "", "", "couldn't read"),
))
def test_capture_hardware_is_not_a_plug_test(tmp_path, monkeypatch, pcm, cards, pins, expected):
    tree = tmp_path / "proc/asound"
    (tree / "card0").mkdir(parents=True)
    (tree / "pcm").write_text(pcm)
    (tree / "cards").write_text(cards)
    (tree / "card0/codec#0").write_text(pins)
    monkeypatch.setattr(attached_devices, "_ROOT", tmp_path)
    assert expected in _tell(attached_devices, "do i have a microphone")
    plugged = _tell(attached_devices, "is a mic plugged in")
    assert "USB microphone" in plugged or "Sound" in plugged
    assert "built-in" not in plugged


def test_missing_source_and_a_refused_read(tmp_path, monkeypatch):
    monkeypatch.setattr(attached_devices, "_ROOT", tmp_path)
    assert "couldn't read" in _tell(attached_devices, "do i have a mic")
    monkeypatch.setattr(_Router, "_turn_forbids_tools", True, raising=False)
    assert "ran nothing" in _tell(attached_devices, "do i have a mic")
