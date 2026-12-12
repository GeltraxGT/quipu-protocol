# CONTRACT — Quipu Protocol (binding for all slices)

Owner confirmation (relay verbatim): "I confirm you may go ahead in all ten crazy-slate-6 clones despite the execution-risk check: write and run code, PRs, merge, benchmarks, deploy Pages" (2026-12-13).

Idea: knotted-cord records (Inca quipu inspired, not a historical claim).
Data encoded in knot type / position / colour on cords, tactile-readable,
error detection via checksum knots + summary cord. Encode/decode real records.
Honest limits published: likely loses on size vs JSON/CSV — say so with numbers.

## Slice A — core (`quipu/__init__.py`, `quipu/core.py`, `tests/test_core.py`)
Python stdlib only. Public API (exact names):
- `QuipuError(Exception)`
- `Knot` dataclass: `kind` in {"single","long","figure8","checksum"}, `place`
  (int, decimal place: 0=units,1=tens,...; checksum knot place=-1),
  `turns` int (digit value encoded; single knots: turns=digit for place>=1;
  long knot: turns=digit 2..9 at place 0; figure8: turns=1 at place 0;
  zero digit = no knot at that place), `colour` str.
- `Cord` dataclass: `colour` str, `knots` list[Knot], `label` str = ""
  (label = field/category name the colour stands for; may be "" if faded).
- `Quipu` dataclass: `cords` list[Cord], `summary` Cord | None
  (summary cord colour "summary": one cluster per colour? Simplify:
  summary encodes grand total of all values as its own knots, colour "summary").
- `encode_records(records: list[dict]) -> Quipu`
  Records: list of dicts field->int (0..999999) ; also allow negative ints
  via a subsidiary sign: encode sign as cord colour suffix? NO — simpler:
  negative raises QuipuError (document). Each (record, field) = one cord,
  colour assigned deterministically from palette by field order, label=field.
  Every cord gets a checksum knot: turns = (value*7 + sum of digits) % 9 + 1,
  kind "checksum", place -1. Summary cord = grand total, also checksummed.
  Empty records -> Quipu with no cords, summary of 0. Non-int / bool / out of
  range -> QuipuError.
- `decode(quipu, *, recover=False) -> list[dict]`
  Groups cords in order: cords were emitted record-major; decode needs record
  boundaries — store them: Quipu also has `fields: list[str]` and
  `record_count: int`. Verify each cord checksum; mismatch -> QuipuError
  naming cord index. If summary present and grand total mismatches ->
  QuipuError (unless recover). With recover=True and exactly one cord
  missing/corrupt-checksum and summary intact: reconstruct that cord's value
  as summary_total - sum(other values), only if result in range and its
  recomputed checksum is consistent with a repaired knot set; return records
  (document that recovery is arithmetic, not magic). Faded colour (label
  present) still decodes via label; label+colour both unknown -> QuipuError.
- `to_dict(quipu) -> dict`, `from_dict(d) -> Quipu` (JSON-serialisable knot
  list; strict validation, QuipuError on malformed).
- `physical_size(quipu) -> dict`: knots count, cords count, cord_metres
  (model: 0.30 m per cord + 0.02 m per knot cluster spacing — state model),
  serialized_bytes = len(json.dumps(to_dict, separators=(",",":")).encode()).
- Damage helpers (pure, return new Quipu): `cut_cord(quipu, index)`,
  `slip_knot(quipu, cord_index, knot_index, delta)` (turns += delta, clamp
  1..9, checksum knot untouched), `fade_colour(quipu, cord_index)`
  (colour="faded", label kept), `fade_label(quipu, cord_index)`.
- Tests: round-trip (incl. 0, 1, 9, 10, 101, 999999, multi-record/field),
  checksum catches slip, cut detected via summary, recover one cut cord,
  fade colour still decodes, malformed from_dict, range/type errors.

## Slice B — SPEC + bench + CLI (`SPEC.md`, `bench/bench.py`, `bin/quipu`, `tests/test_bench_cli.py`)
- SPEC.md RFC-style, explicitly not IETF, not a historical-accuracy claim:
  cord/knot/colour model, digit encoding, checksum+summary, damage model,
  tactile reading, security (no confidentiality/authenticity), honest limits.
- `bench/bench.py`: seeded; datasets (small ledger, census-like 200 records,
  sparse). Compare quipu serialized_bytes + knots + cord_metres vs JSON and
  CSV bytes for same records. Damage trials: cut one cord / slip one knot /
  fade colour, N seeded trials: detection rate, recovery rate (recover=True),
  silent-corruption rate for quipu vs JSON/CSV under analogous byte damage
  (truncate/flip digit) — define analogy explicitly, no fabricated numbers;
  if core absent, refuse (exit 2), never invent results.
  Writes `bench/results.json` only when run at integration against merged core
  (do NOT commit results.json in slice PR if core not merged yet).
- `bin/quipu` executable: `demo|bench|encode|decode`, exit 0/2/1.
  encode: JSON records from stdin/file -> quipu JSON; decode: reverse.
- Tests must pass without core (skip/refusal paths) and with it.

## Slice C — demo (`web/index.html`, `web/quipu.js`, `web/style.css` or inline, `tests/test_demo.py`)
- Self-contained, zero external resources, labelled in-browser simulation.
- Cords hanging from a main cord (SVG/canvas), knots by place/colour,
  sample records encode live, buttons: cut cord / slip knot / fade colour,
  decode verdict in words (ok / detected / recovered), counters
  (knots, metres, bytes vs JSON). Loading state, keyboard + reduced-motion,
  status in words not colour alone.
- tests/test_demo.py: static checks (files exist, no external URLs,
  simulation label present).

## All slices
- Branch per slice, PR closing its issue, merge only after green CI
  (Python 3.10 + 3.12 unittest discover).
- Push via GT API helper ~/workspace/ci-healer-tools/api_push.py
  (plain git push never works for GeltraxGT). Identity
  GeltraxGT <88043201+GeltraxGT@users.noreply.github.com>.
- No backdating, no credentials, Geltrax69 untouched.
- Integration (coordinator): real bench results.json, screenshots/GIF
  headless Chromium unique port, full README with honest losses,
  exec-bit fix if API push drops it, fresh-clone tests, Pages 200.
