# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 InterGenJLU
"""The one wording of the MOK enrolment window and its recovery path.

Every surface that talks about first-boot enrolment — the two installer
frontends' password prompts, the done screens, the Welcomer's first-login
card and the documents — states the same three facts (R001.3 row 37 (c),
decided 2026-09-05 after an enrolment was lost to an unseen prompt):

1. MokManager waits about 10 seconds for a key press; the window can pass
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
    "unseen while a monitor wakes up; if you miss it, the boot stops at a "
    "'Verification failed' menu — choose 'Enroll key from disk', open the boot "
    "partition and pick EFI > InterGenOS > mok.der, then Continue and reboot. "
    "No password is needed on that path. If MokManager appears again on the "
    "next boot after enrollment, choose 'Continue boot'."
)


def mok_first_boot_line(sb_state):
    """When MokManager asks for the enrollment password, in the one wording the
    installer's confirm screen, its done screen and the text installer all use,
    for the Secure Boot state the installer read
    (installer.backend.secureboot.is_secure_boot_enabled(): True on, False off,
    None unreadable).

    docs/users/secure-boot-and-mok.md states it: MokManager is part of shim and
    runs only on a boot with Secure Boot on; turning Secure Boot back on at the
    first reboot is what triggers enrollment, and with Secure Boot left off the
    enrollment stays queued, which is not a failure.
    """
    if sb_state is True:
        return ("Secure Boot is on, so MokManager asks for the enrollment "
                "password at the first boot.")
    if sb_state is False:
        return ("MokManager asks for the enrollment password when you turn "
                "Secure Boot back on in your UEFI firmware setup at the first "
                "reboot; while Secure Boot stays off, the enrollment stays "
                "queued.")
    return ("MokManager asks for the enrollment password at the first boot "
            "with Secure Boot on; if Secure Boot is off, turn it on in your "
            "UEFI firmware setup at the first reboot.")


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
