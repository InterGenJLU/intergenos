# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2015-2016, 2026 InterGenJLU
"""InterGen setup — interactive model download and configuration.

Called by:
  - 'intergen setup' CLI command
  - Forge installer during OS installation
  - Post-install script

Flow:
  1. Detect hardware tier
  2. Show recommended model + download size
  3. Ask user to confirm (or accept --yes flag for Forge)
  4. Download model via model_manager
  5. SHA256 verify
  6. Report success

If the user declines, InterGen still works for basic system queries
(keyword matching + template synthesis) — just no LLM inference.
"""

from __future__ import annotations

import logging
import os
import pwd
import secrets
import subprocess
import sys
from pathlib import Path

from intergen.private_state import (config_dir_path, data_dir_path, private_dir,
                                     private_write_text)

logger = logging.getLogger(__name__)


def _invoking_user() -> tuple[Path, int, int]:
    """Home dir + (uid, gid) of the user the PER-USER setup artifacts belong to.

    `intergen setup` can be launched as root — the Forge installer runs it that
    way, and so does ``sudo intergen setup``. The greeter does NOT: it runs setup
    as the user, and only the model-store write escalates, through the runner
    under org.intergenos.intergen.provision-model-storage. This function is what
    keeps the ROOT case correct, and it is reached only when euid is 0; when
    setup runs unprivileged it returns this user's own home and ids, and the
    chown helper below is a no-op on files they already own.

    The reason the root case needs it: the web-token and dispatch key are
    PER-USER.
    the session daemon (intergen.service) and panel run AS THE USER and read
    ``$HOME/.config/intergen/web-token``. If setup writes them under root's home
    (``/root``), the user-side daemon/panel can never find them — the panel shows
    "No auth token found". So when we are root and pkexec/sudo tells us who
    invoked us, target THAT user's home and hand them ownership.
    """
    if os.geteuid() == 0:
        for env in ("PKEXEC_UID", "SUDO_UID"):
            val = os.environ.get(env)
            if val:
                try:
                    pw = pwd.getpwuid(int(val))
                    if pw.pw_uid != 0:
                        return Path(pw.pw_dir), pw.pw_uid, pw.pw_gid
                except (KeyError, ValueError):
                    pass
        name = os.environ.get("SUDO_USER")
        if name:
            try:
                pw = pwd.getpwnam(name)
                if pw.pw_uid != 0:
                    return Path(pw.pw_dir), pw.pw_uid, pw.pw_gid
            except KeyError:
                pass
    return Path.home(), os.getuid(), os.getgid()


def _chown_user(path: Path, uid: int, gid: int) -> None:
    """chown ``path`` to (uid, gid); no-op on failure or when already owned."""
    try:
        st = path.stat()
        if st.st_uid != uid or st.st_gid != gid:
            os.chown(path, uid, gid)
    except OSError:
        pass


def _user_token_path() -> Path:
    home, _, _ = _invoking_user()
    return home / ".config" / "intergen" / "web-token"


# Default (current-user) locations; the generators below resolve the INVOKING
# user at runtime via _invoking_user() so pkexec/sudo setup lands per-user files
# in the caller's home, not root's.
TOKEN_PATH = config_dir_path() / "web-token"
# Where the daemon files conversations: the data home's sessions directory
# (session_manager.SESSIONS_DIR), which the session manager creates itself.
SESSIONS_DIR = data_dir_path() / "sessions"


def _generate_auth_token() -> str:
    """Generate a random web auth token and write it to disk.

    Called by 'intergen setup' after model download. The token is used
    by the web server and console for WebSocket authentication.
    """
    home, uid, gid = _invoking_user()
    token_path = home / ".config" / "intergen" / "web-token"
    token = secrets.token_hex(32)
    private_dir(token_path.parent)
    # Created 0600 rather than written 0644 and chmod-ed after: the old order
    # left the token on disk world-readable for the length of a write.
    private_write_text(token_path, token)
    # Hand the per-user file (and the dirs we may have just created as root) to
    # the invoking user so their session daemon/panel can read it.
    _chown_user(token_path, uid, gid)
    _chown_user(token_path.parent, uid, gid)
    _chown_user(token_path.parent.parent, uid, gid)
    logger.info("Web auth token generated at %s", token_path)
    return token


def _generate_dispatch_key() -> None:
    """Ensure the AI-6 per-install dispatch signing key exists (gen-on-first-run).

    Generated alongside the web-token so a freshly set-up install can mint
    privileged-dispatch approval tokens (intergen.dispatch_token). Unlike the
    web-token, this is gen-on-first-run-and-keep (ensure_*, not regenerate): the
    signing key must stay stable across daemon restarts, and an explicit rotation
    is a separate, intentional action. 0o600, ~/.config/intergen/dispatch-key.
    """
    from intergen.dispatch_token import ensure_dispatch_key
    home, uid, gid = _invoking_user()
    key_path = home / ".config" / "intergen" / "dispatch-key"
    ensure_dispatch_key(path=key_path)
    _chown_user(key_path, uid, gid)
    _chown_user(key_path.parent, uid, gid)
    logger.info("Dispatch signing key ready at %s", key_path)


def _restart_user_daemon() -> bool:
    """Turn the invoking user's intergen.service on and restart it so it loads
    the just-downloaded model — InterGen goes live with NO reboot and NO
    terminal step, and stays on at the next login.

    Turning it on is three steps, in order: unmask (turning InterGen off from
    the Enable InterGen AI application masks the unit, and a masked unit
    refuses a restart), enable (so it starts at every login), restart (so a
    running daemon loads the new model; a stopped one starts). The first step
    that fails is printed by its command and nothing after it runs. Every
    caller of setup is a person's own act (the Welcomer's button, the Enable
    InterGen AI application's ON, the command typed in a terminal; the
    Welcomer's --show-offer read returns before this), so turning the unit on
    here never undoes an OFF the person did not undo themselves.

    G3-1: the daemon detects the model + starts llama-server (and the embedding
    server, G3-5) ONCE at startup. On first boot the model isn't downloaded yet
    (the Welcomer fetches it minutes later), so without this restart the daemon
    stays mute until the user reboots. `intergen setup` is the onboarding driver,
    so it owns making InterGen live the moment the model lands.

    Runs as the INVOKING user: setup may run as root (the person's own pkexec
    or sudo) or as the person, but intergen.service is a `--user` unit, so a
    bare root `systemctl --user` would target root's (non-existent) manager.
    Under root we drop to the invoking uid/gid, with none of root's groups,
    and their XDG_RUNTIME_DIR so the user's own manager acts. On any failure
    the caller prints the commands that turn it on (_print_how_to_turn_it_on).
    """
    try:
        _, uid, gid = _invoking_user()
    except Exception:
        print("InterGen could not be turned on: the invoking user could not be read.")
        return False
    user_env = {
        "XDG_RUNTIME_DIR": f"/run/user/{uid}",
        "DBUS_SESSION_BUS_ADDRESS": f"unix:path=/run/user/{uid}/bus",
        "PATH": "/usr/bin:/bin",
    }
    for verb in ("unmask", "enable", "restart"):
        cmd = ["systemctl", "--user", verb, "intergen"]
        try:
            if os.geteuid() == 0 and uid != 0:
                # Under pkexec/sudo: drop to the invoking user so `systemctl
                # --user` reaches THEIR session manager, not root's. An empty
                # extra_groups drops root's supplementary groups too; user= and
                # group= alone leave the child holding them.
                result = subprocess.run(cmd, user=uid, group=gid, extra_groups=[],
                                        env=user_env, check=False, timeout=30)
            else:
                # Already the invoking user (plain `intergen setup` in a terminal).
                result = subprocess.run(cmd, env={**os.environ, **user_env},
                                        check=False, timeout=30)
        except Exception as e:
            logger.warning("Could not run %s: %s", " ".join(cmd), e)
            print(f"InterGen could not be turned on: {' '.join(cmd)} could not run ({e}).")
            return False
        if result.returncode != 0:
            print(f"InterGen could not be turned on: {' '.join(cmd)} failed "
                  f"(exit {result.returncode}).")
            return False
    return True


def _print_how_to_turn_it_on() -> None:
    """The commands that turn InterGen on and load its model, in order."""
    print("Turn InterGen on with:")
    print("  systemctl --user unmask intergen")
    print("  systemctl --user enable intergen")
    print("  systemctl --user restart intergen")


def _ensure_embedding_model(mm, progress_callback=None) -> None:
    """Provision the embedding model (nomic-embed-text, Apache-2.0, no license
    gate) so the daemon's Layer-2 semantic matcher has a backend (G3-5).

    Onboarding previously downloaded ONLY the main chat model, so the embedding
    GGUF was never fetched → the daemon logged "no embedding backend available"
    for every intent and semantic routing ran permanently degraded. Small
    (~150 MB) and idempotent (no-op if already present+verified). Best-effort:
    a failure only degrades semantic routing to the keyword/LLM fallback, never
    blocks setup.
    """
    try:
        embed = mm.get_embedding_model()
        if embed.downloaded:
            return
        print()
        print(f"Downloading embedding model ({embed.name}, ~{embed.size_gb:.1f} GB)…")
        if mm.provision_model(embed, progress_callback=progress_callback):
            print()
            print("Embedding model ready — semantic intent matching enabled.")
        else:
            print()
            print("Embedding model did not verify — semantic matching will use "
                  "the keyword/LLM fallback.")
    except Exception as e:
        print(f"(embedding model optional — skipped: {e})")


def _model_source_hosts(mm, model) -> list[str]:
    """The hosts the downloader will actually contact, in the order it uses.

    Derived from the live URLs rather than hard-coded, so the preflight can
    never check a different place than the download goes to. Falls back to the
    known source hosts if the model manager's URL builders are not where this
    expects them.
    """
    from urllib.parse import urlparse

    hosts: list[str] = []
    for attr in ("_mirror_url", "_huggingface_url"):
        url_fn = getattr(mm, attr, None)  # don't hard-couple to private methods
        if url_fn is None:
            continue
        try:
            netloc = urlparse(url_fn(model)).netloc
            if netloc:
                hosts.append(netloc.split("@")[-1].split(":")[0])
        except Exception:  # noqa: BLE001 — preflight must not crash setup
            pass
    if not hosts:  # defensive fallback to the known source hosts
        from intergen.net_diagnostics import MODEL_SOURCE_HOSTS
        hosts = list(MODEL_SOURCE_HOSTS)
    return hosts


def _probe_model_sources(mm, model, timeout: float = 4.0):
    """Is a model download source reachable, and if not, WHY?

    The model download fail-closes when the machine cannot reach a source, so
    the friendly thing is to detect that BEFORE recording license acceptance
    or starting a doomed download. What matters as much as detecting it is
    saying the right thing about it.

    This used to return a bare True/False and the caller printed "you may not
    be online yet — join WiFi" for every False. That covered two different
    machines: one with no network at all, and one whose network works fine
    but whose name server does not answer. The second user was being told to
    join a network they were already on. So the check now returns the CAUSE,
    from intergen.net_diagnostics — the same module the Welcomer's page uses,
    so the two surfaces cannot describe the same machine differently.

    Returns a net_diagnostics.ProbeResult.
    """
    from intergen import net_diagnostics

    return net_diagnostics.probe_hosts(
        _model_source_hosts(mm, model), timeout=timeout)


def _is_discrete_for(tier) -> bool:
    """Whether the detected card counts as a discrete accelerator.

    Reuses the hardware detector's own test rather than re-deriving one, so the
    ladder and tier assignment can never disagree about the same card.
    """
    try:
        from intergen.hardware import HardwareDetector
        return HardwareDetector()._is_discrete_capable(tier.gpu_vendor,
                                                       tier.gpu_vram_mb)
    except Exception:
        return False


_TIER_BLURB = {
    1: "2B — runs on any box, fastest replies, smallest download",
    2: "9B — the model InterGen is designed around",
    3: "35B — the largest model, for cards that can hold it",
}


def _choose_tier(offer, *, auto_yes: bool, home):
    """Ask which model to install; return the chosen tier, or None to stop.

    Returns None ONLY when the user chooses to install NVIDIA's drivers first —
    setup then exits without installing anything, and re-running it re-offers
    the ladder against the newly readable card.
    """
    from intergen import model_choice
    from intergen.interfaces.types import HardwareTierLevel

    if offer.advisory:
        print(offer.advisory_text)
        print()

    # Non-interactive (the Welcomer runs `intergen setup --yes`): honour a
    # choice the user already made, else the most capable model that fits. The
    # Welcomer is where the choice gets presented in that flow.
    if auto_yes:
        remembered = model_choice.load_choice(home)
        if remembered is not None and remembered in offer.tiers:
            print(f"  Using your saved choice: tier {remembered.value}.")
            return remembered
        return offer.tiers[0]

    if not offer.is_choice and not offer.advisory:
        return offer.tiers[0]

    print("This box can run:")
    options = []
    for t in offer.tiers:
        options.append(t)
        print(f"  {len(options)}. {_TIER_BLURB.get(int(t.value), t.name)}")
    extra_install_drivers = None
    if offer.advisory:
        extra_install_drivers = len(options) + 1
        print(f"  {extra_install_drivers}. Install NVIDIA's drivers first — "
              f"stop here, install them, reboot, and run setup again")
    print()
    default = 1
    while True:
        raw = input(f"Which would you like? [{default}] ").strip()
        if not raw:
            return options[default - 1]
        try:
            pick = int(raw)
        except ValueError:
            print("Enter the number of one of the choices above.")
            continue
        if extra_install_drivers is not None and pick == extra_install_drivers:
            print()
            print("Nothing was installed. Install NVIDIA's drivers with the "
                  "package manager, reboot, then run 'intergen setup' again.")
            return None
        if 1 <= pick <= len(options):
            return options[pick - 1]
        print("Enter the number of one of the choices above.")


def report_offer() -> int:
    """Print what this box can run as JSON, for the Welcomer's setup flow.

    Read-only and unprivileged — it detects hardware and reads the GPU driver
    binding, nothing more. The Welcomer is a GTK app that deliberately does not
    import the intergen package, so it asks over this thin process boundary.
    """
    import json as _json
    from intergen import model_choice
    try:
        from intergen.hardware import HardwareDetector
        det = HardwareDetector()
        tier = det.detect()
        offer = model_choice.build_offer(
            is_discrete=det._is_discrete_capable(tier.gpu_vendor,
                                                 tier.gpu_vram_mb),
            vram_mb=tier.gpu_vram_mb,
        )
        payload = offer.to_status()
        payload["detected_tier"] = int(tier.tier.value)
        payload["gpu_model"] = tier.gpu_model or ""
        remembered = model_choice.load_choice(_invoking_user()[0])
        payload["saved_choice"] = (int(remembered.value)
                                   if remembered is not None else None)
    except Exception as e:
        print(_json.dumps({"error": str(e)}))
        return 1
    print(_json.dumps(payload, indent=2))
    return 0


def report_provision_failure(reason: str | None) -> list[str]:
    """The lines to print when the model DOWNLOADED but the install was refused.

    Kept separate from the download-failure reporting because the two are
    different events with different next steps. A refused install leaves a
    verified file in a staging directory that is about to be discarded; what the
    user needs to know is that nothing is wrong with the download and that
    running setup again and authenticating finishes the job.

    The last line is a stable marker rather than prose. The greeter reads this
    process's output, and a caller that has to match sentences to know what
    happened breaks the moment a sentence is reworded.
    """
    lines: list[str] = []
    if reason == "runner-missing":
        lines.append(
            "The model downloaded, but the privileged installer could not be "
            "run, so it was not installed.")
        lines.append(
            "The file /usr/bin/intergen-model-setup-runner is missing or not "
            "executable; the intergen package installs it.")
        lines.append("intergen-setup: result=provisioning-runner-missing")
        return lines
    if reason == "dispatcher-refused":
        lines.append(
            "The model downloaded, but the privileged installer refused to "
            "install it, so it was not installed.")
        lines.append(
            "The reason it gave is in the lines above and in the system log; a "
            "checksum that did not match on the root side is the usual one.")
        lines.append("intergen-setup: result=provisioning-dispatcher-refused")
        return lines
    # "not-authorized", and anything unrecognised: the honest general case is
    # still that the download succeeded and the install did not.
    lines.append(
        "The model downloaded, but the administrator authentication for "
        "installing it was not given, so it was not installed.")
    lines.append(
        "Run setup again and enter the administrator password when it asks:")
    lines.append("  intergen setup")
    lines.append("intergen-setup: result=provisioning-refused")
    return lines


def run_setup(*, auto_yes: bool = False, tier_override: int | None = None) -> bool:
    """Run the interactive setup flow.

    Args:
        auto_yes: Skip confirmation prompt (for Forge installer).
        tier_override: Force a specific tier (1, 2, or 3) instead of auto-detect.

    Returns:
        True if setup completed successfully.
    """
    print("InterGen Setup")
    print("=" * 50)
    print()

    # Step 1: Hardware detection
    print("Detecting hardware...")
    try:
        from intergen.hardware import HardwareDetector
        detector = HardwareDetector()
        tier = detector.detect()
    except Exception as e:
        print(f"Hardware detection failed: {e}")
        return False

    print(f"  RAM:   {tier.ram_gb:.1f} GB")
    print(f"  GPU:   {tier.gpu_vendor or 'None detected'}"
          f"{' (' + tier.gpu_model + ')' if tier.gpu_model else ''}")
    print(f"  Tier:  {tier.tier.value}")
    print()

    # Step 1.5: what this box can run, and let the user pick.
    #
    # The machine reports capability; the person decides. An explicit --tier
    # wins outright (it IS the user deciding, from the Welcomer or the command
    # line). Otherwise, when more than one model fits, ask — and when an NVIDIA
    # card is present without NVIDIA's driver, say plainly that capability
    # cannot be read and offer the 2B now or drivers first.
    from intergen import model_choice
    home, uid, gid = _invoking_user()
    offer = model_choice.build_offer(
        is_discrete=_is_discrete_for(tier),
        vram_mb=tier.gpu_vram_mb,
    )
    if not tier_override:
        chosen_tier = _choose_tier(offer, auto_yes=auto_yes, home=home)
        if chosen_tier is None:
            # The user asked to install drivers first rather than proceed.
            return True
        # Record ONLY a choice a person actually made.
        #
        # Under --yes nobody was asked: _choose_tier returns the remembered
        # choice, or the top of the ladder when there is none. Writing that
        # back stamps an automatic pick with a username and a timestamp and
        # gives it the same standing as a decision — and because a later
        # unattended run honours whatever is recorded, one such write can
        # outrank what the person actually chose and quietly install a
        # different model than they asked for. Measured on a real machine
        # (2026-07-31): a record reading tier 1 sat beside a store holding
        # the tier-2 model the operator had picked and which was serving,
        # leaving that machine primed to downgrade itself on its next
        # unattended setup. An automatic pick is not a preference; it reads
        # one, it does not create one.
        if not auto_yes:
            model_choice.record_choice(chosen_tier, home=home,
                                       advisory_shown=offer.advisory)
            _chown_user(model_choice.choice_path(home), uid, gid)
        # When the pick matches what the box detected, resolution stays on the
        # one shared path (model_manager.resolve_for_detected) that the daemon
        # uses at engine start — it carries the detector's within-tier
        # adjustments and the unpinned-model cap, and setup offering a different
        # model than the daemon will load is the engine-never-starts dead-end.
        #
        # Any OTHER pick is honoured LITERALLY. That covers both directions and
        # both matter: a user on a big card asking for the small model, and a
        # ladder that is narrower than detection thought — an NVIDIA card on the
        # open-source driver is told only the 2B is on offer, so the 2B is what
        # must install. Falling back to the detected recommendation there would
        # download a model the user was never offered.
        if chosen_tier != tier.tier:
            tier_override = int(chosen_tier.value)
    else:
        # An explicit --tier IS the user deciding — it is exactly how the
        # Welcomer hands over the model picked on its card. Record it for the
        # same reason the interactive path records its pick: so a later run
        # honours the choice instead of re-deciding for them.
        #
        # Without this the graphical path — the one a new user actually takes —
        # never wrote a preference at all. A user who deliberately picked the
        # smaller model on capable hardware had that wish forgotten, and the
        # next unattended run would resolve to the most capable model on offer
        # instead, which is the opposite of what they asked for. Found by
        # running the graphical flow end to end and looking for the record it
        # was supposed to leave (2026-07-31).
        from intergen.interfaces.types import HardwareTierLevel
        try:
            picked = HardwareTierLevel(int(tier_override))
        except (TypeError, ValueError):
            picked = None
        if picked is not None:
            model_choice.record_choice(picked, home=home,
                                       advisory_shown=offer.advisory)
            _chown_user(model_choice.choice_path(home), uid, gid)

    # Step 2: Determine model
    try:
        from intergen.model_manager import ModelManager
        mm = ModelManager()
        if tier_override:
            from intergen.interfaces.types import HardwareTierLevel
            effective_tier = HardwareTierLevel(tier_override)
            print(f"  Installing the tier-{tier_override} model.")
            model = mm.get_model_for_tier(effective_tier)
        else:
            # The ONE shared model-resolution path
            # (model_manager.resolve_for_detected), used identically by the daemon
            # at engine-start (dbus_daemon.py) — so `intergen setup` offers EXACTLY
            # the model the daemon will run. It honors the detector's within-tier
            # CPU-only adjustment (an integrated-GPU Tier 2 box gets the 2B, not the
            # 9B, for usable latency) and the unpinned->highest-pinned cap, both of
            # which a bare get_model_for_tier(tier) lookup discards. Divergence here
            # is the ge9b-01 engine-never-starts dead-end.
            model = mm.resolve_for_detected(tier)
    except Exception as e:
        print(f"Model selection failed: {e}")
        return False

    if model is None:
        print("No model available for this tier.")
        return False

    # Check if already downloaded
    if model.downloaded:
        print(f"Model already downloaded: {model.name}")
        print(f"  Path: {model.local_path}")
        print()
        record_ok, record_message = mm.verify_system_license_record(model)
        print(record_message)
        if not record_ok:
            print("Model record verification refused; setup did not complete.")
            print("intergen-setup: result=record-verification-refused")
            return False
        _generate_auth_token()
        _generate_dispatch_key()
        print("Web auth token generated.")
        print()
        _ensure_embedding_model(mm)  # G3-5: backfill embedding model if missing
        # Re-running setup with the model already present also turns InterGen
        # on and (re)loads it: the restart heals a daemon that booted before
        # the model existed and is stuck mute (G3-1). Harmless if it's already
        # serving.
        if _restart_user_daemon():
            print("InterGen is on and restarted: model loaded, and it starts at "
                  "every login. InterGen is ready.")
        else:
            print("The model is ready, but InterGen could not be turned on.")
            _print_how_to_turn_it_on()
        return True

    # Connectivity preflight: the model store is empty and we are about to
    # download. If NO source is reachable — the "set up InterGen before
    # joining WiFi" case — stop NOW with an actionable message instead of
    # recording license acceptance and dead-ending in a fail-closed download.
    # Returns False (NOT a deliberate user skip): setup did not complete, so
    # the exit code is non-zero and the Welcomer correctly shows "didn't
    # finish" rather than a false "ready".
    probe = _probe_model_sources(mm, model)
    if not probe.reachable:
        from intergen import net_diagnostics

        print()
        print("InterGen needs to download its model "
              f"(~{model.size_gb:.1f} GB), and no download source can be "
              "reached right now.")
        print()
        print(net_diagnostics.cause_headline(probe.cause))
        print(net_diagnostics.cause_detail(probe.cause))
        if net_diagnostics.cause_is_name_resolution(probe.cause):
            print()
            print("The Finding Websites page of the InterGenOS Welcomer lets "
                  "you choose a different name server:")
            print("  intergen-welcome --force")
        print()
        print("Then run setup again:")
        print("  intergen setup")
        return False

    # Step 3: Confirm download
    print(f"Recommended model: {model.name}")
    print(f"  Quantization:    {model.quant}")
    print(f"  Download size:   ~{model.size_gb:.1f} GB")
    # Where the download goes, in the order it tries the sources (the model
    # manager's one list), and what the reachability check above contacted:
    # net_diagnostics.probe_hosts stops at the first host that answers.
    for n, (label, url) in enumerate(mm.download_sources(model), 1):
        head = "  Downloaded from:" if n == 1 else ""
        when = "" if n == 1 else ", only if the one above fails"
        print(f"{head:<19}{n}. {label}{when}: {url}")
    hosts = _model_source_hosts(mm, model)
    if hosts:
        later = (f", and {', then '.join(hosts[1:])} only if {hosts[0]} did "
                 f"not answer" if len(hosts) > 1 else "")
        print(f"  Checked first:   setup contacted {hosts[0]} to see that a "
              f"source can be reached{later}.")
    print()

    if not auto_yes:
        print("InterGen needs this model for AI-powered responses.")
        print("Without it, InterGen can still handle basic system queries")
        print("(hostname, disk space, services) but capability will be limited")
        print("until the model is available.")
        if os.geteuid() != 0:
            print()
            print("The model installs into the system-wide store")
            print("(/var/lib/intergen/models, root-owned read-only).")
            print("You'll be asked to authenticate once to complete the install.")
        print()
        response = input("Download now? [Y/n] ").strip().lower()
        if response in ("n", "no"):
            print()
            print("Setup skipped. You can run 'intergen setup' anytime to download.")
            print("InterGen will still handle basic system requests.")
            return True  # Not a failure — user chose to skip

    # Step 3.5: License acceptance. model_manager refuses to download a
    # license-gated model (Qwen → Tongyi-Qianwen) until acceptance is on record,
    # and delegates the show-license / consent / record flow to this CLI layer.
    # Without this the download dead-ends with "License not accepted" and no way
    # to accept.
    if not mm.check_license_acceptance(model):
        from intergen.model_manager import (
            _model_license_ref, QWEN_LICENSE_REF, QWEN_LICENSE_URL,
        )
        license_ref = _model_license_ref(model)
        license_url = (QWEN_LICENSE_URL if license_ref == QWEN_LICENSE_REF
                       else f"the {model.repo_id} model card")
        print()
        print(f"{model.name} is distributed under the {license_ref} license.")
        print(f"  Review the terms: {license_url}")
        if auto_yes:
            accepted = True  # Forge/--yes: consent is given via the install flow
        else:
            accepted = input(
                f"Do you accept the {license_ref} license terms? [y/N] "
            ).strip().lower() in ("y", "yes")
        if not accepted:
            print()
            print("License not accepted — InterGen cannot install this model.")
            print("InterGen will still handle basic system requests; rerun")
            print("'intergen setup' anytime to accept and download.")
            return True  # user declined acceptance — not a crash
        mm.record_license_acceptance(model, accepted_by=os.environ.get("USER", ""))
        print("License accepted and recorded.")

    # Step 4: Download
    print()
    print(f"Downloading {model.name} ({model.size_gb:.1f} GB)...")

    def progress(downloaded: int, total: int) -> None:
        if total > 0:
            pct = downloaded / total * 100
            bar_width = 40
            filled = int(bar_width * downloaded / total)
            bar = "█" * filled + "░" * (bar_width - filled)
            mb = downloaded / (1024 * 1024)
            total_mb = total / (1024 * 1024)
            print(f"\r  [{bar}] {pct:.0f}% ({mb:.0f}/{total_mb:.0f} MB)", end="", flush=True)

    try:
        success = mm.provision_model(model, progress_callback=progress)
    except Exception as e:
        print(f"\nDownload failed: {e}")
        return False

    print()

    if not success:
        # A refused INSTALL is not a failed download. The model manager records
        # which happened; ask it first, because the download-failure reporting
        # below has no answer for this case and used to fall through to its
        # catch-all and tell the user the download had not finished when the
        # file was already on disk.
        provision_reason = getattr(mm, "last_provision_failure", None)
        if provision_reason is not None:
            print()
            for line in report_provision_failure(provision_reason):
                print(line)
            return False

        # Say which failure it actually was. This printed "SHA256
        # verification did not pass" for every kind of failure, including the
        # ones where nothing was ever downloaded to verify — a user whose name
        # server stopped answering mid-setup was told their model was
        # corrupt. The model manager records what it saw; this reports it.
        from intergen import net_diagnostics

        reason = getattr(mm, "last_download_failure", None)
        print()
        if reason == "pin-mismatch":
            print("Download failed — the file that arrived did not match its "
                  "published checksum, so it was discarded.")
            print("Please try again: intergen setup")
        elif reason in (net_diagnostics.NAME_RESOLUTION,
                        net_diagnostics.NO_LINK,
                        net_diagnostics.NO_ROUTE):
            print("The download did not finish.")
            print(net_diagnostics.cause_headline(reason))
            print(net_diagnostics.cause_detail(reason))
            if net_diagnostics.cause_is_name_resolution(reason):
                print()
                print("The Finding Websites page of the InterGenOS Welcomer "
                      "lets you choose a different name server:")
                print("  intergen-welcome --force")
            print()
            print("Then run setup again:")
            print("  intergen setup")
        else:
            print("The download did not finish, and the reason was not one "
                  "this setup could identify.")
            print("Please try again: intergen setup")
        return False

    # Step 5: Verify
    print(f"SHA256 verified: {model.sha256[:16]}...")
    print(f"Model saved to: {model.local_path}")
    print()

    _generate_auth_token()
    _generate_dispatch_key()
    print("Web auth token generated.")
    print()
    _ensure_embedding_model(mm, progress)  # G3-5: embedding backend for semantics
    print()

    print("InterGen is ready.")
    print()
    # The daemon loads its model ONCE at startup with no auto-reload, so a
    # freshly-downloaded model needs a RESTART (`start` is a no-op on the
    # already-running unit), after the unmask and the enable that turn it on.
    # Do it for the user — onboarding is one-click / no-terminal, so a printed
    # "go run systemctl" leaves InterGen mute (G3-1).
    if _restart_user_daemon():
        print("InterGen is on and restarted: the new model is live now, and it "
              "starts at every login. No reboot needed.")
    else:
        print("InterGen could not be turned on to load the new model.")
        _print_how_to_turn_it_on()

    return True


def main() -> None:
    """CLI entry point for 'intergen setup'."""
    if "--show-offer" in sys.argv:
        sys.exit(report_offer())
    auto_yes = "--yes" in sys.argv or "-y" in sys.argv
    tier_override = None

    for arg in sys.argv:
        if arg.startswith("--tier="):
            try:
                tier_override = int(arg.split("=")[1])
            except ValueError:
                pass

    success = run_setup(auto_yes=auto_yes, tier_override=tier_override)
    sys.exit(0 if success else 1)


if __name__ == "__main__":
    main()
