# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2015-2016, 2026 InterGenJLU
"""The CPU answers count cores as cores and logical CPUs as logical CPUs.

lscpu's CPU(s) row counts logical CPUs. On a processor that runs two threads
per core that is twice its cores, and the lscpu summary stated it as cores:
a 12-core desktop was answered "AMD Ryzen 9 5900X 12-Core Processor — 24
cores." and a 4-core laptop "Intel Core i5-1035G1 — 8 cores.", each built by
code from the tool's own output, with no model in the turn. The cores are
Core(s) per socket times Socket(s); the logical CPUs stand beside them as
threads. nproc, which answers "how many cores", counts logical CPUs too, so its
figure is stated as logical CPUs.

The two fixtures carry the rows of two real lscpu runs, spacing as printed.
"""

from __future__ import annotations

import unittest

from intergen.router import ConversationRouter as R

# The rows of lscpu on a desktop with 12 cores and two threads per core.
DESKTOP = "\n".join((
    "Architecture:                            x86_64",
    "CPU op-mode(s):                          32-bit, 64-bit",
    "CPU(s):                                  24",
    "On-line CPU(s) list:                     0-23",
    "Vendor ID:                               AuthenticAMD",
    "Model name:                              AMD Ryzen 9 5900X 12-Core Processor",
    "CPU family:                              25",
    "Thread(s) per core:                      2",
    "Core(s) per socket:                      12",
    "Socket(s):                               1",
    "CPU(s) scaling MHz:                      67%",
    "NUMA node0 CPU(s):                       0-23",
))
# The rows of lscpu on a laptop with 4 cores and two threads per core.
LAPTOP = "\n".join((
    "Architecture:                            x86_64",
    "CPU(s):                                  8",
    "On-line CPU(s) list:                     0-7",
    "Vendor ID:                               GenuineIntel",
    "Model name:                              Intel(R) Core(TM) i5-1035G1 CPU @ 1.00GHz",
    "Thread(s) per core:                      2",
    "Core(s) per socket:                      4",
    "Socket(s):                               1",
    "CPU(s) scaling MHz:                      73%",
))


def _rows(text: str, drop: tuple[str, ...] = (), add: tuple[str, ...] = ()) -> str:
    """`text` without the rows whose name is in `drop`, with `add` appended."""
    kept = [line for line in text.split("\n")
            if line.partition(":")[0].strip() not in drop]
    return "\n".join(kept + list(add))


class TheLscpuSummaryTests(unittest.TestCase):
    def test_two_threads_per_core_is_cores_and_threads(self):
        self.assertEqual(R._summarize_cpu(DESKTOP),
                         "CPU: AMD Ryzen 9 5900X 12-Core Processor — 12 cores, "
                         "24 threads.")
        self.assertEqual(R._summarize_cpu(LAPTOP),
                         "CPU: Intel Core i5-1035G1 — 4 cores, 8 threads.")

    def test_the_question_that_was_answered_with_the_doubled_figure(self):
        # The turn that stated 24 cores: the router's template over the run's
        # lscpu output, as the keyword path renders it.
        text = R._template_synthesis("which processor is this laptop running",
                                     DESKTOP)
        self.assertEqual(text, "CPU: AMD Ryzen 9 5900X 12-Core Processor — "
                               "12 cores, 24 threads.")
        self.assertNotIn("24 cores", text)

    def test_cores_times_sockets(self):
        two_sockets = _rows(DESKTOP, drop=("CPU(s)", "Socket(s)"),
                            add=("CPU(s):                                  48",
                                 "Socket(s):                               2"))
        self.assertEqual(R._summarize_cpu(two_sockets),
                         "CPU: AMD Ryzen 9 5900X 12-Core Processor — 24 cores, "
                         "48 threads.")

    def test_one_thread_per_core_is_still_counted_as_both(self):
        one_each = _rows(LAPTOP, drop=("CPU(s)", "Thread(s) per core"),
                         add=("CPU(s):                                  4",
                              "Thread(s) per core:                      1"))
        self.assertEqual(R._summarize_cpu(one_each),
                         "CPU: Intel Core i5-1035G1 — 4 cores, 4 threads.")

    def test_without_the_core_rows_the_figure_is_logical_cpus(self):
        for case, text in (
                ("no core rows", _rows(DESKTOP, drop=("Core(s) per socket",
                                                      "Socket(s)"))),
                ("a socket count of -",
                 _rows(DESKTOP, drop=("Socket(s)",),
                       add=("Socket(s):                               -",))),
                ("cores per cluster",
                 _rows(DESKTOP, drop=("Core(s) per socket", "Socket(s)"),
                       add=("Core(s) per cluster:                     12",
                            "Socket(s):                               -"))),
                ("a row per core type",
                 _rows(DESKTOP, add=("Core(s) per socket:                      4",
                                     "Socket(s):                               1")))):
            with self.subTest(case):
                text = R._summarize_cpu(text)
                self.assertEqual(text, "CPU: AMD Ryzen 9 5900X 12-Core "
                                       "Processor — 24 logical CPUs.")
                self.assertNotIn("cores", text)

    def test_the_rows_are_read_in_lscpus_indented_layout_too(self):
        indented = "\n".join(
            line if line.startswith(("CPU(s):", "Architecture:", "Vendor ID:"))
            else "    " + line for line in DESKTOP.split("\n"))
        self.assertEqual(R._summarize_cpu(indented),
                         "CPU: AMD Ryzen 9 5900X 12-Core Processor — 12 cores, "
                         "24 threads.")

    def test_cores_without_a_cpus_row_and_neither(self):
        self.assertEqual(R._summarize_cpu(_rows(LAPTOP, drop=("CPU(s)",))),
                         "CPU: Intel Core i5-1035G1 — 4 cores.")
        self.assertEqual(
            R._summarize_cpu(_rows(LAPTOP, drop=("CPU(s)", "Core(s) per socket",
                                                 "Socket(s)"))),
            "CPU: Intel Core i5-1035G1.")
        self.assertIsNone(R._summarize_cpu(_rows(LAPTOP, drop=("Model name",))))


class TheNprocAnswerTests(unittest.TestCase):
    def test_nprocs_figure_is_logical_cpus(self):
        # nproc counts the processing units available to the process that runs
        # it, which its CPU affinity can narrow below the machine's own count,
        # so its figure is stated as the logical CPUs available to this
        # process, and never as this machine's cores.
        for question in ("how many cores does this machine have",
                         "how many cores do I have"):
            for out, said in (
                    ("24", "There are 24 logical CPUs available to this process."),
                    ("1", "There is 1 logical CPU available to this process.")):
                with self.subTest(question, out=out):
                    text = R._template_synthesis(question, out)
                    self.assertEqual(text, said)
                    self.assertNotIn("core", text)


if __name__ == "__main__":
    unittest.main()
