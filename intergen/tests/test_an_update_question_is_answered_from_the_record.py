"""A question about pending updates is answered from this machine's own record,
in every ordinary wording, on every model size.

Only a few wordings were known ("are there any updates?"). For the others the
model was asked: it offered to upgrade everything, told the person to look for
themselves, or gave the manual's example as this machine's state. The forms
below are built by combination; the twins are requests with the same words that
ask for something else.
"""

from __future__ import annotations

import unittest

from intergen.tests.test_a_reading_answers_only_a_question import _direct_reading

QUESTIONS = (
    "How many updates are pending", "How many updates are there", "How many updates do I have",
    "How many security updates are waiting", "How many packages need updating",
    "How many packages can be upgraded", "How many programs are outdated",
    "What needs upgrading", "What needs updating", "What needs to be updated", "What can be upgraded",
    "What should I update", "What updates do I have", "What is outdated",
    "Which packages have updates", "Which packages need updating", "Which programs can I upgrade",
    "Which apps are out of date", "Which updates are there",
    "Is there anything to update", "Is there anything to upgrade", "Is there something to update",
    "Are there packages to upgrade", "Is there anything I need to update",
    "Is there anything that needs updating",
    "Do I need to update anything", "Do I need to upgrade anything", "Do I need to update my system",
    "Do I have to update anything", "Do I need to update this computer",
    "Does anything need updating", "Does my system need updating", "Does this machine need updates",
    "Do any packages need upgrading",
    "Is everything up to date", "Are all my packages up to date", "Are my programs up to date",
    "Is anything out of date", "Are any packages outdated",
    "Are updates available", "Are updates waiting", "Is an update available",
    "Can you see if there are updates", "Can you check if there are any updates",
    "Can you tell me whether there are new updates", "Could you see whether anything needs updating",
    "Please check whether there are updates", "Tell me if there are updates",
    "Check for updates", "Check for available updates", "Please check for new updates",
    "Can you check whether my packages are up to date", "Tell me whether this machine is up to date",
)
ENDS = ("", "?", " right now?", " on this machine?", " for my computer?")

OTHERS = (
    # how it is done
    "How do I check for updates", "How can I update my system", "How often should I update",
    "How do I update everything", "How do I know if something needs updating",
    "How do I see which packages have updates",
    "How often does it check for updates", "What command checks for updates",
    # an act
    "Update my system", "Upgrade everything", "Install the updates", "Update anything that is out of date",
    "Upgrade what needs upgrading",
    # another question about updates
    "When was the last update", "What did the last update change", "Did the update work",
    "Why did the update fail", "Are automatic updates on", "Does my system update itself",
    "How big is the update", "How many updates did I install last week", "What was updated yesterday",
    "Which update broke my sound", "Do I need to restart after an update", "What is an update",
    "How many updates does Debian release in a year",
    # something else that is updated
    "What needs updating in my kitchen", "What needs upgrading on my car", "Do I need to update my resume",
    "Do I need to update anything on my tax form", "Is there anything to update in my resume",
    "Is the wiki up to date", "Is my passport up to date", "Are my vaccinations up to date",
    "Is everything up to date in the report", "Which firmware needs updating",
    "Are there updates about the strike", "Have you got an update on the weather",
    "Do I have an update on my case", "What updates are there on the flood",
    "Check for updates to my order", "Check whether my passport is up to date",
    # another machine
    "Are there updates on my server", "On the NAS, how many updates are pending",
    "Log into that server and check for updates", "Check for updates on my server",
    # a statement
    "I need to update my system later", "Everything is up to date now", "My packages are up to date",
    "I have updates to install tomorrow", "There are updates waiting, I know",
)
OPENINGS = ("", "Hey, ", "One more thing: ", "Quick question, ", "OK. ")


class AnUpdateQuestionIsAnsweredFromTheRecord(unittest.TestCase):

    def test_every_ordinary_wording_is_answered_from_the_record(self):
        asked = [question + end for question in QUESTIONS for end in ENDS]
        self.assertGreater(len(asked), 200)
        for text in asked:
            with self.subTest(text=text):
                self.assertEqual(_direct_reading(text), "pending_updates")

    def test_the_same_words_that_ask_something_else_are_not(self):
        asked = [opening + text for text in OTHERS for opening in OPENINGS]
        self.assertGreater(len(asked), 200)
        for text in asked:
            with self.subTest(text=text):
                self.assertNotEqual(_direct_reading(text), "pending_updates")


if __name__ == "__main__":
    unittest.main()
