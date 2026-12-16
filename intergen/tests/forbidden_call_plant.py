# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 InterGenJLU
"""A program the kernel kills the way the service's system call filter does.

Run as:  python3 -I forbidden_call_plant.py now
         python3 -I forbidden_call_plant.py after-line [MARKER]

`now` makes the forbidden call at once. `after-line` first prints MARKER, when
one is given, and reads one line of its input (or to its end), so it dies only
after the program that started it has spoken to it.

It makes itself not dumpable (the kill writes no core), then sets
no-new-privileges and a seccomp filter on itself that kills the whole
process on chown, lchown and fchownat (ownership calls the service's filter
still denies), then asks for an ownership change, so the kernel kills it with
SIGSYS, as it kills a program under the service's filter. Nothing is changed:
the call is stopped at its entry. Exits 3 when the filter cannot be set and 4
when the call was not stopped, so a test never mistakes either for the kill.
The system call numbers are x86_64's; elsewhere it exits 3.
"""
import ctypes
import os
import platform
import signal
import sys

PR_SET_DUMPABLE = 4
PR_SET_NO_NEW_PRIVS = 38
PR_SET_SECCOMP = 22
SECCOMP_MODE_FILTER = 2
SECCOMP_RET_KILL_PROCESS = 0x80000000
SECCOMP_RET_ALLOW = 0x7FFF0000
AUDIT_ARCH_X86_64 = 0xC000003E
# asm/unistd_64.h: chown 92, lchown 94, fchownat 260 (fchown, 93, is not here:
# the service re-allows it).
KILLED = (92, 94, 260)

#: The return code a parent reads once the kernel has killed the plant.
KILLED_BY_SYS = -int(signal.SIGSYS)

BPF_LD_W_ABS = 0x20  # BPF_LD | BPF_W | BPF_ABS
BPF_JEQ_K = 0x15     # BPF_JMP | BPF_JEQ | BPF_K
BPF_RET_K = 0x06     # BPF_RET | BPF_K


class SockFilter(ctypes.Structure):
    _fields_ = [("code", ctypes.c_ushort), ("jt", ctypes.c_ubyte),
                ("jf", ctypes.c_ubyte), ("k", ctypes.c_uint)]


class SockFprog(ctypes.Structure):
    _fields_ = [("len", ctypes.c_ushort), ("filter", ctypes.POINTER(SockFilter))]


def _program() -> list[tuple[int, int, int, int]]:
    """Kill on a foreign architecture or on any call in KILLED; allow the rest."""
    program = [
        (BPF_LD_W_ABS, 0, 0, 4),                  # seccomp_data.arch
        (BPF_JEQ_K, 1, 0, AUDIT_ARCH_X86_64),
        (BPF_RET_K, 0, 0, SECCOMP_RET_KILL_PROCESS),
        (BPF_LD_W_ABS, 0, 0, 0),                  # seccomp_data.nr
    ]
    for i, nr in enumerate(KILLED):
        # A match jumps over the remaining tests and the allow, to the kill.
        program.append((BPF_JEQ_K, len(KILLED) - i, 0, nr))
    program.append((BPF_RET_K, 0, 0, SECCOMP_RET_ALLOW))
    program.append((BPF_RET_K, 0, 0, SECCOMP_RET_KILL_PROCESS))
    return program


def _set_the_filter() -> None:
    if platform.machine() != "x86_64":
        sys.exit(3)
    libc = ctypes.CDLL(None, use_errno=True)
    libc.prctl.argtypes = [ctypes.c_int, ctypes.c_ulong, ctypes.c_ulong,
                           ctypes.c_ulong, ctypes.c_ulong]
    program = _program()
    filters = (SockFilter * len(program))(*[SockFilter(*i) for i in program])
    fprog = SockFprog(len(program), filters)
    # Not dumpable: the kill writes no core, so no copy of this process's
    # memory reaches the machine's crash collector.
    if libc.prctl(PR_SET_DUMPABLE, 0, 0, 0, 0) != 0:
        sys.exit(3)
    if libc.prctl(PR_SET_NO_NEW_PRIVS, 1, 0, 0, 0) != 0:
        sys.exit(3)
    if libc.prctl(PR_SET_SECCOMP, SECCOMP_MODE_FILTER,
                  ctypes.addressof(fprog), 0, 0) != 0:
        sys.exit(3)


def command(*args: str) -> list[str]:
    """The command line that runs this plant, for a test that starts it."""
    return [sys.executable, "-I", os.path.abspath(__file__), *args]


def main(argv: list[str]) -> int:
    if not argv or argv[0] not in ("now", "after-line"):
        return 2
    if argv[0] == "after-line":
        if len(argv) > 1:
            print(argv[1], flush=True)
        sys.stdin.readline()
    _set_the_filter()
    # The owner and group left as they are (-1): nothing would change even if
    # the call ran, and the filter stops it at its entry.
    os.chown("/", -1, -1)
    return 4


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
