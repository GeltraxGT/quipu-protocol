# Quipu Protocol

Knotted-cord records: data encoded in knot type, position and colour on cords,
tactile-readable, with checksum knots and a summary cord for error detection
and single-cord recovery. Inspired by Inca quipu — a research example, not a
claim of historical accuracy.

**Live demo:** https://geltraxgt.github.io/quipu-protocol/
**Spec:** [SPEC.md](SPEC.md) · **Contract:** [CONTRACT.md](CONTRACT.md)

![Demo](docs/screenshots/demo.png)
![Cut, slip, fade — decode verdicts](docs/screenshots/damage.gif)

## How it works

- Each (record, field) is one cord; cord colour (plus label) says which field.
- Knot position = decimal place; knot turns = digit. Single knots at tens and
  above, long knots for units 2–9, figure-8 for units 1, zero = empty space.
- Every cord ends in a checksum knot: `turns = (value*7 + digit_sum) % 9 + 1`.
- A summary cord encodes the grand total. If exactly one cord is cut or
  corrupt and the summary is intact, its value is rebuilt arithmetically:
  summary total − sum of the rest. That is arithmetic, not magic — two damaged
  cords, a damaged summary, or an ambiguously located cut are refused, never
  guessed.
- A faded colour still decodes from its label. Lose both and the cord is
  unreadable, reported by index.
- Values are whole numbers 0–999999 only; negatives are rejected.

```sh
echo '[{"maize":1204,"beans":87},{"maize":305,"beans":101}]' | ./bin/quipu encode
./bin/quipu demo
./bin/quipu bench        # rewrites bench/results.json (slow: seeded damage trials)
python3 -m unittest discover -s tests
```

CLI exit codes: 0 ok, 1 data/IO error, 2 usage or core unavailable
(refuses rather than fabricates).

## Benchmark (real run, `bench/results.json`, seed 20261213)

Size — **quipu loses, by a lot.** Serialised knot-list bytes vs the same
records as JSON/CSV; cord metres use the stated model
(0.30 m per cord + 0.02 m per knot cluster, a model not a measurement):

| dataset | quipu bytes | knots | cord metres | JSON bytes | CSV bytes | vs JSON | vs CSV |
|---|---:|---:|---:|---:|---:|---:|---:|
| small ledger (5 records) | 2,957 | 39 | 5.58 m | 192 | 63 | 15.4× | 46.9× |
| census-like (200 records) | 193,446 | 2,838 | 297.06 m | 11,371 | 3,002 | 17.0× | 64.4× |
| sparse (60 records) | 22,382 | 252 | 59.34 m | 2,198 | 419 | 10.2× | 53.4× |

A 200-record census would need roughly 297 metres of cord. Knots buy tactile
reading and damage behaviour, not compression.

Damage (200 seeded trials each on the census set; text analogue defined in
`bench/results.json`: cut ≈ truncate bytes, slip ≈ flip one digit,
fade = no text analogue):

| damage | quipu | JSON analogue | CSV analogue |
|---|---|---|---|
| cut one cord / truncate | **recovered 200/200, silent 0** | detected 200/200, recovered 0 | detected 200/200, recovered 0 |
| slip one knot / flip one digit | **recovered 200/200, silent 0** | silent corruption 193/200 (96.5%) | silent corruption 200/200 (100%) |
| fade colour | intact 200/200 (label carries it) | not applicable | not applicable |

Honest reading: the win is narrow and specific — single-cord damage is
detected and arithmetically recovered, where a flipped digit in JSON/CSV
usually parses silently into wrong records. But JSON/CSV plus a checksum
field would get most of this at a fraction of the size; the quipu's real
offer is a record you can read by touch with no power and no parser.
Recovery covers exactly one damaged cord with an intact summary; the
checksum alone has a ~1/9 collision chance per cord (the summary total is
the second check). Truncation detection for text is parsing doing its job,
not a quipu advantage.

## Honest limits

- Loses on size to JSON (10–17×) and CSV (47–64×) on every dataset; physical
  cord length is a stated model, not measured from real cordage.
- Whole numbers 0–999999 only; no negatives, fractions, strings, or nested
  records. All records must share the same field set.
- No confidentiality or authenticity: anyone who can touch the cords can read
  or re-tie them; checksum/summary detect accidents, not adversaries.
- Tactile readability is by design (knot type/position/turns), not tested
  with blind readers — no accessibility claim is made.
- Demo is a labelled in-browser simulation mirroring the core rules;
  `bench/results.json` numbers are authoritative.
- Single Python-stdlib implementation; benchmark damage trials are slow
  (deepcopy-heavy core on an 800-cord set).

## Layout

- `quipu/core.py` — encode/decode, checksum+summary, damage helpers
- `SPEC.md` — RFC-style spec (explicitly not IETF)
- `bench/bench.py` — seeded size/damage benchmark → `bench/results.json`
- `bin/quipu` — CLI `demo|bench|encode|decode [--recover]`
- `web/` — self-contained demo, zero external resources

MIT licence. Future work: subsidiary cords for strings/sign, redundant
per-colour summary cords (recover one cut per colour), second implementation
against SPEC.
