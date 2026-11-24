# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 InterGenJLU
#
# private_session_bus.sh: the piece a runner of this tree's suites sources, so
# that what it runs reaches no installed service through the session bus and it
# can say so. The project-root conftest gives every pytest run a bus of its own
# (intergen/tests/private_session_bus.py); this file is the same guarantee for
# the runner around it, checked before the first case and readable after it.
#
#   . intergen/tests/private_session_bus.sh
#
#   igos_bus_private_run COMMAND [ARG...]
#       Runs COMMAND on a session bus of its own that can activate nothing: the
#       bus daemon gets a scratch HOME and XDG environment, COMMAND gets the
#       caller's environment with the bus's address and no display (DISPLAY and
#       WAYLAND_SOCKET removed, WAYLAND_DISPLAY naming a path that does not
#       exist, since an unset WAYLAND_DISPLAY still reaches the person's display
#       by the default name wayland-0) and a runtime directory of its own in
#       XDG_RUNTIME_DIR (the person's is where every client finds their session
#       bus, user manager and display by name), and a system bus of its own in
#       DBUS_SYSTEM_BUS_ADDRESS (a second bus of the same configuration, so no
#       client finds the machine's at /run/dbus/system_bus_socket; the suite's
#       floor puts the system manager's stand-in on its own), and a GnuPG home
#       of its own in GNUPGHOME (GnuPG finds a home's agent by a path built from
#       the uid, whatever XDG_RUNTIME_DIR says, and with no GNUPGHOME the
#       default home's is the person's own agent socket,
#       /run/user/<uid>/gnupg/S.gpg-agent), whose agent is ended and whose
#       socket directory there is removed when COMMAND returns. igos_bus_entry_check runs in COMMAND's
#       environment first and COMMAND does not start unless it passes (exit 97);
#       the environment handed on is then printed whole to standard error. The
#       account's assistant state is read before and after, and the verdict,
#       UNCHANGED or CHANGED, is written to standard error. Returns COMMAND's
#       exit status.
#   igos_bus_entry_check
#       0 when the bus in DBUS_SESSION_BUS_ADDRESS can activate no name, its
#       daemon runs on scratch bases (neither the account's home nor one of its
#       XDG bases, nor inside one), and no display can be reached (DISPLAY names
#       no X server's socket; WAYLAND_DISPLAY names no socket, and when it is
#       unset the default wayland-0 does not exist), DBUS_SYSTEM_BUS_ADDRESS
#       names a bus that is not the machine's, can activate nothing and runs
#       its daemon on scratch bases, XDG_RUNTIME_DIR names a
#       directory of this account's alone that is neither the person's
#       (/run/user/<uid>) nor inside it, and the suite's floor refuses, from this
#       environment, a connection to each path the person's session is known by
#       (the session bus, the user manager, the Wayland and X displays, the
#       machine's system bus), each
#       proved on a line of its own; otherwise 1, with the reason on standard
#       error. The bus itself is asked, never a configuration file.
#   igos_bus_positive_control
#       0 when the entry check refuses a bus on the standard session
#       configuration, refuses a bus that can activate com.intergenos.InterGen
#       (a scratch activation file, so the control holds on any machine),
#       refuses an unset WAYLAND_DISPLAY beside a wayland-0 socket (a scratch
#       runtime directory), passes the environment igos_bus_private_run hands
#       on, refuses the person's own runtime directory, and refuses the
#       machine's own system bus; each arm's verdict on stdout.
#   igos_account_state_read FILE [HOME]
#       Writes a reading of the account's assistant state to FILE: memory.db,
#       the log, the glass ledger and the dispatch key, each with its sha256,
#       line count, size and modification time, or "absent". HOME defaults to
#       the account's home from the password database, never the environment's.
#   igos_account_state_compare BEFORE AFTER
#       0 when the two readings are equal; otherwise 1, the differences on stdout.
#
# Needs bash, dbus-daemon, dbus-run-session and dbus-send (all from dbus).

IGOS_BUS_SH=$(realpath "${BASH_SOURCE[0]}")

# The configuration of a bus that listens in the directory given: no service
# directory, no include. Byte-for-byte the configuration private_session_bus.py
# writes (a case in test_the_suite_reaches_no_installed_service.py holds the
# two equal).
igos_bus__config() {
  cat <<EOF
<!DOCTYPE busconfig PUBLIC
 "-//freedesktop//DTD D-Bus Bus Configuration 1.0//EN"
 "http://www.freedesktop.org/standards/dbus/1.0/busconfig.dtd">
<!-- A session bus that can activate nothing: no service directory, no
     include. A call to a name nobody owns fails as unknown and starts
     nothing. Written by intergen/tests/private_session_bus.py and .sh alike. -->
<busconfig>
  <type>session</type>
  <listen>unix:dir=$1</listen>
  <auth>EXTERNAL</auth>
  <policy context="default">
    <allow send_destination="*" eavesdrop="true"/>
    <allow eavesdrop="true"/>
    <allow own="*"/>
  </policy>
</busconfig>
EOF
}

igos_bus__account_home() {
  getent passwd "$(id -u)" | cut -d: -f6
}

# A directory short enough for a socket inside it (a unix socket's path is
# limited to 107 bytes), readable by its owner alone; PREFIX names it
# (igos-bus by default).
igos_bus__socket_dir() {  # igos_bus__socket_dir [PREFIX]
  local parent=${TMPDIR:-/tmp}
  [ "${#parent}" -le 48 ] || parent=/tmp
  mktemp -d "$parent/${1:-igos-bus}-XXXXXXXX"
}

igos_bus__call() {  # igos_bus__call ADDRESS METHOD [ARG...]
  local address=$1 method=$2
  shift 2
  dbus-send --bus="$address" --print-reply --dest=org.freedesktop.DBus \
    /org/freedesktop/DBus "org.freedesktop.DBus.$method" "$@"
}

# 0 when VALUE is set, absolute, and neither is, contains nor lies inside the
# account's home's four XDG bases (state_isolation.base_is_private's rule).
igos_bus__base_is_private() {
  local value=$1 home base resolved
  case $value in /*) ;; *) return 1 ;; esac
  home=$(realpath -m "$(igos_bus__account_home)")
  resolved=$(realpath -m "$value")
  for base in "$home/.local/state" "$home/.local/share" "$home/.cache" "$home/.config"; do
    base=$(realpath -m "$base")
    [ "$resolved" = "$base" ] && return 1
    case $resolved/ in "$base"/*) return 1 ;; esac
    case $base/ in "$resolved"/*) return 1 ;; esac
  done
  return 0
}

igos_bus_entry_check() {
  local address=${DBUS_SESSION_BUS_ADDRESS:-} reply names pid variable value
  if [ -z "$address" ]; then
    echo "igos_bus_entry_check: REFUSED: no session bus address is set, and a client would read the account's own bus instead" >&2
    return 1
  fi
  if ! reply=$(igos_bus__call "$address" ListActivatableNames 2>&1); then
    echo "igos_bus_entry_check: REFUSED: the bus at $address did not say what it can activate: $reply" >&2
    return 1
  fi
  names=$(printf '%s\n' "$reply" | sed -n 's/^ *string "\(.*\)"$/\1/p' | grep -vx 'org.freedesktop.DBus' | sort | tr '\n' ' ')
  if [ -n "$names" ]; then
    echo "igos_bus_entry_check: REFUSED: the bus at $address can activate ${names% }" >&2
    return 1
  fi
  pid=$(igos_bus__call "$address" GetConnectionUnixProcessID string:org.freedesktop.DBus 2>/dev/null | sed -n 's/^ *uint32 \([0-9]*\)$/\1/p')
  if [ -z "$pid" ] || [ ! -r "/proc/$pid/environ" ]; then
    echo "igos_bus_entry_check: REFUSED: the environment of the bus daemon at $address cannot be read" >&2
    return 1
  fi
  for variable in HOME XDG_CONFIG_HOME XDG_DATA_HOME XDG_STATE_HOME XDG_CACHE_HOME; do
    value=$(tr '\0' '\n' < "/proc/$pid/environ" | sed -n "s/^$variable=//p" | head -n 1)
    if ! igos_bus__base_is_private "$value"; then
      echo "igos_bus_entry_check: REFUSED: the bus daemon at $address (pid $pid) runs with $variable='$value', which is not scratch state" >&2
      return 1
    fi
  done
  igos_bus__system_check || return 1
  igos_bus__display_check || return 1
  igos_bus__runtime_check || return 1
  igos_bus__path_proof || return 1
  echo "igos_bus_entry_check: PASS: the bus at $address can activate nothing, its daemon (pid $pid) runs on scratch bases, the system bus is not the machine's, no display can be reached, the runtime directory is private and each path of the person's session is refused" >&2
  return 0
}

# 0 when DBUS_SYSTEM_BUS_ADDRESS names a bus that is not the machine's (a
# client takes /run/dbus/system_bus_socket when it is unset), that can activate
# nothing and whose daemon runs on scratch bases; the proof on standard error.
igos_bus__system_check() {
  local address=${DBUS_SYSTEM_BUS_ADDRESS:-} machine socket reply names pid variable value
  machine=$(realpath -m /run/dbus/system_bus_socket)
  if [ -z "$address" ]; then
    echo "igos_bus_entry_check: REFUSED: no system bus address is set, so a client reads the machine's own system bus at $machine" >&2
    return 1
  fi
  socket=$(printf '%s\n' "$address" | tr ';,' '\n\n' | sed -n 's/^\(unix:\)\{0,1\}path=//p' | head -n 1)
  if [ -n "$socket" ] && [ "$(realpath -m "$socket")" = "$machine" ]; then
    echo "igos_bus_entry_check: REFUSED: DBUS_SYSTEM_BUS_ADDRESS=$address is the machine's own system bus" >&2
    return 1
  fi
  if ! reply=$(igos_bus__call "$address" ListActivatableNames 2>&1); then
    echo "igos_bus_entry_check: REFUSED: the system bus at $address did not say what it can activate: $reply" >&2
    return 1
  fi
  names=$(printf '%s\n' "$reply" | sed -n 's/^ *string "\(.*\)"$/\1/p' | grep -vx 'org.freedesktop.DBus' | sort | tr '\n' ' ')
  if [ -n "$names" ]; then
    echo "igos_bus_entry_check: REFUSED: the system bus at $address can activate ${names% }" >&2
    return 1
  fi
  pid=$(igos_bus__call "$address" GetConnectionUnixProcessID string:org.freedesktop.DBus 2>/dev/null | sed -n 's/^ *uint32 \([0-9]*\)$/\1/p')
  if [ -z "$pid" ] || [ ! -r "/proc/$pid/environ" ]; then
    echo "igos_bus_entry_check: REFUSED: the environment of the system bus daemon at $address cannot be read" >&2
    return 1
  fi
  for variable in HOME XDG_CONFIG_HOME XDG_DATA_HOME XDG_STATE_HOME XDG_CACHE_HOME; do
    value=$(tr '\0' '\n' < "/proc/$pid/environ" | sed -n "s/^$variable=//p" | head -n 1)
    if ! igos_bus__base_is_private "$value"; then
      echo "igos_bus_entry_check: REFUSED: the system bus daemon at $address (pid $pid) runs with $variable='$value', which is not scratch state" >&2
      return 1
    fi
  done
  echo "igos_bus_entry_check: entry proof, the system bus by its variable: DBUS_SYSTEM_BUS_ADDRESS=$address can activate nothing and its daemon (pid $pid) runs on scratch bases, not the machine's $machine" >&2
}

# 0 when XDG_RUNTIME_DIR is a directory of this account's alone that is neither
# the person's runtime directory nor inside it; the proof on standard error.
igos_bus__runtime_check() {
  local value=${XDG_RUNTIME_DIR:-} person real
  person=$(realpath -m "/run/user/$(id -u)")
  if [ -z "$value" ] || [[ $value != /* ]]; then
    echo "igos_bus_entry_check: REFUSED: XDG_RUNTIME_DIR is '$value', so a client takes the person's $person" >&2
    return 1
  fi
  real=$(realpath -m "$value")
  if [ "$real" = "$person" ] || [[ $real == "$person"/* ]]; then
    echo "igos_bus_entry_check: REFUSED: XDG_RUNTIME_DIR=$value is the person's runtime directory or inside it, where their session bus, user manager and display are found by name" >&2
    return 1
  fi
  if [ ! -d "$real" ] || [ "$(stat -c %u "$real")" != "$(id -u)" ] || [ $(( 0$(stat -c %a "$real") & 077 )) -ne 0 ]; then
    echo "igos_bus_entry_check: REFUSED: XDG_RUNTIME_DIR=$value is not a directory of this account's alone" >&2
    return 1
  fi
  echo "igos_bus_entry_check: entry proof, the runtime directory by its variable: XDG_RUNTIME_DIR=$value is this account's alone, not the person's $person" >&2
}

# 0 when the suite's floor (private_session_bus.py, beside this file) refuses,
# from this environment, a connection to each path the person's session is
# known by; a line each on standard error. The probe holds the floor's hook and
# connects: each connection is refused on its audit event, before it is made.
igos_bus__path_proof() {
  local tree out line
  tree=$(dirname "$(dirname "$(dirname "$IGOS_BUS_SH")")")
  if ! out=$(python3 -I -c '
import sys
sys.path.insert(0, sys.argv[1])
from intergen.tests import private_session_bus as floor
sys.addaudithook(floor._refuse_what_reaches_the_persons_session)
try:
    lines = floor.prove_refused_by_path()
except floor.PrivateBusRefused as exc:
    sys.exit(str(exc))
print("\n".join(lines))' "$tree" 2>&1); then
    echo "igos_bus_entry_check: REFUSED: ${out:-the path proof of the floor did not run}" >&2
    return 1
  fi
  while IFS= read -r line; do
    echo "igos_bus_entry_check: $line" >&2
  done <<< "$out"
}

# 0 when no display can be reached from this environment; otherwise 1 and why.
igos_bus__display_check() {
  local runtime=${XDG_RUNTIME_DIR:-/run/user/$(id -u)} number wayland
  if [ -n "${DISPLAY:-}" ]; then
    number=${DISPLAY#*:}; number=${number%%.*}
    if [ -S "/tmp/.X11-unix/X$number" ] || { command -v ss > /dev/null && ss -xlnH 2>/dev/null | grep -q "@/tmp/.X11-unix/X$number "; }; then
      echo "igos_bus_entry_check: REFUSED: DISPLAY=$DISPLAY names an X server's socket" >&2
      return 1
    fi
  fi
  if [ -n "${WAYLAND_SOCKET:-}" ]; then
    echo "igos_bus_entry_check: REFUSED: WAYLAND_SOCKET=$WAYLAND_SOCKET hands on a display connection" >&2
    return 1
  fi
  if [ -z "${WAYLAND_DISPLAY:-}" ]; then
    if [ -e "$runtime/wayland-0" ]; then
      echo "igos_bus_entry_check: REFUSED: WAYLAND_DISPLAY is unset, so the default name reaches $runtime/wayland-0" >&2
      return 1
    fi
  else
    case $WAYLAND_DISPLAY in /*) wayland=$WAYLAND_DISPLAY ;; *) wayland=$runtime/$WAYLAND_DISPLAY ;; esac
    if [ -e "$wayland" ]; then
      echo "igos_bus_entry_check: REFUSED: WAYLAND_DISPLAY=$WAYLAND_DISPLAY names $wayland, which exists" >&2
      return 1
    fi
  fi
  return 0
}

igos_account_state_read() {  # igos_account_state_read FILE [HOME]
  local out=$1 home=${2:-$(igos_bus__account_home)} path
  : > "$out" || return 1
  for path in "$home/.local/share/intergen/memory.db" "$home/.local/state/intergen/intergen.log" \
              "$home/.local/state/intergen/glass.jsonl" "$home/.config/intergen/dispatch-key"; do
    if [ -e "$path" ]; then
      printf '%s sha256=%s lines=%s size=%s mtime=%s\n' "$path" \
        "$(sha256sum < "$path" | cut -d' ' -f1)" "$(wc -l < "$path")" \
        "$(stat -c %s "$path")" "$(stat -c %.9Y "$path")" >> "$out"
    else
      printf '%s absent\n' "$path" >> "$out"
    fi
  done
}

igos_account_state_compare() {  # igos_account_state_compare BEFORE AFTER
  diff -- "$1" "$2"
}

# Ends the agent of the GnuPG home given and removes its socket directory,
# which GnuPG keeps under /run/user/<uid>/gnupg and which outlives the home.
igos_bus__gnupg_end() {  # igos_bus__gnupg_end HOME
  command -v gpgconf > /dev/null || return 0
  gpgconf --homedir "$1" --kill all \
    || echo "igos_bus_private_run: gpgconf --kill all for the command's GnuPG home $1 failed" >&2
  gpgconf --homedir "$1" --remove-socketdir \
    || echo "igos_bus_private_run: gpgconf --remove-socketdir for the command's GnuPG home $1 failed" >&2
}

igos_bus_private_run() {
  local sock scratch before after rc variable
  local -a keep=() unset=(-u DISPLAY -u WAYLAND_SOCKET) system=()
  sock=$(igos_bus__socket_dir) || return 1
  # The command's own runtime directory, beside the bus's socket: short enough
  # for the sockets a run starts in it, and this account's alone.
  mkdir -m 700 "$sock/runtime" || return 1
  scratch=$(mktemp -d "${TMPDIR:-/tmp}/igos-bus-scratch-XXXXXXXX") || return 1
  mkdir -m 700 "$scratch/home" "$scratch/config" "$scratch/data" "$scratch/state" "$scratch/cache" \
    "$scratch/gnupg" || return 1
  igos_bus__config "$sock" > "$sock/session.conf" || return 1
  # The system bus: a second bus of the same configuration, listening beside
  # the first, on the same scratch bases; its address and pid on two lines.
  mkdir -m 700 "$sock/system" || return 1
  igos_bus__config "$sock/system" > "$sock/system.conf" || return 1
  mapfile -t system < <(HOME=$scratch/home XDG_CONFIG_HOME=$scratch/config XDG_DATA_HOME=$scratch/data \
    XDG_STATE_HOME=$scratch/state XDG_CACHE_HOME=$scratch/cache \
    dbus-daemon --config-file="$sock/system.conf" --fork --print-address=1 --print-pid=1)
  if [ "${#system[@]}" -ne 2 ] || [ -z "${system[0]}" ]; then
    echo "igos_bus_private_run: the system bus did not start: ${system[*]}" >&2
    [ -n "${system[1]:-}" ] && kill "${system[1]}" 2>/dev/null
    rm -rf "$sock" "$scratch"
    return 1
  fi
  # COMMAND gets the caller's own bases back; the bus daemon keeps the scratch ones.
  for variable in HOME XDG_CONFIG_HOME XDG_DATA_HOME XDG_STATE_HOME XDG_CACHE_HOME; do
    if [ -n "${!variable+set}" ]; then keep+=("$variable=${!variable}"); else unset+=(-u "$variable"); fi
  done
  keep+=("WAYLAND_DISPLAY=$scratch/no-display-was-handed-on" "XDG_RUNTIME_DIR=$sock/runtime"
         "DBUS_SYSTEM_BUS_ADDRESS=${system[0]}" "GNUPGHOME=$scratch/gnupg")
  before=$scratch/account-state-before.txt; after=$scratch/account-state-after.txt
  igos_account_state_read "$before" || return 1
  HOME=$scratch/home XDG_CONFIG_HOME=$scratch/config XDG_DATA_HOME=$scratch/data \
    XDG_STATE_HOME=$scratch/state XDG_CACHE_HOME=$scratch/cache \
    dbus-run-session --config-file="$sock/session.conf" -- \
    env "${unset[@]}" "${keep[@]}" bash -c '. "$1" || exit 97; shift; igos_bus_entry_check || exit 97
      { echo "igos_bus_private_run: environment handed on:"; env | sort; } >&2; exec "$@"' \
    igos-bus-entry "$IGOS_BUS_SH" "$@"
  rc=$?
  igos_bus__gnupg_end "$scratch/gnupg"
  igos_account_state_read "$after" || return 1
  if igos_account_state_compare "$before" "$after" > "$scratch/account-state-diff.txt"; then
    echo "igos_bus_private_run: account state UNCHANGED around the command (exit $rc)" >&2
  else
    echo "igos_bus_private_run: account state CHANGED around the command (exit $rc):" >&2
    cat "$scratch/account-state-diff.txt" >&2
  fi
  kill "${system[1]}" 2>/dev/null
  rm -rf "$sock" "$scratch"
  return "$rc"
}

igos_bus_positive_control() {
  local sock scratch verdict=0 out
  sock=$(igos_bus__socket_dir) || return 1
  # Control 4 binds a socket in this directory: it takes the same rule.
  scratch=$(igos_bus__socket_dir igos-bus-control) || return 1
  mkdir -m 700 "$scratch/home" "$scratch/config" "$scratch/data" "$scratch/state" "$scratch/cache" "$scratch/services"
  printf '[D-BUS Service]\nName=com.intergenos.InterGen\nExec=/bin/false\n' > "$scratch/services/com.intergenos.InterGen.service"
  igos_bus__config "$sock" | sed "s#<auth>EXTERNAL</auth>#<auth>EXTERNAL</auth>\n  <servicedir>$scratch/services</servicedir>#" > "$sock/activating.conf"
  local -a env=(HOME="$scratch/home" XDG_CONFIG_HOME="$scratch/config" XDG_DATA_HOME="$scratch/data"
                XDG_STATE_HOME="$scratch/state" XDG_CACHE_HOME="$scratch/cache")
  out=$(env "${env[@]}" dbus-run-session -- bash -c '. "$1" && igos_bus_entry_check' igos-bus-control "$IGOS_BUS_SH" 2>&1)
  if [ $? -ne 0 ] && [[ $out == *REFUSED* ]]; then
    echo "control 1 PASS: the standard session configuration is refused: $out"
  else
    echo "control 1 FAIL: a bus on the standard session configuration was not refused: $out"; verdict=1
  fi
  out=$(env "${env[@]}" dbus-run-session --config-file="$sock/activating.conf" -- bash -c '. "$1" && igos_bus_entry_check' igos-bus-control "$IGOS_BUS_SH" 2>&1)
  if [ $? -ne 0 ] && [[ $out == *com.intergenos.InterGen* ]]; then
    echo "control 2 PASS: a bus that can activate com.intergenos.InterGen is refused by name: $out"
  else
    echo "control 2 FAIL: a bus that can activate com.intergenos.InterGen was not refused by name: $out"; verdict=1
  fi
  out=$(igos_bus_private_run bash -c '. "$1" && igos_bus_entry_check' igos-bus-control "$IGOS_BUS_SH" 2>&1)
  if [ $? -eq 0 ] && [[ $out == *PASS* ]]; then
    echo "control 3 PASS: the environment igos_bus_private_run hands on is passed: $out"
  else
    echo "control 3 FAIL: the environment igos_bus_private_run hands on was refused: $out"; verdict=1
  fi
  mkdir -m 700 "$scratch/runtime"
  python3 -I -c 'import socket, sys; socket.socket(socket.AF_UNIX).bind(sys.argv[1])' "$scratch/runtime/wayland-0"
  out=$(igos_bus_private_run env -u WAYLAND_DISPLAY XDG_RUNTIME_DIR="$scratch/runtime" bash -c '. "$1" && igos_bus_entry_check' igos-bus-control "$IGOS_BUS_SH" 2>&1)
  if [ $? -ne 0 ] && [[ $out == *"default name reaches $scratch/runtime/wayland-0"* ]]; then
    echo "control 4 PASS: an unset WAYLAND_DISPLAY beside a wayland-0 socket is refused: ${out##*REFUSED: }"
  else
    echo "control 4 FAIL: an unset WAYLAND_DISPLAY beside a wayland-0 socket was not refused: $out"; verdict=1
  fi
  out=$(igos_bus_private_run env XDG_RUNTIME_DIR="/run/user/$(id -u)" bash -c '. "$1" && igos_bus_entry_check' igos-bus-control "$IGOS_BUS_SH" 2>&1)
  if [ $? -ne 0 ] && [[ $out == *"is the person's runtime directory"* ]]; then
    echo "control 5 PASS: the person's own runtime directory is refused: ${out##*REFUSED: }"
  else
    echo "control 5 FAIL: the person's own runtime directory was not refused: $out"; verdict=1
  fi
  out=$(igos_bus_private_run env DBUS_SYSTEM_BUS_ADDRESS=unix:path=/run/dbus/system_bus_socket bash -c '. "$1" && igos_bus_entry_check' igos-bus-control "$IGOS_BUS_SH" 2>&1)
  if [ $? -ne 0 ] && [[ $out == *"is the machine's own system bus"* ]]; then
    echo "control 6 PASS: the machine's own system bus is refused: ${out##*REFUSED: }"
  else
    echo "control 6 FAIL: the machine's own system bus was not refused: $out"; verdict=1
  fi
  rm -rf "$sock" "$scratch"
  return "$verdict"
}
