# InterGenOS — Payload Licenses (proprietary fetches via helpers and at runtime)

**Audience:** users running `pkm install <helper>` or launching
InterGen with a model download required; developers maintaining
the helper packages; auditors checking compliance.

**Status:** authoritative reference for the EULAs the user accepts
by using each helper or fetched-at-runtime component. Each entry
documents the canonical URL, the last-checked date, the SPDX
`LicenseRef-` identifier used in `package.yml`, and a non-binding
summary of the user-facing key restrictions.

The summaries below are **not** the operative license terms. The
operative terms are the vendor's published EULA as in force at the
time of acceptance, retrieved through the URL given. If the
vendor's URL has moved or the EULA's substance has changed since
the last-checked date, the user is bound by the current version
the vendor has linked through the canonical URL, **not** by the
summary in this file. The InterGenOS project will refresh this
document on a best-effort basis as helpers are exercised or
upstreams revise their terms.

---

## How acceptance works

Each helper package runs through `sudo pkm install <helper>` and
asks for acceptance in the terminal before it installs anything. It
prints the product and where the vendor's terms are published, then
asks the user to type `I ACCEPT` (exact match, capitals). Any other
answer exits without installing.

Every helper asks before it downloads its payload, the CUDA toolkit
helper included. NVIDIA's EULA text ships inside the runfile, so that
helper names the EULA's published address when it asks, and writes the
text from the verified runfile to disk once the download arrives (see
its entry below).

If the user accepts, the helper writes an acceptance record to
`/var/lib/intergen/legal/<helper>-<version>-accepted.json`
containing the helper's name and version, the payload license
identifier, the time of acceptance (UTC), and the account that
accepted: the user who ran `sudo`, or the effective account marked as
not naming a consenting user. Some helpers add details, such as the
CUDA toolkit helper's pinned artifact and the path of the EULA text.
Re-running the same helper at the same version skips re-prompting; an
upgrade to a new helper version (which may correspond to a vendor EULA
update) re-prompts.

InterGen's model download checks the license the signed model
manifest declares for the model before any network activity.
Apache-2.0, declared for every model the manifest lists today, is
accepted without a prompt; any other license needs a recorded
acceptance, which `intergen setup` asks for, and the download refuses
until it exists.

---

## Index

| LicenseRef | Product | Helper | Last-checked |
|---|---|---|---|
| `LicenseRef-Google-Chrome-ToS` | Google Chrome | `packages/extra/chrome` | 2026-05-18 |
| `LicenseRef-Microsoft-Edge-EULA` | Microsoft Edge | `packages/extra/edge` | 2026-05-18 |
| `LicenseRef-Microsoft-VSCode-Software-License` | Visual Studio Code | `packages/extra/vscode` | 2026-05-18 |
| `LicenseRef-Spotify-ToS` | Spotify Desktop | `packages/extra/spotify` | 2026-05-18 |
| `LicenseRef-Discord-ToS` | Discord | `packages/extra/discord` | 2026-05-18 |
| `LicenseRef-Brave-EULA` | Brave Browser | `packages/extra/brave` | 2026-05-18 |
| `LicenseRef-Anthropic-Commercial-Terms` | Claude Code CLI | `packages/extra/claude-code` | 2026-05-18 |
| `LicenseRef-OpenAI-Terms-of-Use` | ChatGPT desktop app | `packages/extra/chatgpt` | 2026-11-03 |
| `Apache-2.0 AND LicenseRef-OpenAI-Terms-of-Use` | Codex CLI and Codex extension for VS Code | `packages/extra/codex` | 2026-11-03 |
| `LicenseRef-Valve-SSA` | Steam client | `packages/extra/steam` | 2026-11-03 |
| `LicenseRef-Zoom-Terms-of-Service` | Zoom Workplace | `packages/extra/zoom` | 2026-11-03 |
| `LicenseRef-GE-Proton-Mixed` | GE-Proton (compatibility tool for Steam) | `packages/extra/ge-proton` | 2026-11-03 |
| `GPL-3.0-or-later AND FDK-AAC` | ffmpeg with the Fraunhofer FDK AAC codec, built on the user's machine | `packages/extra/ffmpeg-nonfree` | 2026-11-03 |
| `LicenseRef-NVIDIA-CUDA-EULA` | NVIDIA CUDA Toolkit | `packages/compute/cuda-toolkit` | 2026-08-04 |
| `LicenseRef-Tongyi-Qianwen` | Qwen3.5 (LLM model weights) — **superseded, see below** | `packages/ai/intergen` (model fetch) | 2026-07-02 |

---

## LicenseRef-Google-Chrome-ToS

**Vendor:** Google LLC
**Product:** Google Chrome (Linux x86_64)
**Canonical URL:** `https://www.google.com/intl/en/chrome/terms/`
**Distribution endpoint:** `https://dl.google.com/linux/direct/google-chrome-stable_current_x86_64.rpm`

**Key restrictions (non-binding summary):**

- The Chrome binary is licensed for use under Google Chrome
  Terms of Service. Source code (Chromium) is available
  separately under BSD-style licenses; the binary in
  `google-chrome-stable` includes proprietary additions (Widevine
  CDM, Adobe Flash sandbox interop on older versions, Google-
  branding) that are not redistributable as part of the user's
  fork.
- Use is permitted for personal and commercial purposes by the
  installing user; redistribution of the binary by the user is
  not permitted.
- Google's privacy policies apply to use of Chrome.
- Auto-update behavior fetches from Google's servers; InterGenOS
  does not gate or proxy these.

**Reference:** Google's Chrome ToS at the canonical URL above is
the controlling text.

---

## LicenseRef-Microsoft-Edge-EULA

**Vendor:** Microsoft Corporation
**Product:** Microsoft Edge for Linux
**Canonical URL:** `https://www.microsoft.com/en-us/legal/terms-of-use`
(general); product-specific EULA accessed within the application

**Distribution endpoint:** `https://packages.microsoft.com/repos/edge/`

**Key restrictions (non-binding summary):**

- The Edge binary is licensed for personal or business use by
  the installing user under Microsoft's standard end-user
  license terms.
- Redistribution of the binary is restricted to Microsoft-
  authorized channels.
- Edge fetches from Microsoft servers for updates; InterGenOS
  does not gate.
- Microsoft's privacy and telemetry behavior applies; refer to
  Edge's first-run settings.

---

## LicenseRef-Microsoft-VSCode-Software-License

**Vendor:** Microsoft Corporation
**Product:** Visual Studio Code (the "VS Code" Microsoft-branded
build; distinct from the open-source Code-OSS upstream)
**Canonical URL:** `https://code.visualstudio.com/license`

**Distribution endpoint:** `https://code.visualstudio.com/sha/download?build=stable&os=linux-x64`

**Key restrictions (non-binding summary):**

- The Microsoft-branded VS Code binary is licensed under the
  **VS Code Software License**, not under the MIT license that
  governs the open-source Code-OSS upstream. These are
  distinguishable products:
  - Code-OSS is MIT-licensed and freely buildable from the
    upstream source; it draws extensions from the Open VSX
    Registry rather than Microsoft's Marketplace.
  - `packages/extra/vscode` fetches the Microsoft-
    branded VS Code, which adds proprietary components and a
    different license.
- The Microsoft binary may include telemetry; users can disable
  it in settings.
- Marketplace access (extensions) requires acceptance of
  Microsoft Marketplace terms separately.

**Note:** The helper exists for users who specifically need
Marketplace extensions, which Microsoft restricts to the branded
build. The MIT-licensed Code-OSS build covers the same editing
experience for everyone else, sourcing extensions from Open VSX.

---

## LicenseRef-Spotify-ToS

**Vendor:** Spotify Technology S.A.
**Product:** Spotify Desktop Client (Linux)
**Canonical URL:** `https://www.spotify.com/legal/end-user-agreement/`

**Distribution endpoint:** `http://repository.spotify.com/pool/non-free/s/spotify-client/`

**Key restrictions (non-binding summary):**

- A Spotify account (free or paid) is required to use the
  client; the binary is not useful without account terms
  accepted.
- The Spotify EULA includes restrictions on reverse
  engineering, redistribution, and use in commercial
  background-music settings without separate licensing.
- Spotify's privacy and data-collection policies apply.

---

## LicenseRef-Discord-ToS

**Vendor:** Discord Inc.
**Product:** Discord Desktop (Linux)
**Canonical URL:** `https://discord.com/terms`

**Distribution endpoint:** `https://discord.com/api/download?platform=linux&format=tar.gz`

**Key restrictions (non-binding summary):**

- A Discord account is required; account terms apply.
- Discord's EULA includes standard restrictions (no reverse
  engineering, no redistribution).
- Discord's privacy policies apply; the client is
  network-attached and exchanges voice/text/screen data with
  Discord's servers.

---

## LicenseRef-Brave-EULA

**Vendor:** Brave Software, Inc.
**Product:** Brave Browser (Linux x86_64)
**Canonical URL:** `https://brave.com/terms-of-use/`

**Distribution endpoint:** `https://brave-browser-apt-release.s3.brave.com/`

**Key restrictions (non-binding summary):**

- Brave is open source (MPL-2.0) at the source level, but the
  binary distribution from brave.com includes proprietary
  additions (Brave Rewards, Brave Wallet integrations) governed
  by additional terms.
- Use of Brave Rewards or Brave Wallet requires separate terms
  acceptance within the app.
- Brave's privacy posture is favorable relative to other Chromium
  forks, but is not zero (some opt-out telemetry).

---

## LicenseRef-Anthropic-Commercial-Terms

**Vendor:** Anthropic PBC
**Product:** Claude Code (CLI tool — the Anthropic-distributed
binary, not source available)
**Canonical URL:** `https://www.anthropic.com/legal/commercial-terms`

**Distribution endpoint:** `https://github.com/anthropics/claude-code/releases/`

**Key restrictions (non-binding summary):**

- Claude Code is licensed under Anthropic's Commercial Terms
  for use with an Anthropic API key.
- The user must have a paid Anthropic API account or operate
  under Anthropic's free-tier limits (subject to change).
- Use is for the licensed user; redistribution is not permitted.
- Anthropic's data-handling for API requests is governed by their
  Usage Policies and Privacy Policy, accessed through the
  canonical URL.

---

## LicenseRef-OpenAI-Terms-of-Use

**Vendor:** OpenAI OpCo, LLC
**Product:** ChatGPT desktop app for Linux (ChatGPT, Work and Codex in
one application; OpenAI's `chatgpt` package, installed under
`/opt/chatgpt`)
**Canonical URL:** `https://openai.com/policies/terms-of-use/`

**Distribution endpoint:** `https://persistent.oaistatic.com/codex-app-prod/linux/deb/` —
OpenAI's Linux package repository, distribution `stable`. The helper
verifies the repository's signed `InRelease` against the pinned key
"Codex Linux Repository" (fingerprint
`3BFA 0E4A E8B8 CC16 A2D9 BA68 4A3B 4A56 6C46 60E4`), then the
`Packages` file against `InRelease` and the `.deb` against `Packages`.

**Read from:** the canonical URL answers clients that are not browsers
with an HTTP 403 challenge, so on 2026-11-03 the Terms were read from
the Internet Archive's capture of the page taken 2026-11-02 20:57 UTC
(`https://web.archive.org/web/20261102205725id_/https://openai.com/policies/terms-of-use/`,
sha256 `1ac904f86d5c03eb3d70030adf1d14fc49ce0ef086d197fcb61148dc2fb23558`).
The version read is marked "Effective: January 1, 2026".

**Key restrictions (non-binding summary):**

- The Terms are an agreement with OpenAI OpCo, LLC covering OpenAI's
  services for individuals and their software applications, and they
  include OpenAI's Service Terms.
- Minimum age 13, or the minimum age in the user's country; a user
  under 18 needs a parent's or legal guardian's permission.
- No reverse engineering, decompiling or discovering the source code
  or underlying components of the services, except where the law
  prohibits that restriction.
- The user keeps ownership of their input and owns the output. OpenAI
  may use content to provide, maintain, develop and improve its
  services; the Terms give an opt-out from the use of the user's
  content to train OpenAI's models.
- OpenAI's software may update itself automatically.
- Disputes go to binding individual arbitration with a class-action
  waiver; the user may opt out of arbitration within 30 days of
  creating the account.
- OpenAI's Privacy Policy, linked from the Terms, explains how it
  collects and uses personal information; it is not part of the Terms.

---

## Apache-2.0 AND LicenseRef-OpenAI-Terms-of-Use

**Vendor:** OpenAI
**Product:** Codex — the command-line tool (npm package
`@openai/codex`, pinned 0.159.2, with its platform package
`@openai/codex-linux-x64`) and the Codex extension for VS Code and
Code-OSS (gallery extension `openai.chatgpt`, pinned 26.5917.62051,
platform `linux-x64`)
**Canonical URL:** `https://openai.com/policies/terms-of-use/` for the
extension and the Codex service; the command-line tool is Apache-2.0.

**Distribution endpoints:** `https://registry.npmjs.org/@openai/codex`
(npm checks the registry signature of the pinned version on install)
and `https://openai.gallery.vsassets.io/` (the extension's platform
asset, refused unless its sha256 matches the pin in
`packages/extra/codex/build.sh`).

**Read from (2026-11-03):**

- The pinned npm package itself,
  `https://registry.npmjs.org/@openai/codex/-/codex-0.159.2.tgz`
  (sha256 `cf1e5d7b6e317a4a1d36dbff2ebd9b3cf048ac98d06fcb6682c57248e023cad2`;
  its sha1 `2ebb1aa655e94cf870dc59905a067e797d7fb627` is the
  `dist.shasum` the recipe pins). Its `package.json` declares
  `"license": "Apache-2.0"`; the package carries no separate license
  file. The platform package's registry record,
  `https://registry.npmjs.org/@openai/codex/0.159.2-linux-x64`
  (sha256 `ab1c8cbf4343c7c06fce0601296263bb977690bf16324b691a9c27703c0107c2`),
  declares Apache-2.0 as well.
- The extension's own license file for the pinned version, the
  gallery's `Microsoft.VisualStudio.Services.Content.License` asset
  (sha256 `ddd13d7256e03b29bb3f879f07266ba4d6572c161ccddf7a8a2f82e47b24b2b4`),
  which reads in full: "See https://openai.com/policies/row-terms-of-use."
  The Internet Archive's capture of that page taken 2026-10-26
  21:09 UTC
  (`https://web.archive.org/web/20261026210913id_/https://openai.com/policies/row-terms-of-use/`)
  carries the same text as the Terms of Use summarized under
  `LicenseRef-OpenAI-Terms-of-Use` above.

**Key restrictions (non-binding summary):**

- The command-line tool is open source under Apache-2.0: use,
  modification and redistribution are permitted on that license's
  conditions.
- The extension and the Codex service are used under OpenAI's Terms of
  Use; the summary under `LicenseRef-OpenAI-Terms-of-Use` applies to
  them.

---

## LicenseRef-Valve-SSA

**Vendor:** Valve Corporation
**Product:** Steam client for Linux (Valve's `steam-launcher` package,
amd64)
**Canonical URL:** `https://store.steampowered.com/subscriber_agreement/`

**Distribution endpoint:** `https://repo.steampowered.com/steam/` —
Valve's signed package repository, distribution `stable`, component
`steam`. The helper verifies the signed `InRelease` against Valve's
pinned key (fingerprint
`BA18 16EF 8E75 005F CF5E 27A1 F24A EA9F B054 98B7`), then the
`Packages` file and the `.deb`.

**Read from:** the canonical URL as served on 2026-11-03
(sha256 `8f1195a3b7995770ddbb4bd65a95b931a6aa8418f957f552082eba9ffdd5fc2d`).
The Agreement states that it was last updated on September 10, 2026.

**Key restrictions (non-binding summary):**

- A Steam account is required. The Agreement takes effect when the
  user accepts it, and no one under 13 may become a subscriber.
- Valve grants a non-exclusive license to use the Steam client and the
  content obtained through it for personal, non-commercial use.
- Copying, distributing, reverse engineering, decompiling,
  disassembling or modifying the client or the content needs Valve's
  prior written consent, except where the Agreement or the law permits
  it.
- The user consents to automatic updates of the client and the content.
- The account is personal and cannot be transferred. Washington law
  governs, and Valve notifies amendments by e-mail at least 30 days
  before they take effect.

---

## LicenseRef-Zoom-Terms-of-Service

**Vendor:** Zoom Communications, Inc.
**Product:** Zoom Workplace for Linux (`zoom_amd64.deb`)
**Canonical URL:** `https://explore.zoom.us/en/terms/` — the URL the
helper shows; it now redirects to `https://www.zoom.com/en/trust/terms/`.

**Distribution endpoint:** `https://cdn.zoom.us/prod/7.1.0.3715/zoom_amd64.deb`.
Zoom retired its Linux package repository, so the helper pins the exact
version and the file's
sha256 (`95ba9b55badc3af45ea562d45a7bf4d67a494fb6b319dece1377e9fad3aafaf1`)
and also verifies the package's embedded signature against Zoom's
pinned key (fingerprint
`84C3 65D6 CC9A 4886 CA92 6BCC 4F21 9739 9706 AC24`).

**Read from:** the page as served on 2026-11-03 after the redirect
(sha256 `d02e85369646673a60ee657799c263ca70d3e016767c3e0b4837062ecb14982d`),
marked "Effective Date: August 11, 2023".

**Key restrictions (non-binding summary):**

- The software is licensed, not sold: Zoom grants a limited,
  revocable, non-exclusive, non-transferable license to use it with the
  services.
- Modifying, decompiling, disassembling or reverse engineering the
  services or the software is prohibited.
- An account, its host rights and its login credentials may not be
  shared with another person.
- Zoom is not intended for people under 16, except through a school
  subscriber.
- Telemetry, product-usage and diagnostic data that Zoom collects from
  the software are "Service Generated Data", which the Terms say Zoom
  owns (section 10.5).
- Disputes go to arbitration with a class-action waiver (section 27).

---

## LicenseRef-GE-Proton-Mixed

**Vendor:** the GE-Proton project (GloriousEggroll), built on Valve's
Proton
**Product:** GE-Proton, a compatibility tool that runs Windows games
in Steam (release `GE-Proton11-1`, installed under
`/opt/igos/compat-tools/`)
**Canonical URL:** `https://github.com/GloriousEggroll/proton-ge-custom/blob/GE-Proton11-1/LICENSE`

**Distribution endpoint:** `https://github.com/GloriousEggroll/proton-ge-custom/releases/download/GE-Proton11-1/GE-Proton11-1.tar.gz`.
The project publishes no signatures, so the helper pins the release tag
and the archive's sha512 in `packages/extra/ge-proton/build.sh` and
refuses an archive that does not match.

**Read from (2026-11-03):** the project's `LICENSE` and
`LICENSE.proton` at the tag `GE-Proton11-1`
(`https://raw.githubusercontent.com/GloriousEggroll/proton-ge-custom/GE-Proton11-1/LICENSE`,
sha256 `216d230e098800b1e8f8814f20d4057f4a7a0b484a9132809f2c9a1eb921cac7`;
`https://raw.githubusercontent.com/GloriousEggroll/proton-ge-custom/GE-Proton11-1/LICENSE.proton`,
sha256 `eb61fb9ebaf41402d2d1a21fde9eae0c87e164daa20e388eac7c1a8099401a7a`).

**Key restrictions (non-binding summary):**

- `LICENSE` states that redistribution and use of Proton are governed
  by a variety of licenses: `LICENSE.proton` covers the top-level
  contents of the Proton project, and every bundled component carries
  its own license in a `LICENSE` or `COPYING` file in its directory
  (the helper's prompt names Wine under the LGPL and DXVK under the
  zlib license).
- `LICENSE.proton` is the BSD 3-clause license, copyright Valve
  Corporation: redistribution in source and binary form is permitted
  provided the copyright notice, the conditions and the disclaimer are
  kept, and Valve's name is not used to promote derived products
  without permission.
- `LicenseRef-GE-Proton-Mixed` is this project's name for that
  combination; it is not a single license.

---

## FDK-AAC

**Licensor:** Fraunhofer-Gesellschaft zur Förderung der angewandten
Forschung e.V.
**Product:** ffmpeg rebuilt on the user's machine with
`--enable-nonfree --enable-libfdk-aac` by the `ffmpeg-nonfree` helper
and installed under `/opt/ffmpeg-nonfree/`, linking the Fraunhofer FDK
AAC codec library (`packages/desktop/fdk-aac` 2.0.3, license
`FDK-AAC`). The helper's payload expression is
`GPL-3.0-or-later AND FDK-AAC`; the helper's recipe refers to this
entry as `LicenseRef-FDK-AAC` (`FDK-AAC` is the SPDX identifier).
**Canonical URL:** `https://github.com/mstorsjo/fdk-aac/blob/master/NOTICE`
(the reference the helper's prompt gives)

**Distribution endpoint:** `https://ffmpeg.org/releases/ffmpeg-8.0.1.tar.xz`,
checked against the sha256 pinned in
`packages/extra/ffmpeg-nonfree/build.sh`; the codec library comes from
the InterGenOS `fdk-aac` package.

**Read from:** the library's license as installed by `fdk-aac` 2.0.3-1,
`/usr/share/licenses/fdk-aac/NOTICE`
(sha256 `95ec80da40b4af12ad4c4f3158c9cfb80f2479f3246e4260cb600827cc8c7836`),
"Software License for The Fraunhofer FDK AAC Codec Library for
Android".

**Key restrictions (non-binding summary):**

- Section 2 permits redistribution and use in source and binary form
  without copyright license fees, provided the complete license text is
  kept, the complete source code and any modifications are made
  available free of charge to recipients of binaries, no license fees
  are charged, and modified versions say that they are modified.
- Section 3 grants no patent license: the codec may be used only for
  purposes authorized by the appropriate patent licenses, which section
  1 says may be obtained through Via Licensing or from the patent
  owners.
- The helper builds this ffmpeg for the user's own use; its prompt
  states that an ffmpeg built in the nonfree mode is not
  redistributable and gives `https://www.ffmpeg.org/legal.html` as the
  reference.

---

## LicenseRef-NVIDIA-CUDA-EULA

**Vendor:** NVIDIA Corporation
**Product:** NVIDIA CUDA Toolkit (Linux x86_64 runfile installer)
**Canonical URL:** `https://docs.nvidia.com/cuda/eula/index.html`

**Distribution endpoint:** `https://developer.download.nvidia.com/compute/cuda/13.3.1/local_installers/` — the versioned path the helper downloads from. The unversioned parent directory is not browsable; NVIDIA's index of released versions is at `https://developer.nvidia.com/cuda-toolkit-archive`.

**Pinned version:** 13.3.1 (`cuda_13.3.1_610.43.02_linux.run`).
SHA256 `9f98ec1f6c950401041d3f1308e221f0d5db8771a8e10569001b64caaee31a92`,
recorded in `packages/compute/cuda-toolkit/helper/igos-install-cuda-toolkit`.
The helper verifies this checksum before unpacking anything and refuses the
install on a mismatch.

**Where the license text comes from.** Not from a URL we hope stays
alive: the agreement ships inside the runfile as `EULA.txt`, and the
helper writes that exact file to
`/var/lib/intergen/legal/cuda-toolkit-<version>-EULA.txt` and to
`/opt/cuda/EULA.txt`. The text a user agreed to is on their own disk.

**Key restrictions (non-binding summary; read against the 13.3.1
`EULA.txt` shipped in the pinned runfile):**

- §2.1 licenses the toolkit for developing applications **for use on
  systems with NVIDIA GPUs**.
- §2.2 limits redistribution to the components listed in Attachment A.
  Attachment A is a list of **runtime libraries** — on Linux
  `libcudart.so`, `libcublas.so`, `libcublasLt.so`, `libcufft.so`,
  `libcusparse.so` and their static twins, among others — and permits
  distributing them **"with applications developed by you"**.
- **`nvcc`, the CUDA compiler, is not in Attachment A.** It is not
  redistributable. This is why InterGenOS does not carry the toolkit on
  its mirror and fetches it on the user's machine instead.
- §2.3 permits redistribution of the Linux-only portions only if the
  object code files are unmodified apart from decompression.
- §1.5 forbids using the toolkit in a way that would subject it to an
  open source license — including any license requiring it to be
  distributable at no charge.
- §1.6 states the toolkit is not certified for safety-critical systems
  (avionics, medical, automotive, life support).

**What InterGenOS relies on.** Nothing in Attachment A. InterGenOS
publishes no NVIDIA binaries at all, not even the ones Attachment A
would permit: `packages/compute/llama-cpp-cuda` contains only its own
compiled output from MIT-licensed llama.cpp source, and resolves
`libcudart`, `libcublas` and `libcublasLt` dynamically at run time from
the `/opt/cuda` install this helper creates. The CUDA driver library
`libcuda.so.1` comes from the `nvidia` driver package, not from here.
Declining to exercise a redistribution right we arguably have is
deliberate: it keeps the mirror free of vendor binaries and keeps the
question of what we may republish from ever arising.

---

## LicenseRef-Tongyi-Qianwen — SUPERSEDED

> **This identifier is no longer the declared license for the Qwen3.5
> weights InterGenOS fetches.** Decided 2026-07-02: the signed model
> manifest (`intergen/data/models-manifest.json`, verified against the
> release master key) declares **`Apache-2.0`** for every Qwen3.5 entry —
> the 2B, the 9B, and the 35B-A3B. That signed field is the sole authority
> the runtime consults: `intergen/model_manager.py` reads the acceptance
> gate from it and treats permissive licenses as auto-accepted, so a Qwen
> model download presents **no first-launch acceptance prompt** and the
> obligations described below — the use-restriction list, the
> monthly-active-user scale gate, and the attribution requirement — are not
> asserted against InterGenOS users by the shipped configuration.
>
> The section is retained rather than deleted because it is the record of
> the prior disposition and of what a differently-licensed weight would
> require. **If the license of a fetched model ever changes, the change is
> made in the signed manifest first**; this document follows it.
> The paragraphs below describe the Tongyi Qianwen License as it was
> summarised at the earlier disposition and are not a statement of the
> terms currently in force for the shipped weights.

**Vendor:** Alibaba Cloud
**Product:** Qwen3.5 model weights (2B / 9B / 35B-A3B
quantizations, in GGUF format)
**Canonical URL:** `https://github.com/QwenLM/Qwen3.5/blob/main/LICENSE`
(or `https://huggingface.co/Qwen/Qwen3.5-*/blob/main/LICENSE`)

**Distribution endpoint:** HuggingFace
`https://huggingface.co/unsloth/Qwen3.5-*-GGUF/resolve/main/`

**Key restrictions (non-binding summary):**

The Tongyi Qianwen License is a **source-available, non-FOSS**
license with the following key provisions:

- **Use case restrictions:** The license imposes a use-restrictions
  list including (but not limited to): military uses, surveillance
  applications, generation of CSAM, generation of content that
  incites violence or discrimination, and other restricted use
  cases enumerated in the license.

- **Scale gate:** Use by services with more than 100 million
  monthly active users requires a separate commercial license
  from Alibaba; InterGenOS is well below this threshold today
  but downstream redistributors and service operators must
  evaluate independently.

- **Attribution requirement:** Derivative products that use the
  model output in user-facing contexts must display **"Powered
  by Qwen"** attribution where the model is the primary inference
  engine. InterGen displays this attribution in the assistant's
  UI per Tongyi Qianwen License § 4.

- **Output ownership:** Per the license, the user owns the
  output of their inference; InterGenOS does not assert any
  rights in user output.

- **Modification:** Modifying the weights for redistribution is
  permitted under license, subject to clearly marking the
  modification and the corresponding obligations.

**InterGenOS handling:**

- The full Tongyi Qianwen License text is bundled to
  `/usr/share/licenses/intergen/MODELS/qwen-3.5-LICENSE` at
  intergen package install.
- The InterGen first-launch acceptance gate displays the
  license summary above + the canonical URL + the user-restrictions
  list, requiring explicit acceptance before the model download
  begins.
- The acceptance record is stored at
  `~/.local/share/intergen/legal/qwen-3.5-accepted.json`
  (per-user, not system-wide, because the model is per-user data).
- The "Powered by Qwen" attribution is rendered on four surfaces,
  all from one helper (`intergen/attribution.py`), so they cannot
  state the obligation differently from one another:
  - `intergen --version` prints it under the version.
  - The web conversation view prints it under the composer. The
    GTK panel is a WebKit window onto that same view, so the panel
    carries it without a second rendering. The server injects it
    on every request for the page, not only an authenticated one.
  - The terminal console (`intergen console`) seeds it into the
    view before it connects.
  - The first-boot greeter shows it on its InterGen page, on both
    the "ready" and the "warming up" cards. The greeter is a GTK
    application rather than part of the intergen package, so it
    obtains the line by running `intergen --version` over a
    process boundary, the same way it obtains the model offer.
- Every one of those surfaces names the Qwen-family model actually
  present and renders NOTHING when none is: a Tier-1 box serves
  InternVL3.5-2B, and the attribution would not be a true
  statement about what powers it there. A surface that cannot
  determine the model renders nothing rather than a guess.
- Decided 2026-08-27: an earlier revision of this entry stated
  that the conversation view and the first-boot greeter rendered
  the attribution while no source file in the tree contained the
  string. The claim was corrected to name only `intergen
  --version`, which had just been given the line, and the
  remaining two surfaces were then implemented, together with the
  terminal console, which this entry had never mentioned and which
  is a third place a person converses with the model.

---

## How this file is maintained

- **On creation of a new helper:** the helper author adds a
  `LicenseRef-<short-name>` entry here, sets `payload_license:` in
  the helper's `package.yml`, and updates the [Index](#index)
  table.
- **When a vendor updates their EULA:** the entry's last-checked
  date is refreshed and the summary is reviewed for material
  changes. If a summary's accuracy is in doubt, the entry is
  updated and the helper's version is bumped so accepted-record
  files become stale and the next install re-prompts.
- **When a vendor changes their distribution endpoint:** the entry
  is updated; this is not a license change.
- **When a vendor goes out of business or is sanctioned:** the
  helper is moved to a deprecated state and the entry is
  preserved here for the record.

---

## Cross-references

- [`docs/governance/license-policy.md`](../governance/license-policy.md) —
  the policy this document operationalizes for helper packages.
- [`SOURCES.md`](../../SOURCES.md) — source-availability commitment;
  payload licenses do not affect InterGenOS-side source
  availability of the helper script itself.
- [`PRIVACY.md`](../../PRIVACY.md) — the privacy posture of
  InterGenOS itself; payload software has its own privacy posture
  per the vendor.
- [`docs/legal/PATENTS.md`](PATENTS.md) — patent posture (independent
  of payload-license question, but related for AAC/codec helpers).

---

## Provenance

This file was authored 2026-05-18 as part of the InterGenOS v1.0
legal-readiness sprint. It implements the documentation surface
required by `docs/governance/license-policy.md` § 6 and closes
the documentation portion of audit findings **P-006** (High:
helper packages mislabel proprietary downstream as GPL-3) and
**P-016** (Security: Qwen weights with no acceptance gate).

The mechanical implementation work — adding the
`payload_license:` field to each helper's `package.yml`, the
acceptance-gate code path in the helper install flow, the model-
acceptance gate in `intergen/model_manager.py`, and the
"Powered by Qwen" UI attribution — was tracked separately as part
of this sprint's package-fix pass. The UI attribution was the one
piece of it that stayed unwritten; it was implemented on
2026-08-27 across the four surfaces listed above.

The entries for the ChatGPT, Codex, Steam, Zoom, GE-Proton and
ffmpeg-nonfree helpers were added on 2026-11-03; each summary was
written from the license file or page its **Read from** line names.

**License of this document.** This `payload-licenses.md` is
licensed **CC0-1.0**.

— InterGenJLU
