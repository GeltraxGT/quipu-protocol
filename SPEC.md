# Quipu Protocol — Specification

Status: Experimental research example (crazy-concepts series)
Version: 0.1
Date: 2026-12-13

> This document is written in an RFC-like style for readability. It is
> **not** an IETF RFC, has not been reviewed by the IETF, and claims no
> standards status. It is also **not a historical-accuracy claim**: it is
> inspired by Inca quipu (knotted-cord records), but the encoding below is
> an invented, simplified scheme for a software experiment. Real quipu
> scholarship is richer and contested; nothing here should be cited as
> history.

## Abstract

The Quipu Protocol encodes a list of records — each record a mapping from
field name to a non-negative integer — as a set of cords hanging from an
implied main cord. Each (record, field) pair becomes one cord. The field
is identified by the cord's colour (with a written label as backup), and
the value is encoded in knots: knot kind and decimal place carry the
digits. Every cord carries a checksum knot, and one extra summary cord
encodes the grand total of all values. The checksum and summary exist so
that common physical damage — a cut cord, a slipped knot, a faded colour —
is *detected*, and in one narrow case *repaired arithmetically*. The
format is tactile-readable in principle: a reader can feel knot kind,
count turns, and find decimal places by position along the cord.

It is, by design, a poor storage format by modern measures. See
"Honest limits" (§11): it will almost certainly lose to JSON and CSV on
size, and the benchmark in `bench/bench.py` exists to publish that loss
with numbers rather than hide it.

## 1. Terminology

The key words MUST, MUST NOT, SHOULD, and MAY are used in their ordinary
English sense here (this is not an IETF document; see the note above).

- **Record**: a mapping `field -> int`, value in `0..999999`.
- **Cord**: the encoding of one (record, field) value, plus its checksum.
- **Knot**: one tied unit on a cord, with a kind, a decimal place, a turn
  count, and a colour.
- **Cluster**: the knots at one decimal place on one cord (in this scheme,
  at most one knot per place).
- **Summary cord**: a distinguished cord encoding the grand total.
- **Main cord**: the cord from which all data cords hang. It carries no
  data in this version; it is structure, not payload.

## 2. Data model

A quipu consists of:

- `fields`: the ordered list of field names shared by the records.
- `record_count`: the number of records.
- `cords`: data cords in record-major order — for each record in order,
  one cord per field, in field order. Record boundaries are therefore
  recoverable only from `fields` and `record_count`; a bare pile of cords
  without those two values is ambiguous, and decoders MUST NOT guess.
- `summary`: one summary cord, or absent (`None`) if it has been lost.

Each cord has a `colour` (string), a `label` (the field name the colour
stands for, possibly empty if the label has faded), and a list of knots.
Each knot has a `kind`, a `place`, a `turns` count, and a `colour`
(inherited from its cord in this version).

## 3. Colour assignment

Colours are assigned deterministically from a fixed palette by field
order: the first field gets the first palette colour, and so on, wrapping
if there are more fields than palette entries. Colour is therefore a
*category* signal, not a value signal: all cords for the same field share
a colour across records, so a reader can gather "all the maize cords" by
eye or by touch-adjacent sorting before reading any digits.

Colour alone MUST NOT be treated as identity. Dyes fade (§9), palettes
wrap, and two fields may share a colour after wrapping. The label is the
authoritative field name when present; colour is the fast path.

The summary cord's colour is the reserved string `"summary"`, which MUST
NOT be assigned to a data field.

## 4. Digit encoding

Values are decimal, `0..999999` (up to six digits). Negative values are
not representable and MUST be rejected at encode time; there is no sign
knot in this version. Non-integer values (including booleans, which are
integers in Python but not counts) MUST likewise be rejected.

Each decimal digit is encoded at its place (`place 0` = units,
`place 1` = tens, …, `place 5` = hundred-thousands):

| Digit | Place | Knot kind | Turns |
|------:|------:|-----------|------:|
| 0 | any | — (no knot) | — |
| 1 | 0 | `figure8` | 1 |
| 2–9 | 0 | `long` | digit |
| 1–9 | ≥1 | `single` | digit |

That is: above the units place, a digit is a cluster of that many turns
in a single knot; at the units place, the knot *kind* distinguishes 1
(figure-eight) from 2–9 (long knot with that many turns). Zero is the
absence of a knot at that place — which is exactly why position along
the cord matters (§8): an empty place must be read as "zero here", not
as "nothing here".

Worked examples (digit knots only, checksum omitted):

- `0` → no digit knots.
- `1` → figure8, place 0, turns 1.
- `9` → long, place 0, turns 9.
- `10` → single, place 1, turns 1.
- `101` → single place 2 turns 1; figure8 place 0 turns 1 (tens = 0, no knot).
- `999999` → single knots at places 5..1, turns 9 each; long place 0, turns 9.

## 5. Checksum knot

Every cord, including the summary cord, carries exactly one checksum
knot: kind `checksum`, place `-1`, with

```
turns = (value * 7 + sum_of_decimal_digits(value)) % 9 + 1
```

so `turns` is always in `1..9`. This is a *detection* device, not a
correction code: it is a single decimal-ish digit of redundancy. A
changed value will usually change the checksum, but collisions exist —
roughly, a random change has about a 1-in-9 chance of leaving the
checksum unchanged, and a deliberate forger can always recompute it (§10).
Decoders MUST verify every cord's checksum and MUST report a mismatch
as an error naming the cord, rather than silently returning the value.

Note what the checksum does not cover: the field identity. Swapping two
cords' colours/labels, or reordering cords, is not detected by per-cord
checksums. The summary (§6) catches some of this only if totals change.

## 6. Summary cord

The summary cord encodes the grand total of all values in all records,
using the same digit encoding (§4) and its own checksum knot (§5), with
colour `"summary"`. An empty record list yields no data cords and a
summary of 0.

On decode, if a summary cord is present, its total MUST be compared
against the sum of the decoded cord values; a mismatch is an error
(unless recovery is explicitly requested, §9). The summary is what turns
"a cord is missing" from silent data loss into a detected error: the
remaining cords are each internally consistent, but they no longer add
up.

The summary is a single total, not per-field subtotals. It can therefore
localise *that* something is wrong, but not *which* field or record,
beyond what per-cord checksums already say. Per-colour summary clusters
would localise better and cost more cord; this version deliberately
keeps the simple form and says so.

## 7. Serialisation

The machine-readable form is JSON: an object carrying `fields`,
`record_count`, the cord list (each cord: colour, label, knots with
kind/place/turns/colour), and the summary cord or `null`. Decoders MUST
validate strictly — unknown knot kinds, out-of-range places or turns,
wrong types, and inconsistent counts are errors, not things to coerce.
A lenient decoder would convert detectable damage into silent corruption,
which is the one failure mode this format exists to avoid.

Serialised size is reported as the byte length of the compact JSON form
(no insignificant whitespace). That number is the honest comparison
against JSON/CSV records in the benchmark: the quipu's JSON is a
*description of a physical object*, and it is much larger than the data
it describes. That is expected, and published.

## 8. Tactile reading

Reading a cord by touch, in order:

1. Identify the cord's field by colour if the dye survives, else by its
   label, else stop — an unidentifiable cord is an error, not a guess.
2. Run a finger along the cord from the main cord outward. Places are
   ordered along the cord; cluster spacing marks place boundaries, so an
   empty stretch at a known position reads as zero.
3. At each place, feel the knot kind: figure-eight (a crossing) versus
   long knot (a wrapped barrel) at the units place; count turns for the
   digit.
4. Read the checksum knot last and check it against the value read.
   A mismatch means "read again, then distrust" — never "adjust the
   value to fit".
5. After all cords, read the summary cord and check the grand total.

This is a model of tactile reading, not a tested accessibility claim:
no blind readers were consulted, knot kinds may be hard to distinguish
in real fibre, and turn-counting by touch is error-prone. The checksum
exists partly because human reading is fallible.

## 9. Damage model

The format is designed against four specific, mundane damages. Helpers
in the core library simulate each one purely (returning a new quipu):

- **Cut cord** — a whole cord is removed. Detected by cord count versus
  `fields × record_count` and by the summary total. *Recovery*: with
  recovery explicitly requested, exactly one missing (or
  checksum-corrupt) cord, and an intact summary, the missing value is
  reconstructed arithmetically as
  `summary_total − sum(other values)`, provided the result is in range
  and consistent with a repaired knot set. This is arithmetic, not
  magic: it works because the total was stored redundantly, it recovers
  exactly one value, and it cannot recover *which* record/field beyond
  the missing cord's position. Two cut cords are unrecoverable and MUST
  be reported as such.
- **Slipped knot** — a knot's turn count changes by a small delta
  (clamped to 1..9; the checksum knot itself is not slipped in the
  model). Detected by the cord's checksum in most cases (§5 gives the
  collision caveat). Not correctable from the checksum alone; recovery
  via the summary is possible only in the single-corrupt-cord case
  above, and only if the checksum actually caught it.
- **Faded colour** — colour becomes `"faded"`, label kept. Decoding
  still succeeds via the label. This is the designed-for case: colour
  is a convenience, label is identity.
- **Faded label** — label becomes empty, colour kept. Decoding may
  proceed via colour-to-field mapping if unambiguous. If both colour
  and label are unknown, decoding MUST fail: inventing a field would be
  silent corruption.

Damage outside this model — swapped cords, retied knots with a
recomputed checksum, a replaced summary, fire — is not detected in
general. §10 is blunt about why.

## 10. Security considerations

There is no confidentiality: anyone who can see or touch the cords and
knows this specification can read every value. There is no authenticity:
anyone can tie a cord, recompute a checksum, and retie a summary to
match; the checksum detects accidents, not adversaries. There is no
integrity protection against a deliberate editor, no access control, and
no privacy for the people a census-like record describes. Do not store
anything sensitive in this format, in cord or in JSON form. (The JSON
form inherits all of this and adds the usual parser-attack surface,
hence the strict validation in §7.)

## 11. Honest limits

- **Size**: a value costs a cord (~0.30 m in the physical model, plus
  ~0.02 m per knot cluster) and, serialised, a JSON object per knot.
  JSON records and CSV rows for the same data will be far smaller.
  The benchmark publishes the ratio; expect to lose by a lot.
- **Range**: non-negative integers up to 999999 only. No negatives, no
  fractions, no strings, no dates, no nesting. Real ledgers need all of
  those.
- **Error handling**: detection is probabilistic (checksum collisions),
  correction is limited to exactly one cord via the summary, and
  reordering/identity swaps are largely undetected.
- **Throughput**: tying and reading cords is human-speed. This is a
  teaching artifact about redundancy and damage, not a storage medium.
- **History**: inspired by, not faithful to, historical quipu (§0 note).
  Colour semantics, subsidiary cords, and any non-numeric content of
  real quipu are out of scope.
- **Physical model**: cord metres use a stated model (0.30 m per cord +
  0.02 m per knot cluster). Real cord length depends on fibre, knot
  size, and spacing; treat metres as an order-of-magnitude illustration,
  not a measurement.

## 12. Benchmark and CLI

`bench/bench.py` (seeded, standard library only) compares, on a small
ledger, a census-like set of 200 records, and a sparse set: quipu
serialised bytes, knot count, and cord metres versus JSON and CSV bytes
for the same records; and, over seeded damage trials, detection,
recovery, and silent-corruption rates for cut/slip/fade damage versus
analogous byte damage to JSON/CSV (truncation for a cut, a flipped digit
for a slip; fade has no text analogue and is reported as such). The
analogy is defined in the benchmark output itself. If the core library
is absent, the benchmark refuses (exit 2) rather than inventing numbers.

`bin/quipu` provides `demo`, `bench`, `encode` (JSON records on
stdin/file → quipu JSON), and `decode` (quipu JSON → records, with
`--recover`). Exit codes: 0 success, 1 data/IO error, 2 core library
unavailable or usage error.
