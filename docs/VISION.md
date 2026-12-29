# InterGenOS Vision Document

**Created:** March 30, 2026
**Author:** InterGenJLU
**Status:** Draft — living document
**Last Updated:** 2026-07-26

---

## The Dream

A Linux distribution that puts you in control. Not a reskin. Not a derivative. Built from source, understood completely, designed for people who want to know how their machine works — and for people who wish they could.

## How We Make Decisions

Every choice — package, default, API — answers two questions. If it fails either one, it doesn't ship, regardless of how conventional the alternative is.

**1. Does it keep the user in control?**

Users should be able to understand, modify, and control their own machine. That means no opaque components, no hidden complexity, no defaults that exist for the project's convenience instead of the user's. If a feature doesn't serve the person running the OS — or hides how the system actually works — we don't include it.

This applies to UI choices, default packages, telemetry (nothing we ship sends any unless you turn it on), error messages, and how much friction we accept in the installer or package manager.

**2. Does it hold up against capable adversaries?**

The threat landscape now includes AI-assisted attackers who can find and exploit vulnerabilities faster than human maintainers can patch them. That raises the bar for "secure enough": every package source, every dependency, every default has to be defensible against an attacker with that kind of reconnaissance ability.

Concrete consequences:
- Package sources get supply-chain-level scrutiny (see [`docs/operations/pure-python-github-source-pattern.md`](operations/pure-python-github-source-pattern.md) for the PyPI prohibition + the GitHub-direct sourcing pattern that replaces it).
- The boot chain is sealed end-to-end. An attacker editing `grub.cfg` can't switch boot modes — the UKI signature covers kernel + initramfs + cmdline.
- Reproducible builds, signed artifacts, and minimum-surface package recipes are the default rather than the exception.

When either question conflicts with convenience or upstream defaults, the question wins. That's a trade we make on purpose.

## Core Pillars

### 1. Built From Source (LFS 13.0)

Packages compiled from source with deliberate choices. The default install ships the Microsoft-signed shim, vendor firmware and CPU microcode, and the Go toolchain as their vendors build them. Some of its packages also install compiled files that stand ready-made in their makers' source archives: the WebAssembly modules inside Firefox, Thunderbird and Node.js, the Java archives of the DocBook style sheets, and the Windows launchers of Python's pip and setuptools; the default install runs neither of the last two. At build time its Rust compiler is bootstrapped from a binary seed, and its adw-gtk3 theme is compiled with the vendor-built Dart Sass compiler. The opt-in packages add NVIDIA's drivers, Wine's Gecko and Mono, the Dart Sass compiler, Composer, the WebAssembly runtime inside InfluxDB, the WebAssembly modules inside Docker Buildx and Unsloth, the compiled modules of Erlang/OTP, the GPU bitcode libraries inside Triton, and a Java class or two in Nmap and R as their vendors build them, and use binary seeds or NVIDIA's CUDA toolkit at build time for GHC, OpenJDK, Zig and the CUDA-enabled packages; each of these binary inputs is pinned by sha256 in its recipe. Fonts, cursor images and some desktop themes are installed as their makers publish them, and so are the compiled samples that a few packages carry for their own tests and examples. No inherited bloat, no mystery dependencies. The build system is the product — reproducible, documented, tested.

**Base:** Linux From Scratch 13.0-systemd (released March 5, 2026 — first systemd-only LFS release)
**Target triple:** `x86_64-igos-linux-gnu` (carrying forward from the original builds)

**Core toolchain (LFS 13.0):**
- Linux kernel 6.18.71 (the book names 6.18.10; the kernel follows the 6.18 long-term series for its security fixes)
- GCC 15.2.0
- glibc 2.43
- Binutils 2.46.0
- systemd 259.11
- Python 3.14.3
- 75+ packages, ~603 MB total source download

**Why LFS:** Evaluated Gentoo stage1, Buildroot, Yocto, Alpine, Void, CRUX, T2 SDE, and NixOS. LFS remains the only foundation that provides 100% control and understanding with zero inherited baggage — critical since we're building our own build system and package manager. (Full research: [LFS Alternatives Assessment](research/build_systems/lfs_alternatives_2026-03-31.md))

### 2. Custom Build System (igos-build)

**Architecture:** Python orchestrator + YAML package templates + Bash build functions

- **YAML** for declarative metadata (readable, machine-parseable, reorderable)
- **Bash** for imperative build steps (configure/make/install is shell work)
- **Python** for orchestration (dependency graphs, topological sort, build ordering, validation, caching)
- **Build styles** inspired by Void Linux's xbps-src (autotools, cmake, meson, make, custom)
- **Binary cache** — build once, install from cache. Never rebuild GCC unnecessarily.

**Why not pure Bash:** The original build_003 proved bash works for building packages, but it's the wrong tool for orchestration, dependency resolution, and metadata management at scale. The Gentoo model (Python orchestrator + bash templates) is proven. (Full research: [Build System Survey](research/build_systems/survey_2026-03-31.md))

**Template example:**
```yaml
# packages/core/bash/package.yml
name: bash
version: "5.3"
release: 1
description: "The GNU Bourne Again Shell"
license: GPL-3.0-or-later
source:
  - url: https://ftp.gnu.org/gnu/bash/bash-${version}.tar.gz
    sha256: ...
dependencies:
  build: [bison]
  host: [readline, ncurses]
  runtime: [readline, ncurses]
build_style: autotools
configure_flags:
  - --without-bash-malloc
  - --with-curses
  - --enable-readline
```

### 3. Custom Package Manager (`pkm`)

**Philosophy:** Honest about trade-offs. Transparency over automation.

- **Package format:** `.igos.tar.gz` (gzip tarball + `.PKGINFO` metadata)
- **Dependency tracking:** Explicit, declared in templates, topological sort for resolution
- **Binary cache:** Build once, install from cache
- **Recorded operations:** package metadata commits in one database transaction, and before an upgrade pkm states whether a restore point or a cached rollback archive is available
- **Core operations:** install, remove, query, list, verify

**What it does NOT promise:** NP-complete dependency auto-resolution. The build system handles build ordering; the package manager handles installed-system state.

**Research basis:** Surveyed LFS's seven documented approaches, studied successes (CRUX pkgutils, Slackware pkgtools, Alpine apk, Void XBPS, Nix) and failures (RPM→YUM→DNF trajectory, Corel Linux). (Full research: [Package Management History](research/package_management/pm_history_and_approaches_2026-03-31.md))

### 4. Switchable Desktop Environments

Planned: pick your experience at login. Not a dropdown afterthought — a first-class feature with isolated per-DE configurations. No `~/.config` contamination between environments.

**Target DEs (initial):**
- GNOME (Wayland)
- KDE Plasma (Wayland)
- COSMIC (System76's Rust-based DE — Wayland-native)

**Architecture approach:**
- Per-DE config directories (not shared `~/.config`)
- systemd-homed `preferredSessionLauncher` integration
- Polished greeter (greetd + custom frontend) — not a buried dropdown
- `xdg-session-management-v1` protocol for session restore

### 5. Tiered Local AI Assistant

Hardware-detected, and its model runs on your machine: it sends nothing in the background, a web search you ask for, or accept when it is offered, sends its search words and fetches the first result's page, and a question goes to a cloud provider only if you set one up and approve the send. You drive it by typing — the AI helps you learn Linux, it doesn't hide it from you — and it is vision-capable, able to see a screenshot or image you show it.

**Tier selection is decided by discrete-GPU presence and VRAM alone. System RAM is
never an input** — a large model served out of system memory is slow enough to be the
wrong answer regardless of how much of it there is, so the CPU-friendly floor is
structural rather than a fallback. Detection that cannot read a card's VRAM fails
**down** to Tier 1, never up.

| Tier | Hardware | LLM | Capability |
|------|----------|-----|------------|
| 1 | No discrete GPU (integrated graphics included) | InternVL3.5-2B Q4_K_M (~1.3 GB) | Lightweight assistant — answers, simple commands |
| 2 | Discrete GPU with ≥ ~7 GB VRAM | Qwen3.5-9B Q4_K_M (~5.6 GB) | Multi-turn reasoning, file analysis, package management |
| 3 | Discrete GPU with ≥ ~22 GB VRAM | Qwen3.5-35B-A3B MoE Q4_K_M (~22 GB) | Full local-AI capabilities — long-context reasoning, complex orchestration |

A discrete GPU is distinguished from an integrated one by dedicated VRAM; the Tier-2
gate is sized so an 8 GB card qualifies with headroom for the model, its vision
projector and the key/value cache.

**Key design decisions:**
- Installer detects hardware tier automatically
- AI is an optional service — power users can disable it entirely
- CPU inference via llama.cpp is the baseline (66% of machines lack discrete GPUs)
- NPUs are NOT used for LLM inference (CPU outperforms NPU on current hardware)
- Text and image input, no voice — you type to the assistant and can show it a screenshot or image; voice was evaluated and dropped to keep the assistant simple and predictable
- Vision ships on **every** tier — each pinned model carries a paired image projector, itself SHA-256-pinned in the signed model manifest. A model declaring vision whose projector is not pinned is refused rather than served without it

**AI packages (new "ai" tier):**
- llama.cpp — built from source
- InterGen application — D-Bus service with CLI, GNOME Shell extension, hardware detection
- Model management — automatic tier detection, download from Hugging Face or source mirror

### 5b. InterGen Sentinel — Pluggable Security Scanning

InterGen Sentinel supplies local scanning in the assistant's dispatch path. The shipped service uses a rules floor and can attach a separate local model for deeper review.

**Shipped local scanning:**
- `Local-Rules` — the always-on, network-free rules floor
- `Local-Qwen` — a separate local classifier, using InternVL3.5-2B by default. It is attached when the configured model is present and passes pin verification, and runs in its own on-demand server.

**Cloud scanning:** No cloud scanner is connected in the shipped daemon.

**How it runs today:** Sentinel is not a command you invoke — it sits in the dispatch
path. Web search results, files and screenshots entering a conversation are scanned by the local policy, and tool-dispatch
decisions are recorded in an append-only per-user audit log (`intergen tool-log` shows it). The scan
policy is wired into the shipped daemon.

**Planned commands** (designed, not yet implemented):
- `intergen scan` — scan installed packages for known vulnerabilities (default chain)
- `intergen harden` — AI-guided system hardening recommendations (default chain plus any opt-in providers)
- `intergen audit` — full security audit of the running system

**Design rationale:** The assistant doesn't just find vulnerabilities — it explains what they are, why they matter, and how to fix them. Users understand their security posture, not just their system configuration. The scanner interface leaves room for additional providers; the shipped dispatch path uses local scanning.

**Availability:** The rules floor works offline without a downloaded classifier model. If the configured local classifier is unavailable, the rules floor remains active. Configuring cloud credentials does not attach a cloud scanner.

### 6. The AI Teaches, Not Hides

When the AI runs a command, it explains what it's doing. When it configures something, it shows you the config file and what changed. The goal is a user who understands their system better after every interaction — not one who depends on the AI more.

### 7. Custom Installer (Forge)

A polished, modern installation experience that reflects InterGenOS's philosophy of transparency and user control.

- **Hardware detection:** Automatic AI tier detection, GPU identification, RAM/CPU profiling
- **Transparency:** Every installation step is explained — what's happening and why
- **Partitioning:** guided whole-disk layout
- **Post-install:** System validation, first-boot configuration, AI assistant introduction
- **Secure Boot enrollment:** MOK key generation per-machine; signed-chain verification; user is the trust anchor

**Implementation status:** Backend modules complete (disks / packages / config / users / hooks / mok / bootloader / install / integrity / secureboot — over 7,000 lines, over 400 tests). Forge TUI frontend complete (over 1,200 lines). Forge GUI (GTK4 + libadwaita) and the live-ISO infrastructure (custom initramfs, squashfs builder, 3-entry GRUB menu — Try / Install Graphical / Install Text) are authored in-tree, with end-to-end ISO-boot and GUI live-session validation continuing — see milestones below.

---

## What Makes InterGenOS Different

| Feature | InterGenOS | Ubuntu/Mint | Arch | NixOS |
|---------|-----------|-------------|------|-------|
| Built from source | Yes | No | No | Partially |
| Custom build system | Yes (Python+YAML+Bash) | No | No | Nix language |
| AI assistant | Local, tiered | None | None | None |
| Multi-DE (first-class) | Planned | No | DIY | Declarative but complex |
| Config isolation per DE | Planned | No | No | Via Home Manager |
| Runs on 4GB RAM | Yes (Tier 1) | Barely | Yes | Yes |
| User learns the system | By design | Incidental | By necessity | By necessity |
| Custom installer | Yes | Ubiquity | archinstall | nixos-install |

---

## Technical Architecture

### Build System (igos-build)
- Python orchestrator reads YAML package templates
- Dependency graph → topological sort → build order
- Build styles handle common patterns (autotools, cmake, meson)
- Custom build.sh for complex packages (GCC, glibc)
- Binary cache in .igos.tar.gz format
- Two-phase toolchain validation (carried forward from build_003)
- Full logging with timestamps
- Fatal sanity checks halt build on failure

### Package Management (`pkm`)
- `.igos.tar.gz` package format with Slackware-style text manifests + SQLite database
- `pkm install` for proprietary software (Chrome, VS Code, Claude Code, Steam, Discord, Spotify) — transparent download via vendor helpers, tracked in pkm database
- Dependency tracking and reverse-dependency awareness
- File ownership queries (`pkm provides /usr/bin/bash`)
- Package integrity verification (`pkm verify --all`)
- Operation history logging

### Virtualization / Development Environment
- **KVM/QEMU with libvirt** for build and test VMs
- Near-native performance (0-5% overhead vs VirtualBox's higher overhead)
- Kernel-native — no DKMS compatibility issues
- Fully scriptable via virt-install + virsh
- virtiofs for host-guest file sharing
- qcow2 disk format for snapshots at build milestones
- **(Full research: [KVM Decision](research/virtualization/kvm_decision_2026-03-31.md))**

**Recommended VM configuration:**
- 16 or more vCPUs and 32 GB or more RAM allocated to the guest; a full from-source
  build is long and parallelism is what shortens it
- 300GB qcow2 disk with virtio-scsi + IOThreads
- virtiofs for source tarball sharing
- Ubuntu 24.04 as build host inside VM

### Init System
- systemd (required for homed/logind DE integration; LFS 13.0 is systemd-only)

### Display Server
- Wayland only (GNOME 49, KDE 6.8, and COSMIC are all Wayland-only in 2026)

### Boot
- GRUB 2, with the kernel and initramfs sealed into a Unified Kernel Image. The chain is
  Microsoft-signed shim → MOK-signed GRUB → MOK-signed UKI, anchored to a Machine Owner
  Key the installer generates per machine. systemd-boot was evaluated and not adopted.
- Transparent boot — no Plymouth splash. The boot is shown, not hidden: kernel → systemd `[OK]`/`[FAILED]` scroll is a security signal. See docs/users/desktop-experience.md.

---

## Development Environment

- **Build host:** Ubuntu 24.04 on an AMD workstation
- **Virtualization:** KVM/QEMU with libvirt (replaced VirtualBox — kernel-native, better performance)
- **Build/test:** KVM VMs with qcow2 snapshots, reverted between candidate builds
- **Development storage:** a dedicated ext4 volume for the source tree, with a separate
  faster tier for build traces, checkpoints and mirror staging
- **Version control:** Git (github.com/InterGenJLU)

---

## Research Completed (March 2026)

1. **AI-integrated Linux distros** — nobody has shipped a fully local AI assistant in a distro
2. **Minimum viable LLMs** — Qwen3-0.6B through Phi-4-mini, with hard benchmark numbers
3. **Switchable DE architecture** — systemd-homed has the spec, nobody wired it up
4. **Base distro options** — LFS chosen deliberately over derivatives (re-evaluated March 31, 2026 — decision stands)
5. **Distro building toolchains** — Calamares, live-build, Penguins Eggs, GitHub Actions
6. **Consumer hardware 2018-2026** — 8GB RAM is the floor, 16GB growing fast, NPUs irrelevant for LLMs
7. **Build systems beyond Bash** — Surveyed 9 systems (ALFS, Buildroot, Yocto, Gentoo, Void, Nix, CRUX, Arch, Alpine). Chose Python+YAML+Bash hybrid.
8. **Package template formats** — Real-world analysis of template formats across 6 distros. Designed InterGenOS template format.
9. **Package management history** — Studied 7 LFS approaches, 6 successful minimal PMs, multiple failure cases. Designed honest, minimal PM.
10. **Virtualization** — KVM vs VirtualBox vs VMware. KVM selected for performance, kernel compatibility, and scriptability.
11. **LFS version pinning** — Evaluated LFS 12.3 through 13.0. Pinned to 13.0 (March 2026 release).

Full research archives in [docs/research/](research/INDEX.md) (180+ documents across more than 25 topical subdirectories — including post-mortems on the signing ceremony, pkm migration design lessons, code audit deliverables, and shim-review preparation)

---

## Milestones (No Deadlines)

### Foundation

1. ☑ Development environment (KVM setup, build host validation)
2. ☑ Build system core (igos-build — parser, graph, builder, tracker, styles)
3. ☑ First package templates (LFS 13.0 toolchain — 28 packages)
4. ☑ Toolchain build (cross-compilation toolchain in KVM chroot)
5. ☑ Core system build (full LFS 13.0 Chapter 8 — 115 packages)
6. ☑ Package manager implementation (`pkm` — install, remove, query, verify, depends, install-helper)
7. ☑ Single DE working (GNOME 49.4 on Wayland — first boot April 7, 2026)
8. ☑ BLFS package database + meson feature database
9. ☑ 5-distro kernel convergence (Ubuntu, Fedora, Arch, Debian, openSUSE)
10. ☑ 4-LLM code review + 77-issue audit remediation

### Build system maturity (April–May 2026)

11. ☑ Forge installer backend (several thousand lines across its core modules — disks/packages/config/users/hooks/mok/bootloader/install/integrity/secureboot)
12. ☑ Forge installer TUI frontend (over 1,200 lines)
13. ☑ Test harness (over 400 tests covering installer backend, MOK validation, Class 1 signing-chain verification, supersedes parser/db/verifier)
14. ☑ AppArmor LSM (apparmor 3.1.7 + starter profiles, default-on for v1.0)
15. ☑ Supersedes RFC v1 (parser supersedes field, pkm DB columns, atomic supersede transaction, content-hash verifier, Phase 7 unit tests)
16. ☑ Theming canonical (InterGenOS GTK + Shell themes, first-party InterGenOS icon theme default — promoted 2026-07-23 at 1.4 — with Papirus-Dark and Cybernetic Blue included alternates, Bibata-Modern-Classic cursor, dark scheme)
17. ☑ First themed qcow2 image build (May 3, 2026 — kernel 6.18.10, GNOME 49 on Wayland, 478 packages, full theming applied)

### Signing chain + secure boot (May 2026)

18. ☑ Signing-key ceremony (Tails 7.7 air-gap; RSA-4096 master + 4 signing subkeys + encryption sub; LUKS-encrypted master backup; base16 paperkey × 2; revocation cert)
19. ☑ Hardware token chain (Nitrokey 3 NFC × 4; signing subs keytocard'd to all 4; UIF touch-policy enabled; 2-year expiry 2028-05-04)
20. ☑ EFI vendor cert (Nitrokey #1 PIV slot 9c; 2-year cert; rotated AES-256 management key)
21. ☑ Master pubkey published (`keys.openpgp.org` email-verified + `keyserver.ubuntu.com` SKS index; `docs/signing-key.asc` committed)
22. ☑ Forge Secure Boot toolchain (gnu-efi + rpm + efitools + mokutil + sbsigntool built from source; shim-signed carries the Microsoft-signed shim)
23. ☐ Shim-review submission (complete artifact set under the required dated tag, linked from an upstream review issue; replaces the piggyback path)
24. ☐ Microsoft UEFI CA 2023 migration — obtaining an InterGenOS-owned MS-signed shim
    We use Fedora's signed shim, which lets users enroll a MOK and enable Secure Boot
    today. The condition this item used to wait on — shipping an installable image — has
    happened: public release images are downloadable and installed on hardware. What
    remains is the submission itself through the normal shim-review process (#23):
    preparation exists, and no dated submission tag or upstream review issue has been
    filed yet.

### v1.0 application + experience layer

25. ☑ Bare metal validated at scale — multiple installs across current and legacy hardware, back to a ~2012 2nd/3rd-generation Intel Core i5, each deploying the full signed boot chain through the end-to-end ISO-installer path with zero failed systemd units.
26. ☑ Live ISO infrastructure (custom initramfs + squashfs builder + 3-entry GRUB menu: Try / Install Graphical / Install Text) — authored in-tree; end-to-end ISO-boot validation continuing on hardware
27. ☑ Forge GUI frontend (GTK4 + libadwaita; Welcome → Disk → User → Install → Done) — authored in-tree; live-session validation continuing
28. ☑ FLUX-generated branding (theming canonical assets — logo, icon theme, cursor; no Plymouth, per the project's transparent-boot design). The boot menu's polish has since landed as its own package, `packages/desktop/intergenos-grub-theme`: a theme that suppresses the menu border so the brand mark stays visible, twelve resolution-matched backgrounds and a runtime selector that picks one from the mode GRUB negotiates. The login screen takes its appearance from the shell stylesheet in `packages/desktop/intergenos-theme`; no separate greeter-branding package exists in the tree.
29. ☑ Application roadmap Phase 1 — 9 install-helpers shipping (Brave, Chrome, Claude Code, Discord, Edge, Signal, Spotify, VS Code, Zoom). Steam has since landed as well, with the 32-bit and Proton stack it needs (`packages/extra/steam`, `gaming`, `ge-proton`, `wine`, `dxvk`, `gamescope`, `lib32-*`). ChatGPT and Codex have landed as well.
30. ☑ Application roadmap Phase 2 — Firefox 153.9.0esr, Audacity 3.7.7, Transmission 4.1.3, Rhythmbox 3.4.9 + LV2 plugin host stack landed, and LibreOffice, Thunderbird, GIMP and Inkscape have since landed too. VLC is not packaged; `mpv` and `celluloid` are the shipped video players.
31. ☐ Multi-DE with config isolation (KDE Plasma, COSMIC)
32. ☑ AI Tier 1 + Tier 2 integration — `intergen daemon` + console live; hardware-tier detection and `intergen ask` (tool-calling) validated end-to-end on a bare-metal install. The Tier-2 9B ships and auto-selects on capable hardware, and vision — screenshot/image understanding — ships on every tier. All three tiers, and their paired vision projectors, are SHA-256-pinned in the signed model manifest, and the Tier-3 35B has been served on high-end GPU hardware. The Tier-3 NATIVE DISPATCH LANE is what remains unshipped: `SHIPPED_LOGIC_LANES` in `intergen/dispatch_policy.py` holds Tier 2 alone, so a machine serving the 35B decides actions through the code-owned locked path
33. ☑ InterGen Sentinel security scanning (Local-Rules floor; separate Local-Qwen classifier when available; no connected cloud scanner) — scan policy wired into the tool registry, tool-dispatch decisions audited
34. ☑ Public binary mirror — `repo.intergenos.org` is live, serving per-package `.igos.tar.gz` archives whose hashes the signed index covers, a signed `InterGenOS.db` index, and the GPL source-archive tree under `sources/`; `pkm sync` validates the index signature. The ISO download path is live on the same host — the image, its checksum file and the signature over that checksum are published under `iso/` and linked from the project's front page. Remaining: full v1.0 package coverage.

### Release

35. ☑ First public release line (R001)

---

## Development Pipeline (Planned)

### Persistent Build Environment
Snapshot the build VM after a successful build (`virsh snapshot-create-as igos-build build-ready`). Any time a new package needs to be built, start the VM — the full toolchain and all libraries are ready. No 5-hour rebuild for a single package.

### Package Generator
A tool that generates package templates from a name + version: detects build system (autotools/meson/cmake), queries BLFS database for dependencies, downloads source, generates `package.yml` + `build.sh`. Turns "add a new package" from a 20-minute research task into a 30-second command.

### Automated Build Testing
After a successful build, run a scripted test suite inside the booted VM:
- Verify all systemd services start without errors
- Verify GNOME session launches and renders
- Verify gvfs backends load (`/usr/lib/gvfs/`)
- Verify Vulkan (`vulkaninfo`)
- Verify GSettings schemas compiled
- Verify icon/font/pixbuf caches populated
- Verify pkm can query and install packages

### Universal Kernel Config
Kernel configuration derived from convergence analysis of 5 major distributions. The baseline covers more than 9,000 options: drivers by union across Ubuntu, Fedora and openSUSE, policy where at least 4 of the 5 agree. InterGenOS-specific overrides add desktop optimizations (PREEMPT, HZ=1000), IoT support, and hardware-specific drivers (HP laptop SOF audio, RTW88 WiFi, LPSS I2C).

---

## History

- **2015:** InterGenOS build_001 — first LFS attempt (Linux 3.18.2)
- **2016:** build_002, build_003 — refined, 83 packages, fully automated build on multiple machines
- **2016-2025:** Life happened. Project shelved.
- **2026:** Revival. Leveraging a decade of growth and AI development experience to bring Linux closer to everyday users — proving that a from-source distribution can be both deeply educational and genuinely accessible.
