#!/usr/bin/env python3
"""Seeded benchmark for the Quipu Protocol (Slice B).

Compares, on identical records:
  * size: quipu serialised bytes + knots + cord metres (physical model)
    vs JSON bytes and CSV bytes for the same records;
  * damage: detection / recovery / silent-corruption rates over seeded
    trials of cut-cord, slipped-knot, and faded-colour damage, vs
    analogous byte damage to the JSON/CSV forms.

Analogy definition (also embedded in the results): a *cut cord* is
analogised for JSON/CSV as truncating the serialised bytes at a seeded
position; a *slipped knot* is analogised as flipping one digit character
to a different digit. Faded colour has no honest text analogue (the
nearest, mangling a field name, damages identity rather than a redundant
signal), so it is reported as not applicable for JSON/CSV rather than
forced. JSON/CSV carry no checksum or summary, so they have no recovery
mechanism: recovery rate is 0 by construction, not by measurement of a
repair attempt. Detection for JSON/CSV means the damaged bytes fail to
parse as the same schema (list of records, same fields, int values);
silent corruption means they parse cleanly to different records.

Honesty rule: if the core library (Slice A) is absent, this script
refuses with exit code 2 and writes nothing. It never fabricates
numbers. `bench/results.json` is written only when run against a real
core (at integration); the slice PR does not commit it.

Standard library only. Usage:
    python3 bench/bench.py [--seed N] [--trials N] [--out PATH] [--stdout]
"""
import argparse
import csv
import io
import json
import pathlib
import random
import sys

REPO_ROOT = pathlib.Path(__file__).resolve().parent.parent
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

DEFAULT_SEED = 20261213
DEFAULT_TRIALS = 200

ANALOGY = (
    "cut cord ~ truncate serialised bytes at a seeded position; "
    "slipped knot ~ flip one digit character to a different digit; "
    "faded colour ~ no text analogue (reported not_applicable for "
    "JSON/CSV). JSON/CSV have no checksum/summary, so recovery is 0 "
    "by construction. Detection (text) = damaged bytes fail to parse "
    "as the same schema; silent corruption = parse to different records."
)


class CoreUnavailable(Exception):
    """Raised when the Slice A core library cannot be imported."""


def load_core():
    """Import the core API, or raise CoreUnavailable. Never fakes it."""
    try:
        import quipu
    except Exception:
        try:
            from quipu import core as quipu  # type: ignore
        except Exception as exc:
            raise CoreUnavailable(
                "core library 'quipu' is not available (Slice A not "
                "merged yet); refusing to fabricate benchmark results"
            ) from exc
    required = ["QuipuError", "encode_records", "decode", "to_dict",
                "from_dict", "physical_size", "cut_cord", "slip_knot",
                "fade_colour"]
    missing = [name for name in required if not hasattr(quipu, name)]
    if missing:
        # __init__ may not re-export; try the core module before refusing.
        try:
            from quipu import core as core_mod
        except Exception as exc:
            raise CoreUnavailable(
                f"core library missing {missing}; refusing to fabricate"
            ) from exc
        missing = [n for n in required if not hasattr(core_mod, n)]
        if missing:
            raise CoreUnavailable(
                f"core library missing {missing}; refusing to fabricate")
        return core_mod
    return quipu


# ---------------------------------------------------------------- datasets

def datasets(seed=DEFAULT_SEED):
    """Deterministic datasets: small ledger, census-like, sparse."""
    rng = random.Random(seed)
    small_ledger = [
        {"maize": 120, "potatoes": 45, "llamas": 3},
        {"maize": 0, "potatoes": 101, "llamas": 1},
        {"maize": 999, "potatoes": 9, "llamas": 10},
        {"maize": 42, "potatoes": 0, "llamas": 0},
        {"maize": 7, "potatoes": 230, "llamas": 2},
    ]
    census = [
        {
            "household": rng.randint(1, 12),
            "maize": rng.randint(0, 9999),
            "potatoes": rng.randint(0, 9999),
            "llamas": rng.randint(0, 60),
        }
        for _ in range(200)
    ]
    sparse = []
    for _ in range(60):
        sparse.append({
            "maize": rng.choice([0, 0, 0, 0, rng.randint(1, 500)]),
            "potatoes": rng.choice([0, 0, 0, rng.randint(1, 500)]),
            "llamas": rng.choice([0, 0, 0, 0, 0, rng.randint(1, 9)]),
        })
    return {
        "small_ledger": small_ledger,
        "census_like_200": census,
        "sparse": sparse,
    }


# ---------------------------------------------------------------- size

def json_bytes(records):
    return len(json.dumps(records, separators=(",", ":")).encode())


def csv_bytes(records):
    if not records:
        return 0
    fields = list(records[0].keys())
    buf = io.StringIO()
    writer = csv.DictWriter(buf, fieldnames=fields, lineterminator="\n")
    writer.writeheader()
    writer.writerows(records)
    return len(buf.getvalue().encode())


def csv_text(records):
    fields = list(records[0].keys())
    buf = io.StringIO()
    writer = csv.DictWriter(buf, fieldnames=fields, lineterminator="\n")
    writer.writeheader()
    writer.writerows(records)
    return buf.getvalue()


def size_comparison(core, records):
    quipu_obj = core.encode_records(records)
    size = core.physical_size(quipu_obj)
    # CONTRACT fixes the quantities, not every key spelling; accept the
    # obvious variants rather than crashing at integration.
    def pick(*names):
        for name in names:
            if name in size:
                return size[name]
        raise KeyError(f"physical_size missing any of {names}: {sorted(size)}")
    serialized = pick("serialized_bytes")
    jb, cb = json_bytes(records), csv_bytes(records)
    return {
        "records": len(records),
        "fields": list(records[0].keys()) if records else [],
        "quipu_serialized_bytes": serialized,
        "quipu_knots": pick("knots", "knot_count", "knots_count"),
        "quipu_cords": pick("cords", "cord_count", "cords_count"),
        "quipu_cord_metres": pick("cord_metres", "cord_meters", "metres"),
        "json_bytes": jb,
        "csv_bytes": cb,
        "quipu_to_json_ratio": round(serialized / jb, 3) if jb else None,
        "quipu_to_csv_ratio": round(serialized / cb, 3) if cb else None,
    }


# ---------------------------------------------------------------- damage

def _rates(counts):
    trials = counts["trials"]
    if not trials:
        return {**counts, "detection_rate": None, "recovery_rate": None,
                "silent_corruption_rate": None, "intact_rate": None}
    return {
        **counts,
        "detection_rate": round(counts["detected"] / trials, 4),
        "recovery_rate": round(counts["recovered"] / trials, 4),
        "silent_corruption_rate": round(counts["silent"] / trials, 4),
        "intact_rate": round(counts["intact"] / trials, 4),
    }


def _classify_quipu(core, damaged, original):
    """Return one of detected/recovered/silent/intact for a damaged quipu.

    detected: plain decode raises. recovered: plain decode raises but
    recover=True returns the original records. silent: plain decode
    succeeds with different records. intact: plain decode returns the
    original (damage was to a redundant signal, e.g. faded colour).
    """
    try:
        result = core.decode(damaged)
    except core.QuipuError:
        try:
            recovered = core.decode(damaged, recover=True)
        except core.QuipuError:
            return "detected"
        return "recovered" if recovered == original else "detected"
    return "intact" if result == original else "silent"


def quipu_damage_trials(core, records, trials, seed):
    rng = random.Random(seed)
    base = core.encode_records(records)
    outcomes = {kind: {"trials": 0, "detected": 0, "recovered": 0,
                       "silent": 0, "intact": 0}
                for kind in ("cut_cord", "slip_knot", "fade_colour")}
    n_cords = len(base.cords)
    if n_cords == 0:
        return {k: _rates(v) for k, v in outcomes.items()}

    # Valid slip targets: non-checksum knots where a delta changes turns.
    slip_targets = []
    for ci, cord in enumerate(base.cords):
        for ki, knot in enumerate(cord.knots):
            if knot.kind == "checksum":
                continue
            for delta in (-1, 1):
                if 1 <= knot.turns + delta <= 9:
                    slip_targets.append((ci, ki, delta))

    for _ in range(trials):
        damaged = core.cut_cord(base, rng.randrange(n_cords))
        outcomes["cut_cord"]["trials"] += 1
        outcomes["cut_cord"][_classify_quipu(core, damaged, records)] += 1

        damaged = core.fade_colour(base, rng.randrange(n_cords))
        outcomes["fade_colour"]["trials"] += 1
        outcomes["fade_colour"][_classify_quipu(core, damaged, records)] += 1

        if slip_targets:
            ci, ki, delta = slip_targets[rng.randrange(len(slip_targets))]
            damaged = core.slip_knot(base, ci, ki, delta)
            outcomes["slip_knot"]["trials"] += 1
            outcomes["slip_knot"][_classify_quipu(core, damaged, records)] += 1
    return {k: _rates(v) for k, v in outcomes.items()}


def _parse_json_records(text, fields, count):
    data = json.loads(text)
    if not isinstance(data, list) or len(data) != count:
        raise ValueError("schema: record count")
    for row in data:
        if not isinstance(row, dict) or list(row.keys()) != fields:
            raise ValueError("schema: fields")
        if any(not isinstance(v, int) or isinstance(v, bool)
               for v in row.values()):
            raise ValueError("schema: values")
    return data


def _parse_csv_records(text, fields, count):
    rows = list(csv.reader(io.StringIO(text)))
    if not rows or rows[0] != fields or len(rows) - 1 != count:
        raise ValueError("schema: header/rows")
    records = []
    for row in rows[1:]:
        if len(row) != len(fields):
            raise ValueError("schema: columns")
        records.append({f: int(v) for f, v in zip(fields, row)})
    return records


def text_damage_trials(records, trials, seed):
    """Analogous byte damage for JSON and CSV (see ANALOGY)."""
    rng = random.Random(seed)
    fields = list(records[0].keys())
    forms = {
        "json": (json.dumps(records, separators=(",", ":")),
                 _parse_json_records),
        "csv": (csv_text(records), _parse_csv_records),
    }
    results = {}
    for name, (text, parse) in forms.items():
        outcomes = {kind: {"trials": 0, "detected": 0, "recovered": 0,
                           "silent": 0, "intact": 0}
                    for kind in ("truncate", "flip_digit")}
        digit_positions = [i for i, ch in enumerate(text) if ch.isdigit()]
        for _ in range(trials):
            # Truncate (cut analogue): keep a seeded proper prefix.
            cut = rng.randrange(1, len(text))
            outcomes["truncate"]["trials"] += 1
            try:
                parsed = parse(text[:cut], fields, len(records))
                key = "intact" if parsed == records else "silent"
            except Exception:
                key = "detected"
            outcomes["truncate"][key] += 1

            # Flip one digit (slip analogue).
            if digit_positions:
                pos = digit_positions[rng.randrange(len(digit_positions))]
                replacement = rng.choice(
                    [d for d in "0123456789" if d != text[pos]])
                damaged = text[:pos] + replacement + text[pos + 1:]
                outcomes["flip_digit"]["trials"] += 1
                try:
                    parsed = parse(damaged, fields, len(records))
                    key = "intact" if parsed == records else "silent"
                except Exception:
                    key = "detected"
                outcomes["flip_digit"][key] += 1
        results[name] = {k: _rates(v) for k, v in outcomes.items()}
        results[name]["fade_colour"] = "not_applicable"
    return results


# ---------------------------------------------------------------- main

def run_bench(seed=DEFAULT_SEED, trials=DEFAULT_TRIALS, core=None):
    """Run the full benchmark against a real core. Raises CoreUnavailable."""
    if core is None:
        core = load_core()
    data = datasets(seed)
    result = {
        "seed": seed,
        "trials_per_damage": trials,
        "analogy": ANALOGY,
        "physical_model": "0.30 m per cord + 0.02 m per knot cluster "
                          "(model, not a measurement; see SPEC.md)",
        "size": {name: size_comparison(core, records)
                 for name, records in data.items()},
        "damage": {},
    }
    # Damage trials on the census-like set: large enough that cutting one
    # cord is a small, realistic loss rather than a third of the data.
    census = data["census_like_200"]
    result["damage"]["dataset"] = "census_like_200"
    result["damage"]["quipu"] = quipu_damage_trials(
        core, census, trials, seed)
    result["damage"]["text"] = text_damage_trials(census, trials, seed)
    return result


def main(argv=None):
    parser = argparse.ArgumentParser(
        description="Quipu Protocol benchmark (refuses without core)")
    parser.add_argument("--seed", type=int, default=DEFAULT_SEED)
    parser.add_argument("--trials", type=int, default=DEFAULT_TRIALS)
    parser.add_argument("--out", default=str(REPO_ROOT / "bench" / "results.json"),
                        help="where to write results JSON")
    parser.add_argument("--stdout", action="store_true",
                        help="print results instead of writing --out")
    args = parser.parse_args(argv)
    if args.trials < 1:
        parser.error("--trials must be >= 1")
    try:
        result = run_bench(seed=args.seed, trials=args.trials)
    except CoreUnavailable as exc:
        print(f"bench: {exc}", file=sys.stderr)
        return 2
    text = json.dumps(result, indent=2) + "\n"
    if args.stdout:
        sys.stdout.write(text)
    else:
        out = pathlib.Path(args.out)
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_text(text)
        print(f"wrote {out}")
        for name, s in result["size"].items():
            print(f"{name}: quipu {s['quipu_serialized_bytes']} B / "
                  f"{s['quipu_knots']} knots / {s['quipu_cord_metres']} m "
                  f"vs JSON {s['json_bytes']} B vs CSV {s['csv_bytes']} B")
    return 0


if __name__ == "__main__":
    sys.exit(main())
