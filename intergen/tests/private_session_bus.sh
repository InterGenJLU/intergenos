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
#       caller's environment and the bus's address. igos_bus_entry_check runs on
#       that bus first and COMMAND does not start unless it passes (exit 97).
#       The account's assistant state is read before and after, and the verdict,
#       UNCHANGED or CHANGED, is written to standard error. Returns COMMAND's
#       exit status.
#   igos_bus_entry_check
#       0 when the bus in DBUS_SESSION_BUS_ADDRESS can activate no name and its
#       daemon runs on scratch bases (neither the account's home nor one of its
#       XDG bases, nor inside one); otherwise 1, with the reason on standard
#       error. The bus itself is asked, never a configuration file.
#   igos_bus_positive_control
#       0 when the entry check refuses a bus on the standard session
#       configuration, refuses a bus that can activate com.intergenos.InterGen
#       (a scratch activation file, so the control holds on any machine), and
#       passes the bus igos_bus_private_run gives; each arm's verdict on stdout.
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
# limited to 107 bytes), readable by its owner alone.
igos_bus__socket_dir() {
  local parent=${TMPDIR:-/tmp}
  [ "${#parent}" -le 48 ] || parent=/tmp
  mktemp -d "$parent/igos-bus-XXXXXXXX"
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
  echo "igos_bus_entry_check: PASS: the bus at $address can activate nothing, and its daemon (pid $pid) runs on scratch bases" >&2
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

igos_bus_private_run() {
  local sock scratch before after rc variable
  local -a keep=()
  sock=$(igos_bus__socket_dir) || return 1
  scratch=$(mktemp -d "${TMPDIR:-/tmp}/igos-bus-scratch-XXXXXXXX") || return 1
  mkdir -m 700 "$scratch/home" "$scratch/config" "$scratch/data" "$scratch/state" "$scratch/cache" || return 1
  igos_bus__config "$sock" > "$sock/session.conf" || return 1
  # COMMAND gets the caller's own bases back; the bus daemon keeps the scratch ones.
  for variable in HOME XDG_CONFIG_HOME XDG_DATA_HOME XDG_STATE_HOME XDG_CACHE_HOME; do
    if [ -n "${!variable+set}" ]; then keep+=("$variable=${!variable}"); else keep=(-u "$variable" "${keep[@]}"); fi
  done
  before=$scratch/account-state-before.txt; after=$scratch/account-state-after.txt
  igos_account_state_read "$before" || return 1
  HOME=$scratch/home XDG_CONFIG_HOME=$scratch/config XDG_DATA_HOME=$scratch/data \
    XDG_STATE_HOME=$scratch/state XDG_CACHE_HOME=$scratch/cache \
    dbus-run-session --config-file="$sock/session.conf" -- \
    bash -c '. "$1" || exit 97; shift; igos_bus_entry_check || exit 97; exec env "$@"' \
    igos-bus-entry "$IGOS_BUS_SH" "${keep[@]}" "$@"
  rc=$?
  igos_account_state_read "$after" || return 1
  if igos_account_state_compare "$before" "$after" > "$scratch/account-state-diff.txt"; then
    echo "igos_bus_private_run: account state UNCHANGED around the command (exit $rc)" >&2
  else
    echo "igos_bus_private_run: account state CHANGED around the command (exit $rc):" >&2
    cat "$scratch/account-state-diff.txt" >&2
  fi
  rm -rf "$sock" "$scratch"
  return "$rc"
}

igos_bus_positive_control() {
  local sock scratch verdict=0 out
  sock=$(igos_bus__socket_dir) || return 1
  scratch=$(mktemp -d "${TMPDIR:-/tmp}/igos-bus-control-XXXXXXXX") || return 1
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
    echo "control 3 PASS: the bus igos_bus_private_run gives is passed: $out"
  else
    echo "control 3 FAIL: the bus igos_bus_private_run gives was refused: $out"; verdict=1
  fi
  rm -rf "$sock" "$scratch"
  return "$verdict"
}
