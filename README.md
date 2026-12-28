# InterGenOS

![InterGenOS — Security is not first. It is only.](images/intergenos_hero.png)

**A Linux distribution built from source with a custom package manager, a tiered local AI assistant, and an integrated local security scanner.**

The default install ships the Microsoft-signed shim, vendor firmware and CPU microcode, and the Go toolchain as their vendors build them. Some of its packages also install compiled files that stand ready-made in their makers' source archives: the WebAssembly modules inside Firefox, Thunderbird and Node.js, the Java archives of the DocBook style sheets, and the Windows launchers of Python's pip and setuptools; the default install runs neither of the last two. At build time its Rust compiler is bootstrapped from a binary seed, and its adw-gtk3 theme is compiled with the vendor-built Dart Sass compiler. The opt-in packages add NVIDIA's drivers, Wine's Gecko and Mono, the Dart Sass compiler, Composer, the WebAssembly runtime inside InfluxDB, the WebAssembly modules inside Docker Buildx and Unsloth, the compiled modules of Erlang/OTP, the GPU bitcode libraries inside Triton, and a Java class or two in Nmap and R as their vendors build them, and use binary seeds or NVIDIA's CUDA toolkit at build time for GHC, OpenJDK, Zig and the CUDA-enabled packages. The recipes use SHA-256 pins. InfluxDB checks its separately supplied runtime during the build. Fonts, cursor images and some desktop themes are installed as their makers publish them, and so are the compiled samples that a few packages carry for their own tests and examples.

**[Website](https://intergenos.org)** · **[Updates](https://intergenos.org/news.html)** · **[Documentation](https://wiki.intergenos.org)** · **[InterGen Studios](https://intergenstudios.com)**

> ### 📀 [Download InterGenOS R001.4](https://repo.intergenos.org/iso/intergenos-r001.4.iso)
> x86_64 UEFI live ISO · 9.8 GiB · sha256 `4608b40b9d8854a36489a435776e9bb08e20c7dd03cadf02929632b2cfe5b7d0` — [checksum file](https://repo.intergenos.org/iso/intergenos-r001.4.iso.sha256) and the [signature over it](https://repo.intergenos.org/iso/intergenos-r001.4.iso.sha256.asc)
> **Verify before you write it:** check the signature on the checksum file, then check the image against the checksum — [the steps are here](docs/getting-started.md#2-verifying-the-iso-image).
> Signed on-hardware with the [release key](https://repo.intergenos.org/keys/intergenos-release-key.asc), fingerprint `5597 A3E0 587B 2530 06D0 DD7B 8C50 8261 8208 3050` — the same key signs the image checksum, the release tag and the package mirror index.

InterGenOS puts the user in control of their own machine. Building from source is one rung of its security ladder: we build our own packages, so what is inside them does not rest on another distribution's word. The one binary package we take from another distribution for the installed system is Fedora's shim package, with shim and MokManager. With Secure Boot on, firmware that trusts Microsoft's signature starts shim, and shim checks the installed bootloader against your enrolled key. What comes ready-built from its own makers is listed above. Every design decision serves one purpose: giving people a system they understand, can modify, and can trust.

**InterGen**, the local AI assistant, doesn't just help you use your system — it helps you understand and secure it. After setup it can answer offline on a laptop without discrete graphics or on a GPU workstation. InterGen recommends a model for the graphics hardware it finds. Every tier is multimodal. **InterGen Sentinel** checks text from web results, files and locally transcribed screenshots before it enters a conversation. Its rules scanner is always on. With the default settings, Sentinel also uses a local classifier (`Local-Qwen`) when its model is present and verified. The default model is InternVL3.5-2B.

"Fully offline" means the local model can answer without a network connection after setup. Model downloads use the network, as do web searches and network commands you request and Phone-A-Friend requests you approve. A search also tries to fetch the first result's page.

![InterGenOS desktop — GNOME 49.4 on Wayland](images/screenshots/gnome-desktop.png)

## Screenshots

GNOME 49.4 on Wayland with the InterGenOS shell theme.

| | |
|---|---|
| ![Applications menu](images/screenshots/applications-menu.png) | ![Application overview](images/screenshots/application-overview.png) |
| ![Quick Settings](images/screenshots/quick_settings.png) | ![Calendar](images/screenshots/calendar.png) |

![Settings — Appearance](images/screenshots/appearance-wallpapers.png)

Desktop ships with the **first-party InterGenOS icon theme** as default (it inherits Adwaita and hicolor for full application coverage). **Papirus-Dark** and the **Cybernetic Blue** icon theme by [SethStormR](https://github.com/SethStormR/Cybernetic) ship as featured alternates, switchable in the first-boot Welcomer or later with GNOME Tweaks. Typography is **Inter** for the interface — shipped as the variable family `Inter Variable`, which is the family name the desktop defaults request — paired with **JetBrains Mono** on terminal and code surfaces, over a system-wide prefer-dark colour scheme.

## Security-Only Alignment

**InterGenOS is built for a world where AI-assisted vulnerability discovery is a foregone conclusion, not a theoretical threat.** Recent frontier-AI evaluations have demonstrated working-exploit yields two orders of magnitude above the previous generation, with broad benchmark coverage across major operating systems and browsers — and that capability will proliferate. We build this distribution assuming adversaries have superhuman vulnerability discovery and make every design decision with that in mind. Release images carry signed boot files. We strongly recommend enabling Secure Boot on the installed system and enrolling your machine's key. Every package choice is a security choice. Nothing that hides how the system works gets shipped.

Security is not first. It is **only**.

**The Forge Secure Boot chain** — with Secure Boot on, the firmware checks shim. The installer generates a Machine Owner Key per machine to sign GRUB and the Unified Kernel Image.

```mermaid
flowchart TD
    FW["UEFI firmware<br/>(Secure Boot on)"] --> E1["&nbsp;trusts MS UEFI CA&nbsp;"] --> SHIM["shim<br/>Microsoft-signed"]
    SHIM --> E2["&nbsp;verifies SBAT + signature&nbsp;"] --> GRUB["GRUB<br/>MOK-signed"]
    GRUB --> E3["&nbsp;verifies&nbsp;"] --> UKI["Unified Kernel Image<br/>MOK-signed"]
    UKI --> KRN["kernel<br/>lockdown=integrity<br/>module sig_enforce"]
    MOK(["Your Machine Owner Key<br/>for the installed GRUB and UKI"]) -.-> S1["&nbsp;signs&nbsp;"] -.-> GRUB
    MOK -.-> S2["&nbsp;signs&nbsp;"] -.-> UKI
    classDef lab fill:#4b4b4b,color:#ffffff,stroke:none;
    class E1,E2,E3,S1,S2 lab;
```

## The Prime Directive

*InterGenOS exists to put the user in control of their own machine. Every design decision, every default, every included component must serve this purpose: giving people a system they understand, can modify, and can trust. Any complexity that doesn't serve the user — or that hides how the system works — is not welcome, regardless of how conventional it may be.*

The Prime Directive and the security-only alignment above are complementary: a machine the user cannot trust is a machine they do not control.

## Features

- **Built from source** — Based on LFS 13.0 / BLFS 13.0, every component chosen deliberately
- **Custom package manager** (`pkm`) — Natural-language CLI with SQLite + text manifest hybrid storage
- **System installer** (`forge`) — graphical and text installer powered by pkm, from partition to bootable desktop
- **Custom build system** (`igos-build`) — Python orchestrator with YAML templates, dependency resolution, and full build logging
- **BLFS package database** — 1,000+ packages with 3,900+ dependencies queryable via SQL, plus a meson feature database for auditing build options across packages
- **5-distro kernel convergence** — kernel config derived from Ubuntu, Fedora, Arch, Debian, and openSUSE consensus (9,000+ options: drivers by union across Ubuntu, Fedora and openSUSE, policy where at least 4 of the 5 agree)
- **GNOME desktop** — Wayland-native with dark theme and InterGenOS branding; it starts with a top bar and a dock, and the Welcome app offers two other layouts
- **Transparent boot** — no Plymouth splash. You can watch the kernel hand off to systemd and see service status messages such as `[OK]` and `[FAILED]`. Spotting odd boot output is a real practice for catching compromise or hardware change — we give you that surface rather than hide it behind a logo. See [docs/users/desktop-experience.md](docs/users/desktop-experience.md).
- **Forge Secure Boot chain** — signed shim → MOK-signed GRUB → MOK-signed kernel → `MODULE_SIG_FORCE=y` modules. The installer generates your machine’s key to sign GRUB and the Unified Kernel Image (UKI). See [Secure Boot and MOK on InterGenOS](docs/users/secure-boot-and-mok.md).
- **Test harness** — over 700 tests in `installer/tests/` covering installer backend, MOK validation, install-integrity, and Class 1 signing-chain verification; Phase A scaffold for GRUB `check_signatures=enforce` empirical validation. A further over 7,800 tests across the repo-level suites under `tests/` (preflight, repo-publish, SBOM, upstream-check, download-sources, and more), and over 11,500 for the assistant under `intergen/`.
- **Extra tier** — 190+ packages spanning install-helpers for software its vendors build (Brave, ChatGPT, Chrome, Claude Code, Codex, Discord, Edge, Signal, Spotify, Steam, VS Code, Zoom, and GE-Proton for Windows games) plus open-source applications (Firefox, LibreOffice, Audacity, GIMP, Inkscape, Thunderbird, MPV, Rhythmbox, Transmission), the Rust CLI suite (eza, hyperfine, just, starship, zoxide, and more; ripgrep, bat and fd are among the base CLI utilities), and container runtimes (podman, crun, conmon, netavark). Each of these helpers fetches its vendor's own build through pkm when you install it. Every installation carries Firefox, Thunderbird, Celluloid, MPV and command-line tools such as bottom, dust, eza, lazygit, starship, tealdeer and zoxide; the rest comes with the installer's Extras group or from the mirror.
- **InterGen** — tiered local AI assistant with permission-gated tool calling, D-Bus activation, and a local LLM stack (llama.cpp). Hardware-detected, fully offline, and **multimodal on every tier** — each chat model has a paired vision projector. InterGen refuses the model if the signed manifest lacks the projector's pin.
- **InterGen Sentinel** — Security-scanner layer. `Local-Rules` runs first. With the default settings, `Local-Qwen` can review text locally once its model is present and verified. Audit logging and sandbox enforcement are local plumbing — they apply regardless of which scanner is active.

## Meet InterGen

![Meet InterGen — first-boot assistant setup in the Welcomer](images/screenshots/welcomer-intergen-setup.png)

**Meet InterGen — your onboard AI assistant.** Fully offline, hardware-aware, and built to understand the specific machine it's running on. During interactive setup, InterGen checks the graphics hardware and driver and offers a choice when several models are available. The hardware recommendation uses discrete graphics and video memory. Extra system RAM does not raise it. If setup detects an NVIDIA card without NVIDIA’s driver, it offers the 2B model or lets you install the driver first. What runs also depends on your choice and the models installed.

| Detected hardware | Hardware recommendation |
|---|---|
| No discrete GPU | Tier 1 — a 2-billion-parameter model, the CPU-friendly floor |
| Discrete GPU, 7,168–21,999 MiB VRAM | Tier 2 — a 9-billion-parameter model |
| Discrete GPU, at least 22,000 MiB VRAM | Tier 3 — a 35-billion-parameter mixture-of-experts model |
| Discrete GPU, smaller or unreadable VRAM | Tier 1 — detection fails **down**, never up |

The tier chooses the model; it does not decide whether the graphics card is
used. With the shipped `auto` setting, InterGen separately compares the chosen
model, its vision projector and serving headroom with the detected video
memory. With those figures it requests all layers if the model fits.
Otherwise it estimates how many layers will fit and reports processor-only
use if none fit. An explicit
`llama_server.gpu_layers` setting remains the user's override.

The local model needs no cloud account or API key. Web searches and page
retrieval you request, and Phone-A-Friend requests you approve, use the network
only when you choose those features.

What separates InterGen from a generic local-LLM wrapper is the permission model. Every tool call is classified before dispatch: read-only operations may run automatically, state-changing operations require confirmation, and blocked operations are refused. Confirmed privileged operations cross PolicyKit through a short-lived runner rather than inheriting the assistant daemon's `NoNewPrivileges` setting. The built-in tools declare their safety tiers in the shipped code. InterGen tries to record each tool call separately for review. If the write fails, it logs a warning. The AI is a system component, not a hole in it.

**InterGen Sentinel** checks text from web results, files and screenshots on your machine. `Local-Rules` runs first. A block is final. With the default settings, flagged text and text selected for deep scanning can also go to `Local-Qwen` once InternVL3.5-2B is present and verified.

```mermaid
flowchart TD
    U["You"] --> IG["InterGen<br/>local LLM assistant"]
    IG --> T1["&nbsp;tool call&nbsp;"] --> CHECK{"Permission check"}
    CHECK -->|Allowed| RUN["Run tool"]
    RUN -->|"Web, file or screenshot text"| SEN["InterGen Sentinel<br/>Local-Rules"]
    SEN -->|When needed and available| LQ["Local-Qwen"]
    RUN -.-> LOG["Try to log the outcome"]
    classDef lab fill:#4b4b4b,color:#ffffff,stroke:none;
    class T1 lab;
```

See `intergen(1)` for an overview, `intergen --help` for commands and `/etc/intergen/config.yml` for the default configuration.

## Tools

| Tool | Purpose |
|------|---------|
| `pkm` | Package manager — install, remove, search, verify, depends |
| `forge` | System installer — partition, deploy archives, configure, boot |
| `intergen` | Natural-language CLI to the InterGen AI assistant daemon |
| `igos-build` | Build system — source to archives with dependency resolution |
| `blfs-query` | BLFS database query tool — deps, gaps, chain-cost, versions, meson-flags, meson-audit |
| `populate-meson-db` | Meson feature database populator — parses options from source tarballs |

## Package Tiers

| Tier | Purpose |
|------|---------|
| toolchain | Cross-compilation (LFS Ch. 5-7) — 25+ packages |
| core | Full system: kernel, shell, coreutils, systemd, GCC, SSH — 300+ packages |
| base | CLI tools: htop, rsync, strace, screen — 30+ packages |
| desktop | GNOME on Wayland: GTK, Mesa, GStreamer, GNOME Shell — 450+ packages |
| extra | User applications: Firefox, Google Chrome, VS Code, Claude Code — 190+ packages |
| compute | GPU compute platform: the ROCm stack and its SDKs — 50+ packages |
| ai | Local AI assistant: llama.cpp, InterGen, InterGen Sentinel, and the model-tooling stack — 55+ packages |

Tiers build in that order. A tier's default decides whether its packages ship on
the installation image or are available from the mirror only, and individual
packages override that default either way — so **the tier is the rule, not the
shipped reality.** Of the 1,100+ package definitions, roughly three quarters ship on the image and
the rest are mirror-only, apart from the toolchain tier's build intermediates, which ship nowhere, with a couple of hundred packages overriding their tier
default in one direction or the other. `compute` is
mirror-only in full; the `ai` tier ships `intergen` and `llama-cpp` on the image
and keeps the rest of the model-tooling stack on the mirror.

## Build System

Launch a full build as a transient systemd unit so it survives a disconnected
shell and retains a named control and logging surface:

```bash
UNIT="igos-build-$(/usr/bin/date +%Y%m%d-%H%M%S)"
/usr/bin/sudo /usr/bin/systemd-run \
    --unit="$UNIT" --working-directory=/mnt/intergenos \
    /usr/bin/bash /mnt/intergenos/scripts/build-intergenos.sh \
    --user <username> --checkpoint --debug-verbose
```

See [Running the builder](docs/operations/02-running-the-builder.md#full-build-invocation)
for prerequisites, monitoring, signing pauses, and resume commands.

Phases: `validate → verify-sources → setup → toolchain → chroot-prep → chroot-tools → core → config → core-extra → base → kernel → desktop → extra → compute → ai → bootloader → image → manifest → squashfs → ukis-verity → iso`

```mermaid
flowchart TD
    V["&nbsp;validate&nbsp;"] --> VS["&nbsp;verify-sources<br/>(SHA-256 source gate)&nbsp;"]
    VS --> TC["&nbsp;toolchain&nbsp;"] --> CO["&nbsp;core&nbsp;"] --> BA["&nbsp;base&nbsp;"] --> KE["&nbsp;kernel&nbsp;"]
    KE --> DE["&nbsp;desktop&nbsp;"] --> EX["&nbsp;extra&nbsp;"] --> CM["&nbsp;compute&nbsp;"] --> AI["&nbsp;ai&nbsp;"]
    AI --> BL["&nbsp;bootloader<br/>(stage signed shim and build GRUB)&nbsp;"]
    BL --> IM["&nbsp;image → manifest<br/>(signed archive manifest)&nbsp;"]
    IM --> SQ["&nbsp;squashfs&nbsp;"] --> UV["&nbsp;ukis-verity<br/>(dm-verity roothash → signed UKI)&nbsp;"]
    UV --> ISO["&nbsp;Assemble ISO&nbsp;"]
    ISO -.-> VERIFY["At publication<br/>sign the checksum file"]
```

Resume from any phase with `--start-at`, stop with `--stop-after`. With `--checkpoint`, a restore tarball is saved after the toolchain, core, and desktop phases.

## Quick Start

```bash
# Build the OS on the Ubuntu 24.04 build VM using the canonical
# transient-unit invocation in “Build System” above.

# Query the local database built from the BLFS book with scripts/parse-blfs-book.py
python3 scripts/blfs-query.py info samba
python3 scripts/blfs-query.py deps mesa --recursive
python3 scripts/blfs-query.py chain-cost openldap

# Query the Meson tables after running scripts/populate-meson-db.py on the source archives
python3 scripts/blfs-query.py meson-flags gtk4
python3 scripts/blfs-query.py meson-audit --tier desktop
python3 scripts/blfs-query.py meson-impact shaderc

# Package management (on a running InterGenOS system)
sudo pkm install alsa-utils
sudo pkm install chrome              # Proprietary: fetched from Google, installed via pkm
sudo pkm install vscode              # Proprietary: fetched from Microsoft, installed via pkm
# If VS Code or Code-OSS is installed, each helper also tries to install its editor extension from the gallery.
sudo pkm install claude-code         # Anthropic's Claude Code CLI from npm
sudo pkm install codex               # OpenAI's Codex CLI from npm
sudo pkm install chatgpt             # Proprietary: ChatGPT desktop app with Codex, fetched from OpenAI
sudo pkm remove htop
pkm list installed
pkm search audio
pkm info openssh
pkm provides /usr/bin/bash
sudo pkm verify --all
```

## Try InterGenOS in a Virtual Machine

A virtual machine is the fastest way to evaluate InterGenOS without dedicated hardware. Full Forge installations are verified on **VirtualBox 7.x** and **VMware Workstation Pro**. InterGenOS is **UEFI-only** — enable EFI firmware in the VM settings; there is no legacy BIOS fallback.

| Setting | VirtualBox | VMware Workstation Pro |
|---|---|---|
| Firmware | EFI enabled | EFI enabled |
| Memory | 8 GB | 8 GB |
| Processors | 4 cores | 4 cores |
| Disk | 36 GB or larger | 36 GB or larger |
| Graphics | VMSVGA, 256 MB VRAM, 3D acceleration on | VMware SVGA |
| Network | NAT | NAT |
| Guest integration | none — do not install Guest Additions | `open-vm-tools` (not bundled VMware Tools) |

These resources give a responsive GNOME desktop and usable InterGen latency. InterGenOS will boot with as little as 4 GB and 2 cores, but at that floor the desktop and the local assistant feel noticeably slow and it is not a representative evaluation — allocate the recommended 8 GB and 4 cores. Without a suitable discrete GPU visible to the VM, InterGen recommends the 2-billion-parameter model regardless of how much system RAM you allocate.

- **VirtualBox:** set the resolution in Settings → Displays after first boot (e.g. 1920×1080) on high-DPI hosts. Do not install Guest Additions — the locked-down kernel rejects unsigned out-of-tree modules by design.
- **VMware:** scales correctly out of the box using the in-tree `vmwgfx` driver with EDID support.
- Both hypervisors may log a cosmetic `failed to create vmw_framebuffer: -22` message in the live session; the display works normally.
- Start either VM with Secure Boot off. Forge installs the signed boot files. To use Secure Boot, request key enrollment in Forge and check the final screen. If preparation failed, keep Secure Boot off and follow the recovery instructions there. Otherwise, turn it on in the VM’s firmware at the first restart and press a key within ten seconds on the blue MokManager screen to enroll your key.

**Install:** boot the ISO, choose **Install InterGenOS (Graphical)** from the GRUB menu, and follow Forge screen by screen. Forge waits for you to confirm on the review screen before partitioning the target disk.

![Forge — the graphical installer](images/screenshots/forge-install.png)

Full walkthrough: **[Virtual Machine guide](https://wiki.intergenos.org/install/virtual-machine.html)**.

## Project Structure

```
intergenos/
├── igos-build/          # Build system (Python — parser, graph, builder, tracker)
├── pkm/                 # Package manager (Python — install, remove, query, verify)
├── installer/           # Forge installer (Python — GUI + TUI + backend)
├── intergen/            # InterGen, the local AI assistant (Python — daemon, CLI, panel)
├── packages/            # 1,100+ YAML package templates, many with a build.sh script
│   ├── toolchain/       # LFS Ch. 5-7 cross-toolchain
│   ├── core/            # LFS Ch. 8 + TLS/PAM/SSH + Forge SB primitives
│   ├── base/            # End-user CLI tools
│   ├── desktop/         # GNOME desktop stack
│   ├── extra/           # User-facing applications
│   ├── compute/         # GPU compute platform (ROCm stack + SDKs)
│   └── ai/              # Local AI assistant stack
├── scripts/             # Build orchestrator, chroot scripts, BLFS tools
├── data/                # Curated metadata (meson option-to-dep mappings)
├── config/              # Kernel config, systemd units, gsettings overrides
├── build/               # Tracked patches and selected sources, plus local logs and archives
├── tests/               # Repo-level test suites
└── docs/                # Project documentation, governance, security policy, and research
```

## Status

R001.x is the first public release line; the project is in active development. The current release is always stated at [https://intergenos.org/news.html](https://intergenos.org/news.html). Originally built 2015-2016 (build_001 through build_003 on GitHub). Revived March 2026.

**Now:** 1,100+ package templates across seven tiers (toolchain, core, base, desktop, extra, compute, ai). First successful GNOME 49.4 desktop boot on Wayland achieved April 7, 2026 — kernel 6.18.10 with config converged from 5-distro analysis. The installer (`forge`) handles partition → package installation → signed boot chain → post-install hooks, and `pkm` ships as a system tool (`/usr/bin/pkm`) so package management works out of the box on an installed target.

**Secure Boot validated on bare metal (first hardware, July 2026).** The full signed chain — Microsoft-signed shim → MOK-signed GRUB → MOK-signed Unified Kernel Image → `MODULE_SIG_FORCE=y` modules — runs end-to-end under enforced Secure Boot, with per-machine Machine Owner Key enrollment through MokManager, after earlier end-to-end validation in a virtual machine. From R001.3, new installs encrypt the owner's kernel-signing key. Kernel updates ask for the owner's passphrase and refuse unattended signing, leaving the previous signed image in place. With Secure Boot on and the machine's key enrolled, the signed boot chain is enforced. With Secure Boot off, the kernel still requires signed modules. A fresh install does not turn Secure Boot on for you.

**NVIDIA proprietary driver packaged** from the SHA-256-pinned upstream `.run` (open kernel modules rebuilt per machine, closed userspace repackaged). A hybrid Intel + NVIDIA laptop runs a discrete-GPU-accelerated GNOME Wayland desktop with multi-monitor output and the full EGL external-platform set; the kernel post-install hook chain — rebuild modules → MOK-sign → rebuild UKI → re-sign — is proven on hardware.

**Install-integrity verification.** Release builds seal a GPG-signed archive manifest into the squashfs. Forge checks it offline before partitioning the target disk.

**Clean installs at scale.** Multiple bare-metal installs validated with every package deploying, zero build failures, and zero failed systemd units — across current and legacy hardware, from recent laptops back to a ~2012 2nd/3rd-generation Intel Core i5, each deploying the full signed boot chain through the end-to-end ISO-installer path.

**Local assistant.** InterGen setup downloads the selected model if needed. It recommends the entry tier when it finds no discrete GPU or cannot read the card's video memory. The built-in tools declare their safety tiers in code. InterGen checks permission before dispatch and tries to log each call.

**Mirror and signing.** The public binary mirror is live at `repo.intergenos.org`, serving package archives whose SHA-256 values are covered by a signed `InterGenOS.db` index; the archives are not individually signed. `pkm` checks mirror downloads against the hashes in the signed index. Local archive installs have separate trust settings. The installation image carries its own signed archive manifest. The signing-key ceremony is complete (RSA-4096 master with hardware-token signing subkeys).

**Test harness.** over 700 tests in `installer/tests/` covering installer backend, MOK validation, install-integrity, and Class 1 signing-chain verification, plus over 7,800 tests across the repo-level suites under `tests/` (preflight, repo-publish, SBOM, upstream-check, download-sources, and more) and over 11,500 for the assistant under `intergen/`.

**External reviews:** Full codebase reviewed by four external LLMs (ChatGPT, DeepSeek, Gemini, Grok) across build system, installer, orchestration, and package management. Initial audit findings have all been remediated, and hardening continues as new edge cases surface.

## Upcoming

Items actively in flight or planned post R001.4:

- **Microsoft shim-review submission** — obtaining an InterGenOS-owned MS-signed shim via the `rhboot/shim-review` sponsor track, so Secure Boot works out of the box without the first-boot MOK-enrollment step.
- **OneDrive and Google Drive integration** — built-in cloud-file access for users coming from Windows: connect a Microsoft or Google account through a guided graphical sign-in that is as easy as logging in on a phone, with files syncing to the local desktop — no command line, no config files.
- **Switchable desktop environments** — Forge currently requires GNOME on Wayland. KDE Plasma, XFCE and other Wayland-capable desktops are planned as additional options.
- **Automated CVE advisories** — a pre-build scan now matches NVD, OSV, Debian security tracker and CISA KEV data against every shipped package at its pinned version before each build, and the per-package result is published with each release on the [Updates page](https://intergenos.org/news.html); a continuous advisory pipeline and prioritized package updates remain upcoming.
- **Package-set expansion** — new from-source packages planned for upcoming releases, including Qt6 and the KDE frameworks that underpin the switchable-desktop work above.

## History

- **2015:** build_001 — First LFS attempt
- **2016:** build_002, build_003 — 83 packages, fully automated
- **2016-2025:** Life happened. Project shelved.
- **2026:** Revival. New build system, package manager (pkm), installer (forge), BLFS database, GNOME desktop, a Secure Boot chain with the user's own signing key, and the conviction that a from-source distribution can be both deeply educational and genuinely accessible — and that security-only alignment is not a luxury for the next decade of computing.

## Research

Every major decision is documented. See [docs/research/](docs/research/INDEX.md) — over 180 markdown documents (plus supporting diagrams and data files) across more than 25 subdirectories covering:

- Why LFS over Gentoo, Buildroot, NixOS
- Build system design (9 systems evaluated)
- Package management history and design
- Kernel config convergence analysis (5 distros)
- GNOME desktop dependency chain (about 290 new packages beyond the base in the April study)
- Application roadmap (Flathub/Snap/Arch data-driven)
- Forge Secure Boot design, signing-key custody, MS shim sponsorship research
- FLUX.2 branding pipeline

## Acknowledgments

InterGenOS is built on the foundation of [Linux From Scratch](https://www.linuxfromscratch.org/) (LFS 13.0) and [Beyond Linux From Scratch](https://www.linuxfromscratch.org/blfs/) (BLFS 13.0). The LFS project and its contributors have made from-source Linux building accessible and educational for over two decades. This project would not exist without their work.

All included packages carry their own licenses as tracked in their package templates. See [CREDITS](CREDITS) and the individual package notices for attribution.

## Legal

InterGenOS ships under a layered licensing posture. The summary table
below points you to the operative document for each layer; nothing
here is a substitute for those documents.

| Layer | License | Reference |
|---|---|---|
| Build system, tools, package templates, pkm, Forge, InterGen wrapper, scripts (InterGenOS-authored code) | GPL-3.0-or-later | [LICENSE](LICENSE) |
| Individual upstream packages (over 1,100 build targets and counting) | Upstream's own license (SPDX in each `package.yml`) | [CREDITS](CREDITS), [docs/governance/license-policy.md](docs/governance/license-policy.md) |
| GPL source availability | §6d network access + §6b 3-year written offer | [SOURCES.md](SOURCES.md) |
| Brand assets (name, logo, color palette, shell-theme name) | Common-law trademark; **carved out of GPL-3** | [TRADEMARK.md](TRADEMARK.md) |
| AGPL-licensed packages shipped (ghostscript, mupdf) | AGPL-3.0-or-later, with project posture not exposing as network service | [docs/governance/license-policy.md](docs/governance/license-policy.md) § 3 |
| Patent-encumbered codecs (FDK-AAC, H.264/H.265) | Various; the default ISO ships the FDK-AAC library, which PipeWire and GStreamer's bad plugins link, and an FFmpeg built with H.264 and H.265 but not with FDK-AAC; the opt-in `ffmpeg-nonfree` builds one that has it | [docs/legal/PATENTS.md](docs/legal/PATENTS.md) |
| Install helpers for vendor software (Brave, ChatGPT, Chrome, Claude Code, Codex, Discord, Edge, NVIDIA CUDA Toolkit, Spotify, Steam, VS Code, Zoom) | Product licenses and terms, accepted at install time | [docs/legal/payload-licenses.md](docs/legal/payload-licenses.md) |
| Fetched-at-runtime LLM weights (via InterGen) | As declared per model in the signed model manifest — currently Apache-2.0 for every shipped entry, which the acceptance gate treats as permissive and auto-accepts | [docs/legal/payload-licenses.md](docs/legal/payload-licenses.md) |
| Privacy posture | Local-first, no telemetry; GDPR / CCPA disclosures | [PRIVACY.md](PRIVACY.md) |
| Export-control posture | ECCN 5D002 self-classified, TSU + ENC license exceptions | [EXPORT-NOTICE.md](EXPORT-NOTICE.md) |
| Contributor sign-off | Developer Certificate of Origin 1.1; `Signed-off-by:` trailer required | [DCO.md](DCO.md) |
| Vulnerability disclosure | Responsible-disclosure flow | [SECURITY.md](SECURITY.md) |
| Contributing | Issue + PR workflow | [CONTRIBUTING.md](CONTRIBUTING.md) |
| Project contributor record | Contributors and co-authors | [AUTHORS](AUTHORS) |

If you redistribute InterGenOS, check the source-availability, trademark
and export-control obligations that apply to your distribution. The respective documents explain what that means for you.

## Author

InterGenJLU — [InterGen Studios](https://intergenstudios.com)
