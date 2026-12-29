# InterGenOS — Privacy Notice

**Effective date:** 2026-05-18 (initial publication); revised 2026-12-29

InterGenOS is a **local-first operating system**. What you do on it
stays on it, except in the cases section 5 lists one by one. Each says
what is sent, to whom, and what starts it. This document tells you what
that means in concrete terms, what the named exceptions are, what your
rights are under applicable laws, and how to exercise them.

If you only read one section, read [§3 — In one paragraph](#3-in-one-paragraph).

---

## 1. Why this notice exists

The founding goal of InterGenOS is simple:

> *InterGenOS exists to put the user in control of their own machine.
> Every design decision, every default, every included component must
> serve this purpose: giving people a system they understand, can
> modify, and can trust.*

A user who cannot tell what data the system is processing — and where
that data goes — does not control the machine. So this notice exists
for two reasons:

1. **Transparency.** You are entitled to know what the system does
   with information about and from you, regardless of any legal
   obligation to disclose it.

2. **Compliance.** The General Data Protection Regulation (EU
   2016/679, "GDPR"), the California Consumer Privacy Act (Cal. Civ.
   Code §1798.100 *et seq.*, "CCPA"), the UK Data Protection Act
   2018, and equivalent statutes in other jurisdictions require a
   privacy notice from anyone who processes personal data of
   residents of those jurisdictions — even if the processing is
   entirely local on the user's own machine and even if no data is
   sold or shared.

This notice covers both purposes. Where a section is a legal
disclosure required by a specific statute, that statute is cited
inline.

---

## 2. Who is the controller

The **data controller** for purposes of GDPR Art. 4(7), the
**business** for purposes of CCPA §1798.140(d), and the equivalent
identified party in other jurisdictions is:

```
InterGenJLU
trading as InterGen Studios
contact: privacy@intergenos.org
```

In practice we process your data mainly in two ways: the records our web
server keeps of requests to our websites and mirrors (§5.1), and the
mail you send us (§7). Most of what you do on InterGenOS happens
entirely on your own machine and never reaches us.

---

## 3. In one paragraph

InterGenOS processes information **locally on your machine**. Local
processing includes your interactions with the desktop, your shell
history, your application data, system logs, the **InterGen**
assistant's conversation history, and the **pkm** package manager's
install records. **None of this is sent to the project, to a cloud
service, or to any third party** as part of normal operation. The
named exceptions are: (a) **package downloads** from the InterGenOS
mirror at `repo.intergenos.org`, which reveal your IP and User-Agent
to our mirror like any HTTPS request; (b) **LLM model downloads** from
the InterGenOS model mirror (with the model author's distribution,
HuggingFace, as a fallback), which reveal your IP and User-Agent to
whichever source serves the file; (c) **explicit user-invoked network
actions** (the InterGen assistant's web searches and the network
commands you ask it to run; your web browser and your mail program,
which also ask a few servers for things of their own each time you
start them (§5.7); any package you install that makes network calls),
which behave according to those tools' own network behavior; and
(d) the opt-in **Phone-A-Friend (Frontier/Cloud Escalation)**
feature, which sends conversation content to a cloud AI provider
that you configure, and only after you consent. The **desktop services**
in §5.8 also make requests. These include Location Services, Weather,
updates to extensions you install and Network Discovery. Even with
Location Services off, your computer can look up `api.beacondb.net` at
sign-in and when the network changes.
There is **no telemetry**, no analytics ping, no usage reporting and no
crash reporting transmitted off your machine. The system also makes
mechanical exchanges to join a network, keep the clock right and look
up names (§5.6). These exchanges can include the computer's name,
its network address, the adapter's hardware address, IPv6 multicast
group membership and the name and type of record requested.
What we keep of the requests that reach our own servers, and who can
read it, stands in §5.1.

The rest of this document is the detail behind that paragraph.

---

## 4. What we do not collect or send

To establish the baseline before discussing the narrow exceptions:

- **No telemetry.** There is no daemon, service, timer, or
  scheduled job whose purpose is to report usage, configuration,
  errors, or any other data to InterGenJLU, InterGen Studios, or any
  third party. We did not write one, and where an upstream program
  carries a telemetry feature, it sends nothing as shipped: our builds
  of Firefox and Thunderbird cannot send theirs, because sending is
  switched off in the build, and their crash reporters are compiled out;
  the GitHub CLI's (`gh`) is off by default; and the Go toolchain's
  keeps its counts on your machine unless you run `go telemetry on`.

- **No analytics.** No application installed by default sends
  usage statistics, page-view counts, click-tracking, or
  fingerprinting data to us or to anyone else as part of normal
  operation. (Applications you install later may include such
  facilities; that is between you and those applications.)

- **No accounts.** InterGenOS does not require, and does not
  offer, an "InterGenOS account". You do not sign in to use the
  system, and there is no account you could create.

- **No phone-home version check.** The system does not check for
  updates by contacting an InterGenOS server in the background.
  Updates happen when you run `pkm sync`/`pkm upgrade` (or are
  scheduled by you), at which point the package-mirror exception
  in §5.1 applies. A daily timer (`pkm-check-updates.timer`)
  compares your installed packages with the index you last synced,
  without connecting to anything, so the desktop can tell you when
  updates are waiting.

- **No crash reporting.** Crashes and errors are written to the
  systemd journal on your machine. They are not transmitted off
  your machine by any default component.

- **No advertising IDs.** There is no advertising identifier on
  InterGenOS and no mechanism to track you across sessions or
  installations for advertising purposes.

- **No "improved by your data" model training.** Nothing you do on
  InterGenOS — including your conversations with InterGen — is used
  by InterGenJLU to train, fine-tune, or otherwise improve any model.
  We do not have your conversations. (If you opt in to the
  Phone-A-Friend feature in §5.5 and consent to a send, the cloud
  provider you chose receives that content under its own terms, which
  may differ; that is a choice you make and control.)

- **No data sales.** We do not sell, lease, rent or trade personal data.
  The only personal data we hold is listed in §7.

This baseline applies to the system as InterGenOS ships it. Third-
party software you install later operates under its own privacy
terms, which we do not control.

---

## 5. Named exceptions: when data crosses the network

These are the points where your data crosses the network in the
system as we ship it (§5.1-§5.5), each a deliberate, documented data
flow with a stated purpose, the mechanical exchanges the system
makes on its own (§5.6), what Firefox and Thunderbird ask when you
start them (§5.7) and what the desktop asks for (§5.8).

### 5.1 Package downloads to / from the InterGenOS mirror

**What.** When you run `pkm sync`, pkm fetches the signed package
index, and when you run `pkm install` or `pkm upgrade`, it downloads
the package archives it needs. Each is an HTTPS request to:

```
https://repo.intergenos.org/x86_64/current/InterGenOS.db
https://repo.intergenos.org/x86_64/current/InterGenOS.db.sig
https://repo.intergenos.org/x86_64/current/<package>.igos.tar.gz
```

**Who sees what.** Like any HTTPS request, our mirror server's access
log records — by default — your **IP address**, the **User-Agent**
string pkm sends, the **time** of the request, and the **path**
requested. The User-Agent identifies pkm and its version; it does
not include your hostname, username, or any other system identifier.
TLS prevents the request body and response body from being read by a
network observer in transit between you and the mirror, on the
assumption that the certificate chain holds: an adversary able to
obtain or mis-issue a trusted certificate for `repo.intergenos.org`,
or to add its own certificate authority to your trust store, can
terminate the connection and read both. Package integrity does not
rest on TLS — `pkm` verifies the signed index and each archive's
hash independently, which is why the mirror design treats TLS as
transport-only (see [docs/mirror/design.md](docs/mirror/design.md)).

**Where it goes.** The mirror runs on a virtual private server
operated under InterGenJLU's name; the operator is **KnownHost
Inc.**, the cPanel container is on `origin.intergenstudios.com`,
and the underlying VPS is physically located in the United States.
The server deletes its own access logs: they are archived monthly, and
each archive is deleted after 60 days. We copy each record, with the
address in it, to a computer of our own. Nothing deletes those copies
yet.

**What we do with it, and who can read it.** We keep the records of our
websites in the same way. We use them to run the mirror and the
websites, to find faults and attacks, and to count how much the project
is used. To our copies we add which network and country the address
belongs to, and whether the request looks like a robot's or an attack.
The person who runs this project can read them, and so can the AI models
that help run it. Those models run at Anthropic and OpenAI, so a record
that one of them looks into is sent to that company. KnownHost can reach
what is on the server. Beyond that, the one thing we pass on is the
address of a suspected attack, and only to the party we report it to:
the network it came from, or the authorities. We sell none of the
records. We do not build profiles of users, and we do not try to find
out who downloaded what.

**What we are changing.** An ordinary request will carry a code in place
of the address. The code is made from the address in a way that cannot
be reversed, and it changes every day. Only a request that looks like an
attack will keep its address. We will delete the records of attacks
after 90 days and all others after 13 months, and we will remove the
addresses we now hold on ordinary requests. This is not in place yet.
When it is, this notice will say so.

**Your control.** You can:
- Run `pkm sync` only when you want to (the default does not
  schedule it; you trigger it).
- Use the system without ever running `pkm sync` — InterGenOS
  works fully offline once installed.
- Route pkm through a proxy or Tor (pkm respects standard `HTTPS_PROXY`
  / `http_proxy` environment variables).
- Run your own mirror (the mirror layout is documented in
  [`docs/mirror/design.md`](docs/mirror/design.md)) and point pkm
  at it via `/etc/pkm/repos.conf`.

### 5.2 LLM model downloads (InterGen)

**What.** The InterGen AI assistant is a local-first component
that runs language-model inference on your machine. The models
themselves are not bundled with InterGenOS (model weights are
large and have their own licenses); InterGen downloads them when
you set it up (the Welcomer's set-up card or `intergen setup`),
**and only then**.

**Where from.** InterGen fetches the GGUF model the signed model
manifest lists for your hardware's tier (InternVL3.5-2B, Qwen3.5-9B
or Qwen3.5-35B-A3B), the multimodal projector that model pairs
with, and the nomic-embed-text-v1.5 embedding model, from two
possible sources, tried in order:

1. The **InterGenOS model mirror** at `repo.intergenos.org/models`,
   which is the authoritative source and hosts the exact
   integrity-pinned files we validate. This is the same mirror
   described in §5.1, operated under InterGenJLU's name.
2. **HuggingFace** (`huggingface.co`) as a fallback if the mirror
   is unavailable. HuggingFace is a third-party service operated by
   **Hugging Face, Inc.** (United States); its privacy policy
   applies to data it receives.

Every downloaded file is verified against a SHA-256 pin shipped with
the InterGen package, regardless of which source served it, so a
drifted or substituted file is rejected. When InterGen requests a
model file, your IP address and User-Agent reach whichever source
serves it.

**Who decides this happens.** You do. InterGen does not auto-launch
or auto-download at install or at boot in the default configuration:
the installer asks whether to turn it on, and the answer is no unless
you say yes. Nothing is downloaded until you set InterGen up and
agree. When you run `intergen setup` from the command line, it first
checks whether it can reach the InterGenOS mirror. It looks up the name
and tries to connect. It checks Hugging Face only if the mirror does
not answer. It shows the model and sources and asks before downloading.
For the small model, InternVL3.5-2B, it shows about 1.3 GB. That covers
the model alone. With the vision projector and the embedding model,
the full download is about 2.1 GB. The Welcomer's setup card counts
the model and projector. It starts the check and download only when
you click it. When the Welcomer starts, it sends nothing. It reads which
name server your machine uses and whether it is connected from the
machine's own state. If you decline,
nothing is downloaded, and InterGen still answers basic system
questions without a model.

Model licensing is declared per model in the signed model manifest,
and that signed field is what the acceptance gate reads — never a
guess from the model's name or origin. A model under a restrictive
license requires a separate, explicit acceptance step before it will
download, recorded on disk. **Every model shipped today declares
Apache-2.0**, which the gate treats as permissive and auto-accepts,
so no separate license-acceptance step appears for the current set.
If a future model ships under restrictive terms, that step returns.
See [`docs/governance/license-policy.md`](docs/governance/license-policy.md).

**What we do with it.** When our model mirror serves the file, §5.1
applies: the same record, kept in the same way. When Hugging Face serves
it, we are not in the path. You can verify this by inspecting the
network calls or reading the [InterGen source](intergen/).

**Your control.**
- Decline at the set-up prompt (nothing is downloaded).
- To uninstall InterGen and its on/off switch, run
  `sudo pkm remove intergen-toggle intergen`.
- Pre-stage models offline (copy them onto your machine by any means)
  and tell InterGen to use the pre-staged files through the
  `INTERGEN_MODEL_PATH` / `INTERGEN_EMBED_MODEL_PATH` environment
  variables instead of fetching.

### 5.3 Explicit user-invoked network actions

**What.** When you ask InterGen for something that needs the
network — a web search (`web_search`, which sends your search words to
DuckDuckGo, or to Serper first if you have set a key for it, and then
fetches the first result's page from that page's own site), a network
command such as `ping` or `dig`, or your public address (one name lookup
to Cloudflare's resolver) — or when you browse in your
web browser, send mail from your mail program, or use any package
that itself makes network calls, that action makes network requests
to the relevant third party. **Your action is the trigger.**
If you install Tailscale, its service keeps its own logs on this computer
by default. To send those logs to Tailscale, remove the line
`TS_NO_LOGS_NO_SUPPORT=true` from `/etc/default/tailscaled` and restart
`tailscaled`.

**Disclosure.** A web search runs when you ask for one, or when you
accept one the assistant offers. A network command runs without
asking only when you asked for it directly and nothing from outside
the machine has been read into the conversation; otherwise the
assistant asks you first (see
[`docs/architecture/intergen-provenance-gate-design.md`](docs/architecture/intergen-provenance-gate-design.md)).
Your machine talks to those third parties when you ask it to, not
otherwise.

**What we do with it.** Nothing — InterGenJLU is not in the path
for these requests either. Your network requests to third parties
do not transit through any InterGenJLU service.

### 5.4 First-boot account creation in the GUI installer (Forge)

**What.** When you install InterGenOS from the live ISO using
Forge (the graphical installer), you are prompted for a username
and password. These are stored **on your installed system's local
disk only**. They are never transmitted off the machine.

**No exception.** This is included for clarity only — it is not
actually a network-crossing exception. Install-time account
creation happens entirely on your hardware.

### 5.5 Phone-A-Friend (Frontier/Cloud Escalation)

**What.** InterGen includes an opt-in feature called **Phone-A-Friend
(Frontier/Cloud Escalation)**. When a request is multi-step, sensitive,
or outside what the local model can do well, InterGen can offer to
forward the relevant conversation content to a more capable cloud AI
model that you have configured. If the request goes ahead, that content
is sent to a third-party AI provider.

**Off by default; you choose the provider.** No cloud provider is
configured out of the box, so escalation cannot send anything until you
deliberately set one up. InterGenOS supports several providers you may
choose from — for example Claude (Anthropic), Gemini (Google), Copilot
(Microsoft), ChatGPT (OpenAI), Grok (xAI), and DeepSeek — and you supply
your own credentials for whichever you pick. Those credentials are
stored locally on your machine.

**Who decides each send.** You do. In the default mode, InterGen
**offers** to escalate and waits for your consent before anything
leaves your machine; it shows you what would be sent first. You can
disable the feature entirely (escalation mode `never`), or change the
behavior to suit you. The cloud connection is refused over anything but
an encrypted (TLS) transport, and a security scan of any further
content derived from what you approved stops a send that carries a
secret the scanner recognises.

**Who sees what.** Whatever content you consent to send reaches the
cloud provider you configured, and that provider's privacy policy
governs what it does with the data. **InterGenJLU is not in this path:**
the connection is directly between your machine and your chosen
provider. We do not see, log, or proxy the request.

**Your control.**
- Leave it off (no provider configured — the default).
- Set escalation mode to `never` to suppress every offer.
- Review what would be sent before each send, and decline any of them.
- Choose, change, or remove your provider and credentials at any time.

### 5.6 Mechanical exchanges the system makes on its own

These exchanges carry no content of yours.

- **The network address.** NetworkManager asks for an address using
  DHCP. On our test network the request included the computer's name
  and the adapter's hardware address as a client identifier.
  `nmcli connection modify <connection> ipv4.dhcp-send-hostname no ipv6.dhcp-send-hostname no`
  takes the name out. The kernel also exchanges local addresses and
  announces IPv6 multicast group membership. Disconnect to stop these
  exchanges.
- **Time synchronization.** `systemd-timesyncd` keeps the clock right
  by asking the NTP Pool's public time servers (`0.pool.ntp.org` to
  `3.pool.ntp.org`) at boot and from time to time after that. It is
  on by default; `timedatectl set-ntp false` turns it off, and
  `/etc/systemd/timesyncd.conf` names other servers.
- **Name lookups.** The system can answer locally or from its cache.
  When `systemd-resolved` forwards a question, the name server can see
  your network address, the name and the type of record requested.
  You can change the network's choice of name server on the Welcomer's
  Finding Websites page. If the network names none, `systemd-resolved`
  falls back to its built-in public servers (Cloudflare, Google and
  Quad9).

### 5.7 What Firefox and Thunderbird ask when you start them

**What.** Firefox and Thunderbird contact servers before you open a
page or a mailbox. On December 28, 2026, we recorded the connections
each program made in its first ten minutes on one R001.5 installation.
We used a new profile and no account for each. We clicked no links.
The tables also note requests that come later or depend on your settings.

| Firefox asks | For what | What it is told |
|---|---|---|
| `firefox.settings.services.mozilla.com`, `firefox-settings-attachments.cdn.mozilla.net`, `content-signature-2.cdn.mozilla.net` | Mozilla's lists: revoked certificates, blocked add-ons, known data leaks, trackers | which list |
| `services.addons.mozilla.org` | newer versions of your add-ons | the names of your add-ons, and your language |
| `aus5.mozilla.org` | which video plug-ins are current | Firefox's build, your language, and the versions of your kernel, GTK and PulseAudio; the kernel's version shows that this is InterGenOS |
| `ciscobinary.openh264.org` | the OpenH264 video plug-in, from Cisco | |
| `location.services.mozilla.com` | which country you are in | |
| `detectportal.firefox.com` | whether a sign-in page, such as a hotel's, blocks the network | Firefox version, operating system and preferred languages, sent over unencrypted HTTP |
| `push.services.mozilla.com` | the line for notifications from websites | a random identifier this server gave your Firefox profile |
| `edgedl.me.gvt1.com`, or `www.google.com` if that one fails, both Google's | the plug-in for protected video, only once you turn on "Play DRM-controlled content" in the settings | |

| Thunderbird asks | For what | What it is told |
|---|---|---|
| `live.thunderbird.net`, `start.thunderbird.net` | the start page | Thunderbird's build, and your language |
| `thunderbird-settings.thunderbird.net` | whether the lists Thunderbird uses have changed | Your network address. Thunderbird's code asks for changes using the version it expects (zero if unknown) and, when available, the last version it saw. |
| `services.addons.thunderbird.net` | newer versions of your add-ons | the names of your add-ons, and your language |
| `location.services.mozilla.com` | which country you are in | |
| `notifications.thunderbird.net` | Thunderbird's own messages, not in the first minutes | |

**Who sees what.** Each server you contact sees your network address.
It can also learn the program's name and version and that it runs on
Linux. We saw Thunderbird connect to its settings server before anyone
entered an email address. The request was encrypted, so we could not
read what it sent. None of it reaches us.

**Name lookups.** Before you click, Firefox can ask your name server
about shortcuts and links on its new tab. We saw lookups for
`www.wikipedia.org`, `www.youtube.com`, `www.reddit.com`,
`addons.mozilla.org` and `support.mozilla.org`. Its connection checks
also looked up `example.org`, `ipv4only.arpa` and `cloudflare-dns.com`.
We saw those questions locally. We could not tell which reached the
resolver over the encrypted connection. We saw no new web connection
naming those sites. The resolver also followed aliases including
`mozilla.map.fastly.net`, `reddit.map.fastly.net`, `dyna.wikimedia.org`,
`d156sk07toobyl.cloudfront.net` and `d1aj75xh157otc.cloudfront.net`.
Cloudflare was also the name server we had chosen for this computer.

**What is off.** The crash reporter of both programs is compiled out,
and our builds of them cannot send telemetry. Firefox's studies and the
changes Mozilla can send between two updates, and Thunderbird's data
and error reports, are off and locked.

**Your control.** We read these settings in the Firefox code. We did
not try them in this test.

- In **Settings**, open **Home** and turn off **Shortcuts** to hide
  them on new tabs.
- In `about:config`, set `network.dns.disablePrefetch` to `true`
  to turn off lookups ahead of a click.
- Set `network.connectivity-service.enabled` to `false` to turn off
  the connection checks. For the separate sign-in page check at
  `detectportal.firefox.com`, set `network.captive-portal-service.enabled`
  to `false` too.

To prevent either program from connecting at startup, disconnect before
opening it and stay offline. For later starts in Thunderbird, open
**Settings** → **General** → **Offline Settings**. Clear **Automatically
follow detected online state** and choose **Offline** under **Manual
state when starting up**. Staying offline stops the settings check and
also stops sending and receiving mail. We checked this in the code only.

### 5.8 What the desktop asks for

**Location Services** is off by default. At sign-in and when the network
changes, your computer can look up `api.beacondb.net` even with Location
Services off. A cached answer can stay on your computer. If the question
goes to your name server, it sees the name. This lookup alone does not
contact BeaconDB. If you turn it on and an app asks where you are,
BeaconDB can receive the hardware addresses and signal strengths of
nearby Wi-Fi access points. If you configure the service to use
`reallyfreegeoip.org` for IP lookup instead, that site estimates your
location from your network address. Turn off Location Services in
Settings to stop location requests. The name lookup can still happen.

**Weather.** When you add a place, Weather sends its coordinates to
the Norwegian Meteorological Institute for a forecast. For current
conditions it sends a nearby station code, when available, to the
US National Weather Service. Remove the place in Weather to stop
requests for it.

**Extension updates.** Once you install a GNOME Shell extension
yourself, GNOME Shell checks `extensions.gnome.org` for updates. It
sends the identifiers and versions of the extensions you installed,
its own version and whether you disabled extension version checks.
Remove the extensions you installed to stop these checks.

**Network Discovery.** When you turn on Network Discovery in the
Welcomer, your computer announces its name and addresses to devices
on your local network. Those devices can also see searches for
printers. The setting stays on across restarts and network changes.
Turn it off in the Welcomer before joining a network you don't trust.

---

## 6. Local data on your installed system

InterGenOS as a normal operating system writes a variety of data
to local disk. This data **remains on your machine** unless you
explicitly transfer it. It is your data, controlled by you, on
your storage.

For transparency, the locations are:

| What | Where | Default rotation |
|---|---|---|
| System and service logs | `/var/log/journal/` (systemd journal) | Bounded by `SystemMaxUse` in `journald.conf` |
| Shell history | `~/.bash_history` (per user) | Bounded by `HISTSIZE` / `HISTFILESIZE` |
| Application data | `~/.config/`, `~/.local/share/`, `~/.cache/` (per user) | Per application |
| InterGen conversation history | `~/.local/share/intergen/sessions/` (per user, one JSON file per session) | Kept until you delete it; there is no automatic expiry |
| InterGen tool-call audit log | `$XDG_STATE_HOME/intergen/tool-dispatch.jsonl` (per user) | Rotated daily and kept 30 days (`/etc/logrotate.d/intergen-tool-dispatch`); `intergen tool-log --clear` empties it |
| Package install records | `/var/lib/igos/pkm.db` (the package database) and `/var/lib/igos/packages/` (one manifest per installed package) | Retained as long as the package is installed |
| Package cache | `/var/cache/pkm/` | Pruned by `pkm cache clean` (`--keep-current` by default, or `--keep N`, `--all`, `--rollback`); not limited in size |
| User documents and files | wherever you put them | Per your filesystem usage |

You can read, modify, delete, or back up any of these at any time
using ordinary filesystem tools. You are the owner, and the only
party with access to them, on a machine you control. **No background
sync** uploads any of these to anything.

The InterGen assistant's `tool-log` CLI (per the dispatcher design)
provides a convenient interface for reviewing and wiping the
tool-call audit log if you prefer that to direct file operations.

---

## 7. What we know about you

Under GDPR Art. 13(1)(a), Art. 14, and CCPA §1798.130(a)(5), we
must tell you what personal data we have. Here is the complete
list of personal data that InterGenJLU as a controller may hold
about you:

- **If you have visited our websites, or used our package or model
  mirror:** a record of each request, with your IP address, the time,
  the path, the User-Agent, the page that sent you there
  if your browser names it, and the server's answer (§5.1). The server's
  own log of it is gone within about three months. Our copy has no end
  date yet. We do not link it to a named individual unless you have
  separately identified yourself to us.

- **If you have contacted us at `privacy@intergenos.org`,
  `legal@intergenos.org`, `trademark@intergenos.org`, or any other
  project email address:** the email itself and our reply, retained
  for the period needed to handle the inquiry and any follow-up
  obligations.
  Our mail server also records each mail: your address, its subject
  line, the time and the server it came from. We copy these records too,
  and nothing deletes those copies yet. Who can read them is the same as
  in §5.1.

- **If you have filed an issue, opened a pull request, or commented
  on GitHub at `github.com/InterGenJLU/intergenos`:** the
  information you provided to GitHub for that purpose, visible to
  us through GitHub. GitHub's privacy policy governs that data;
  we do not receive a copy independent of GitHub.

- **If you have requested source code under our `SOURCES.md` §6b
  written offer:** the contact information you provided in your
  request and our shipping records for the fulfillment.

- **If you have made a Data Subject Request (see §10 below):** the
  information you provided to authenticate the request and our
  records of the disposition.

That is the exhaustive list. We do not hold any personal data
acquired by other means.

---

## 8. Legal bases for processing (GDPR Art. 6)

For data subjects in the European Economic Area, the United Kingdom,
or other jurisdictions applying GDPR-equivalent law, the legal
bases for our processing are:

- **Performance of a contract / pre-contractual steps** (Art. 6(1)(b))
  — for processing your source-code request, your trademark
  permission request, your legal correspondence.

- **Legitimate interests** (Art. 6(1)(f)) — for the records of requests
  to our servers (§5.1). Our interest is in running the mirror and the
  websites, finding faults and attacks, and counting how much the
  project is used.

- **Compliance with a legal obligation** (Art. 6(1)(c)) — where
  applicable to retention of correspondence required by law.

We do **not** rely on consent (Art. 6(1)(a)) for these records, and we
do not rely on the "necessary for a task carried out in the public
interest" basis (Art. 6(1)(e)).

---

## 9. International transfers

If you are located outside the United States and you fetch packages
from our mirror, your IP address and request metadata are
transmitted to a server located in the United States. We rely on:

- **Article 49(1)(b)** GDPR — the transfer is necessary for the
  performance of a request initiated by you (you requested the
  package).

- Our own copies are kept in the United States. KnownHost, Anthropic and
  OpenAI (§5.1) are companies based in the United States.

If you want to avoid this international transfer, you can:
- Use a regional mirror operated by a third party (none currently
  exists at scale, but the layout is documented and anyone can
  operate one),
- Operate your own mirror,
- Use the system entirely offline after initial installation.

---

## 10. Your rights

Depending on your jurisdiction, you have some or all of the
following rights:

### Under GDPR (residents of the EEA and UK)

- **Right of access** (Art. 15) — ask us what personal data we
  hold about you. Response is the list in §7 above, populated for
  your specific case.
- **Right to rectification** (Art. 16) — ask us to correct
  inaccurate data.
- **Right to erasure** (Art. 17) — ask us to delete data we hold
  about you. We will honor this request promptly except where law
  requires us to retain (e.g., financial records of a source-media
  shipment).
- **Right to restriction of processing** (Art. 18).
- **Right to data portability** (Art. 20) — receive your data in
  a machine-readable format.
- **Right to object** (Art. 21) — including to processing based
  on legitimate interests.
- **Right not to be subject to automated decision-making** (Art.
  22) — n/a, we do not engage in automated decision-making about
  you.
- **Right to lodge a complaint with a supervisory authority**
  (Art. 77).

### Under CCPA / CPRA (California residents)

- **Right to know** what personal information we collect, use,
  disclose, and share.
- **Right to delete** personal information we have collected from
  you.
- **Right to correct** inaccurate personal information.
- **Right to opt out of sale or sharing** — moot, because we do
  not sell or share personal information.
- **Right to limit use of sensitive personal information** — moot,
  because we do not collect or use sensitive personal information.
- **Right to non-discrimination** for exercising any CCPA right.

### Under other applicable law

If you are in a jurisdiction with an equivalent statute (UK DPA
2018, Quebec Law 25, Brazil LGPD, etc.), the corresponding rights
under your statute are available to you to the extent applicable.

---

## 11. How to exercise your rights

Email `privacy@intergenos.org` with subject line:

```
Data Subject Request — <right being exercised>
```

Examples:
- `Data Subject Request — Access` (GDPR Art. 15)
- `Data Subject Request — Erasure` (GDPR Art. 17)
- `CCPA Right to Know`
- `CCPA Right to Delete`

Include:
1. The right(s) you are exercising
2. Enough information for us to identify what we may hold about
   you (an email address you have used to contact us, the
   approximate date of your interaction, etc.). If we cannot
   identify you in our records we may need additional information
   or may report back that we hold nothing matching.
3. Verification information appropriate to the request — we may
   confirm a small detail of prior correspondence to verify that
   the requester is the data subject.

We will respond:
- **EU/UK residents:** within one (1) month per GDPR Art. 12(3),
  extensible by two months for complex requests with notice.
- **California residents:** within forty-five (45) days per CCPA
  §1798.130(a)(2), extensible by forty-five days with notice.
- **Other jurisdictions:** within the time the applicable statute
  requires, or within 45 days if no statute applies, whichever is
  shorter.

There is no charge for routine requests. For repetitive or
manifestly excessive requests, we reserve the right to charge a
reasonable fee or refuse, per GDPR Art. 12(5) and equivalent
provisions.

---

## 12. Children

InterGenOS is not directed to children under 13 (United States)
or 16 (EEA, depending on member state). We do not knowingly collect
personal information from children. If you believe a child has
provided personal information to us — typically through a GitHub
issue, email, or source-media request — please notify
`privacy@intergenos.org` and we will delete the information.

---

## 13. Security

We protect personal data we hold to a standard appropriate to its
sensitivity. Concretely:

- The mirror VPS is access-restricted (SSH key auth, no password
  login).
- The release-signing keys (which are not personal data, but are
  critical infrastructure) are on offline hardware tokens, not
  on the VPS.
- Email correspondence is stored in standard professional email
  systems with provider-side encryption-in-transit and at-rest.
- We do not store payment information; physical-media fulfillment
  under SOURCES.md §6b is invoice-based.

In the event of a personal data breach affecting EU/UK residents,
we will notify the relevant supervisory authority within 72 hours
where the breach is likely to result in risk to your rights and
freedoms (GDPR Art. 33), and notify affected individuals where
required (Art. 34).

---

## 14. Changes to this notice

We may revise this notice. The version currently in effect is the
one at the top of this file (or in the master branch of the
canonical repository, whichever is more recent). Material changes
will be announced through the project's release-notes channel and
[`CHANGELOG.md`](CHANGELOG.md). Clarifications, typographical
corrections, and structural reorganization may be made without
announcement.

Prior versions of this notice are available in the repository's
git history. The version that applied to your data at the time we
received it is the version that governs disposition of that data.

---

## 15. Contact

For privacy questions, Data Subject Requests, breach reports, and
all matters arising under this notice:

```
privacy@intergenos.org
```

For routine project questions, see
[`CONTRIBUTING.md`](CONTRIBUTING.md). For security vulnerability
reports, see [`SECURITY.md`](SECURITY.md). For legal correspondence
on other matters, `legal@intergenos.org`.

If you are dissatisfied with our response, you may lodge a complaint
with your jurisdiction's data protection authority. In the EEA,
this is your member-state Data Protection Authority. In the UK, it
is the Information Commissioner's Office (ICO). In California, the
California Privacy Protection Agency (CPPA).

---

## 16. Cross-references

- [`LICENSE`](LICENSE) — GPL-3.0-or-later license for the code.
- [`SOURCES.md`](SOURCES.md) — source-availability commitment.
- [`TRADEMARK.md`](TRADEMARK.md) — trademark policy.
- [`EXPORT-NOTICE.md`](EXPORT-NOTICE.md) — export-control posture.
- [`SECURITY.md`](SECURITY.md) — vulnerability disclosure.
- [`docs/architecture/intergen-provenance-gate-design.md`](docs/architecture/intergen-provenance-gate-design.md)
  — InterGen tool-dispatcher design (covers per-tool consent and
  audit-log behavior).
- [`docs/mirror/design.md`](docs/mirror/design.md) — public binary
  mirror design and operational notes.

---

## 17. Provenance

This notice was authored 2026-05-18 as the initial privacy notice
for the first public release line, R001, and revised 2026-11-03 to
name the mechanical exchanges and correct the local data paths, and
2026-12-22 to name the addresses Firefox and Thunderbird ask when
they start, 2026-12-24 to describe how the network learns the
machine's name, and 2026-12-29 to describe Firefox's name lookups,
Thunderbird's settings check and the desktop services in §5.8.

**License of this document.** This `PRIVACY.md` is licensed
**CC0-1.0** (public domain dedication) so other projects may adapt
its text. Adapting it does not transfer any obligation from us to
you, and vice versa; each project must make its own commitments.

— InterGenJLU
