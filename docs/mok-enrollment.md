# MOK (Machine Owner Key) Enrollment Runbook

**Audience:** end users installing InterGenOS on Secure Boot hardware, and reviewers verifying our key-management posture.
**Scope:** the full path from a freshly-installed InterGenOS system to a working MOK-enrolled keyring that out-of-tree modules can chain against.
**Last updated:** 2026-12-24
**Status:** v1.

This document is the canonical end-user procedure for MOK enrollment on InterGenOS. Companion docs:
- [docs/ephemeral-module-signing.md](ephemeral-module-signing.md) — how in-tree modules are signed (different key, different lifetime)
- [docs/shim-review-submission.md](shim-review-submission.md) — the full Secure Boot chain context
- [docs/signing-procedure.md](signing-procedure.md) — distro-side release-signing operational procedure
- [installer/backend/mok.py](../installer/backend/mok.py) — the install-time MOK provisioning code

---

## 0. The enrollment procedure, in three steps

MOK enrollment spans your firmware settings and the installer, and the **order matters**.
These three steps are the supported procedure; everything else in this document assumes it.

1. **Before you install, turn Secure Boot OFF in UEFI firmware setup.** The shim does not
   know the key our install medium is signed with, so with Secure Boot on that medium
   stops at "Verification failed". The installed system is signed with a Machine Owner
   Key of its own, which you enroll in step 3.

2. **During installation, in Forge, turn on Secure Boot enrollment and set a MOK
   enrollment password.** On the Forge account page, the **Secure Boot enrollment**
   section carries a **MOK enrollment password** field. Entering a password is what turns
   enrollment on; leaving the field empty skips enrollment entirely. **You choose the
   password** — Forge never generates one, never displays one back, and never writes it
   to a log. Remember what you set; you need it in step 3.

3. **On the first reboot after Forge finishes, turn Secure Boot back ON in UEFI firmware
   setup.** At the first start after the install a blue screen, MokManager, asks for the
   password you set in step 2, with Secure Boot on or off. Press a key within ten seconds;
   if it passes, the request is gone, and §7 shows how to enroll the key from the disk.
   Entering the password enrolls your MOK into the firmware's key store.

Enrollment happens once. After it completes, the machine boots normally with Secure Boot
enforcing, and every subsequent kernel UKI your machine signs with that MOK is trusted.

---

## 1. Overview + threat model

### What a MOK is

A **Machine Owner Key** is an X.509 keypair that lives on *your* machine. The Forge installer generates one when you install InterGenOS, and at first boot you enroll its public half into the UEFI firmware's MOK list. Once enrolled, the kernel trusts modules signed by your MOK's private half.

This matters because InterGenOS ships with `CONFIG_MODULE_SIG_FORCE=y` — modules whose signature doesn't verify against a trusted key are refused. That includes any third-party module DKMS might build on your system (e.g., the NVIDIA proprietary driver, ZFS, VirtualBox host modules). Without a MOK, those modules cannot load.

### Which key is which

InterGenOS deals with four distinct keys. Confusing them is the most common source of MOK-enrollment user error.

| # | Key | Whose | Used for | Where it lives |
|---|---|---|---|---|
| 1 | Distro GPG | InterGenOS | Signs the package repo index + releases | Hardware tokens (NK#1 to NK#4); never on your machine |
| 2 | Distro EFI X.509 | InterGenOS | Signs the **live/repo** `grubx64.efi` (the ISO + mirror build-ceremony binary) via `sbsign` — NOT the installed grub (re-signed per-machine with your MOK) and NOT vmlinuz (MOK-signed) | Hardware token PIV slot 9c; never on your machine |
| 3 | Kernel module-signing X.509 | InterGenOS, per-kernel-build | Signs in-tree `.ko` files for one specific kernel image | Ephemeral; embedded into the kernel it signs, then discarded |
| 4 | **MOK (this document)** | **You** | **Signs the installed GRUB, UKI, recovery vmlinuz and out-of-tree modules on your machine** | **`/var/lib/intergen/mok/` on your machine, never anywhere else** |

The MOK is *yours*. The InterGenOS project has no copy and cannot recover it. If you wipe `/var/lib/intergen/mok/` you must re-enroll a new MOK.

### What MOK enrollment protects against

- **Unsigned-module loading from a compromised account on your system.** Even with root, an attacker cannot load arbitrary kernel modules — they would need a key your kernel trusts.
- **Pre-boot tampering.** The MOK is enrolled into UEFI firmware variables; a physically-present attacker with shim password access can enroll a different MOK, but cannot enroll one silently.
- **Module substitution from network sources.** Modules pulled from third-party repos must be signed by your MOK to load.

### What MOK enrollment does NOT protect against

- **A physically-present attacker who can boot from another medium.** On an unencrypted disk they can copy the private half from `/var/lib/intergen/mok/mok.key`. Since 2026-09-17 that file is encrypted under a passphrase you set during the install, so copying it is not the same as being able to sign with it — their remaining route is guessing that passphrase. On an encrypted disk they get ciphertext either way. A machine installed before that date holds a key with no passphrase until the next kernel or driver update offers to set one.
- **Firmware-level attacker.** A bug in UEFI implementation, or an SMM-level rootkit, sits below the MOK trust boundary.
- **Compromised in-tree kernel.** If a vulnerability lets attacker code run in kernel context, module signing is bypassed by definition.
- **Targeted social engineering of the enrollment flow.** A user who blindly enrolls a third party's MOK along with their own loses the boundary entirely.

The kernel refuses unsigned modules with or without a MOK. The MOK is how you add a signer of your own. It is not a substitute for full-disk encryption, and it is not a substitute for hardware-rooted Secure Boot.

---

## 2. The boot chain being enrolled into

InterGenOS uses a UKI-parity boot architecture for installed systems per requirement D-005 (installed-system boot architecture, UKI parity signed by the user's MOK). The user's machine-local MOK signs Unified Kernel Images (UKIs) at kernel install + upgrade time; the InterGenOS distro EFI X.509 PIV slot 9c key stays at HQ and never leaves it. The trust-chain at HEAD:

```
UEFI firmware (verifies against its built-in cert store + MOK list)
        │
        ▼
shim-x64.efi  ──── signed by Microsoft 2011/2023 UEFI CA
        │           Fedora's shim; the InterGenOS vendor cert is enrolled as a MOK for the live medium
        │
        ▼
grubx64.efi   ──── signed by YOUR MOK private half (re-signed at install time)
        │           Verified by shim against your enrolled MOK list
        │           Forge rebuilds grub with SBAT and re-signs it per-machine
        │           (installer/backend/bootloader.py _install_signed_efi_chain).
        │           On the LIVE ISO / mirror this same grub is distro-PIV-signed
        │           (slot 9c, HQ-only) and shim-verified against the vendor cert.
        │
        ▼
UKI (primary) ──── signed by YOUR MOK private half (this document)
        │           Verified by shim against your enrolled MOK list
        │           Built by `ukify` at kernel install/upgrade per D-005;
        │           bundles vmlinuz + initramfs + cmdline + microcode in
        │           a single PE envelope. linux-kernel/hooks/post-install.sh
        │           is the canonical signing path.
        │
        │  (Recovery fallback path if UKI signing fails — also user-MOK-signed)
        ▼
vmlinuz       ──── signed by YOUR MOK private half (recovery only)
        │           Verified by shim against your enrolled MOK list
        │           Authored by installer/backend/bootloader.py at install time
        │           as the grub-loads-vmlinuz recovery fallback per D-005
        │           recovery semantics.
        │
        ▼
in-tree .ko   ──── signed by ephemeral per-build kernel module key
        │           Verified by kernel against .builtin_trusted_keys
        │
        ▼
out-of-tree .ko ──── signed by YOUR MOK private half (this document)
                    Verified by kernel against .secondary_trusted_keys
                    (enabled by CONFIG_SECONDARY_TRUSTED_KEYRING=y)
```

On an installed system the machine-local MOK signs **four** layers in the chain: the **installed GRUB binary**, the UKI (primary), the recovery vmlinuz (fallback), and out-of-tree modules. The InterGenOS distro EFI X.509 PIV slot 9c key signs only the **live/repo GRUB** — the build-ceremony binary shipped on the ISO and the mirror — and never touches an installed machine. At install time Forge rebuilds GRUB with SBAT and re-signs it with the per-machine MOK (`installer/backend/bootloader.py`, `_install_signed_efi_chain`), so the installed GRUB carries the user's own MOK signature rather than the distro PIV signature. The distro's PIV private key stays at HQ and is never present on a user's system.

MOK enrollment is what populates `.secondary_trusted_keys` with your MOK's public half. Until enrollment completes, only modules whose pubkey matches `.builtin_trusted_keys` (i.e., the in-tree set built with the running kernel) will load.

> **Note (history):** Prior versions of this document described vmlinuz as InterGenOS-distro-EFI-X.509-signed. That framing pre-dated D-005 (2026-05-18) which ratified UKI parity for installed systems with user-MOK signing. The InterGenOS PIV slot 9c key stays at HQ; only the **live/repo GRUB** (the ISO/mirror build-ceremony binary) carries that signature — the **installed GRUB is re-signed per-machine with the user MOK** at install time, so the installed GRUB, vmlinuz, UKI, and DKMS modules all sign with the user's machine-local MOK. Audit row B-047 closure 2026-05-22 records the vmlinuz refresh; the live-vs-installed GRUB distinction was added 2026-06-27 (code-verified against the `sign_efi_binary` call at `sign_efi_binary` in `installer/backend/bootloader.py`; RESOLUTION PROPOSED, pending confirmation).

For a deeper treatment of the ephemeral kernel-module key (#3) and why it is distinct from the MOK, see [docs/ephemeral-module-signing.md](ephemeral-module-signing.md).

---

## 3. Pre-install state — what InterGenOS ships today

As of this writing InterGenOS uses Fedora's MS-signed shim binary
(`shim-x64-16.1-8`) for the pre-boot chain. Preparation for an InterGenOS shim
is documented in [docs/shim-review-submission.md](shim-review-submission.md),
but it has not reached submitted state: the public fork carries a preparation
branch, while the upstream review process requires a dated tag linked from a
review issue.

**The MOK enrollment flow described here works identically against both the Fedora-piggyback shim and our own forthcoming MS-signed shim.** The shim binary changes; the MOK enrollment path does not. The shim is just the carrier — what matters at MOK time is that *some* MS-signed shim is loaded, exposing the standard `MokManager` interface from `mmx64.efi`.

A reviewer or end user verifying the loaded shim at boot can run:

```bash
sbverify --list /boot/efi/EFI/InterGenOS/shimx64.efi
```

and inspect which Microsoft signatures are present. Firmware accepts only a
signature that chains to a certificate in its Secure Boot `db`:

| Firmware trust database | 2011-only shim | 2023-only shim | Dual-signed shim |
|---|---|---|---|
| Microsoft UEFI CA 2011 only | Boots while that CA remains trusted | Does not boot | Should boot through the 2011 signature |
| Microsoft UEFI CA 2023 only | Does not boot | Boots | Should boot through the 2023 signature |
| Both CAs | Boots | Boots | Boots |

The Fedora 16.1-8 shim currently shipped by InterGenOS carries both Microsoft
signatures, so it bridges the two single-CA database states on firmware that
evaluates both signatures correctly. Dual-signing is not a universal firmware
guarantee: some implementations evaluate only one signature, and revocation
state still applies. Under Microsoft's current signing policy, a newly approved
shim is returned with the 2023 signature only and therefore requires the 2023
CA in firmware `db`.

---

## 4. Install-time MOK provisioning

The Forge installer (`installer/backend/mok.py`) handles install-time MOK setup. The one thing it asks of you is the enrollment password (§0 step 2) — everything else below happens on its own. End users do not need to manually run any of the commands in this section; they are documented here so you can verify what the installer did and so reviewers can audit the procedure.

### What the installer does

1. **Generate keypair** ([mok.py, function generate_mok_keypair](../installer/backend/mok.py)):
   - RSA-2048 X.509 self-signed cert, valid 100 years. The long validity is deliberate, and the reason is worth knowing: **nothing verifies those dates.** shim disables the certificate time check when it verifies a signature, and accepts an expired certificate by design — there is no trustworthy clock before the system starts. The kernel does not compare a certificate's validity window against the clock either when it checks a module signature. Neither does any part of InterGenOS. A shorter validity would therefore state a boundary nothing enforces, while risking a machine that will not boot the day some layer begins enforcing it.
   - **A key is retired by removing it, not by letting it expire.** Reinstalling generates a new key and leaves the old one enrolled and trusted, so a machine reinstalled several times trusts several keys. Forge offers to remove the earlier ones during an install, and `mokutil --export` followed by `mokutil --delete <file>` does the same thing by hand at any time; either way the firmware asks you to confirm the removal at the same prompt that confirms an addition. A removal that is asked for and then missed at that prompt is dropped and changes nothing, and the Welcomer's first page says so at the next login, with the command that asks again. The install writes what was decided about each earlier key to `/etc/intergenos/mok-prior-keys`, a world-readable record with one fingerprint per line, `kept=` or `retired=`, and the first page reads it to report a retirement that did not happen.
   - Subject is `CN=InterGenOS Machine Owner Key` by default. The installer allows you to override the CN with a label of your choice (e.g., `CN=Christopher's laptop MOK`), constrained to a safe-character whitelist to prevent shell injection.
   - Files written under `/var/lib/intergen/mok/` on your installed system, with mode 0700 on the directory:
     - `mok.key` — RSA private key, PEM, **encrypted under the owner's passphrase**, **mode 0600**
     - `mok.crt` — self-signed cert, PEM, mode 0644
     - `mok.der` — same cert in DER format, mode 0644 (required by `mokutil`)
   - The install reads the private key back before it goes on, with an EMPTY passphrase, and that read must FAIL. A key that opens without a passphrase fails the install rather than raising a warning, because that is the state earlier releases shipped in and nothing noticed.
   - `/etc/intergenos/mok-key-protection` records whether the key has a passphrase on it, world-readable, so the first-login page — which runs as you, not as the administrator — can say so without reading the key.

2. **Set the enrollment password** (validated by [_validators.py:validate_mok_password](../installer/backend/_validators.py)):
   - **You choose it, during install** — Forge prompts you for it in the **Secure Boot enrollment** section (GUI) or at the **Secure Boot MOK password** prompt (TUI). This is §0 step 2.
   - Printable-ASCII, 8–256 characters. The installer enforces that range so the value pipes cleanly to `mokutil` at staging time; pick something you can retype accurately at a firmware-text prompt, where the keyboard layout may be US-QWERTY regardless of your locale.
   - **Forge does not generate it, does not display it back, and does not write it to any log.** Remember the password you chose — you type it once, at MokManager (§0 step 3, §5 below).
   - Leaving the field empty skips MOK enrollment entirely.

2a. **Set the signing key's passphrase** (validated by [_validators.py:validate_mok_key_passphrase](../installer/backend/_validators.py)):
   - A **different secret** from the enrollment password above, in its own step, and not optional on an EFI install. The enrollment password is typed once, in MokManager, shim's key manager, to confirm that this machine's key may be trusted. This passphrase protects the key itself, which signs every boot image and driver module the machine will load, for the life of the machine.
   - Printable-ASCII, 8–256 characters, and it **may not be your disk passphrase**: the two protect different things and are typed in different places, and someone who watches the disk passphrase typed at boot must not thereby be able to sign a boot image this machine will trust. Reusing the enrollment password is allowed — that is your choice to make, not a rule the installer invents.
   - **You are asked for it again every time this machine signs something**, which in practice means at a kernel update and at a graphics-driver rebuild. Keep it where you can find it.
   - Forge does not generate it, does not display it back, and does not write it to any log or to the install trace. It reaches the signing tools through a process environment variable and through a pipe, never as a command-line argument, because an argument is readable in the process table by every user on the machine.

3. **Queue MOK for enrollment** ([mok.py, function queue_mok_enrollment](../installer/backend/mok.py)):
   - Invokes `mokutil --import /var/lib/intergen/mok/mok.der` inside the install chroot.
   - The chroot has `/sys/firmware/efi/efivars` bind-mounted (see [installer/backend/hooks.py:mount_efivars](../installer/backend/hooks.py)), which is what allows `mokutil` to write the staged enrollment into EFI variables.
   - The password is piped to `mokutil` on stdin (it requires two confirmations); this is why the installer enforces printable-ASCII-only passwords — embedded control chars would split the stdin reads.

After install, the MOK is *queued* but *not yet enrolled*. Enrollment completes at the first start after the install, when MokManager asks for the enrollment password, with Secure Boot on or off (§5).

The installer also stages the DER certificate at two more places so the from-disk recovery and the first-login check work without another machine: `/boot/efi/EFI/InterGenOS/mok.der` (the boot partition, beside shim — what MokManager's "Enroll key from disk" reads) and `/etc/intergenos/mok.der` (world-readable; the Welcomer compares its SHA1 with `mokutil --list-enrolled` at the first login and shows the recovery steps while the key is not enrolled). The certificate is public; the private key stays in the 0700 directory.

### What happens when the passphrase is not given

A signing step that cannot get the passphrase **refuses**. It does not sign with nothing, and it does not skip signing and report success.

Concretely, for a kernel update:

- nothing is written to the EFI system partition. The boot image is built to a staging name in that directory and only renamed into place after its signature has been verified against this machine's own certificate, so until that rename the partition holds exactly what it held before;
- the previous release's signed boot image is still there and is still the boot-menu target, so the machine still boots;
- the hook says, in its own words, that the new kernel is `NOT BOOTABLE UNTIL SIGNED`, and the package manager repeats it in the advisory that is still on the screen when the transaction ends, naming the kernel and the command that finishes the job;
- the hook exits non-zero, so the package manager records the transaction as incomplete rather than as a success.

Three attempts are allowed at the prompt, then it refuses. To finish afterwards, at the console:

```bash
sudo pkm reinstall linux-kernel
```

For a graphics-driver rebuild, the module is left unsigned and the script says so and exits non-zero; an unsigned module is refused by the kernel under `CONFIG_MODULE_SIG_FORCE=y`, so a rebuild that reported success with an unsigned module would have surfaced as a driver that does not load at the next boot.

Two cases are **not** refusals, and each says which it is: an install where the image builder has not been extracted yet, and a machine with no key at all whose firmware is not enforcing Secure Boot. A machine with no key **whose firmware is enforcing Secure Boot** is a refusal — an image built there could not load, and writing it over a working one would take the machine down.

### Machines installed before the key had a passphrase

Every machine installed before 2026-09-17 holds a key with no passphrase on it. They are not left that way and they are not changed behind anyone's back.

At the next kernel or driver update the signing step notices, says what the state means, and asks for a passphrase twice. Then it rewrites the key encrypted in place, destroys the previous bytes, and reads the result back — with an empty passphrase first, which must fail, and then with the passphrase just set, which must succeed — before anything signs with it.

A refused migration changes nothing at all: the key is left exactly as it was, nothing is signed, and the offer comes again at the next update. The machine keeps booting on the kernel it already has.

Nothing invents a passphrase for you. A key protected by something you were never told is not protected from your point of view.

### Verifying what the installer wrote

On the installed system you can verify that the MOK files are in place:

```bash
sudo ls -la /var/lib/intergen/mok/
# Expect:
#   drwx------ ... mok/                    (mode 0700)
#   -rw------- ... mok.key                 (mode 0600 — your private key)
#   -rw-r--r-- ... mok.crt                 (PEM cert)
#   -rw-r--r-- ... mok.der                 (DER cert — what mokutil enrolled)

# Cert details
sudo openssl x509 -in /var/lib/intergen/mok/mok.crt -noout -text | head -20

# Does a request wait for the next start?
mokutil --list-new
# While one waits, this shows the cert subject line "CN=InterGenOS Machine Owner Key"
```

If it shows nothing and `mokutil --test-key /etc/intergenos/mok.der` says that the key is not enrolled, no request waits: none was queued, or MokManager has asked once already. Ask again:

```bash
sudo mokutil --import /var/lib/intergen/mok/mok.der
# You will be prompted for a NEW enrollment password (the original is gone).
# Pick one and write it down — you cannot recover this either.
```

---

## 5. First-boot MokManager walkthrough

This is the step that requires you to act. It happens once, on the first boot after install.

### First: turn Secure Boot back on

Forge finishes and offers to reboot. **Before InterGenOS starts, enter UEFI firmware setup
and turn Secure Boot back ON** (the setting you disabled in §0 step 1), then save and exit.
Firmware setup is typically reached with F2, F10, Del, or Esc during POST — the key varies
by vendor.

MokManager is part of shim, and the firmware loads shim with Secure Boot on or off. So the
blue screen comes at this first start in either state, and it asks only once: if ten seconds
pass without a key press, the request is gone. With Secure Boot off the machine then starts
InterGenOS as usual; with Secure Boot on it stops at a "Verification failed" menu. §7 has
the way back for both.

### What you will see

On that first boot, **before** the InterGenOS boot menu appears, the firmware-loaded shim detects the pending MOK enrollment and surfaces the MokManager interface. The exact appearance varies by hardware vendor.

> **If the machine instead bootloops with "MOK Manager not found":** shim looks for
> `mmx64.efi` only in the directory it was launched from. Images built before
> 2026-07-16 staged MokManager beside the `EFI/InterGenOS/` shim but not the
> `EFI/BOOT/` fallback shim (nor on the live medium at all), and some firmware
> takes the fallback path on default boot — with an enrollment pending, that shim
> hard-fails and the machine loops. Workaround on such images: open the firmware
> boot menu (often F11) and select the **InterGenOS** entry explicitly, which
> launches the shim whose directory carries MokManager. Current images stage
> `mmx64.efi` beside every shim instance, on both the live medium and the
> installed ESP, so any launch path can run enrollment.

**On most hardware:** a blue or black text-mode screen with white text, similar to:

```
                            Shim UEFI key management

                       Press any key to perform MOK management

                                  (10 seconds)
```

**You have ~10 seconds** to press a key. If you miss the prompt, the queued request is dropped. With Secure Boot on, the boot then stops at a "Verification failed" menu; with Secure Boot off, the system starts as usual, and `sudo mokutil --import` asks for the prompt again at the next start. See §7.

### The MokManager menu

After you press a key, you see:

```
                            Perform MOK management

                       Continue boot
                    ►  Enroll MOK
                       Enroll key from disk
                       Enroll hash from disk
```

Navigate to **"Enroll MOK"** with arrow keys and press **Enter**.

### Reviewing the staged MOK

```
                            View key 0

                       Subject: CN=InterGenOS Machine Owner Key
                       Issuer:  CN=InterGenOS Machine Owner Key
                       SHA1:    <40-char hash>
                       Valid from: <date>
                       Valid to:   <date + 100 years>

                       Continue
                    ►  View key 0
```

This is the cert that was generated on your machine at install time. Confirm the **Subject** matches what the installer reported (`CN=InterGenOS Machine Owner Key`).

Press **Enter** on "View key 0" once if you want to see the full details, then **Esc** to go back. Then arrow to "Continue" and press **Enter**.

### Entering the password

```
                            Enroll the key(s)?

                    ►  No
                       Yes
```

Arrow to **"Yes"** and press **Enter**.

```
                            Password:
                            _
```

Type the **enrollment password you set during install** (§0 step 2). (Not your user login password. Not your root password. The one you chose specifically for MOK enrollment.) Characters do not echo. Press **Enter**.

```
                            Perform MOK management

                    ►  Reboot
                       Enroll key from disk
                       Enroll hash from disk
```

**"Reboot"** is selected; press **Enter**. The system reboots into InterGenOS proper.

### What just happened cryptographically

When you confirmed enrollment, MokManager:
1. Verified the password you typed matches the hash the installer queued.
2. Wrote the cert into the `MokList` UEFI variable. At every start shim copies that list to `MokListRT`, and with Secure Boot on the kernel reads it from there into its `.machine` keyring, which `.secondary_trusted_keys` includes.
3. Cleared the staging variable (`MokNew`), so the cert is no longer pending enrollment.

The next boot reads the MOK list into kernel keyring before any modules load. From here forward, with Secure Boot on, any out-of-tree module signed with your MOK's private half (kept at `/var/lib/intergen/mok/mok.key`) will load.

---

## 6. Post-enrollment validation

After the post-MokManager reboot, log in and run the validation commands below. A post-install smoke-test framework lives at [installer/smoke/](../installer/smoke/) (entrypoint `smoke-test.sh`); the installed system carries it as `/usr/bin/intergenos-smoke-test`.

### Confirm Secure Boot is on and shim is loaded

```bash
mokutil --sb-state
# SecureBoot enabled

bootctl status 2>/dev/null | grep "Secure Boot"
# Secure Boot: enabled (user)
```

### Confirm your MOK is enrolled

```bash
mokutil --list-enrolled
# Should include an entry for CN=InterGenOS Machine Owner Key,
# and fedoraca, the certificate built into the shim.
```

### Confirm the kernel keyring picked it up

```bash
sudo keyctl list %:.machine
# Should list one or more keys including your MOK cert.
# The CN in the listing should match what mokutil --list-enrolled shows.
```

If your MOK is missing here but `mokutil --list-enrolled` shows it, look at `mokutil --sb-state`: the kernel takes the key only with Secure Boot on. If Secure Boot is on and the key is still missing, report it at [github.com/InterGenJLU/intergenos/issues](https://github.com/InterGenJLU/intergenos/issues).

### Confirm signed-module enforcement

```bash
cat /sys/module/module/parameters/sig_enforce
# Y   ← enforcement on

cat /sys/kernel/security/lockdown
# none [integrity] confidentiality   ← the word in brackets is in force
```

### End-to-end out-of-tree module chain test

If you've installed an out-of-tree module package such as NVIDIA, the test is whether `modprobe <name>` loads it.

```bash
sudo modprobe nvidia 2>&1 | head
# No error → the module signed by your MOK loaded successfully.
# "Key was rejected" → either the module's hook didn't sign it with your MOK, or your MOK
#                      isn't enrolled. Check `mokutil --list-enrolled` first.
```

To audit which key signed a loaded module:

```bash
sudo modinfo nvidia | grep -E "^signer|^sig_key"
# signer:  InterGenOS Machine Owner Key  ← your MOK by CN
# sig_key: <the serial number of the signer's certificate, in hex>
```

Compare `sig_key` with the serial number of your MOK cert:

```bash
sudo openssl x509 -in /var/lib/intergen/mok/mok.crt -noout -serial
# serial=<hex>   ← the same digits as sig_key, without the colons
```

---

## 7. Failure modes + recovery

### "I missed the 10-second MokManager prompt"

Two cases, told apart by what the screen shows.

**The boot stopped at "Verification failed"** (Secure Boot on, the window passed unseen): the queued request was consumed by the timeout — `mokutil --list-new` is empty afterwards — and shim's menu offers only *Continue boot*, *Enroll key from disk* and *Enroll hash from disk*. The installer stages the certificate on the boot partition for this case: choose *Enroll key from disk* → the FAT volume → EFI → InterGenOS → mok.der → Continue → Yes → Reboot. No password, no timeout. (Never *Enroll hash from disk*: it pins the current binaries and breaks at the next kernel.) Measured on a real machine on 2026-09-05.

**The system started InterGenOS as usual** (Secure Boot was off): the request is gone here too. Log in and ask again:

```bash
sudo mokutil --import /var/lib/intergen/mok/mok.der
# Pick a new enrollment password when prompted, write it down,
# then reboot to retry MokManager.
sudo reboot
```

### "I typed the wrong password at MokManager"

MokManager allows three attempts, then says "Failed to enroll keys" and goes back to its menu:
- Choose **Enroll MOK** there to try again, or **Enroll key from disk** (above), which asks for no password.
- Do it before you leave the menu: the request left the firmware's store when the screen opened, so the next start does not ask again.

If you've forgotten the install-time password entirely, enroll the key from the disk; or, with Secure Boot off, start the system and ask again with a new password:

```bash
sudo mokutil --import /var/lib/intergen/mok/mok.der
sudo reboot
```

### "MokManager never appeared"

Three common causes:

**(a) It came and went unseen.** It waits ten seconds at the first start after the install, with Secure Boot on or off, and a monitor may still be waking up. Then the request is gone, and no later start asks again. "I missed the 10-second MokManager prompt" above has the way back.

**(b) No request was queued.** With the **MOK enrollment password** left empty in the installer, the key is made but nothing asks for it. Queue it now, choose a password, and restart:

```bash
sudo mokutil --import /var/lib/intergen/mok/mok.der
```

A firmware in "Setup Mode" (no platform key) is not a cause: MokManager runs there too. But Secure Boot cannot be on in that state. In firmware setup, find "Restore factory keys" or "Reset Secure Boot keys" and enable. This re-enrolls the platform key and exits setup mode.

**(c) Hardware vendor's firmware skips the MokManager prompt under Secure Boot user-mode.** Reported on some Lenovo ThinkBook and HP ProBook models; **not reproduced on the hardware this runbook has been validated against**, so treat it as a vendor-specific report rather than a documented InterGenOS behavior. The reported workaround is to enter firmware setup, disable Secure Boot, boot once so the enrollment is surfaced, enroll, then re-enable Secure Boot; shim and MokManager run with Secure Boot off as well. Look at (a) and (b) first.

### "Vendor-specific BIOS variants"

| Vendor | MokManager UI behavior | Quirks |
|---|---|---|
| Lenovo ThinkPad / IdeaPad | Standard text-mode, ENTER/arrows | Reliable; oldest ThinkPads pre-2015 may need BIOS update for shim 16.x |
| HP ProBook / EliteBook | Standard text-mode | Some models present MokManager at next boot only if Fast Boot is disabled |
| Dell Latitude / XPS | Standard text-mode | Reliable |
| ASUS ROG / ZenBook | Text-mode, F-key navigation | Some require F10 to confirm enrollment instead of Enter |
| MSI gaming series | Standard text-mode | Reliable |
| Acer Aspire / Predator | Standard text-mode | Some models need "Secure Boot Mode: Custom" rather than "Standard" |
| Apple Mac (Intel) | Not supported | Mac firmware does not implement MokManager prompts |

### "I see 'invalid signature' on an out-of-tree module after enrollment"

Two causes in descending order of likelihood:

**(a) The module was signed with a different key than the one you enrolled.** Happens if `/var/lib/intergen/mok/` was regenerated after install (e.g., manual `openssl req` run). Compare the two:

```bash
modinfo <module> | grep sig_key
sudo openssl x509 -in /var/lib/intergen/mok/mok.crt -noout -serial
# The same digits. If not, re-enroll the current cert via mokutil --import.
```

**(b) The MOK was enrolled but the kernel hasn't picked it up.** The kernel reads the enrolled keys only when it starts, and only with Secure Boot on. Check `mokutil --sb-state`, then reboot.

### "I want to revoke a MOK"

If your machine changes hands, or you want to invalidate your current MOK and start fresh, ask for its removal. This system's own boot files are signed with that key, so turn Secure Boot off first: with it on, the system no longer starts once the key is gone.

```bash
# Ask for the removal; choose a password for it
sudo mokutil --delete /etc/intergenos/mok.der
sudo reboot
# MokManager asks at that start, for ten seconds: Delete MOK, Continue, Yes, the password, Reboot
```

For a new key, reinstall with Forge: it makes a fresh MOK and signs the boot files with it. (There is no separate command for that.)

---

## References

- [docs/ephemeral-module-signing.md](ephemeral-module-signing.md) — the in-tree module-signing key (separate from MOK)
- [docs/shim-review-submission.md](shim-review-submission.md) — pre-boot chain submission to `rhboot/shim-review`
- [docs/signing-key.md](signing-key.md) — InterGenOS's two long-lived distro keys
- [installer/backend/mok.py](../installer/backend/mok.py) — install-time MOK provisioning
- [installer/smoke/](../installer/smoke/) — post-install smoke-test framework (signing-chain checks)
- [Linux kernel module signing facility](https://www.kernel.org/doc/html/latest/admin-guide/module-signing.html) — upstream reference
- [shim project (rhboot/shim)](https://github.com/rhboot/shim) — the bootloader hand-off implementation
- [Microsoft UEFI Signing Service](https://techcommunity.microsoft.com/blog/hardware-dev-center/updated-microsoft-uefi-signing-requirements/1062916) — the trust root for the shim's MS signature
