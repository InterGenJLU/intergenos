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
    "is there a microphone on this laptop", "does my computer have a built-in mic",
    "do i have a mic on this machine", "is a microphone connected to this pc",
    "is there a mic on this computer",
))
def test_input_is_not_an_audio_test(tmp_path, monkeypatch, question):
    monkeypatch.setattr(attached_devices, "_ROOT", tmp_path)
    answer = _tell(attached_devices, question)
    assert answer and "microphone" in answer and "Sound" in answer


def test_builtin_and_live_audio_are_different(tmp_path, monkeypatch):
    monkeypatch.setattr(attached_devices, "_ROOT", tmp_path)
    card = tmp_path / "proc/asound/card0"
    card.mkdir(parents=True)
    (card.parent / "pcm").write_text("00-00: Analog : Analog : capture 1\n")
    (card.parent / "cards").write_text(" 0 [PCH ]: HDA - Sound\n")
    (card / "codec#0").write_text("  Pin Default 0xb7a60130: [Fixed] Mic at Oth Mobile-In\n")
    answer = _tell(attached_devices, "does this computer have a mic")
    assert answer == "The sound driver reports a built-in microphone."
    (card.parent / "cards").write_text(" 0 [USB ]: USB-Audio - USB Microphone\n")
    (card / "codec#0").write_text("")
    assert "USB microphone" not in _tell(attached_devices, "does my laptop have a built-in microphone")


@pytest.mark.parametrize("question", (
    "can you hear me", "can my browser hear me", "how do i turn on the mic",
    # Whether anything listens is what is asked here, and the listed text says it.
    "can this computer hear me", "can my laptop hear me",
    "is the microphone working", "does this phone have a microphone",
    "is there a mic on this laptop and is it muted",
))
def test_input_does_not_claim_other_questions(question):
    assert _tell(attached_devices, question) is None
