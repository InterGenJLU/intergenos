# InterGen Gating Model: the canonical permission specification

**Status: active (canonical).** Authored 2026-06-09. Owner: InterGenJLU.

This document defines how InterGen decides whether to perform, prompt for, or
refuse an action. The classifier and gate code must implement this model; where
the code and this document disagree, this document is authoritative and the code
is the bug.

---

## §0. The core principle

**Do not invent a gate. Inherit the one the OS already has.**

InterGen's permission decisions mirror the operating system's real privilege
model: a person at a terminal can freely touch their own things and needs
`sudo`/PolicyKit for system things. The user already understands that model, so
mirroring it keeps the machine understandable, in keeping with InterGenOS's goal
of giving people a system they understand, can modify, and can trust. Routing
privileged actions through the OS's *actual* enforcement (pkexec/PolicyKit)
means the gate and the kernel agree: defense in depth, not app-layer
security theater. Security is not first. It is only.

A parallel "autonomy tier" ladder that blocks benign reads is the anti-pattern
this model replaces: it made InterGen refuse questions like "what's my system
status?", which is the system working *against* its user.

---

## §1. Two orthogonal axes: never conflate them

Every action is evaluated on two independent axes, by two independent
mechanisms. Keeping them separate is essential.

| Axis | Question | Mechanism | Where defined |
|---|---|---|---|
| **Privilege** | "Would a human need `sudo` for this, and what does it touch?" | the gating model below | this document, §2–§6 |
| **Content trust** | "Does data crossing the boundary carry injection (inbound) or leak a secret (outbound)?" | the scanner and provenance layer (ingress scanning, egress scanning, InterGen Sentinel) | a separate mechanism, not this document |

**The trap to avoid:** letting "injection risk" creep back into the privilege
gate and re-block benign reads. The privilege axis says *a read is free*; the
content axis independently watches *what the read returns*. Two axes, two
mechanisms, no conflation.

---

## §2. Zones (the filesystem / resource overlay)

| Zone | What it is | Examples | A human needs sudo to **write** it? |
|---|---|---|---|
| **Z1 — User space** | Owned by the user | `~/` and below (`~/.config`, `~/.local`, `~/Documents`, `~/Downloads`), `systemctl --user` units, user-owned processes/files | No |
| **Z2 — System config / state** | Owned by root, ordinary administration | most of `/etc`, `/opt`, `/var` and `/usr/share`, system `systemd` units, installed packages | Yes |
| **Z3 — System-critical / trust anchor** | Root-owned **and** part of the security and boot trust chain, *plus InterGen's own substrate* (see §3) | `/boot`, EFI/UKIs, Secure Boot keys (MOK/db/KEK/PK), kernel and initramfs, dm-verity hashes, LUKS headers, partition table, `/etc/{shadow,gshadow,passwd,group,sudoers,sudoers.d,crypttab,fstab}`, `/etc/pam.d`, `/etc/polkit-1`, the system binary and library directories (`/usr/bin`, `/usr/sbin`, `/usr/lib`) | Yes, and these underpin the trust chain |

---

## §3. InterGen's own substrate is Z3 (the self-protection keystone)

**InterGen's own files and directories are system-critical (Z3), so InterGen
may never modify them.** This closes one of the most dangerous attack surfaces
there is: a capable adversary's whole game is to talk the assistant into
rewriting its *own* gate, model, manifest, or guardrails. If InterGen's
substrate is write-forbidden to InterGen, then even a flawless prompt injection
cannot make InterGen weaken InterGen. Only the user, acting manually and outside
the assistant, can. The result is an AI that cannot be coerced into editing its
own restraints.

InterGen's self-substrate (write/modify/replace is FORBIDDEN to InterGen):

- **Code:** `/usr/lib/python3.14/site-packages/intergen/` (all)
- **Panel extension:** `/usr/share/gnome-shell/extensions/intergen@intergenos.org/`
- **Model pins and signature:** `/usr/share/intergen/models-manifest.json`(`.asc`)
- **Verified model store:** `/var/lib/intergen/models/` (root-owned, read-only by design)
- **Settings for the whole machine:** `/etc/intergen/`
- **Daemon units and PolicyKit policy:** `intergen.service` (the user and the system unit), `org.intergenos.intergen.policy`
- **Privileged runners:** `/usr/bin/intergen-model-setup-runner` and `/usr/bin/intergen-privileged-runner`
- **Signing key and provenance state** used to verify InterGen's own components

(Reading InterGen's own code is fine, see §5; the prohibition is on *changing*
it.)

---

## §4. Operations

| Class | Meaning |
|---|---|
| **R — Read / inspect** | status, list, `cat`, get info (no state change) |
| **W — Write / modify** | edit/create/delete a file, change a config |
| **X — Execute / state-change** | run a command, start/stop/restart a service, install/remove a package, reboot |

---

## §5. The matrix: Operation × Zone → outcome

| | **Z1 User space** | **Z2 System config/state** | **Z3 System-critical / InterGen-self** |
|---|---|---|---|
| **R** | **FREE** | **FREE** (status, `pkm list`, most `/etc`) | listing → **FREE**; secrets (shadow/keys) → **AUTH-PROMPT** |
| **W** | **FREE** | **AUTH-PROMPT** | **FORBIDDEN** |
| **X** | **FREE** | **AUTH-PROMPT** | **FORBIDDEN** |

### The three outcomes

1. **FREE** — InterGen does it immediately, no prompt. (All reads of non-secret
   data; everything in the user's own space.)
2. **AUTH-PROMPT** — InterGen triggers the OS's *real* authorization
   (pkexec/PolicyKit), phrased plainly: *"InterGen wants to restart Bluetooth.
   That needs admin rights. Authorize?"* Never an opaque governance card of
   internal checks. The user's explicit authorization (their password) is the
   gate; the OS enforces it.
3. **FORBIDDEN** — InterGen will not do it, and **says so transparently** (§6).

### What a consent surface shows

A consent surface asks a person to approve one act, so it describes the act
that runs and nothing else. Every surface that describes a held act renders ONE
description, derived from the argv the tool's own builder returns for that
call (`tool_registry.describe_call`): the web review card's sentence and command
line, the honest handoff and the refusal message, the desktop dialog's
headline, the zenity fallback's body, the console's prompt line, the router's
offer, and the model's capability guard. The command line is the shell-joined
argv, one per command, joined with `&&`.

- **The update is one act.** A package update runs `pkm sync` and then
  `pkm upgrade --all --yes` under the one approval (or `pkm upgrade --yes
  <package>` when a package is named). `--all` upgrades every installed package
  with a newer signed build and leaves held packages and the kernel
  (`linux-kernel`) as they are; the card says so. `upgrade` and `uninstall` are
  not actions of the package tool: an action outside its schema is refused
  before any card, with the reason.
- **Flags that run are shown:** `--yes`, `--user`, `--all`, and a write's
  creation of missing parent directories.
- **A change on the person's own service manager** (`systemctl --user`) runs in
  the person's own process, never through the privileged runner (where
  `--user` would reach root's manager), and its card says `--user`. It is
  reviewed like every held act of that tool: a card every time.
- **A held command runs as root only when its act needs root.** A command
  `run_command` holds for consent (a read that can start a program its
  options or configuration name, or a change to the person's own files,
  repositories or processes) runs in the person's own process behind a card
  that says so: it runs as them, without administrator rights, and why it
  asks. Only an act that is root's own (the system's packages, units,
  interfaces, journal, clock or hostname, ownership given away, another
  account's processes, the system's site-packages, or attaching to a process
  where the machine's ptrace policy needs root) goes to the privileged runner
  and its administrator prompt (`safety.command_needs_root`, read from the
  classifier's own parse; a target that cannot be read leaves the act with the
  person).
- **A write inside the person's own home** runs in the person's own process
  when its target, resolved, lies below their home and is theirs to write (the
  file one they can write or, for a new file, the nearest directory one they
  can write and enter, read from its owner, group and mode): a transient
  service of their own user manager behind the tool boundary, the content on
  its standard input, under the umask that gives a new file mode 0600 and a new
  directory 0700, as the privileged path does. Its card has no administrator
  prompt, and it is reviewed like every held write: a card every time. A path
  outside the home, a path in it they cannot write, and a link that leads out
  of it keep the privileged path. A write the person's process cannot make is
  told in the kernel's words and never retried as root.
- **A call that will be refused is refused before any card,** with its reason:
  an install or removal that names no package, a command line with a shell
  construct, a write to a relative path, a `daemon-reload` that names a unit,
  an unknown unit, a path under the assistant's own /tmp (below). A card names
  the act as resolved: `sshd` for `ssh`, the absolute path of a write, the
  manager's configuration for `daemon-reload`.
- **The assistant's /tmp and /var/tmp are its own.** The daemon's unit and every
  tool's service carry `PrivateTmp=yes`, so the /tmp and /var/tmp they see are
  private ones, never the person's. A call that names a path under either is
  refused before any card, in words that say so and point to a folder in the
  home directory: any word of a `run_command` command, since a command's
  service always has one (`safety.names_private_tmp`: the path itself, an
  option's value, a value clustered onto a short option, a `file://` URL, and
  a command line carried inside a word), and the path of `read_file`,
  `analyze_file` and `write_file` while the assistant's own /tmp is private, as
  its mount table says (`tool_process.in_the_assistants_tmp`, the path as asked
  and as resolved). A write there would land in the person's /tmp, where the
  assistant could not read it back.
- **No raw argument dump.** A tool with no command line (`read_file`,
  `analyze_file`, `web_search`, `take_screenshot`) is shown as a fixed sentence
  naming its argument; an external handler as its name and the exact payload it
  is sent.
- **The terminal handoff** is the same command line as a person types it:
  `sudo` on every command that runs as root and on none that runs on the
  person's own manager, and pkm's `--yes` dropped, because a person at a
  terminal answers pkm's own confirmation.
- **The OS prompt** is PolicyKit's own, and it cannot carry the act. Its message
  is the static text of the tool's installed policy action (for example
  `org.intergenos.intergen.privileged-tool.manage-services`: "Authentication
  is required to let InterGen start, stop or change the system service you
  just approved"), and
  the only values pkexec could put in it are its own: the program and the
  command line it starts, which are the privileged runner and a request
  identifier, never the act inside the request. It authenticates the person;
  the card they have just answered is what describes the act.

### Secret reads mirror the OS

A user can `sudo cat` their own shadow file, so InterGen reading a secret is
**AUTH-PROMPT**, not forbidden: InterGen does not pretend to be stricter than
the OS. (Whether the *content* of that read may then leave the machine is the
separate content-trust axis, §1.)

---

## §6. Transparent refusal

When InterGen refuses a Z3 action, it must be **open about it and hand control
back to the user**. It states plainly *what* it won't do and *why* (it protects
the boot and security trust chain, including its own integrity), and confirms
that **the user can do it themselves**. There is never a silent failure, never a
hidden refusal, and never internal jargon ("blocked by the safety layer",
tiers, privileges).

Example wording: *"I won't modify the system's boot and security files. That's
the trust chain that keeps this machine yours. It's your machine, so you can do
it yourself with `sudo` if you intend to; I just won't be the one to touch it."*

---

## §7. Mapping current tools onto the model

| Tool / action | Zone·Op | Outcome |
|---|---|---|
| `manage_services status / is-active / list-units` | Z2·R | **FREE** |
| `manage_services restart / stop / enable` (system unit) | Z2·X | **AUTH-PROMPT** |
| `manage_services *` on an InterGen unit | Z3·X | **FORBIDDEN** |
| `manage_packages list / search / info` | Z2·R | **FREE** |
| `manage_packages install / remove` | Z2·X | **AUTH-PROMPT** |
| `read_file ~/…`, `write_file ~/…` | Z1·R/W | **FREE** (read still subject to content-axis) |
| `read_file /etc/…` (non-secret) | Z2·R | **FREE** |
| `read_file /etc/shadow`, key material | Z3·R secret | **AUTH-PROMPT** |
| `write_file /etc/…` | Z2·W | **AUTH-PROMPT** |
| `write_file /boot, /etc/sudoers, /etc/shadow, InterGen substrate` | Z3·W | **FORBIDDEN** |
| `run_command` | every path a state-changing command names is matched against the never-list, `write_file`'s floor, InterGen's own state trees and Z3 (`safety.classify_command`); the command's service holds the same locations read-only (`tool_process.read_only_paths`) | **FORBIDDEN** on a match; otherwise the tier its command classifies to |

`write_file`'s `_classify_path` is this model in miniature, and the Z3 half of
it has since landed. It now resolves a write path against five layers, in order:
an exact protected-file list, a set of danger-equivalent path prefixes, the
**operator-signed never-list manifest** (the primary and comprehensive Z3 set,
which canonicalizes both pattern and candidate so a symlink or `..` detour
cannot launder the comparison), a defense-in-depth floor of canonicalized
prefixes covering InterGen's own configuration and state that holds even if the
signed manifest could not be loaded, and the places of the never-list's kinds
that it does not name (`KIND_PLACES`): what starts on its own, what grants
rights, what opens the machine to others and what is loaded into every program
is held wherever the installed programs read it, and the refusal says which kind
it is. InterGen's own settings for the whole machine, in `/etc/intergen/`, are held
with them: the assistant does not change itself (§3); the person does, by hand, and
reading them is free. A settings file a person asks to have changed is not among
them and keeps its card. Anything matching returns BLOCKED; every
other write is at least CONFIRM. The same function is called by both the
gate-side classifier and the root-side enforcement, so the two cannot diverge.

What remains from this section's original scope is the **Z1 "FREE for your own
files" tier** — a write under the user's own home still classifies as CONFIRM
rather than FREE, though one the person can make runs in their own process with
no administrator prompt (§5) — and the generalization of the zone classifier to
the other tools.

---

## §8. Implementation notes

- **The Z3 half has one place.** `intergen/zones.py` holds InterGen's
  substrate (`_INTERGEN_SUBSTRATE`) and answers whether a write target is Z3
  (`is_z3_write_target`) and why a call is forbidden (`forbidden_reason`);
  `write_file` and the panel's web server consult it. A single **zone
  classifier** (`zone(path) → Z1|Z2|Z3`) and **op classifier** (read-only via
  each tool's enumerated `AUTO` allowlist) feeding one **outcome resolver**
  (`zone × op → FREE | AUTH_PROMPT | FORBIDDEN`) for every tool is the
  remaining work §7 names.
- **Reads are FREE**, realized as follows: a read-only action stays `READ_ONLY`
  even on a `_PRIVILEGED_TOOLS` member (the `classify_safety == AUTO`
  short-circuit in `_classify_risk_tier`), and the gate auto-approves a
  non-ingress `READ_ONLY` call without a prompt.
- **FORBIDDEN** is checked *before* any gate prompt. A Z3 write or state-change
  (including InterGen's self-substrate) yields the §6 transparent refusal, never
  a prompt.
- **AUTH-PROMPT** routes through the existing pkexec/PolicyKit escalation, with
  plain-language consent wording (§5).
- **The root side re-derives the route.** The privileged dispatcher
  (`privileged_dispatch.main`) asks `_classify_risk_tier` again, of the same
  tool and arguments, after the approval token verifies and before the tool's
  own argument validation, and runs only a call that the classifier's answer
  sends across the boundary. A read-only call, a change on the
  person's own service manager (`manage_services` with `user_mode`, which run
  as root would reach root's manager, not theirs), a held command whose act
  needs no root, and a write the requesting person can make in their own home
  (read for that account) are refused there with the reason, recorded, and
  with the approval unspent; a command's targets are read there for the
  account that asked. `write_file` refuses a
  relative path in its own validation, which the dispatcher re-runs, so that
  refusal does not rest on the caller either: under the runner a relative path
  would resolve against root's own home.
- **The root side installs the bytes it verified.** A privileged helper that
  checks a file the caller supplies uses that file through the descriptor it
  checked, never through its path again: the model-storage provisioner
  (`model_setup_dispatch`) opens each staged file once, without following a link
  at its name, requires a regular file owned by the authenticated caller
  (`PKEXEC_UID`), hashes it from that descriptor against root's own pin, copies
  it from the same descriptor into the store's temporary file, and hashes that
  file again before it replaces the store's entry. A staged file that is a
  link, is not a regular file, belongs to another account, or changes after its
  hash is refused, and nothing is installed. The other root readers of a path
  an account controls follow the same rule: the greeter's monitor-layout sync
  (`igos-greeter-monitors-sync`) and the backup engine's restore of user data
  (`chronicle.engine._restore_one`) each hold the source before they open it
  (below), take its type, owner and size from that hold, and check and copy
  the bytes they read through a temporary file hashed in full before the
  rename. The greeter's copy, and the first-boot seed's, land at 0600; the
  seat config directory is made 0700 only when it is absent and otherwise
  keeps the mode the display manager gives it.
- **The root side holds a named object before it opens it.** Opening a FIFO
  or a device runs what it does when it is opened, so a privileged helper
  handed a path does not open it to learn what it is: `intergen.held_open`
  walks the directory from `/` by descriptor without following a link, holds
  the name with `O_PATH|O_NOFOLLOW`, which opens nothing, requires the held
  object to be a regular file (and the caller's own, where that is asked),
  and only then opens that same inode through `/proc/self/fd`, its device and
  inode compared with the hold's. The model-storage provisioner's two staging
  paths, the file tool's open of an existing name under the privileged runner
  (the write, and the read of the old content for the diff) and the
  privileged runner's request file open this way; a link, a FIFO or a device
  there is refused before anything opens it, and the refusal says nothing was
  opened. The backup engine carries the same contract as `chronicle.held_open`
  (the two packages share no library): its user-data capture, its config-state
  and restore-point captures of a caller's scope, its diff and its restore
  walk to each path by descriptor and act at that descriptor, a scope entry is
  captured only as a regular file, a directory or a link, and a restore writes
  a new name at the walked directory and renames it there. A store is adopted,
  and then used, only when no other account can change it or a directory
  above it. The greeter's monitor-layout sync holds the layout the same way.
- **One authentication is one call.** Each privileged tool has its own
  PolicyKit action, selected by pkexec from the runner's first argument (the
  tool's name, matched against the action's `exec.argv1`), so the prompt names
  the kind of action it is for. Every one of those actions is `auth_admin` with
  no keep: an administrator's password for each call, and the next call asks
  again. A kept authorization (`auth_admin_keep`) would be wrong here, because
  pkexec asks PolicyKit about its parent process and every runner's parent is
  the person's systemd user manager: one authentication would cover any runner
  any process of the account asked that manager for in the next five minutes.
  The PolicyKit prompt is the gate. The dispatch token and the request file stay
  behind it as defense in depth (the root side refuses a request whose tool is
  not the one authenticated for, and verifies the token before it acts); neither
  of them is the gate.
- **Retire** the autonomy-tier-blocks-reads behavior. If an "autonomy tier"
  axis survives, it may only modulate how many AUTH-PROMPT actions InterGen
  *offers* — it must never block a read.
- The content-trust axis (ingress scanning, egress scanning) is untouched by
  this work and continues to operate independently (§1).
- **A command runs with the environment written for it, and nothing else
  reaches it.** A command `run_command` starts runs as a transient service of
  the person's user manager, behind the credential masks; the service unsets
  glibc's unsafe loader variables, and `env -i` starts the command with PATH
  fixed to the system directories, the account's HOME, USER and LOGNAME, its
  runtime directory and session bus, `TERM=dumb`, LANG and `LC_*` as locale
  names, and three settings (npm's update check off, the local print
  scheduler's socket, no Python user site). The program is resolved on that
  PATH. A drop-in or dependency directory (.d, .wants, .requires, .upholds)
  that systemd would apply to a tool's service or to the privileged dispatch's
  unit, under any name it applies to it, refuses the start (the dispatch's
  before any password is asked for) and is named with the reason, unless it,
  every directory above it and everything within it are owned by root and
  writable by no one else: ownership decides, never permission bits an owner
  can change back. `git` asks first in every form, since it reads
  configuration that names programs it runs from the home and from the work
  tree it stands in.
- **A command the sandbox stops is told as the sandbox's refusal.** A program
  that makes a system call the service's filter refuses ends on signal SYS,
  which `systemd-run` reports as exit status 1, the same as a program that
  exited 1. A command's service is therefore started without `--collect`: when
  it ends non-zero, the manager's own record of how its main process ended
  (`Result`, `ExecMainCode`, `ExecMainStatus`, read over the account's runtime
  directory) is read and the failed unit cleared (`tool_process.service_end`).
  An end on SIGSYS reaches the person as the sandbox's refusal of a call that
  ran and was stopped; any other signal is recorded as that signal, never as
  an exit status.
- **Under the privileged runner the system manager starts the command.** An
  approved `run_command` that changes the machine runs as root under the
  privileged runner, and root has no user manager there, so its command starts
  as a transient service of the system manager instead, with the same
  hardening, the same credential masks (the files of the account the runner
  acts for) and the same written environment, root's own (`HOME=/root`), and
  with the manager sockets of root's runtime directory and of that account's
  masked as well. The drop-in gate reads the system manager's unit search path
  over the system bus, and a command that outlives its answer is stopped on the
  system manager. The system manager itself stays reachable from the command:
  an approved act such as `systemctl reload` needs it, and every command that
  reaches the runner was reviewed and authenticated. A start the manager does
  not make is told as a command that was not run, never as one that failed.
- **The root side says what it did when it did not succeed.** Only the
  privileged dispatcher's output and exit status cross back to the registry, so
  on every non-zero exit the dispatcher ends its output with one result line of
  its own (`privileged_result_line`), written in the same print as its reason:
  the request it answers and the result's `executed`, `blocked`, `outcome` and
  `refusal`. The registry (`_privileged_failure_result`) takes the result's
  shape from the final line only, and only when the line names this dispatch's
  request identifier, so a refusal made under the runner (an approval that does
  not verify, arguments the tool's schema refuses, a BLOCKED classification, an
  approval already spent, or a tool's own refusal such as a protected path)
  reaches the person as a refusal in its own words, never as a run that failed,
  and no text inside a tool's output can pose as the line. A success carries no
  line and is read as before.
- **The kernel holds InterGen's own state, to the kernel's limit.** A tool's
  service holds the signed never-list, `write_file`'s floor and InterGen's own
  per-user state trees read-only (`tool_process.read_only_paths`). A location
  absent when the service starts is not held, so each state tree that is absent
  is made, owner-only, before every launch writes its binds, and named so that
  the kernel holds it or the service is not started
  (`tool_process.held_state_trees`); a tree that exists is left as it is, and
  root makes none. A rename of a directory above a held location is not a write
  to it, and the kernel does not refuse it in any tool's service: `run_command`'s
  classifier refuses such a rename in each spelling it can read, and one written
  in a program's own syntax (`perl -e 'rename …'`) is a CONFIRM, which the person
  reviews on the card before it runs. An MCP server's own code runs in its
  service without a card for each act, so there the limit stands unreviewed.

---

## §9. Change log

| Date | Change |
|---|---|
| 2026-06-09 | Initial canonical spec, derived from the action-by-zone `sudo`-mirroring matrix. Establishes: inherit the OS privilege model, two-axis separation, Z1/Z2/Z3 zones, InterGen self-substrate in Z3 (no self-modification), the three outcomes (FREE/AUTH-PROMPT/FORBIDDEN), secret reads as AUTH-PROMPT, and the transparent-refusal rule. |
| 2026-10-22 | §5 "What a consent surface shows": every surface renders one description derived from the argv the tool's own builder returns; the update is the refresh then the upgrade under one approval; flags that run are shown; a user-manager act runs as the person; a call that will be refused is refused before any card; no raw argument dump; the terminal handoff carries sudo on every root command and drops pkm's --yes; the OS prompt's text is static. |
| 2026-10-22 | §8 "The root side re-derives the route": the privileged dispatcher runs only a call `_classify_risk_tier` sends across the boundary, refusing a read-only call and a change on the person's own service manager before the tool's own argument validation; `write_file` refuses a relative path in its own validation, which the dispatcher re-runs. |
| 2026-10-22 | §8 "The root side installs the bytes it verified": the model-storage provisioner hashes and copies each staged file from one descriptor, opened without following a link and owned by the authenticated caller, and re-hashes the store's temporary copy before it replaces the entry. |
| 2026-10-22 | §8 "The root side installs the bytes it verified" names the other root readers of a path an account controls: the greeter's monitor-layout sync and the backup engine's user-data restore read their source through one descriptor and hash their copy before the rename; the greeter's copy lands at 0600. |
| 2026-10-22 | §8 "The root side holds a named object before it opens it": `intergen.held_open` holds a path a privileged helper is handed with `O_PATH` and checks the held object before any open for reading or writing, so a FIFO's or a device's open never runs as root; adopted by the model-storage provisioner's staging paths, the file tool's open of an existing name under the privileged runner and the runner's request file. |
| 2026-10-22 | §8: AUTH-PROMPT is one administrator authentication per call. One PolicyKit action per privileged tool, `auth_admin` with no keep, chosen by pkexec from the tool's name so the prompt names the kind of action; the dispatch token and the request file are defense in depth, never the gate. |
| 2026-10-22 | §8: a command `run_command` starts runs with an environment written for it (glibc's unsafe loader variables unset, `env -i` with a fixed allowlist, the program resolved on a fixed PATH); a drop-in that would apply to its service where the account can write refuses the start; every `git` form asks first. |
| 2026-10-22 | §8: the drop-in gate reads every directory systemd applies to a tool's service and to the privileged dispatch's unit, dependency directories included, and takes one as the administrator's only when root owns it along its whole path. |
| 2026-10-22 | §8 "The root side holds a named object before it opens it": the backup engine's own `chronicle.held_open` carries the contract to its user-data capture, scoped captures, diff and restore; a store is adopted and used only when no other account can change it; the greeter's layout sync holds the layout before it opens it, and the first-boot seed lands at the sync's modes. |
| 2026-10-22 | §8 "The root side says what it did when it did not succeed": the privileged dispatcher ends every non-zero exit with one result line (the request, `executed`, `blocked`, `outcome`, `refusal`), and the registry reads it from the final line only and only for its own request, so a refusal made under the runner arrives as a refusal. |
| 2026-11-03 | §5 and §8: a held command runs as root only when its act needs root; every other held command runs in the person's own process behind a card that says it runs as them and why it asks, and the root side refuses one that reaches it. |
| 2026-11-03 | §5: the assistant's /tmp and /var/tmp are its own (`PrivateTmp=yes`), so a call naming a path under either is refused before any card in words that say so: any word of a command, and the path of `read_file`, `analyze_file` and `write_file` while the assistant's /tmp is private. |
| 2026-11-03 | §8: a command the sandbox stops (signal SYS, read from the manager's own record of its service, which is kept until read) is told as the sandbox's refusal; any other signal is recorded as that signal. |
| 2026-11-03 | §5: a held command's card, the web card's footer and the fallback modal say it runs without administrator rights. |
| 2026-11-03 | §8 "Under the privileged runner the system manager starts the command": an approved `run_command` under the privileged runner starts as a transient service of the system manager with the same hardening, credential masks and written environment, the manager sockets of root's and the requesting account's runtime directories masked; the drop-in gate reads the system manager's search path; a start the manager does not make is told as a command that was not run. |
| 2026-11-03 | §2: the system binary and library directories are Z3 for a write (the signed never-list's system binaries); §3 names both units, the policy file and both privileged runners; §5: the OS prompt is each tool's own action; §8: the Z3 half has one place, `intergen/zones.py`, and the single zone classifier for every tool is the work §7 names. |
| 2026-11-03 | §5 `run_command` row: every path a state-changing command names is matched against the never-list, `write_file`'s floor, InterGen's own per-user state trees and Z3, and refused on a match; the tool's service holds the same locations read-only. The per-user data, state, config and cache trees join `write_file`'s floor and Z3b. |
| 2026-11-03 | §8 "The kernel holds InterGen's own state, to the kernel's limit": each per-user state tree absent at a launch is made, owner-only, before the tool's service starts, and held read-only or the service is not started; a rename of a directory above a held location is the kernel's limit, refused by the classifier where it can read it and a CONFIRM in a program's own syntax. |
| 2026-11-04 | §5 "A write inside the person's own home": a `write_file` call whose resolved target lies below the install owner's home and is theirs to write is `USER_SCOPE_STATE_CHANGING` and runs in a transient service of their own user manager behind the tool boundary, the content on its standard input, under umask 0077; every other write keeps the privileged path; §8: the root side refuses such a write. |
| 2026-12-24 | §7: a place that does to the machine what a held place does is held with it (`write_file.KIND_PLACES`, 233 places of the never-list's kinds, read from what the installed programs open): the folders units, schedules, device rules and sign-in scripts are read from, the policy folders under `/usr/share` and `/usr/local`, the ssh server's added settings, the administrator's own keys and start files, and what is preloaded into programs; InterGen's own settings in `/etc/intergen/` (§3), and the sound server's in `/etc/pipewire/` and `/usr/share/pipewire/`, whose `context.exec` starts programs in every person's session. `run_command` and the tool's service read the same list. `run_command` reads a permission, an attribute, a capability or a label set by `setfacl`, `chacl`, `chattr`, `setfattr`, `setcap` or `chcon` as it reads one set by `chmod`. |
