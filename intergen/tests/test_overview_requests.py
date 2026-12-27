# SPDX-License-Identifier: GPL-3.0-or-later
"""Plain questions about the machine as a whole use its existing readings."""
import pytest

from intergen.class_routes import machine_state
from intergen.request_asked import asks_for_a_look, asks_for_an_act
from intergen.tests.test_how_this_machine_is_is_told_in_words import _tell, this_machine  # noqa: F401


@pytest.mark.parametrize("question", [
    "give me a quick status of this computer", "give me a status report",
    "give me a summary of my system", "how's the system looking?",
    "What shape is the laptop in?", "Is my laptop working properly?", "Check on my PC",
    "Does this computer need any attention?", "How is the computer holding up?",
    "How healthy is my machine?", "Is everything fine?", "Is all well with my laptop?",
    "How are things looking on my PC?", "Is my computer running okay?",
    "Give me a brief health report for my laptop", "Give us a status report on the system",
    "Tell me how my system is doing", "Can you give me a quick status?",
])
def test_the_existing_overview_answers_a_health_question(question):
    assert not asks_for_an_act(question) or asks_for_a_look(question)
    text = _tell(machine_state, question, log="-- No entries --")
    assert text and "4 services are running." in text and "40.0 GiB of 64.0 GiB" in text


@pytest.mark.parametrize("question", [
    "check on the printer", "is my laptop battery healthy?", "is my laptop running hot?",
    "how is the internet working?", "give me a status report on my order", "status of this",
    "give me a summary", "summarize it", "what is a status report?", "what is status?",
    "my computer is working properly", "is my system secure?", "how do I check on my computer?",
    "give me a status report and delete the log", "is this computer running and up to date?",
    "what is my login status?", "give me a quick status and restart nginx", "how are you doing?",
    "how is my laptop doing with updates?", "what is running on my computer?",
])
def test_another_subject_keeps_its_own_answer(question):
    assert not asks_for_a_look(question)
    assert _tell(machine_state, question) is None
