# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 InterGenJLU
"""The one wording of the MOK enrolment window and its recovery path.

Every surface that talks about first-boot enrolment — the two installer
frontends' password prompts, the done screens, the Welcomer's first-login
card and the documents — states the same three facts (R001.3 row 37 (c),
decided 2026-09-05 after an enrolment was lost to an unseen prompt):

1. MokManager asks at the first start after the install, with Secure Boot on
   or off. It waits about 10 seconds for a key press; the window can pass
   unseen (a monitor still waking up), and then the queued request is gone.
2. Missing it is recoverable without another machine: shim's failure menu
   offers "Enroll key from disk"; the certificate is staged on the boot
   partition at EFI/InterGenOS/mok.der (no password, no timeout).
3. Which Microsoft signing authorities the firmware trusts, when readable.
"""

MOK_WINDOW_ADVISORY = (
    "MokManager is the blue screen that enrolls your machine's signing key "
    "before InterGenOS starts. If the screen stays black, press Esc to bring "
    "up the menu. "
    "MokManager waits about 10 seconds for a key press and the prompt can pass "
    "unseen while a monitor wakes up; if you miss it, the boot stops, once "
    "Secure Boot is on, at a "
    "'Verification failed' menu — choose 'Enroll key from disk', open the boot "
    "partition and pick EFI > InterGenOS > mok.der, then Continue and reboot. "
    "No password is needed on that path. If MokManager appears again on the "
    "next boot after enrollment, choose 'Continue boot'."
)


MOK_FIRST_START_LINE = (
    "At the first start after the install a blue screen asks for the "
    "enrollment password, with Secure Boot on or off. Press a key within ten "
    "seconds; if it passes, the request is gone."
)


def mok_first_boot_line(sb_state):
    """When MokManager asks for the enrollment password, in the one wording the
    installer's password page, its confirm and done screens and the text
    installer all use. Where Secure Boot is off, or could not be read, the
    advice to turn it back on at the first reboot stands before it; sb_state is
    what installer.backend.secureboot.is_secure_boot_enabled() read: True on,
    False off, None unreadable.

    Nothing waits for Secure Boot. The shim this system ships opens MokManager
    at the first start that finds an enrollment request, in either state,
    counts down from ten and drops the request when no key is pressed (shim
    16.1, started in virtual machines on 2026-12-24).
    """
    if sb_state is True:
        return MOK_FIRST_START_LINE
    if sb_state is False:
        return ("Turn Secure Boot back on in your UEFI firmware setup at the "
                "first reboot. " + MOK_FIRST_START_LINE)
    return ("If Secure Boot is off, turn it back on in your UEFI firmware "
            "setup at the first reboot. " + MOK_FIRST_START_LINE)


PRIOR_KEY_ADVISORY = (
    "This machine already trusts {count} key(s) from earlier installs of "
    "InterGenOS. They do not expire out of the way — nothing checks the dates "
    "in these certificates — so they stay trusted until they are removed. "
    "Keeping them changes nothing; retiring them means the firmware will ask "
    "you to confirm the removal at the same prompt that confirms this "
    "install's new key."
)

PRIOR_KEY_KEEP_LINE = (
    "Keep them all — nothing is removed and this install's key is added as "
    "usual."
)


def prior_key_advisory(count):
    """The one wording of the prior-key offer, or an empty string when there is
    nothing to offer (never a sentence about zero keys)."""
    if not count:
        return ""
    return PRIOR_KEY_ADVISORY.format(count=count)


def firmware_ca_line():
    """The plain-language sentence about the firmware's signature database,
    or an empty string when it cannot be read (never a guess)."""
    from .secureboot import microsoft_ca_advisory, microsoft_uefi_ca_state
    return microsoft_ca_advisory(microsoft_uefi_ca_state())
