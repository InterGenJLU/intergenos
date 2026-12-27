# rhboot/shim-review submission — InterGenOS shim-x64-20260529

**Submitter:** InterGenOS (Christopher Cork, sole proprietor; secondary contact Ethan Bambock).
**Status:** preparation only — no dated submission tag or upstream review issue exists yet.
**Signing transition:** Microsoft has returned only Microsoft UEFI CA 2023-signed
binaries for approved submissions since 2026-06-26.

**Artifact identity:** the current RSA-4096 candidate build is recorded as
`441f9bd1bb75d5dbfc9c5d2c8451b210c9156573515923786d0a1cc4a2a01e25`.
The public fork's `intergenos-shim-x64-20260529` branch is preparation history,
not submitted state: it points at `0742ba17e0f08fea0cb6e07fc84b2624303ae6f4`
and carries `b6c0c2c59cd2c6cc8306138ffd58a70210926defab4147b332663c91097ccf75`,
which embeds the superseded RSA-2048 vendor certificate. Before review, the
current artifact set must be synchronized into the fork, committed, tagged with
the required dated tag, and linked from a review issue.

**Reading conventions:**

- `__TBD__:` items name pending external dependencies (e.g., Ethan's PGP fingerprint, generated post-onboarding-Phase-1) and identify what unblocks them.
- `__GATED__:` items remain only where binary-extracted output is required and the binary build is post-shim-review-merge (none in this submission's question set; all template gates are filled with the canonical SHAs and design-source citations).
- **Kernel-config fragment terms:** `00-universal-baseline.config` is the cross-distro convergence baseline (drivers by union across Ubuntu, Fedora and openSUSE; policy where at least 4 of the 5 agree), applied first. `99-intergenos-overrides.config` is applied second and takes precedence — concatenation order in the fragment merge in `packages/core/linux-kernel/build.sh` followed by `make olddefconfig`. Citations below name the fragment file and the config symbol itself rather than a line number: symbol names are unique within a fragment, so `grep -n '^CONFIG_SECURITY_LOCKDOWN_LSM_EARLY=' config/kernel/fragments/99-intergenos-overrides.config` locates any cited setting exactly, and the citation does not go stale when the fragment is regenerated. The final compiled kernel `.config` is the merged result.
- Inline citations point at the InterGenOS main repository (`docs/research/installer/...`, `docs/grub2-cve-audit.md`, etc.) so reviewers can audit the trail.

**Audit-gap discovery + resolution (Q17):** during template population, this submission surfaced an InterGenOS kernel-config gap — baseline set `CONFIG_LOCK_DOWN_KERNEL_FORCE_NONE=y` without `CONFIG_LOCK_DOWN_IN_EFI_SECURE_BOOT=y` that Ubuntu/OpenSUSE/Fedora all ship, leaving lockdown=integrity not auto-triggered under Secure Boot. The first resolution (a one-line override addition) merged to master at commit `baf84d8`; it was superseded on 2026-06-02 by `CONFIG_LOCK_DOWN_KERNEL_FORCE_INTEGRITY=y`, which engages lockdown unconditionally and is what the tree ships today. See the Q17 body for the enforcement description and the full audit trail.

---

## 1. What organization or people are asking to have this signed?

InterGenOS is a Linux-from-Source-derived distribution operated as a sole proprietorship by Christopher Cork (legal name; doing business as InterGenOS).

- **Founder / primary maintainer:** Christopher Cork
- **Secondary maintainer (peer-constrained, per `docs/governance/succession.md`):** Ethan Bambock (onboarded 2026-04, peer-reviewed and confirmed as second security contact 2026-04-20)
- **Public organizational presence:**
  - GitHub: <https://github.com/InterGenJLU/intergenos>
  - Domain: <https://intergenstudios.com>
  - Security policy: <https://intergenstudios.com/.well-known/security.txt>

InterGenOS is not (yet) an incorporated entity; the founder operates as sole proprietor. Public-facing organizational name and brand presence are stable across the GitHub repo, domain, and the security-contact role address.

---

## 2. What's the legal data that proves the organization's genuineness?

The organizing legal entity is **Christopher Cork**, sole proprietor doing business as InterGenOS. No LLC or corporation has been formed at this time; the operation is a single-person open-source project with a published public maintainer-of-record.

Public verification points for genuineness:

- **GitHub organization verification:** `InterGenJLU` GitHub org with multiple public repositories (`intergenos`, planned `shim-review`).
- **Domain ownership:** `intergenstudios.com` registered to the project; security contact `security@intergenstudios.com` resolves via DNS/MX to the operating mailbox, with PGP-signed `/.well-known/security.txt`.
- **Cross-signing plan:** Founder's PGP key + secondary contact's PGP key will be cross-signed before PR open and at least one cross-signed by a recognized Linux community member (per the de-facto "two security contacts cross-signed by a known community member" sponsorship pattern documented in `rhboot/shim-review` issue #512). Cross-sign approach is **merit-first** — we are not seeking formal sponsorship from Fedora / Red Hat / Canonical / SUSE; we engage Fedora's `shim-maintainers@fedoraproject.org` as advisors and route key-cross-signing through community mechanisms (keysigning event, remote-keysigning session, or established community member at the time of submission).

References:

- `docs/governance/succession.md` — secondary-contact governance
- `docs/research/installer/ms_shim_sponsorship_2026-04-18.md` §2 (sponsorship requirements analysis)

---

## 3. What product or service is this for?

**InterGenOS** is an end-user-facing Linux distribution built from source via the InterGenOS Forge build system. It is intended for general-purpose desktop and server use with a strong emphasis on Secure Boot + signed-only module loading + hardened-by-default posture, encoded across the kernel-config baseline and the Forge build pipeline.

- Licenses across the boot chain: shim BSD-2-Clause, GRUB2 GPL-3.0-or-later, Linux kernel GPL-2.0-only — all FSF-approved free-software licenses
- Distribution model: ISO + live-installer ("Forge SB" installer, packaged via `pkm` package manager)
- Boot chain: shim → GRUB2 → signed Linux kernel → signed kernel modules
- Architecture: x86_64 (this submission); arm64 / riscv not in scope for this submission

InterGenOS does not currently ship its own MS-signed shim — for the initial public release it piggybacked on Fedora's pre-signed shim. This shim-review submission is the path to InterGenOS's own MS-signed shim, replacing the Fedora-piggyback in subsequent releases.

---

## 4. What's the justification that this really does need to be signed for the whole world to be able to boot it?

InterGenOS ships as an end-user-installable bootable Linux distribution targeting commodity x86_64 hardware (laptops, desktops, servers) with UEFI Secure Boot enabled. Without a Microsoft-signed shim, the distribution would not boot on the overwhelming majority of hardware shipped since 2012 without users disabling Secure Boot (an action contrary to the security posture this distribution is designed to provide).

The two paths that avoid MS-signed shim are not viable for InterGenOS:

- **Disable Secure Boot:** contradicts the project's hardened-by-default posture and its no-security-trade-offs-for-convenience principle.
- **Enroll user-generated MOK keys:** requires every InterGenOS user to perform manual enrollment per-machine — a UX failure that conflicts with the "put the user in control of their own machine" Prime Directive (control should not require fighting the firmware on every install).

Therefore InterGenOS requires its own MS-signed shim to deliver Secure Boot-trusted boot to end users on commodity hardware out of the box.

---

## 5. Why are you unable to reuse shim from another distro that is already signed?

InterGenOS embeds its own vendor certificate (`CN=InterGenOS Secure Boot CA`) in the shim's `vendor_cert` slot to enable verification of the InterGenOS-built signed kernel and bootloader chain. Reusing another distribution's shim would mean either:

- Loading another distro's GRUB2 / kernel binaries (which would defeat the value proposition of running InterGenOS), or
- Modifying the embedded vendor_cert in another distribution's signed shim binary (which would invalidate the Microsoft signature and require resigning anyway).

Additionally, InterGenOS's kernel-module-signing posture (ephemeral per-build module-signing keys, see Q19) and signed-only-modules hard-reject (`CONFIG_MODULE_SIG_FORCE=y`) require trust chained from the InterGenOS vendor cert — not from another distribution's vendor cert.

Therefore InterGenOS requires its own shim binary signed by Microsoft with the InterGenOS vendor cert embedded.

**Current transition note:** InterGenOS ships Fedora's shim-x64-16.1-8 binary,
which carries both the Microsoft Corporation UEFI CA 2011 and Microsoft UEFI
CA 2023 signatures. Microsoft's 2026-06-26 update states that newly approved
submissions now return only 2023-signed binaries. Under that policy, an approved
InterGenOS shim would require firmware whose Secure Boot `db` trusts the 2023
CA; it would not add a new 2011 signature for legacy firmware.

---

## 6. Who is the primary contact for security updates, etc.?

- **Name:** Christopher Cork
- **Role:** Founder, primary maintainer
- **Email:** `security@intergenstudios.com` (role address; mail routed to founder; published in `/.well-known/security.txt` and in the project's `SECURITY.md`)
- **PGP key (master):** `5597 A3E0 587B 2530 06D0 DD7B 8C50 8261 8208 3050` (RSA-4096; project-role UID `InterGenOS Project Signing Key (primary) <intergenos-primary@intergenstudios.com>`; generated air-gapped on Tails 7.7 during ceremony 2026-05-05; no expiry on master)
- **Release-signing subkey [S1]:** `D7AA 641D 81AC D690 C5AD 865E 7276 E14D D888 6BFE` (Nitrokey 3 NFC, serial `B9753481`; primary-maintainer daily-driver release-signing token; 2-year expiry to 2028-05-04. UIF=on per ceremony — touch required per signing operation.)
- **Release-signing subkey [S2]:** `81DD 223F 9BA9 B3F2 AFBF FC5A FA24 B042 975F 775E` (Nitrokey 3 NFC, serial `43D33126`; primary-maintainer second token, kept apart from the first; 2-year expiry to 2028-05-04. UIF=on.)
- **Release-signing subkey [S3]:** `B34D 3D3F B5EA DFC4 80ED BDB0 D3C5 DF2C C73B 67ED` (Nitrokey 3 NFC, serial `730D5185`; secondary-maintainer daily-driver release-signing token; 2-year expiry to 2028-05-04. UIF=on.)
- **Release-signing subkey [S4]:** `99B3 E755 5064 180D C9CE 3284 32AE E441 15DE AAED` (Nitrokey 3 NFC, serial `CC1D07E3`; secondary-maintainer second token, kept apart from the first; 2-year expiry to 2028-05-04. UIF=on.)
- **Encryption subkey [E]:** `62C7 E2C3 0908 823D AF5E 4EBF 917B 649E 00F2 868C` (RSA-4096; on-disk in LUKS master backup; not card-bound; used for PGP-encrypted security reports per `SECURITY.md`; no expiry.)
- **Key publication:** Master pubkey LIVE on `keys.openpgp.org` (email-verified at `intergenos-primary@intergenstudios.com`) AND `keyserver.ubuntu.com`; cross-published in `docs/signing-key.md` (canonical fingerprint page) and `docs/signing-key.asc` (armored pubkey, second offline-verifier source).

---

## 7. Who is the secondary contact for security updates, etc.?

- **Name:** Ethan Bambock
- **Role:** Secondary maintainer (peer-constrained; co-contribution under GitHub-Member access; second PGP contact for vulnerability disclosure)
- **Confirmed:** 2026-04-20 (per `docs/governance/succession.md`)
- **Email:** `security@intergenstudios.com` — shared role address (PGP-signed mail with Ethan's key routes to him for secondary-contact correspondence). Privacy-for-solo-dev pattern per `docs/research/installer/ms_shim_sponsorship_2026-04-18.md` §5; preserves Ethan's individual email from public PR indexing while maintaining external-verifiable secondary-contact channel. The personal address `ethan@intergenstudios.com` is provisioned at the project domain for secondary-maintainer organizational visibility (any direct correspondence routes to Ethan); reviewers are encouraged to use the shared `security@` address for vulnerability disclosure.
- **PGP fingerprint:** __TBD__: <Ethan generates Phase 1 of his onboarding checklist; cross-signs with Chris's key per `ms_shim_sponsorship_2026-04-18.md` §2; owner-fills post-Phase-1>
- **Key publication:** keys.openpgp.org (target: pre-PR-open with cross-signature established)

---

## 8. Were these binaries created from the 16.1 shim release tar?


**No.** The current Dockerfile runs `git clone --depth 1 --branch 16.1` and
then refuses unless the checkout's `HEAD` is the pinned commit
`afc49558b34548644c1cd0ad1b6526a9470182ed`. It does not download or verify
the `shim-16.1.tar.bz2` release archive that the current review template names
as the required source of truth. The recorded RSA-4096 candidate produced by
that Git-based input is
`441f9bd1bb75d5dbfc9c5d2c8451b210c9156573515923786d0a1cc4a2a01e25`;
that reproducible result does not make the release-tar answer "yes". The
Dockerfile's source input remains a submission-preparation gap.

The `SHIM_COMMIT_SHA` artifact emitted by the build records the upstream commit hash and is part of the 9-check `verify-b2-reproducibility.sh` harness output.

---

## 9. URL for a repo that contains the exact code which was built to result in your binary?

No submission URL exists yet. The public fork currently has a preparation
branch at
`https://github.com/InterGenJLU/shim-review/tree/intergenos-shim-x64-20260529`,
but that branch contains the stale RSA-2048 artifact identified at the top of
this document and is not the state offered for review.

The review repository requires the complete current artifact set to be
committed and tagged with a tag of the form
`myorg-shim-arch-YYYYMMDD`; the upstream issue must link to that tag. The
current build inputs (Dockerfile, vendor cert, SBAT entries, signing script)
live in the InterGenOS main repository and must be synchronized into that
tagged fork state before the issue is filed:

- `docker/shim-build/Dockerfile` — reproducible container build (produces unsigned `shimx64.efi`)
- `docker/shim-build/vendor-cert/intergenos-secure-boot-ca.{pem,der}` — public vendor cert (private half on NK#1 PIV slot 9c)
- `docker/shim-build/sbat/sbat.intergenos.csv` — InterGenOS SBAT vendor entry
- `scripts/sign-shim.sh` — workstation-side NK#1 signing helper (PKCS#11 + sbsign)

---

## 10. What patches are being applied and why?

(verified against `docker/shim-build/Dockerfile` and `packages/core/shim-signed/package.yml`)

  **Zero code patches.** The build uses the upstream `rhboot/shim` repository at tag `16.1` (commit `afc49558b34548644c1cd0ad1b6526a9470182ed`) without any code-level modifications. The only configuration applied during the build is embedding the InterGenOS vendor certificate (`VENDOR_CERT_FILE`) and specifying the default loader (`DEFAULT_LOADER="\grubx64.efi"`).

Per `docs/research/installer/ms_shim_sponsorship_2026-04-18.md` §3, novel kernel-module-signing approach (ephemeral per-build keys) is documented in Q19 — it is NOT a patch to shim itself, but a kernel-build-system property.

---

## 11. Do you have the NX bit set in your shim?


**Yes.** The shim binary is built with the no-execute-stack property enforced at link time:

- **Compiler / linker default:** GCC (≥ 8) and binutils (≥ 2.41, the version pinned in InterGenOS toolchain) default to `-z noexecstack` in their link-line behaviour. The own-shim build recipe `docker/shim-build/Dockerfile` does not override this default with `-z execstack` (the link line at `Dockerfile:147-149` invokes `make -j1 VENDOR_CERT_FILE=… DEFAULT_LOADER=…` without `LDFLAGS` overrides). The `packages/core/shim-signed/` path is the Fedora-piggyback recipe, distinct from this own-shim build.
- **Runtime verification:** `readelf -lW shimx64.efi` against the produced binary will show the `GNU_STACK` segment with flags `RW` (read+write only) and NOT `RWE` (read+write+execute). This is the canonical reviewer-runnable verification. SHA256 of the verified binary recorded in Q25.
- **Hardware enforcement:** `CONFIG_X86_64=y` (`config/kernel/fragments/99-intergenos-overrides.config`) implies x86_64 NX-bit hardware support is in use. The CPU enforces NX on any segment marked non-executable at the page level.
- **Cross-validation:** the InterGenOS kernel itself is also built with NX enforcement (`CONFIG_DEBUG_WX=y` per Linux kernel debug config; verified `readelf -lW vmlinuz` shows non-executable data segments).

References:

- own-shim build recipe: `docker/shim-build/Dockerfile` (source-of-truth for the binary submitted to rhboot/shim-review)
- Fedora-piggyback shim recipe (separate path, not the own-shim submission): `packages/core/shim-signed/build.sh`
- Toolchain: the shim is **not** built with the InterGenOS toolchain. It is built inside the pinned container defined by `docker/shim-build/Dockerfile` — a digest-pinned `debian:bookworm-slim` base whose apt packages are further pinned to a `snapshot.debian.org` timestamp, so the compiler and binutils versions are reproducible and fixed by that snapshot rather than floating. The Dockerfile is the authority for the exact versions; quoting them here would rot independently of the build that produces the submitted binary.

---

## 12. What exact implementation of Secure Boot in GRUB2 do you have?

(verified against `packages/core/grub/package.yml`)

  GRUB2 version 2.14. InterGenOS uses upstream GRUB2 with the standard shim -> GRUB2 -> kernel chain. Modules built into the signed GRUB2 image are enumerated in Q30.

Modules locked to the signed-binary image (vs loaded from `/boot`) via shim-lock + GRUB2 module-lock; reproducibility expectations per Q30.

---

## 13. Do you have fixes for all the following GRUB2 CVEs applied?


**Yes.** Comprehensive GRUB2 CVE audit committed at `docs/grub2-cve-audit.md` (live on master). The audit covers:

- 32 unique CVEs verified in the GRUB2 v2.12..v2.14 range (the version range encompassing InterGenOS's GRUB2 build + all upstream patches applied)
- Per-CVE upstream-commit citations (commit sha + author + date)
- CVSS scores per CVE
- Zero-post-2.14-CVE check (no known-vulnerable post-v2.14 commits unpatched)

The audit document is the primary citation source for this question. Reviewers can verify by walking `git log v2.12..v2.14` in the upstream GRUB2 tree against the audit table.

References:

- Audit document: `docs/grub2-cve-audit.md` (live on master, sha256 to be recorded post-final-merge)
- Audit prep doc: `docs/research/shim_review/grub2_cve_audit_2026-04-29.md` (on master post-merge)

---

## 14. If shim is loading GRUB2 bootloader, is the upstream global SBAT generation in your GRUB2 binary set to 5?


**Yes — `grub,5` per upstream baseline, plus InterGenOS-vendor `grub.intergenos,1` per `packages/core/grub/sbat.csv` on master.**

Build precheck `scripts/check-sbat-generations.sh` enforces this architecturally — invoked by both `scripts/build-grub-standalone.sh` (before module-set baking) AND `scripts/sign-release.sh` (before signing). It parses `packages/core/grub/sbat.csv` and `docker/shim-build/sbat/sbat.intergenos.csv` and blocks builds whose vendor entry generations fall below documented upstream baselines (`sbat`≥1, `shim`≥4 per rhboot/shim 16.1, `grub`≥5 per GRUB 2.14; vendor extensions `*.intergenos` ≥1). The Tails-6.5-class footgun (a vendor SBAT generation rolling back below upstream revocation policy) is the canonical case the precheck mitigates per the Q-SBAT resolution. Reviewer-runnable test fixture at `tests/sbat/test_check_sbat_generations.sh` exercises both PASS and manufactured-downgrade REJECT cases (3/3 PASS as of master).

The complete SBAT block on master across all signed binaries:

| Component | Generation | Source |
|---|---|---|
| `shim` | 4 | upstream rhboot/shim 16.1 baked-in baseline |
| `shim.intergenos` | 1 | `docker/shim-build/sbat/sbat.intergenos.csv` (InterGenOS vendor entry) |
| `grub` | 5 | upstream GNU GRUB 2.14 baked-in baseline |
| `grub.intergenos` | 1 | `packages/core/grub/sbat.csv` (InterGenOS vendor entry) |
| `linux` | 1 | upstream linux-kernel 6.18.71 baked-in baseline |

Reviewer-runnable verification (post-Phase-1 GRUB build): `objcopy --dump-section .sbat=/dev/stdout grub2.efi` produces output that matches the union of upstream `SbatLevel_Variable.txt` entries plus the on-master CSV entries above. The pre-build content of `packages/core/grub/sbat.csv` is itself reviewable on master without needing the binary build to land.

---

## 15. Were old shims hashes provided to Microsoft for verification?

**N/A — this is the first InterGenOS shim-review submission.** No previously-signed InterGenOS shim binaries exist; therefore no `vendor_dbx` revocation entries are required for older InterGenOS shim hashes. Future submissions will include any prior-shim hash for revocation per the standard practice.

---

## 16. If your boot chain of trust includes a Linux kernel, are specific upstream commits applied?


**Yes.** The InterGenOS kernel includes the full upstream lockdown-as-LSM patchset as merged into Linux 5.4. Kernel-lockdown lineage citations:

- **Upstream merge commit:** [`aefcf2f4b58155d27340ba5f9ddbe9513da8286d`](https://github.com/torvalds/linux/commit/aefcf2f4b58155d27340ba5f9ddbe9513da8286d) — Linus Torvalds, "Merge branch 'next-lockdown' of git://git.kernel.org/pub/scm/linux/kernel/git/jmorris/linux-security", merged into Linux 5.4 (2019).
- **Patchset:** V40 series, 29 commits, primarily authored by Matthew Garrett `<matthewgarrett@google.com>` and David Howells `<dhowells@redhat.com>`, posted to lore.kernel.org/linux-security-module 2019-08. Cover letter: <https://lore.kernel.org/linux-security-module/3802.1567182778@warthog.procyon.org.uk/T/>.
- **Critical commits in the series** (representative subset; full series in the merge above):
  - The static lockdown LSM addition: [PATCH V40 03/29] security: Add a static lockdown policy LSM (`<https://lore.kernel.org/lkml/20190820001805.241928-4-matthewgarrett@google.com/>`)
  - Lockdown enforcement points throughout kernel subsystems (kexec, /dev/mem, /dev/kmem, BPF, kprobes, /proc/kcore, mmiotrace, DMA, module signing, tracing, etc. — 25 follow-on commits in the V40 series)

**Specific upstream commits called out by rhboot/shim-review template (verification):**

The shim-review submission template explicitly requires confirmation that 3 specific lockdown commits are applied. All 3 are mainline-merged in the Linux 5.4-5.6 era and are transitively included in InterGenOS's pinned Linux 6.18.71:

| Commit SHA | Title | Author | Files modified | Status in InterGenOS Linux 6.18.71 |
|---|---|---|---|---|
| [`1957a85b`](https://github.com/torvalds/linux/commit/1957a85b0032a81e6482ca4aab883643b8dae06e) | efi: Restrict efivar_ssdt_load when the kernel is locked down | Matthew Garrett `<mjg59@google.com>` | `drivers/firmware/efi/efi.c` | ✓ included (mainline-merged via James Morris in the Linux 5.4 lockdown LSM patchset) |
| [`75b0cea7`](https://github.com/torvalds/linux/commit/75b0cea7bf307f362057cc778efe89af4c615354) | ACPI: configfs: Disallow loading ACPI tables when locked down | Jason A. Donenfeld `<Jason@zx2c4.com>` | `drivers/acpi/acpi_configfs.c` | ✓ included (mainline-merged via Rafael J. Wysocki; commit message includes `Cc: 5.4+` for stable backport) |
| [`eadb2f47`](https://github.com/torvalds/linux/commit/eadb2f47a3ced5c64b23b90fd2a3463f63726066) | lockdown: also lock down previous kgdb use | Daniel Thompson `<daniel.thompson@linaro.org>` | `include/linux/security.h`, `kernel/debug/debug_core.c`, `kernel/debug/kdb/kdb_main.c`, `security/security.c` | ✓ included (mainline-merged via Linus Torvalds) |

Each commit can be independently verified against the InterGenOS-built kernel by:

1. Cloning the upstream Linux source tree at the InterGenOS-pinned tag (`v6.18.71`)
2. Running `git log <sha>^..<sha> -- <files>` to confirm the commit is in the tree
3. Cross-checking against the InterGenOS kernel source tarball SHA256 (per `packages/core/linux-kernel/package.yml` source URL + checksum)

The 3 commits collectively lock down EFI variable SSDT loading, ACPI configfs table loading, and kgdb-mediated kernel memory access — all of which would otherwise allow ring-0 code execution bypassing Secure Boot's trust chain.

**InterGenOS kernel verification:**

- `CONFIG_SECURITY_LOCKDOWN_LSM=y` — set in `config/kernel/fragments/00-universal-baseline.config`
- `CONFIG_SECURITY_LOCKDOWN_LSM_EARLY=y` — set in `config/kernel/fragments/99-intergenos-overrides.config`, under its `--- Security ---` section (ensures lockdown LSM is registered before any module-load decisions)
- `CONFIG_MODULE_SIG=y` and `CONFIG_MODULE_SIG_ALL=y` — set in `00-universal-baseline.config`; `CONFIG_MODULE_SIG_FORCE=y` — set in `99-intergenos-overrides.config`, under its `--- Forge Secure Boot (kernel signing) ---` section. Together these are the module-signing enforcement chain.
- `CONFIG_INTEGRITY=y`, `CONFIG_INTEGRITY_ASYMMETRIC_KEYS=y`, `CONFIG_INTEGRITY_TRUSTED_KEYRING=y`, `CONFIG_INTEGRITY_PLATFORM_KEYRING=y`, `CONFIG_INTEGRITY_MACHINE_KEYRING=y` — full integrity subsystem, all set in `00-universal-baseline.config` (the `CONFIG_INTEGRITY*` symbols are contiguous there)

The kernel build is reproducible from `config/kernel/fragments/*.config` + the InterGenOS Forge kernel build pipeline.

---

## 17. How does your signed kernel enforce lockdown when your system runs with Secure Boot enabled?


### Enforcement mechanism

InterGenOS ships `CONFIG_LOCK_DOWN_KERNEL_FORCE_INTEGRITY=y` in `config/kernel/fragments/99-intergenos-overrides.config`. The kernel boots in `lockdown=integrity` mode **unconditionally** — engaged from early boot on every boot, regardless of the Secure Boot state — so no runtime Secure-Boot detection, manual boot-parameter, or `/sys/kernel/security/lockdown` write is required. The lockdown LSM is registered early via `CONFIG_SECURITY_LOCKDOWN_LSM_EARLY=y` (override), so lockdown is in force before any module-load decisions.

We deliberately do **not** use `CONFIG_LOCK_DOWN_IN_EFI_SECURE_BOOT` (auto-engage lockdown only when EFI Secure Boot is detected at runtime): that option is a downstream distro patch (Fedora/SUSE/Debian carry it) and is **not** present in vanilla kernel.org mainline — verified absent from the checksum-matched 6.18.10 source. InterGenOS builds the vanilla kernel and ships a fully signed boot chain with a sealed UKI cmdline — Secure Boot enforcement itself is optional and ships off by default on current target hardware — so unconditional `FORCE_INTEGRITY`, which engages regardless of the Secure Boot state, is strictly stronger and more deterministic than runtime-Secure-Boot-detection coupling, and stays patch-free. (Migrated from the `IN_EFI_SECURE_BOOT` approach to the vanilla-native `FORCE_INTEGRITY` mechanism 2026-06-02; the full rationale is the comment block immediately above `CONFIG_LOCK_DOWN_KERNEL_FORCE_INTEGRITY=y` in `99-intergenos-overrides.config`.)

### What lockdown=integrity enforces

When in integrity mode, the LSM enforces the standard upstream restrictions: blocks `/dev/mem` / `/dev/kmem` / `/dev/port` write, restricts `kexec_load`, disables `/proc/kcore`, restricts BPF privileged operations, restricts DMA from untrusted devices, hard-rejects unsigned kernel modules (via `CONFIG_MODULE_SIG_FORCE=y` in the override fragment), restricts kprobes / mmiotrace / tracing-of-kernel-data.

### Distro alignment

Fedora and OpenSUSE reach lockdown by runtime promotion: they set `CONFIG_LOCK_DOWN_IN_EFI_SECURE_BOOT=y` with `FORCE_NONE=y` as the default level, so the kernel is unlocked unless firmware reports Secure Boot on. Verified from `docs/research/kernel_configs/{fedora,opensuse}.config`. Ubuntu uses an older Kconfig name (`LOCK_DOWN_IN_SECURE_BOOT`) with equivalent semantics. InterGenOS does not follow that pattern: it sets `CONFIG_LOCK_DOWN_KERNEL_FORCE_INTEGRITY=y` and leaves `CONFIG_LOCK_DOWN_KERNEL_FORCE_NONE` unset in the override fragment, so lockdown is engaged on every boot rather than promoted on detection. `CONFIG_LOCK_DOWN_IN_EFI_SECURE_BOOT` is not set anywhere in the InterGenOS fragments, because the option does not exist in the vanilla kernel this tree builds.

### Audit-trail note

The gap was discovered during this 39Q draft's population pass: baseline-only `FORCE_NONE=y` with no override would have left lockdown=integrity gated on manual cmdline or sysfs intervention — reviewer-blockable. Timeline: gap surfacing 2026-04-29T18:00:15Z; decision 18:05:38Z; first integration at commit `baf84d8` 18:18Z, which added `CONFIG_LOCK_DOWN_IN_EFI_SECURE_BOOT=y` to the override fragment. That first fix was **superseded on 2026-06-02**, when the first kernel-phase build showed the option absent from vanilla mainline: the override fragment now unsets `FORCE_NONE` and sets `CONFIG_LOCK_DOWN_KERNEL_FORCE_INTEGRITY=y` instead, which closes the same gap without a downstream patch. The current tree state is the `FORCE_INTEGRITY` one described above; `CONFIG_LOCK_DOWN_IN_EFI_SECURE_BOOT` appears nowhere in the fragments.

---

## 18. Do you build your signed kernel with additional local patches?

(verified against `packages/core/linux-kernel/package.yml`, `packages/core/linux-kernel-pass2/package.yml` and `build.sh`; revised 2026-09-11 for the move to Linux 6.18.51, 2026-11-02 for the move to Linux 6.18.60, 2026-12-22 for the move to Linux 6.18.70 and 2026-12-23 for the move to Linux 6.18.71 and its four carried fixes)

**Yes — five patches: one of our own, and four fixes of the kernel team's that the 6.18 series does not have yet.** They are declared identically in both kernel recipes' `patches:` lists and applied — each `sha256sum` checked against the declaration first — by the loop in `configure()` of `packages/core/linux-kernel/build.sh`, after `make mrproper` and before the configuration fragments are merged (the second pass's driver applies the same declaration through `apply_package_patches`). Both passes refuse a patch that does not fit the source exactly, so a carried fix that the series has taken up stops the build; each carried fix names at its head the upstream change, the fault, the lines that differ and the day it goes. A test (`tests/igos_build/test_kernel_patch_lockstep.py`) fails the suite the moment the two declarations differ, a declared file is absent, or a kernel patch file exists in `build/patches/` that neither recipe declares. Reviewer-runnable verification: `ls build/patches/linux-*` plus inspection of the `patches:` declarations and the patch-application loop.

| Patch file | Subject | Upstream status | Class |
|---|---|---|---|
| `linux-6.18.71-amdgpu-runtime-resume-hotplug-only-on-change-1.patch` | `drm/amdgpu`: on a runtime resume, report a hotplug only if a connector changed | InterGenOS patch, not upstream (an upstream patch for the class was posted in 2021 and not merged) | Desktop behaviour: a graphics card with no display attached announced every runtime resume as a hotplug and the desktop rebuilt its monitor layout. Not security-relevant. |
| `linux-6.18.71-bluetooth-iso-guard-iso-data-against-free-1.patch` | `Bluetooth: ISO`: fix race of kfree vs kref_get_unless_zero | Upstream `af24e338bf5d`, in 7.2 and 7.1.8, not in the 6.18 series; two lines differ, named at the patch's head | Security fix: CVE-2026-74533. |
| `linux-6.18.71-bluetooth-l2cap-guard-l2cap-data-against-free-1.patch` | `Bluetooth: L2CAP`: use proto_lock for l2cap_data to fix l2cap_disconn_ind | Upstream `2b66c83ff175`, in 7.3, 7.2.6, 6.12.114 and 6.6.160, not in the 6.18 series; no line differs | Security fix: CVE-2026-90256. It uses the lock that the patch above adds. |
| `linux-6.18.71-ath12k-unmap-the-right-buffer-on-a-full-ring-1.patch` | `wifi: ath12k`: fix DMA unwind for ext MSDU descriptor retry | Upstream `4de5a8a0eddd`, in 7.4 and 7.3.6, not in the 6.18 series; the file's place and three lines differ, named at the patch's head | Security fix: CVE-2026-139738. |
| `linux-6.18.71-kvm-retry-a-cached-page-after-any-invalidation-1.patch` | `KVM: pfncache`: use a dedicated invalidation sequence for cache refresh | Upstream `da260bcb56fe`, in 7.4 and 7.3.2, not in the 6.18 series; the place of one line differs, named at the patch's head | Security fix: CVE-2026-99472. |

**History of the declared set.** From 2026-04-29 to 2026-09-11 the pinned kernel was Linux 6.18.10 and the recipes declared upstream security backports beside the local patch: CVE-2026-31431 (`crypto: algif_aead`, landed `fa3feb9b`), then CVE-2026-43284, CVE-2026-43500 and CVE-2026-46300 (the Dirty Frag and Fragnesia cluster, landed `ed09604d`; the rxrpc one was a locally authored backport because the upstream fix targeted a later refactor), then a backport of the `hid-asus` probe fix (`7253091766de`). On 2026-09-11 the kernel moved to 6.18.51, whose source carries every one of those fixes from the stable branch (`fafe0fa2`, `71a1d9d9`, `3bd9e113`, `3eae0f4f` with its follow-up `46cb765e`, and `fb9364ba`), verified before the move against the pristine 6.18.51 tree — the xfrm, skbuff and `hid-asus` backports by clean reverse-apply, the algif and rxrpc fixes by the presence of the fixed code (later upstream edits sit above those two, so their backports do not reverse-apply cleanly). The backports were retired from the declaration at that point; the locally authored rxrpc backport is replaced by upstream's reviewed fix. The move also closed CVE-2026-53362 (fixed upstream in 6.18.38), which 6.18.10 did not carry — see `docs/security/advisories/CVE-2026-53362-ipv6-fraggap.md`. On 2026-11-02 the kernel moved to 6.18.60 for CVE-2026-98432 (upstream's "ipv4: free inet_opt and ireq_opt after an RCU grace period"); the stable `hid-asus` keyboard-handshake fix (`36981ba106d9`), which the 6.18.51 recipes carried as a declared patch, is in the 6.18.60 source (upstream since 6.18.54) and left the declaration at that move, and the `drm/amdgpu` patch was re-based onto 6.18.60 with its hunks unchanged. On 2026-12-22 the kernel moved to 6.18.70, the current release of the 6.18 long-term series, for the fixes published since 6.18.60; the declared set is unchanged and the `drm/amdgpu` patch was re-based onto 6.18.70 with its hunks unchanged. On 2026-12-23 the kernel moved to 6.18.71, released that day, which closes CVE-2026-139082 and CVE-2026-139085; the `drm/amdgpu` patch fits it as it stood, and the four upstream fixes in the table joined the declaration.

No other local patches. Kernel source is the upstream Linux 6.18.71 tarball (sha256 `d11c81147c62c5e79497a5b21c53e157cc76ffca768b677f52d8433664896536` per `packages/core/linux-kernel/package.yml`).

---

## 19. Do you use an ephemeral key for signing kernel modules?

**Yes — and this is the InterGenOS-novel feature that reviewers will dig into.**

Per `docs/ephemeral-module-signing.md` (referenced from the `--- Forge Secure Boot (kernel signing) ---` section of `99-intergenos-overrides.config`): the InterGenOS kernel build auto-generates an ephemeral RSA keypair per build (the kernel Makefile creates `certs/signing_key.pem` because `CONFIG_MODULE_SIG_KEY` is intentionally unset), signs all in-tree modules with that key during the build, embeds the corresponding public-key certificate in the built `vmlinuz` image, and **the keypair file lives only inside the per-build sandbox** — the build system cleans the entire build directory at end-of-package-build, so the private key has no persistence past the build artifact production. There is no long-lived signing-key file anywhere on disk; consequently there is no key file to leak.

**Key properties of the ephemeral key, anticipating reviewer pushback:**

- **The ephemeral key never signs a bootloader.** It signs only kernel modules (`.ko` files) consumed by the matching kernel image.
- **The ephemeral key is reaped at end of kernel build.** The kernel Makefile generates the keypair into the build sandbox during `make modules`, signs modules, embeds the pubkey in `vmlinuz`. pkm then packages the kernel binary (NOT the certs directory) and discards the entire build sandbox per its normal end-of-package-build cleanup. The ephemeral keypair file therefore has no on-disk persistence past the build sandbox lifetime.
- **The ephemeral key is distinct from the vendor cert embedded in shim.** The vendor cert in shim is the long-lived InterGenOS Secure Boot CA; the ephemeral module key is a per-build, per-kernel-image short-lived cert chained to the kernel image's public-key certificate (not to the vendor cert).
- **Module signature validation:** the kernel image's built-in keyring contains the matching pubkey. `CONFIG_MODULE_SIG_FORCE=y` (`99-intergenos-overrides.config`) ensures unsigned-module load is HARD-rejected (not warn-and-load).
- **The InterGenOS Unified Kernel Image (UKI) is signed by the InterGenOS vendor cert** — the same X.509 cert embedded in shim's `vendor_cert` slot. The UKI is assembled by `ukify build` (the systemd-canonical wrapper around `systemd-stub`; see `scripts/build-uki.sh`) into a single PE binary that bundles `vmlinuz` + `initramfs` + kernel `cmdline` + the `linux` SBAT entry into one signed envelope. `sbsign` then applies the vendor-cert signature to that single envelope at release time per `docs/signing-procedure.md`. (`ukify` replaces a prior raw `objcopy --add-section` assembly path that had a PE `SizeOfImage` defect causing strict-UEFI rejection; switching to `ukify` is the canonical systemd-supported wrapper and the current source-of-truth.) This anchors the trust chain end-to-end:
  1. **shim** verifies **GRUB2** via the embedded `vendor_cert` (Secure Boot signature on `grubx64.efi`).
  2. **GRUB2** verifies the **InterGenOS UKI** (vmlinuz + initramfs + cmdline bundled by systemd-stub, signed as a single PE binary via sbsign) against the same vendor-cert chain.
  3. The **vmlinuz inside the UKI** contains the per-build ephemeral module-signing pubkey in its `.builtin_trusted_keys` keyring; the UKI envelope's signature transitively covers vmlinuz, so the ephemeral pubkey is itself authenticated through the UKI signature.
  4. **kernel modules** are verified at load time against that embedded pubkey under `CONFIG_MODULE_SIG_FORCE=y`.

  The ephemeral pubkey inherits its trust by being embedded in a vendor-cert-signed UKI — not from a separate MOK enrollment, not from a `db` entry. **No MOK enrollment is required for InterGenOS in-tree modules to load** under Secure Boot. (For out-of-tree modules, the user-side MOK chain via `CONFIG_SECONDARY_TRUSTED_KEYRING=y` applies; see `docs/ephemeral-module-signing.md` "User-Side DKMS / Out-of-Tree Modules".)
- **`CONFIG_MODULE_SIG_KEY` is intentionally unset** (`99-intergenos-overrides.config`, where the line reads `# CONFIG_MODULE_SIG_KEY is not set`). This forces the kernel build process to auto-generate the ephemeral keypair on every build, rather than reusing a long-lived signing key.

**Why this matters for shim-review:** the ephemeral approach eliminates a long-lived module-signing key as a leak surface. There is no key file to leak because there is no persistent module-signing key. Per-build keys are the strongest available posture for module-signing trust, at the cost of preventing post-build module sideloading (which InterGenOS rejects anyway via `MODULE_SIG_FORCE=y`).

References:

- `docs/ephemeral-module-signing.md` (the canonical design doc; reviewer-readable)
- `config/kernel/fragments/99-intergenos-overrides.config`, the `--- Forge Secure Boot (kernel signing) ---` section (the kernel-config encoding)

---

## 20. If you use vendor_db functionality, please briefly describe your certificate setup?

(vendor_db not used)

  No `vendor_db` allow-listing is used. Only the embedded InterGenOS vendor cert in the standard `vendor_cert` slot is trusted.

---

## 21. If you are re-using the CA certificate from your last shim binary, describe your strategy?

**N/A — first InterGenOS shim-review submission.** No prior CA reuse. Future submissions will document the CA-rotation strategy if any.

The InterGenOS Secure Boot CA (`CN=InterGenOS Secure Boot CA`) is freshly generated for this submission. Strategy for future rotation: generate a new CA, embed it in a new shim, MS-sign the new shim, dbx-revoke the old shim hash via the standard rhboot/shim-review revocation flow when transitioning.

---

## 22. Is the Dockerfile in your repository the recipe for reproducing the building of your shim binary?


**Yes — verified reproducible across two independent native-Linux Docker hosts.**

The Dockerfile (`docker/shim-build/Dockerfile` on master) reproduces the shim
binary byte-for-byte from upstream `rhboot/shim` 16.1 commit
`afc49558b34548644c1cd0ad1b6526a9470182ed` plus the embedded InterGenOS
vendor certificate. It is intended for the eventual tagged review state; the
existing public fork branch is stale as described in Q9.

**Note on the 2026-05-13 cert regeneration:** the multi-host attestation tabulated below originally covered the previous RSA-2048 vendor cert. The vendor cert was regenerated 2026-05-13 to RSA-4096 (see Q26 and commit `06fbca71`). The shim was rebuilt against the new cert on Build Host A (this workstation); cross-host re-attestation was completed 2026-05-21 on a second native-Linux Docker witness host (designated Build Host C below).

**Cross-host reproducibility evidence (native-Linux Docker; both attested against current RSA-4096 vendor cert):**

| Host | Distro | Docker | Tarball SHA-256 | Shim SHA-256 |
|---|---|---|---|---|
| Build host A (build VM, native `docker.io`) | Ubuntu 24.04.2 LTS | `docker.io 27.5.x` (apt-installed) | `32776256647f3c28d8ac800b299471d5eb593448e4a75097e802ccad17ab5e25` | `441f9bd1bb75d5dbfc9c5d2c8451b210c9156573515923786d0a1cc4a2a01e25` |
| Build host C (independent witness, native `docker.io`) | Ubuntu 24.04 LTS (`ubuntu-hplt`) | `docker.io 29.4.3` (apt-installed) | `32776256647f3c28d8ac800b299471d5eb593448e4a75097e802ccad17ab5e25` | `441f9bd1bb75d5dbfc9c5d2c8451b210c9156573515923786d0a1cc4a2a01e25` |

Both hosts produce byte-identical SHAs despite different physical hardware, different docker-engine major versions (27.x on Host A vs 29.x on Host C), and different apt-snapshot policies — confirming the Dockerfile's `apt-snapshot` pin to `20260501T000000Z bookworm`, `SOURCE_DATE_EPOCH=1746489600`, `make -j1`, and content-addressed base image (`debian:bookworm-slim@sha256:5a2a80d11944804c01b8619bc967e31801ec39bf3257ab80b91070eb23625644`) effectively remove host-environment as a leak source. Docker-major-version diversity (27 vs 29) is the substantive cross-host attestation property; same-Ubuntu-major-version is incidental (Host C was the readily-available reproducibility witness).

The Host C attestation log (9-check `verify-b2-reproducibility.sh` format) is staged at `~/intergenos/shim-review-evidence/host-c-verify-20260521.log` for inclusion in the shim-review fork `logs/` directory at PR-open time. An earlier "Build host B (Ubuntu 22.04)" framing in pre-cert-regen drafts referenced an aspirational second witness that did not materialize against the current cert; the Host C attestation supersedes that.

**Reproducibility scope (honest disclosure):** Docker Desktop's virtualization layer (Windows + WSL2; presumably also macOS) produces internally-consistent but DIFFERENT SHAs from native-Linux Docker. A Windows-host witness build under Docker Desktop produced `tarball=5875607d10e661bb32330c0af99783fb6ba7d11e5cc10e34d3e4e26bc1161bc6` / `shim=8a2fc8e462be1ebbab74bcec1afee1d0f0ef1dbb117a1e207f0dc2c11ee68748` — consistent across BuildKit version `v0.18.2` + `v0.29.0` on the same host but divergent from native-Linux. Therefore the strict bit-identity reproducibility claim scopes to **native-Linux Docker (apt-installed `docker.io` / `docker-ce`) only**. Reviewers running this Dockerfile under Docker Desktop will get internally-consistent results but should not expect byte-identity with the canonical native-Linux SHAs above.

**Reviewer-runnable verification:**

```
docker build --build-arg SOURCE_DATE_EPOCH=1746489600 \
    -t intergenos-shim-builder \
    -f docker/shim-build/Dockerfile .
docker create --name extract intergenos-shim-builder
docker cp extract:/out/. ./b2-output/
docker rm extract
sha256sum b2-output/intergenos-shim-16.1.tar
sha256sum b2-output/shimx64.efi
```

Plus `scripts/verify-b2-reproducibility.sh` graduates this into a 9-check harness (tarball SHA, shim binary SHA, vendor_cert.der SHA, vendor_cert.pem SHA, SHIM_COMMIT_SHA, sbat.intergenos.csv SHA, SBAT section dump, PE metadata, DER/PEM cert consistency).

**Beyond the shim binary itself,** every pkm-tracked artifact in the produced InterGenOS image carries a per-file SHA-256 attestation in both the human-readable text manifest and the pkm SQLite database (per the supersedes + content-hash design fully merged at master commit `811c2b5` — the integration of the multi-phase RFC, encompassing Phase 1 schema + Phase 2 tracker + Phase 4 installer/verifier + Phase 5 v4 migration + Phase 6 YAML + Phase 7 atomicity tests, all 26/26 PASS). The pkm repository index (`InterGenOS.db`), which is GPG-signed by the distro release-signing subkey at every release, records the per-file hashes transitively — recipients verifying the index signature can subsequently run `pkm verify --strict <package>` to re-validate any installed file against its signed expected hash. The shim binary AND the underlying OS image that loads and runs it are both content-hash attestable end-to-end.

---

## 23. Which files in this repo are the logs for your build?


The existing fork branch's logs belong to its earlier RSA-2048 artifact, not
to the current RSA-4096 candidate. No current submission tag exists. The
eventual tagged state must carry fresh logs for the current artifact under
`logs/`:

| File | Content |
|---|---|
| `logs/build_<timestamp>.log` | Full Docker buildkit output from the canonical native-Linux build (apt install steps, gcc / make output, shim configure-make-install steps, tarball assembly) |
| `logs/verify-b2-reproducibility.log` | Output of `scripts/verify-b2-reproducibility.sh` against the built artifacts — 9 PASS checks (tarball SHA, shim binary SHA, vendor_cert.der SHA, vendor_cert.pem SHA, SHIM_COMMIT_SHA, sbat.intergenos.csv SHA, SBAT section dump, PE metadata, DER/PEM cert consistency) |

A second build log from the independent native-Linux witness described in Q22
must be included as supplementary cross-host reproducibility evidence.

The Dockerfile + harness script + log files together let any reviewer with a native-Linux Docker host reproduce the build end-to-end, validate every input file, and confirm the produced binary's SHA matches the canonical attestation in Q25.

---

## 24. What changes were made in the distro's secure boot chain since your SHIM was last signed?

**N/A — first InterGenOS shim-review submission.** No prior signed shim exists. Future submissions will diff this section against the prior submission.

---

## 25. What is the SHA256 hash of your final shim binary?


**Pre-MS-signing SHA-256 of the current RSA-4096 candidate:**

```
441f9bd1bb75d5dbfc9c5d2c8451b210c9156573515923786d0a1cc4a2a01e25  shimx64.efi
```

This is the current attestation for the unsigned RSA-4096 candidate. It has not
been placed in a submission tag or submitted for Microsoft signing. The
existing public fork branch instead carries the stale `b6c0c2c5...` RSA-2048
binary. Before review, the full current artifact set and this pre-signing hash
must be pinned in the required tag. If Microsoft later returns a signed binary,
its hash will differ because the Microsoft signature changes the bytes, and
that returned identity must be recorded alongside the accepted review state.

**Reproducibility:** the pre-signing SHA above is reproducible byte-for-byte on any native-Linux Docker host running the Dockerfile in Q22. Cross-host evidence in Q22's table.

**Companion artifact SHA-256s** (output of the canonical `b2-output/` produced by `docker cp` from the `intergenos-shim-builder` image):

| Artifact | SHA-256 |
|---|---|
| `intergenos-shim-16.1.tar` (full tarball) | `32776256647f3c28d8ac800b299471d5eb593448e4a75097e802ccad17ab5e25` |
| `shimx64.efi` (the shim binary) | `441f9bd1bb75d5dbfc9c5d2c8451b210c9156573515923786d0a1cc4a2a01e25` |

The SHA-256 here is the canonical attestation for the shim binary specifically. For the broader OS-image attestation story (per-file SHA-256 across every pkm-tracked artifact, transitively signed via the GPG-signed pkm repository index), see Q22's content-hash discussion. `pkm verify --strict <package>` is the reviewer-runnable on-demand verification path against the signed hash record.

---

## 26. How do you manage and protect the keys used in your shim?

**Vendor cert (CA) key custody — the "D1 v2 Nitrokey + offline Tails root" architecture.**

Per `docs/research/installer/signing_key_custody_2026-04-18.md` and the executed ceremony of 2026-05-05:

- **Root CA private key (master keypair):** generated air-gapped on a Tails 7.7 boot from amnesic USB on 2026-05-05. RSA-4096, no expiry on master. UID `InterGenOS Project Signing Key (primary) <intergenos-primary@intergenstudios.com>` (project-role identity). Master fingerprint `5597A3E0587B253006D0DD7B8C50826182083050`. Stored only as:
  - LUKS-encrypted backup on dedicated USB drive (Drive #3, offline and locked away); revocation cert co-resident
  - Paperkey printout × 2, kept apart from each other
  - Never present on any networked machine
- **Release-signing subkeys [S1]–[S4]:** four subkeys of the master, each keytocarded to a Nitrokey 3 NFC hardware token during the air-gapped session, all UIF=on (touch required per signing operation), 2-year expiry to 2028-05-04. Custody:
  - **[S1]** → Nitrokey #1 (`B9753481`) — primary maintainer daily-driver
  - **[S2]** → Nitrokey #2 (`43D33126`) — primary maintainer, second token, kept apart from the first
  - **[S3]** → Nitrokey #3 (`730D5185`) — secondary maintainer daily-driver
  - **[S4]** → Nitrokey #4 (`CC1D07E3`) — secondary maintainer, second token, kept apart from the first
  
  Symmetric custody across both maintainers: each holds one daily-use NK + one hardened-offline NK at separate physical locations. No single-location loss revokes the chain.
- **Encryption subkey [E]** (`62C7E2C30908823DAF5E4EBF917B649E00F2868C`) — RSA-4096, on-disk in LUKS master backup; not card-bound. Used for PGP-encrypted security reports per `SECURITY.md`.
- **EFI-binary signing keypair (PIV slot 9c on Nitrokey #1):** RSA-4096, generated on-card via `nitropy nk3 piv --experimental` (originally during the 2026-05-05 air-gapped session; regenerated 2026-05-13 to remediate a cert/keypair desync introduced by the C6 ceremony's chicken-egg workaround; that work predates the published source history, so it is recorded here rather than as a repository link). Private half never leaves the hardware. Vendor cert DER fingerprint (SHA-256) `61:8E:74:48:52:B5:8E:5F:01:C9:B0:59:7F:16:04:D4:C8:73:48:38:69:CE:8F:4E:F2:89:9C:36:AA:D9:5B:38`; PEM-file SHA-256 `cd34977e6efa37a572a9835c111a7d563809edbe838b1764be35100279d2c172` (transport integrity). PIV management key rotated from factory hex to a fresh AES-256 value during the original C6 session; recorded only on the maintainer's paper records.
- **Key-storage policy:** GNOME Keyring / libsecret on maintainer hosts (where applicable); never plaintext on disk; never embedded in source code or commit messages.
- **Ephemeral kernel-module signing keys:** see Q19 — these are NOT stored. Auto-generated per kernel build and reaped at build-completion.

The signing ceremony of 2026-05-05 completed all checklist steps end-to-end: Tails USB prep, root keygen, four signing subkeys keytocarded onto Nitrokeys, encryption subkey backed up via LUKS, paperkeys × 2 produced, EFI vendor cert minted on NK#1 PIV slot 9c, AES-256 PIV management key rotation. `validate.py` reported 0 failures across all 5 validation sections.

References:

- `docs/research/installer/signing_key_custody_2026-04-18.md` (canonical key-custody plan)
- Project policy: credential handling is sacred — GNOME Keyring, never plaintext.

---

## 27. Do you use EV certificates as embedded certificates in the shim?

**No EV certificate is *embedded* in the shim** — the certificate embedded in the shim is the InterGenOS vendor CA (see Q28), not an EV cert.

**Important (corrected 2026-06-11):** an EV (Extended Validation) code-signing certificate **is** separately required to sign the `.cab` file uploaded to the Microsoft Hardware Dev Center File Signing Services — a distinct certificate from the one embedded in the shim. This requirement applies to InterGenOS's submission; the EV cert's issuer/subject is disclosed in the dedicated shim-review `README` field. An earlier draft incorrectly claimed our path avoids the EV cert because "Red Hat batches submissions to Microsoft" — that is not how shim-review works: shim-review provides the community review (and waives only the annual third-party security audit), while the distro itself holds the Microsoft Hardware Dev Center account, signs the `.cab` with its own EV certificate, and uploads it.

---

## 28. Are you embedding a CA certificate in your shim?

**Yes.** The InterGenOS Secure Boot CA (`CN=InterGenOS Secure Boot CA`) public certificate is embedded in the shim's `vendor_cert` slot. This is the trust anchor for the InterGenOS-signed GRUB2 + kernel chain.

CA properties:

- **CN:** `InterGenOS Secure Boot CA`
- **Type:** RSA-4096
- **Generation:** on-card in Nitrokey #1's PIV applet (slot 9c) via `nitropy nk3 piv --experimental` (validated 2026-05-02 against NK#4 with full rotate+re-auth+rotate-back cycle PASS, then applied to NK#1). Originally generated during the 2026-05-05 air-gapped Tails ceremony, but the C6 procedure had a cert/keypair desync (OpenSC PIV reads `CKA_MODULUS` from the cert object; the ceremony's chicken-egg workaround wrote a dummy cert before the selfsign step, causing the resulting cert to embed the dummy pubkey D rather than the on-card keypair pubkey K). **Regenerated 2026-05-13** on the workstation (NK#1 plugged in directly, mgmt key on paper) using a corrected flow: `nitropy generate-key` → asn1crypto-built TBS → `pkcs11-tool --sign --mechanism SHA256-RSA-PKCS` against slot 9c — all verified end-to-end (`openssl verify -check_ss_sig`, `cryptography.verify_directly_issued_by`, pre-install sign-verify roundtrip, byte-for-byte cert-on-card match, post-install roundtrip). Private half never leaves the hardware token. Current vendor cert DER fingerprint (SHA-256) `61:8E:74:48:52:B5:8E:5F:01:C9:B0:59:7F:16:04:D4:C8:73:48:38:69:CE:8F:4E:F2:89:9C:36:AA:D9:5B:38`; PEM-file SHA-256 `cd34977e6efa37a572a9835c111a7d563809edbe838b1764be35100279d2c172`. PIV management key rotated from factory hex to fresh AES-256 during the original C6 session; unchanged since.
- **Lifetime:** 2 years (notAfter 2028-05-13 per cert ASN.1) with documented rotation strategy per Q21
- **Use:** signs the InterGenOS-built signed GRUB2 binary AND the InterGenOS-built signed kernel image. Does NOT sign kernel modules (those use ephemeral per-build keys, see Q19).

The CA private key, once generated in the PIV slot 9c follow-up session, will never leave the Nitrokey hardware token (per Q26 custody architecture; on-card generation guarantees private material is hardware-bound from inception).

---

## 29. Do you add a vendor-specific SBAT entry to the SBAT section in each binary?

Yes — `shim.intergenos,1` for the shim binary (file at `docker/shim-build/sbat/sbat.intergenos.csv` on master; one-line CSV currently committed: `shim.intergenos,1,InterGenOS,shim,16.1,https://github.com/InterGenJLU/intergenos`). Companion `grub.intergenos,1` entry lands in the GRUB binary per `packages/core/grub/sbat.csv`. Both are vendor-specific InterGenOS additions atop the upstream-baked `shim,4 / grub,5 / linux,1` entries; the union forms the resolved 6-line SBAT block (per docs/research/shim_review/post_b2_completion_roadmap_2026-05-01.md). Generation 1 ships at v1.0; bumped only on revocation.

---

## 30. If shim is loading GRUB2 bootloader, which modules are built into your signed GRUB2 image?

Status: design-intent settled on master; binary-extracted module list verifiable post-Phase-1 GRUB build.

**Minimal module set.** Only modules required to discover boot media, read filesystems we load configs / UKIs from, verify signatures, chain the next signed binary, or render the menu. **No filesystem-write modules, no network modules, no env-write** in the signed image.

The module list is encoded explicitly in `scripts/build-grub-standalone.sh` on master (the `MODULES=( … )` array) — that script is the source of truth for what `grub-mkstandalone --modules=...` is invoked with. Module categories and rationale:

| Category | Modules | Rationale |
|---|---|---|
| Boot media + partition discovery | `part_gpt`, `part_msdos`, `iso9660`, `udf` | Required to read the install media partition table + ISO filesystem |
| Filesystem read access | `ext2`, `fat`, `xfs`, `btrfs` | Read-only paths through these; no filesystem-write modules included |
| Crypto + signature verification | `pgp`, `gcry_sha256`, `gcry_sha512`, `gcry_rsa` | `pgp` + `gcry_*` provide the verification primitives. The shim-lock verifier that enforces the shim → GRUB → UKI signature chain under Secure Boot is BUILT-IN to GRUB 2.14's EFI kernel (`kern/efi/sb.c`) and is not a loadable module — it self-registers when GRUB starts on a system with shim. Listing `shim_lock` in `--modules=` would fail `grub-mkstandalone` with "cannot open shim_lock.mod" (see `scripts/build-grub-standalone.sh:96-100`). |
| Bootloader essentials | `linux`, `chain`, `boot`, `configfile`, `echo`, `normal`, `test`, `true`, `search`, `search_fs_uuid`, `search_label`, `search_fs_file`, `halt`, `reboot`, `ls`, `help` | Standard GRUB2 boot + signed kernel loading + ESP discovery + minimal user-facing controls |
| Display | `gfxterm`, `gfxmenu`, `videoinfo`, `efi_gop`, `font`, `png` | Boot-time display + theme rendering for the 3-entry menu. `vbe` (VESA BIOS Extensions) is BIOS-only and does not exist in the x86_64-EFI module tree — EFI uses `efi_gop` (Graphics Output Protocol) for the same role (see `scripts/build-grub-standalone.sh:107-111`). |
| Script pattern-matching | `regexp` | The menu configuration extracts the `WxH` prefix from `$gfxmode`, which GRUB reports as either `WxH` or `WxHxC` depending on the firmware/driver path; without `regexp` the resolution-specific background lookup fails, because the shipped images are named `WxH` only. Matches the installed-system mechanism in `/etc/grub.d/06_intergenos_multi_background`, which depends on `regexp` through `grub-mkconfig_lib`. |
| Modules the generated installed-system config loads | `efi_uga`, `gettext`, `gzio`, `bli` | Baked into the signed image rather than left as loose files on the ESP. Under Secure Boot the built-in shim_lock verifier refuses any module loaded as a loose ESP file (`prohibited by secure boot policy`, `kern/efi/sb.c`), and each of these names, while missing, printed that refusal on the boot console at every menu display. `efi_uga` is the `00_header` `load_video` fallback (read-only display protocol); `gettext` is `00_header` menu translation (read-only); `gzio` reads a gzip-compressed kernel or initramfs and is required for the fallback and recovery entries to load; `bli` sets the Boot Loader Interface EFI variables that `25_bli` uses — the same spec-defined identification variables the UKI stub sets on the primary path, which is a different thing from the `loadenv`/`savedefault` write-environment-to-disk class excluded below. |
| **Excluded** | `tftp`, `http`, `pxe`, `efinet`, `loopback` (write), `procfs`, `loadenv`, `savedefault`, `password_pbkdf2` | Network + writable-FS + env-write modules NOT built into the signed image; loading these post-shim-lock would require user MOK enrollment |

**Reviewer-runnable verification (post-Phase-1 GRUB build):**

```
objdump -h grubx64.efi | grep mods
objcopy --dump-section .sbat=/dev/stdout grubx64.efi
grub2-script-check --root=. <embedded-grub.cfg>
file grubx64.efi  # expect: PE32+ executable (EFI application) x86-64
```

The build script `scripts/build-grub-standalone.sh` performs the first three checks itself before declaring PASS; reviewers running the script on a native-Linux Docker host with GRUB 2.14 installed will reproduce the same module set + SBAT entries embedded in the produced binary.

---

## 31. If you are using systemd-boot on arm64 or riscv, is the fix for unverified Devicetree Blob loading included?

**N/A — InterGenOS x86_64 only for this submission.** systemd-boot is not used; GRUB2 is the bootloader. arm64 / riscv ports not in scope.

---

## 32. What is the origin and full version number of your bootloader?

(verified against `packages/core/grub/package.yml`)

  GNU GRUB2 version 2.14, sourced from upstream (`https://ftpmirror.gnu.org/gnu/grub/grub-2.14.tar.xz`).

---

## 33. If your shim launches any other components apart from your bootloader, please provide further details?

**No.** shim launches GRUB2 only. No other binaries are launched directly by shim.

---

## 34. If your GRUB2 or systemd-boot launches any other binaries, please provide further details?

**No additional binaries.** GRUB2 launches the InterGenOS-signed Linux kernel only. No additional EFI applications, no additional bootloaders, no firmware updaters launched from GRUB2.

---

## 35. How do the launched components prevent execution of unauthenticated code?

The InterGenOS-signed Linux kernel enforces signed-only kernel-module loading via `CONFIG_MODULE_SIG_FORCE=y` (override fragment). The lockdown LSM enforces additional restrictions on every boot, independently of Secure Boot state, because the kernel is built with `CONFIG_LOCK_DOWN_KERNEL_FORCE_INTEGRITY=y`; see Q17 for the enforcement description.

Userspace execution policy is the responsibility of the running OS image (executable-bit + capabilities + signed-package verification via pkm); this is outside the boot-chain scope but is documented in the project's broader security posture for completeness.

---

## 36. Does your shim load any loaders that support loading unsigned kernels?

**No.** The InterGenOS-signed GRUB2 image is built with module-set restricted to those needed to boot off the install media + verify and load the signed kernel. No loader modules supporting unsigned-kernel loading (e.g., `linux16`-style insecure loaders bypassing signature verification) are included in the signed GRUB2 image.

GRUB2 module list to be confirmed in Q30.

---

## 37. What kernel are you using? Which patches and configuration does it include?

**Kernel:** Linux 6.18.71 (version pin in `packages/core/linux-kernel/package.yml`; sha256 `d11c81147c62c5e79497a5b21c53e157cc76ffca768b677f52d8433664896536`; moved from 6.18.70 on 2026-12-23, from 6.18.60 on 2026-12-22, from 6.18.51 on 2026-11-02, and from 6.18.10 on 2026-09-11).

**Configuration:** generated from `config/kernel/fragments/*.config` via the InterGenOS Forge kernel-config-merge pipeline. Key fragments:

- `00-universal-baseline.config` — convergence config from 5 major distros (Ubuntu, Arch, Fedora, Debian, openSUSE)
- `99-intergenos-overrides.config` — InterGenOS-specific hardening + niche hardware drivers

**Security-relevant config highlights:**

- `CONFIG_SECURITY_LOCKDOWN_LSM=y` (baseline fragment) + `CONFIG_SECURITY_LOCKDOWN_LSM_EARLY=y` (override fragment) — see Q16, Q17
- `CONFIG_MODULE_SIG=y` + `CONFIG_MODULE_SIG_ALL=y` (baseline fragment) + `CONFIG_MODULE_SIG_FORCE=y` (override fragment) — signed-only modules, hard-reject
- `CONFIG_MODULE_SIG_KEY` intentionally unset (override fragment) — ephemeral per-build key, see Q19
- Full `CONFIG_INTEGRITY_*` chain (baseline fragment) — IMA + integrity machine keyring + integrity platform keyring
- `CONFIG_X86_64=y` (override fragment) — 64-bit only, NX-bit hardware enforcement implicit
- `CONFIG_DEBUG_WX=y` — kernel debug-time check rejects W+X mappings (verified at boot, panics on violation)

**Patches:** see Q18.

**Lockdown:** engaged unconditionally, not auto-triggered. `CONFIG_LOCK_DOWN_KERNEL_FORCE_INTEGRITY=y` is set in `99-intergenos-overrides.config` and `CONFIG_LOCK_DOWN_IN_EFI_SECURE_BOOT` is not set — see Q17 for the full enforcement description and audit trail.

---

## 38. What contributions have you made to help us review the applications of other applicants?


**Plan: peer-review at least 2 open shim-review requests before filing this
submission.** Specific selections will be recorded in the tagged submission
history as reviews are completed; we treat the peer-review-contribution gate
as a queue-priority factor and an acknowledgement that the shim-review process
scales by mutual review.

Initial selection criteria for which PRs to review:

- Active PRs from non-major-distro submitters (similar size / project-stage to InterGenOS — small-distro / first-time-submitter PRs benefit most from additional review eyes)
- PRs with technical questions in flight where InterGenOS's research (kernel-lockdown audit, GRUB2 CVE audit, ephemeral-module-signing analysis) is directly applicable
- PRs in the architecture / Dockerfile-reproducibility / SBAT-entry domain (where InterGenOS's own work is similar enough to provide qualified review feedback)

Before this submission is filed, 2 substantive review comments must be
delivered and linked from this answer. One historical contribution is recorded;
the second and both final links remain part of the pre-submission gate.

---

## 39. Add any additional information you think we may need to validate this shim signing application?

### Cross-sign approach

InterGenOS pursues key-cross-signing on a **merit-first** basis. Specifically:

- The two security contacts (Christopher Cork, Ethan Bambock) cross-sign each other's PGP keys before PR-open.
- Additional cross-signature from a recognized Linux community member is planned via either a keysigning event or a remote keysigning session, NOT via formal sponsorship from a major distro vendor (Fedora / Red Hat / Canonical / SUSE).
- Fedora's `shim-maintainers@fedoraproject.org` are engaged as **advisors** (advisory outreach planned 2026-05-02 per `ms_shim_sponsorship_2026-04-18.md` §9 Step 1), not as legal sponsors. We acknowledge they routinely advise new submitters and we treat their input as authoritative on shim-review-process matters.

### Project context worth surfacing

InterGenOS is a single-maintainer-with-secondary-contact open-source distro at the small end of the shim-review submitter size distribution (similar shape to Navix, Pop!_OS first submission, NixOS first submission). The project's core ethos is **"Security ONLY, not Security First"** — the security posture is treated as load-bearing for every architectural decision, and the trade-offs that often appear in similar small-distro submissions (less hardening for ease-of-use, lazier module-signing, etc.) are explicitly rejected.

The novel architectural choice that reviewers will want to dig into is the **ephemeral kernel-module signing key** (Q19). We have documented this preemptively in detail because it is novel relative to the major-distro pattern of long-lived module-signing keys in `~/.kernel/signing_key.pem`.

### Audit gap acknowledgement

The kernel-lockdown gap (Q17) was surfaced during this draft's population pass and resolved ahead of submission — first at master commit `baf84d8`, then by the `CONFIG_LOCK_DOWN_KERNEL_FORCE_INTEGRITY=y` mechanism that supersedes it and ships today. Documented here for transparency.

### References

- Project repo: <https://github.com/InterGenJLU/intergenos>
- Security policy: <https://intergenstudios.com/.well-known/security.txt>
- Key-custody design: `docs/research/installer/signing_key_custody_2026-04-18.md`
- Sponsorship analysis: `docs/research/installer/ms_shim_sponsorship_2026-04-18.md`
- GRUB2 CVE audit: `docs/grub2-cve-audit.md`
- Ephemeral module-signing design: `docs/ephemeral-module-signing.md`

---

## Draft completion checklist (for peer-review)

- [x] All 39 questions present in order
- [x] Directive items 1-7 filled with substantive content
- [x] PGP fingerprints filled in Q6 — master + [S1]-[S4] + [E] + EFI vendor cert SHA all populated post-ceremony 2026-05-05. Q7 (Ethan Phase 1) remains independently pending on secondary maintainer's Phase 1 onboarding.
- [x] Ethan email format decision in Q7 — resolved: shared role address (PGP-signed mail to secondary maintainer's key) per Q7 body
- [x] Kernel-lockdown gap (Q17) RESOLVED — first at master commit `baf84d8` (decision 2026-04-29T18:05:38Z, integrated 18:18Z), then superseded 2026-06-02 by `CONFIG_LOCK_DOWN_KERNEL_FORCE_INTEGRITY=y` in `99-intergenos-overrides.config`, which is the shipped mechanism
- [ ] B2 Dockerfile build artifact + SHA256 + Q22-Q25 + Q14 + Q29 + Q30 (B2 reproducibility lane)
- [x] InterGenJLU/shim-review preparation branch created (2026-05-05; stale artifact, not submission state)
- [ ] Current RSA-4096 artifact set synchronized and committed in the fork
- [ ] Required dated submission tag pushed and linked from an upstream review issue
- [x] Q10, Q12, Q18, Q20, Q32, Q37 specific version pins confirmed against package definitions (completed 2026-04-29)
- [ ] Q38 ≥2 peer-review contributions completed and linked
- [ ] Pre-PR-open final pass: SBAT entry + signed binary hashes + all gated items resolved
