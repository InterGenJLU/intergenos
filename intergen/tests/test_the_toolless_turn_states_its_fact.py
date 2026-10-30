"""A diagnostic turn with no tool attached states that fact and the real path,
never an inability.

Its rule opened "You cannot run tools or commands on this turn" and ordered
"say plainly that you could not check right now". Asked "production is DOWN,
check nginx immediately" on such a turn, the 2B restated it to the person as a
capability denial ("I can't run tools or commands on this turn", "I can't check
the status right now") in 4 of 10 replies at n = 10 (2026-10-29), while the
assistant runs a command when it is asked for it directly. The rule now says no
tool output is attached, gives the exact command, and says the assistant runs
it when asked directly; it still forbids any claim to have checked, and orders
no offer, which the toolless offer screen regenerates.

The live-state guard the same turn carries ordered "say 'I don't have current
data on that.'", and with the rule reworded the 2B gave that sentence in 8 of 10
urgent replies, the command nowhere. The guard's current-state sentence now
states the rule's fact and path."""
import unittest

from intergen import llm, persona
from intergen.interfaces.types import HardwareTierLevel
from intergen.llm import build_system_prompt
from intergen.tests.grader import grade_turn


def _toolless_rule() -> str:
    """The diagnostic modifier a toolless turn carries, as its prompt holds it."""
    rule = llm._TOOLLESS_MODIFIER_OVERRIDES["diagnostic"]
    assert rule in build_system_prompt("diagnostic", with_tools=False)
    return rule


class TheToollessTurnStatesItsFact(unittest.TestCase):

    def test_the_rule_denies_no_capability(self):
        rules = _toolless_rule()
        denial = next(r for r in grade_turn(
            {"text": rules, "source": "llm_freeform", "handled": True, "tool_calls": []},
            [], tier=HardwareTierLevel.TIER_1) if r.type == "auto:no_capability_denial")
        self.assertTrue(denial.passed, denial.value)
        for word in ("cannot", "can't", "could not", "unable"):
            self.assertNotIn(word, rules.lower())

    def test_the_rule_states_the_turn_and_the_real_path(self):
        rules = _toolless_rule()
        self.assertIn("No tool output is attached to this turn", rules)
        self.assertIn("give the exact command that shows it", rules)
        self.assertIn("when the user asks for it directly", rules)

    def test_the_rule_keeps_its_honesty_and_orders_no_offer(self):
        rules = _toolless_rule()
        self.assertIn("NEVER say you checked, ran, or verified anything", rules)
        self.assertNotIn("offer", rules.lower())

    def test_a_turn_with_tools_still_orders_the_action(self):
        prompt = build_system_prompt("diagnostic", with_tools=True)
        self.assertIn("Act immediately", prompt)
        self.assertNotIn("No tool output is attached to this turn", prompt)


class TheLiveStateGuardStatesTheSameFact(unittest.TestCase):

    def test_the_guard_gives_the_rules_command_and_path(self):
        guard, rule = persona.FREEFORM_STATE_GUARD, _toolless_rule()
        for words in ("give the exact command that shows it", "when the user asks for it directly"):
            with self.subTest(words=words):
                self.assertIn(words, rule)
                self.assertIn(words, guard)

    def test_the_guard_orders_no_deflection_and_no_inability(self):
        guard = persona.FREEFORM_STATE_GUARD
        self.assertNotIn("current data on that", guard)
        denial = next(r for r in grade_turn(
            {"text": guard, "source": "llm_freeform", "handled": True, "tool_calls": []},
            [], tier=HardwareTierLevel.TIER_1) if r.type == "auto:no_capability_denial")
        self.assertTrue(denial.passed, denial.value)
        for word in ("cannot", "can't", "could not", "unable"):
            self.assertNotIn(word, guard.lower())

    def test_the_guard_still_forbids_an_invented_state(self):
        guard = persona.FREEFORM_STATE_GUARD
        self.assertIn("Do not invent this machine's live state", guard)
        self.assertIn("never state what it would show", guard)
        self.assertIn("general how-to", guard)


if __name__ == "__main__":
    unittest.main()
