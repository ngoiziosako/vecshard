"""Pins the "rounds" options of run_benchmark.py used by Experiment 9:
--rep-offset adds a further round to the same results folder (new repeat
numbers, new query samples), --router-seed changes the k-means layout, and a
run name that already exists is refused instead of silently mixed in."""
from __future__ import annotations

import shutil
import subprocess
import sys
import unittest
import uuid
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parent.parent
BASE = [sys.executable, str(ROOT / "scripts" / "run_benchmark.py"), "--quick", "--mode", "inprocess",
        "--no-pg", "--backend", "flat", "--nodes", "2", "--strategies", "cluster", "--probes", "1",
        "--workloads", "uniform", "--no-drift", "--tp-repeats", "1", "--concurrency", "1",
        "--repeats", "1", "--queries", "100"]


class TestRounds(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.name = f"_unittest_rounds_{uuid.uuid4().hex[:8]}"
        cls.out = ROOT / "results" / cls.name
        try:
            cls.r1 = subprocess.run(BASE + ["--out", cls.name], capture_output=True, text=True,
                                    timeout=300)
            cls.r2 = subprocess.run(BASE + ["--out", cls.name, "--rep-offset", "1", "--router-seed", "43"],
                                    capture_output=True, text=True, timeout=300)
            cls.r3 = subprocess.run(BASE + ["--out", cls.name], capture_output=True, text=True,
                                    timeout=300)
        except Exception:
            shutil.rmtree(cls.out, ignore_errors=True)
            raise

    @classmethod
    def tearDownClass(cls):
        shutil.rmtree(cls.out, ignore_errors=True)

    def test_two_rounds_add_up(self):
        self.assertEqual(self.r1.returncode, 0, self.r1.stderr[-2000:])
        self.assertEqual(self.r2.returncode, 0, self.r2.stderr[-2000:])
        s = pd.read_csv(self.out / "summary.csv")
        self.assertEqual(list(s.rep), [0, 1])
        self.assertEqual(list(s.run), ["cluster_p1_n2_size20000_uniform_rep0",
                                       "cluster_p1_n2_size20000_uniform_rep1"])
        tp = pd.read_csv(self.out / "throughput.csv")
        self.assertEqual(list(tp.tp_rep), [0, 1])
        self.assertTrue((self.out / "config_used.yaml").exists())
        self.assertTrue((self.out / "config_used_repoff1.yaml").exists())

    def test_router_seed_changes_the_layout(self):
        b = pd.read_csv(self.out / "build.csv")
        self.assertEqual(len(b), 2)
        self.assertNotEqual(b.shard_sizes.iloc[0], b.shard_sizes.iloc[1])

    def test_same_round_twice_is_refused(self):
        self.assertNotEqual(self.r3.returncode, 0)
        self.assertIn("already exist", self.r3.stderr + self.r3.stdout)
        self.assertEqual(len(pd.read_csv(self.out / "summary.csv")), 2)   # nothing added


if __name__ == "__main__":
    unittest.main()
