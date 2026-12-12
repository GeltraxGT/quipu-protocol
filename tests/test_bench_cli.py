"""Slice B tests: SPEC, bench, CLI.

Must pass without the Slice A core (refusal paths: exit 2, nothing
fabricated, no results file) and with it (real round-trips and a real
small benchmark). Which world we are in is detected by importing the
core exactly the way bench.py does.
"""
import importlib.util
import json
import pathlib
import subprocess
import sys
import tempfile
import unittest

ROOT = pathlib.Path(__file__).resolve().parent.parent
BENCH = ROOT / "bench" / "bench.py"
CLI = ROOT / "bin" / "quipu"


def load_bench_module():
    spec = importlib.util.spec_from_file_location("quipu_bench", BENCH)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


bench = load_bench_module()
try:
    CORE = bench.load_core()
except bench.CoreUnavailable:
    CORE = None


def run_cli(*argv, stdin=""):
    return subprocess.run(
        [sys.executable, str(CLI), *argv],
        input=stdin, capture_output=True, text=True, cwd=ROOT)


def run_bench(*argv):
    return subprocess.run(
        [sys.executable, str(BENCH), *argv],
        capture_output=True, text=True, cwd=ROOT)


class SpecTests(unittest.TestCase):
    def test_spec_exists_and_is_honest(self):
        text = (ROOT / "SPEC.md").read_text()
        for needle in ("not an IETF", "not a historical",
                       "checksum", "summary", "Honest limits",
                       "no confidentiality", "tactile"):
            self.assertIn(needle.lower(), text.lower(), needle)

    def test_cli_exists_with_shebang(self):
        # Exec bit is set locally; the GT API replay may drop it and the
        # coordinator mode-fixes at integration, so do not assert the
        # mode here or CI on the slice branch would fail spuriously.
        self.assertTrue(CLI.exists())
        self.assertTrue(CLI.read_text().startswith("#!/usr/bin/env python3"))


class BenchDataTests(unittest.TestCase):
    """Dataset/size helpers need no core and must be deterministic."""

    def test_datasets_deterministic_and_shaped(self):
        first, second = bench.datasets(123), bench.datasets(123)
        self.assertEqual(first, second)
        self.assertEqual(len(first["census_like_200"]), 200)
        self.assertTrue(first["small_ledger"])
        self.assertTrue(first["sparse"])
        for records in first.values():
            for record in records:
                for value in record.values():
                    self.assertIsInstance(value, int)
                    self.assertGreaterEqual(value, 0)
                    self.assertLessEqual(value, 999999)

    def test_sparse_is_actually_sparse(self):
        values = [v for r in bench.datasets()["sparse"] for v in r.values()]
        self.assertGreater(values.count(0) / len(values), 0.5)

    def test_json_csv_bytes(self):
        records = [{"a": 1, "b": 22}, {"a": 333, "b": 4}]
        self.assertEqual(bench.json_bytes(records),
                         len(b'[{"a":1,"b":22},{"a":333,"b":4}]'))
        self.assertEqual(bench.csv_text(records), "a,b\n1,22\n333,4\n")
        self.assertEqual(bench.csv_bytes(records), len(b"a,b\n1,22\n333,4\n"))

    def test_text_damage_trials_shape(self):
        records = bench.datasets()["census_like_200"]
        result = bench.text_damage_trials(records, trials=30, seed=7)
        for form in ("json", "csv"):
            self.assertEqual(result[form]["fade_colour"], "not_applicable")
            for kind in ("truncate", "flip_digit"):
                entry = result[form][kind]
                self.assertEqual(entry["trials"], 30)
                self.assertEqual(entry["recovered"], 0)
                total = (entry["detected"] + entry["silent"]
                         + entry["intact"] + entry["recovered"])
                self.assertEqual(total, 30)
                for rate in ("detection_rate", "silent_corruption_rate"):
                    self.assertGreaterEqual(entry[rate], 0.0)
                    self.assertLessEqual(entry[rate], 1.0)
        # Flipping a digit in JSON/CSV has no checksum to catch it:
        # it must never be "detected" by our schema check unless the
        # flip breaks a leading-zero-free int parse, which it cannot.
        self.assertEqual(result["json"]["flip_digit"]["detected"], 0)
        self.assertEqual(result["csv"]["flip_digit"]["detected"], 0)


@unittest.skipIf(CORE is not None, "core present: refusal paths N/A")
class WithoutCoreTests(unittest.TestCase):
    def test_bench_refuses_exit2_and_writes_nothing(self):
        with tempfile.TemporaryDirectory() as tmp:
            out = pathlib.Path(tmp) / "results.json"
            proc = run_bench("--out", str(out))
            self.assertEqual(proc.returncode, 2, proc.stderr)
            self.assertIn("refusing", proc.stderr)
            self.assertFalse(out.exists())

    def test_bench_stdout_refuses_too(self):
        proc = run_bench("--stdout")
        self.assertEqual(proc.returncode, 2)
        self.assertEqual(proc.stdout, "")

    def test_cli_subcommands_refuse_exit2(self):
        for argv, stdin in ((("demo",), ""),
                            (("bench", "--stdout"), ""),
                            (("encode",), '[{"maize": 1}]'),
                            (("decode",), "{}")):
            proc = run_cli(*argv, stdin=stdin)
            self.assertEqual(proc.returncode, 2, (argv, proc.stdout, proc.stderr))
            self.assertEqual(proc.stdout, "")

    def test_run_bench_raises_not_fabricates(self):
        with self.assertRaises(bench.CoreUnavailable):
            bench.run_bench(trials=1)


class CliSurfaceTests(unittest.TestCase):
    def test_help_exit0(self):
        proc = run_cli("--help")
        self.assertEqual(proc.returncode, 0)
        for word in ("demo", "bench", "encode", "decode"):
            self.assertIn(word, proc.stdout)

    def test_unknown_subcommand_exit2(self):
        self.assertEqual(run_cli("frobnicate").returncode, 2)


@unittest.skipIf(CORE is None, "core not merged yet")
class WithCoreTests(unittest.TestCase):
    def test_cli_encode_decode_roundtrip(self):
        records = [{"maize": 120, "llamas": 3}, {"maize": 0, "llamas": 101}]
        enc = run_cli("encode", stdin=json.dumps(records))
        self.assertEqual(enc.returncode, 0, enc.stderr)
        dec = run_cli("decode", stdin=enc.stdout)
        self.assertEqual(dec.returncode, 0, dec.stderr)
        self.assertEqual(json.loads(dec.stdout), records)

    def test_cli_encode_bad_data_exit1(self):
        proc = run_cli("encode", stdin='[{"maize": -1}]')
        self.assertEqual(proc.returncode, 1)
        proc = run_cli("encode", stdin="not json")
        self.assertEqual(proc.returncode, 1)

    def test_cli_demo(self):
        proc = run_cli("demo")
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertIn("Round-trip OK", proc.stdout)

    def test_bench_small_run_real_numbers(self):
        proc = run_bench("--stdout", "--trials", "20", "--seed", "99")
        self.assertEqual(proc.returncode, 0, proc.stderr)
        result = json.loads(proc.stdout)
        self.assertEqual(result["seed"], 99)
        self.assertIn("truncate", result["analogy"])
        for name in ("small_ledger", "census_like_200", "sparse"):
            size = result["size"][name]
            self.assertGreater(size["quipu_serialized_bytes"], 0)
            self.assertGreater(size["json_bytes"], 0)
            self.assertGreater(size["csv_bytes"], 0)
            self.assertGreater(size["quipu_knots"], 0)
            self.assertGreater(size["quipu_cord_metres"], 0)
        quipu_damage = result["damage"]["quipu"]
        for kind in ("cut_cord", "slip_knot", "fade_colour"):
            entry = quipu_damage[kind]
            self.assertEqual(entry["trials"], 20)
            self.assertEqual(entry["detected"] + entry["recovered"]
                             + entry["silent"] + entry["intact"], 20)
        # Faded colour with label kept must still decode intact.
        self.assertEqual(quipu_damage["fade_colour"]["intact"], 20)
        # A cut cord is never silent: summary/count must catch it.
        self.assertEqual(quipu_damage["cut_cord"]["silent"], 0)

    def test_bench_deterministic(self):
        first = bench.run_bench(seed=5, trials=10, core=CORE)
        second = bench.run_bench(seed=5, trials=10, core=CORE)
        self.assertEqual(first, second)


if __name__ == "__main__":
    unittest.main()
