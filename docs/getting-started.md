# Getting Started with InterGenOS

Welcome to InterGenOS R001.5. This guide covers how to verify your download, write the installation media, and what to expect during your first boot, as well as how to keep your new system up to date.

R001.x is the first public release line; the project is in active development. The current release is always stated at https://intergenos.org/news.html.

## 1. Hardware Requirements

InterGenOS is built for modern 64-bit hardware with the following minimum requirements:

*   **CPU:** x86-64-v2 (Intel Nehalem / AMD Jaguar or newer)
*   **RAM:** 4GB minimum (the floor InterGen's entry AI tier is built for); 8GB+ recommended for a comfortable desktop; the larger local-AI tiers are chosen by graphics memory, not system RAM
*   **Storage:** 32 GiB minimum, about 34.4 GB as sold (the installer refuses smaller targets); more gives headroom for kernel updates and packages
*   **Boot:** UEFI, with Secure Boot supported by the firmware. Turn Secure Boot off to start the installer. Check the enrollment instructions on the final screen before turning it back on.

## 2. Verifying the ISO Image

Before writing the image to a USB drive, verify it. InterGenOS uses a strict "security-only alignment" doctrine; verifying your download is what protects you against a tampered mirror, an interception in transit, or a truncated file.

The image is published with a checksum file, and that checksum file is signed. Verification is therefore two steps, in this order — first prove the checksum file is the project's, then prove the image is the one it names. This is the procedure for every InterGenOS release; substitute the release's own filenames.

**1. Get the release public key and check its fingerprint.**

The same key is served from the project mirror and from the public keyservers. Fetching it from more than one place and comparing the fingerprint is stronger than fetching it from any single one.

```bash
curl -O https://repo.intergenos.org/keys/intergenos-release-key.asc
gpg --import intergenos-release-key.asc

# or, from a keyserver
gpg --keyserver keys.openpgp.org --recv-keys 5597A3E0587B253006D0DD7B8C50826182083050
```

The fingerprint to compare is the **primary** key's:

```
5597 A3E0 587B 2530 06D0  DD7B 8C50 8261 8208 3050
```

That primary key carries several signing subkeys, and the subkey is what your tools will report as "using RSA key …" when they check a signature. Subkey fingerprints change when a subkey is rotated; the primary fingerprint is the one to compare. The same fingerprint is published in [docs/signing-key.md](signing-key.md), and the armored key itself is in the repository at [docs/signing-key.asc](signing-key.asc).

**2. Download the image, its checksum, and the signature over that checksum.**

```bash
curl -O https://repo.intergenos.org/iso/intergenos-r001.5.iso
curl -O https://repo.intergenos.org/iso/intergenos-r001.5.iso.sha256
curl -O https://repo.intergenos.org/iso/intergenos-r001.5.iso.sha256.asc
```

**3. Verify the signature on the checksum file, then the image against the checksum.**

```bash
gpg --export 5597A3E0587B253006D0DD7B8C50826182083050 > release-key.gpg
gpgv --keyring ./release-key.gpg \
     intergenos-r001.5.iso.sha256.asc intergenos-r001.5.iso.sha256

sha256sum -c intergenos-r001.5.iso.sha256
```

Check that `gpgv` reports a good signature from the InterGenOS Project Signing Key whose primary fingerprint you checked in step 1 and that `sha256sum` prints `intergenos-r001.5.iso: OK`. Stop if either check fails.

The SHA-256 in the signed checksum file should match `b5d1c57d3ea1c572f8604c40bde1a17f69d263fc45423540cb63fa03a210798a`.

Both halves matter, and each answers a different question. The signature proves the checksum file is the project's and was not altered on the mirror or in transit. It says nothing about the file on your disk — hashing the image against that checksum is the step that catches a truncated download or a substituted image.

`gpgv` is used rather than `gpg --verify` on purpose: it checks the signature against exactly the keyring you name and nothing else, which is the question you are asking here.

## 3. Writing the Installation Media

Once both checks pass, choose a USB flash drive large enough for the R001.5 image. It takes 10,587,398,144 bytes (about 9.86 GiB).

**On Linux or macOS with GNU tools**
```bash
# Replace /dev/sdX with your actual USB device. DOUBLE-CHECK THIS.
sudo dd if=intergenos-r001.5.iso of=/dev/sdX bs=4M status=progress oflag=sync
```

**On Windows:**
We recommend using [Rufus](https://rufus.ie) or [balenaEtcher](https://balena.io/etcher) in "DD Image" mode.

**Checking the USB drive with GNU tools**

Read back exactly the image's byte count from the device and hash it. Replace `/dev/sdX` with the same device you wrote to.

```bash
head -c "$(stat -c %s intergenos-r001.5.iso)" /dev/sdX | sha256sum
```

The value it prints must equal the checksum you verified in section 2.

## 4. Booting and Installation

1.  Insert the USB drive and boot your machine.
2.  Enter your UEFI/BIOS boot menu (often F12, F11, or F8) and select the USB drive.
3.  Turn Secure Boot **off** in UEFI firmware setup before you install. A Microsoft-signed shim anchors the trust chain, and it does not know the key our install medium is signed with: with Secure Boot on, the medium stops at "Verification failed". On the installed system, GRUB and the kernel's Unified Kernel Image are signed with a Machine Owner Key (MOK) that Forge generates for your machine; follow the enrollment instructions on Forge’s final screen. See the MOK Enrollment step below.
4.  The boot menu offers **Install InterGenOS (Graphical)** and **Install InterGenOS (Text)** — Forge ships both a graphical installer and a text (TUI) installer; choose either.
5.  Follow the prompts to partition your disk, set your hostname, and create your user account.
6.  **MOK Enrollment:** In the installer's **Secure Boot enrollment** section, set a one-time MOK enrollment password. You choose it; Forge never generates, displays, or logs one, and leaving the field empty skips enrollment. If Forge prepared enrollment, turn Secure Boot back on in firmware at the first restart. If you skipped enrollment or preparation failed, leave it off and follow Forge’s instructions. With enrollment pending, the blue MokManager screen asks for the enrollment password at the first start, whether Secure Boot is on or off. Press a key within ten seconds; if it passes, the request is gone, and the walkthrough below shows how to enroll the key from the disk. This is what lets the shim (currently Fedora's pre-signed shim; an InterGenOS submission is in preparation but has not been filed) trust the MOK-signed GRUB and kernel. It also covers any out-of-tree kernel modules (for example the NVIDIA driver's) you install later. The full walkthrough is in [docs/mok-enrollment.md](mok-enrollment.md).

*(For details on Forge's installer architecture, see the [Forge component reference](components/forge.md)).*

## 5. First Boot

After the installation completes, reboot first, then remove the USB drive as the system restarts.

If Forge prepared enrollment successfully, re-enter UEFI firmware setup on this reboot and turn Secure Boot back **on**. MokManager, a blue screen, asks for that password at this first start, with Secure Boot on or off, and waits ten seconds for a key press; enter the password, choose Reboot, and enrollment is done — once only.

On your very first boot, log in with the user credentials you chose during the
Forge install. Forge sets both your user password and the root (administrator)
password during installation, so there is no separate first-boot password prompt.
Day-to-day `sudo` and the desktop's administrative prompts ask for your own user
password. The administrator password is for repairing the system: `su` asks for it,
and so does the emergency shell when the system cannot start normally. SSH host keys
are generated the first time the SSH server starts.

## 6. Keeping Your System Secure and Up To Date

Once you're at your desktop, you will use the pkm package manager to pull updates from our canonical mirror at https://repo.intergenos.org/x86_64/current/.

Your first step should be to run:
```bash
sudo pkm sync
```
This simple command automatically fetches the InterGenOS.db index, verifies its cryptographic signature against the bundled release key, and securely refreshes your local package metadata so you can begin installing software.

Then apply any available upgrades with:
```bash
sudo pkm upgrade --all
```
This upgrades your installed packages to the newest signed versions from the refreshed index (`pkm sync` only refreshes the index; `pkm upgrade` is what applies updates). A bare `pkm upgrade` with no package names and no `--all` refuses to run rather than risk silently mass-modifying the system — pass `--all` for a full upgrade, `--security-only` for the security fixes alone, or name specific packages (e.g. `sudo pkm upgrade firefox`) to upgrade only those. A new kernel comes only when you ask for it: `--all` leaves `linux-kernel` out and says so, and `sudo pkm upgrade --all --allow-kernel-replace` brings it with everything else. It starts at the next reboot. When a release or an advisory names a kernel fix, your machine has it only after that.

For details on the cryptographic verification your machine performs during every pkm sync, see the [Repository Trust Model](repository-trust.md).

## 7. Next Steps

*   **InterGen AI Assistant:** To understand the AI assistant runtime, see the [InterGen component reference](components/intergen.md).
*   **Package Management:** To learn how to install software via our secure package manager, read the pkm(1) man page or the [Package Management user guide](users/package-management.md).
*   **FAQ:** Check the [Frequently Asked Questions](faq.md) for common issues and answers.
*   **Contribute:** If you want to help develop the OS, see the [Contributor Guide](contributor-guide.md).
