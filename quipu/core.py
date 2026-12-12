"""Quipu Protocol core: knotted-cord records.

Inca-quipu-inspired encoding (not a historical claim). Each
(record, field) pair becomes one cord; the field determines the cord
colour (deterministically, by field order) and is also stored as the
cord label. A value 0..999999 is encoded digit by digit:

- units place (place 0): digit 1 is a ``figure8`` knot (turns=1),
  digits 2..9 are a ``long`` knot (turns=digit), digit 0 is no knot;
- higher places (place >= 1): digit d > 0 is one ``single`` knot with
  turns=d at that place, digit 0 is no knot.

Every cord ends with a ``checksum`` knot (place=-1) whose turns are
``(value * 7 + sum_of_digits) % 9 + 1``. A summary cord (colour
``"summary"``) encodes the grand total of all values, also checksummed,
so a missing or slipped cord is detectable -- and, with
``decode(..., recover=True)``, exactly one missing/corrupt cord can be
reconstructed arithmetically as ``summary_total - sum(other values)``.
That recovery is arithmetic, not magic: it needs the summary intact,
every other cord intact, the result in range, and (for a corrupt cord
still present) the stored checksum knot to agree with the repaired
value. If a missing cord's position cannot be located uniquely from
the surviving label/colour sequence (e.g. single-field records, where
every cord looks alike), recovery refuses rather than guessing an
order.

Negative values are not supported and raise :class:`QuipuError`;
records must all carry the same set of fields.
"""

from __future__ import annotations

import copy
import json
from dataclasses import dataclass, field

__all__ = [
    "QuipuError",
    "Knot",
    "Cord",
    "Quipu",
    "PALETTE",
    "MAX_VALUE",
    "encode_records",
    "decode",
    "to_dict",
    "from_dict",
    "physical_size",
    "cut_cord",
    "slip_knot",
    "fade_colour",
    "fade_label",
]

MAX_VALUE = 999999

#: Deterministic cord colours, assigned by field order. Beyond the
#: palette, colours repeat with a cycle suffix (``red-2`` ...) so every
#: field keeps a unique colour.
PALETTE = (
    "red",
    "blue",
    "green",
    "yellow",
    "black",
    "white",
    "brown",
    "purple",
    "orange",
    "pink",
)

_KINDS = ("single", "long", "figure8", "checksum")
_SUMMARY_COLOUR = "summary"
_FADED = "faded"


class QuipuError(Exception):
    """Raised for unencodable records and damaged/malformed quipus."""


@dataclass
class Knot:
    kind: str  # "single" | "long" | "figure8" | "checksum"
    place: int  # decimal place; -1 for the checksum knot
    turns: int  # digit value encoded (checksum: 1..9 check value)
    colour: str


@dataclass
class Cord:
    colour: str
    knots: list[Knot] = field(default_factory=list)
    label: str = ""  # field name the colour stands for; "" if faded


@dataclass
class Quipu:
    cords: list[Cord] = field(default_factory=list)
    summary: Cord | None = None
    fields: list[str] = field(default_factory=list)
    record_count: int = 0


# ---------------------------------------------------------------- helpers

def _is_int(value) -> bool:
    return isinstance(value, int) and not isinstance(value, bool)


def _colour_for_field(index: int) -> str:
    base = PALETTE[index % len(PALETTE)]
    cycle = index // len(PALETTE)
    return base if cycle == 0 else f"{base}-{cycle + 1}"


def _checksum_turns(value: int) -> int:
    return (value * 7 + sum(int(d) for d in str(value))) % 9 + 1


def _value_knots(value: int, colour: str) -> list[Knot]:
    """Digit knots for ``value`` (no checksum), most significant first."""
    knots: list[Knot] = []
    digits = str(value)
    for offset, ch in enumerate(digits):
        place = len(digits) - 1 - offset
        digit = int(ch)
        if digit == 0:
            continue
        if place == 0:
            kind = "figure8" if digit == 1 else "long"
        else:
            kind = "single"
        knots.append(Knot(kind=kind, place=place, turns=digit, colour=colour))
    return knots


def _make_cord(value: int, colour: str, label: str) -> Cord:
    knots = _value_knots(value, colour)
    knots.append(
        Knot(kind="checksum", place=-1, turns=_checksum_turns(value), colour=colour)
    )
    return Cord(colour=colour, knots=knots, label=label)


def _validate_knot(knot, where: str) -> None:
    if not isinstance(knot, Knot):
        raise QuipuError(f"{where}: not a Knot")
    if knot.kind not in _KINDS:
        raise QuipuError(f"{where}: unknown knot kind {knot.kind!r}")
    if not _is_int(knot.place) or not _is_int(knot.turns):
        raise QuipuError(f"{where}: place and turns must be ints")
    if not isinstance(knot.colour, str):
        raise QuipuError(f"{where}: knot colour must be a str")
    if knot.kind == "checksum":
        if knot.place != -1 or not 1 <= knot.turns <= 9:
            raise QuipuError(f"{where}: checksum knot needs place=-1, turns 1..9")
    elif knot.kind == "figure8":
        if knot.place != 0 or knot.turns != 1:
            raise QuipuError(f"{where}: figure8 knot needs place=0, turns=1")
    elif knot.kind == "long":
        if knot.place != 0 or not 2 <= knot.turns <= 9:
            raise QuipuError(f"{where}: long knot needs place=0, turns 2..9")
    else:  # single
        if knot.place < 1 or not 1 <= knot.turns <= 9:
            raise QuipuError(f"{where}: single knot needs place>=1, turns 1..9")


def _cord_value(cord: Cord, where: str, *, max_place: int | None) -> tuple[int, int | None]:
    """Validate a cord's knots; return (value, stored checksum or None)."""
    if not isinstance(cord, Cord):
        raise QuipuError(f"{where}: not a Cord")
    if not isinstance(cord.colour, str) or not isinstance(cord.label, str):
        raise QuipuError(f"{where}: cord colour and label must be strs")
    if not isinstance(cord.knots, list):
        raise QuipuError(f"{where}: knots must be a list")
    value = 0
    checksum: int | None = None
    seen_places: set[int] = set()
    for i, knot in enumerate(cord.knots):
        _validate_knot(knot, f"{where} knot {i}")
        if knot.kind == "checksum":
            if checksum is not None:
                raise QuipuError(f"{where}: more than one checksum knot")
            checksum = knot.turns
            continue
        if knot.place in seen_places:
            raise QuipuError(f"{where}: duplicate knot at place {knot.place}")
        seen_places.add(knot.place)
        if max_place is not None and knot.place > max_place:
            raise QuipuError(f"{where}: value out of range (place {knot.place})")
        if knot.place > 18:
            raise QuipuError(f"{where}: value implausibly large (place {knot.place})")
        value += knot.turns * (10 ** knot.place)
    return value, checksum


# ---------------------------------------------------------------- encode

def encode_records(records: list[dict]) -> Quipu:
    """Encode ``records`` (field -> int in 0..999999) as a Quipu.

    Cords are emitted record-major, fields in first-record order.
    Negative, non-int, bool, or out-of-range values raise QuipuError,
    as do records whose field sets differ. Empty input yields a Quipu
    with no cords and a summary cord encoding 0.
    """
    if not isinstance(records, (list, tuple)):
        raise QuipuError("records must be a list of dicts")
    fields: list[str] = []
    for r, record in enumerate(records):
        if not isinstance(record, dict):
            raise QuipuError(f"record {r}: not a dict")
        for name in record:
            if not isinstance(name, str) or not name:
                raise QuipuError(f"record {r}: field names must be non-empty strs")
        if r == 0:
            fields = list(record.keys())
        elif set(record.keys()) != set(fields):
            raise QuipuError(
                f"record {r}: fields {sorted(record)} do not match "
                f"first record's fields {sorted(fields)}"
            )
        for name, value in record.items():
            if not _is_int(value):
                raise QuipuError(f"record {r} field {name!r}: value must be an int")
            if value < 0:
                raise QuipuError(
                    f"record {r} field {name!r}: negative values are not supported"
                )
            if value > MAX_VALUE:
                raise QuipuError(
                    f"record {r} field {name!r}: value {value} exceeds {MAX_VALUE}"
                )
    cords: list[Cord] = []
    total = 0
    for record in records:
        for index, name in enumerate(fields):
            value = record[name]
            total += value
            cords.append(_make_cord(value, _colour_for_field(index), name))
    summary = _make_cord(total, _SUMMARY_COLOUR, _SUMMARY_COLOUR)
    return Quipu(
        cords=cords, summary=summary, fields=fields, record_count=len(records)
    )


# ---------------------------------------------------------------- decode

def _expected_field(quipu: Quipu, position: int) -> str:
    return quipu.fields[position % len(quipu.fields)]


def _cord_matches_field(cord: Cord, quipu: Quipu, position: int) -> bool:
    """True if label/colour are consistent with the field at ``position``.

    A faded colour decodes via its label; a faded label decodes via its
    colour. Both unknown is an error, handled by the caller.
    """
    field_name = _expected_field(quipu, position)
    expected_colour = _colour_for_field(position % len(quipu.fields))
    if cord.label and cord.label != field_name:
        return False
    if cord.colour == expected_colour:
        return True
    if cord.colour == _FADED:
        return bool(cord.label)
    # An unknown (non-palette) colour with a valid label is treated as
    # faded; a known colour belonging to another field is a mismatch.
    known = {_colour_for_field(i) for i in range(len(quipu.fields))}
    return cord.colour not in known and bool(cord.label)


def _check_quipu_shape(quipu) -> None:
    if not isinstance(quipu, Quipu):
        raise QuipuError("not a Quipu")
    if not isinstance(quipu.cords, list):
        raise QuipuError("cords must be a list")
    if (
        not isinstance(quipu.fields, list)
        or any(not isinstance(f, str) or not f for f in quipu.fields)
        or len(set(quipu.fields)) != len(quipu.fields)
    ):
        raise QuipuError("fields must be a list of unique non-empty strs")
    if not _is_int(quipu.record_count) or quipu.record_count < 0:
        raise QuipuError("record_count must be a non-negative int")
    if quipu.summary is not None and not isinstance(quipu.summary, Cord):
        raise QuipuError("summary must be a Cord or None")


def decode(quipu: Quipu, *, recover: bool = False) -> list[dict]:
    """Decode a Quipu back to records, verifying checksums and summary.

    A checksum mismatch raises QuipuError naming the cord index; a
    summary mismatch raises QuipuError. With ``recover=True`` and
    exactly one cord missing or checksum-corrupt, and the summary
    intact, that cord's value is reconstructed as
    ``summary_total - sum(other values)`` (arithmetic recovery; see the
    module docstring for the exact conditions).
    """
    _check_quipu_shape(quipu)
    expected = quipu.record_count * len(quipu.fields)
    if len(quipu.cords) > expected:
        raise QuipuError(
            f"too many cords: {len(quipu.cords)} for "
            f"{quipu.record_count} records x {len(quipu.fields)} fields"
        )

    # Summary first: recovery and cut-detection both depend on it.
    summary_total: int | None = None
    if quipu.summary is not None:
        summary_total, summary_checksum = _cord_value(
            quipu.summary, "summary cord", max_place=None
        )
        if summary_checksum is None or summary_checksum != _checksum_turns(summary_total):
            raise QuipuError("summary cord: checksum mismatch")

    missing = expected - len(quipu.cords)
    if missing > 1:
        raise QuipuError(f"{missing} cords missing; at most one can be recovered")
    if missing == 1 and not recover:
        raise QuipuError(
            "one cord is missing (cut cord detected"
            + (" via summary" if summary_total is not None else "")
            + "); pass recover=True to reconstruct it"
        )

    # Locate the missing cord, if any, by aligning the surviving
    # label/colour sequence against the expected record-major sequence.
    positions: list[int]  # expected position of each surviving cord
    missing_position: int | None = None
    if missing == 0:
        positions = list(range(expected))
        for i, cord in enumerate(quipu.cords):
            if not _cord_matches_field(cord, quipu, i):
                if not cord.label and cord.colour in (_FADED, ""):
                    raise QuipuError(
                        f"cord {i}: label and colour both unknown; cannot decode"
                    )
                raise QuipuError(
                    f"cord {i}: label/colour do not match expected field "
                    f"{_expected_field(quipu, i)!r}"
                )
    else:
        alignments = []
        for gap in range(expected):
            cand = [p for p in range(expected) if p != gap]
            if all(
                _cord_matches_field(cord, quipu, pos)
                for cord, pos in zip(quipu.cords, cand)
            ):
                alignments.append(gap)
        if not alignments:
            raise QuipuError(
                "one cord is missing and the survivors do not align with "
                "the expected field sequence"
            )
        if len(alignments) > 1:
            raise QuipuError(
                "one cord is missing but its position is ambiguous "
                f"(could be any of {alignments}); refusing to guess"
            )
        missing_position = alignments[0]
        positions = [p for p in range(expected) if p != missing_position]

    # Read values, noting checksum-corrupt cords.
    values: dict[int, int] = {}
    corrupt: list[tuple[int, int, int | None]] = []  # (cord index, position, stored checksum)
    for i, (cord, pos) in enumerate(zip(quipu.cords, positions)):
        value, checksum = _cord_value(cord, f"cord {i}", max_place=5)
        if value > MAX_VALUE:
            raise QuipuError(f"cord {i}: value {value} exceeds {MAX_VALUE}")
        if checksum is None or checksum != _checksum_turns(value):
            corrupt.append((i, pos, checksum))
        else:
            values[pos] = value

    problems = len(corrupt) + missing
    if corrupt and not recover:
        i = corrupt[0][0]
        raise QuipuError(f"cord {i}: checksum mismatch")
    if problems > 1:
        raise QuipuError(
            f"{problems} cords missing/corrupt; at most one can be recovered"
        )
    if problems == 1:
        if summary_total is None:
            raise QuipuError("cannot recover: no summary cord")
        repaired = summary_total - sum(values.values())
        if not 0 <= repaired <= MAX_VALUE:
            raise QuipuError(
                f"cannot recover: reconstructed value {repaired} out of range"
            )
        if corrupt:
            i, pos, stored = corrupt[0]
            if stored is not None and stored != _checksum_turns(repaired):
                raise QuipuError(
                    f"cord {i}: reconstructed value {repaired} is inconsistent "
                    "with the stored checksum knot; refusing to recover"
                )
            values[pos] = repaired
        else:
            assert missing_position is not None
            values[missing_position] = repaired
    elif summary_total is not None and sum(values.values()) != summary_total:
        raise QuipuError(
            f"summary mismatch: cords total {sum(values.values())}, "
            f"summary cord encodes {summary_total}"
        )

    records: list[dict] = []
    for r in range(quipu.record_count):
        record = {}
        for f, name in enumerate(quipu.fields):
            record[name] = values[r * len(quipu.fields) + f]
        records.append(record)
    return records


# ------------------------------------------------------------ serialisation

def _cord_to_dict(cord: Cord) -> dict:
    return {
        "colour": cord.colour,
        "label": cord.label,
        "knots": [
            {
                "kind": k.kind,
                "place": k.place,
                "turns": k.turns,
                "colour": k.colour,
            }
            for k in cord.knots
        ],
    }


def to_dict(quipu: Quipu) -> dict:
    """JSON-serialisable dict form of a Quipu."""
    _check_quipu_shape(quipu)
    return {
        "fields": list(quipu.fields),
        "record_count": quipu.record_count,
        "cords": [_cord_to_dict(c) for c in quipu.cords],
        "summary": _cord_to_dict(quipu.summary) if quipu.summary is not None else None,
    }


def _cord_from_dict(data, where: str) -> Cord:
    if not isinstance(data, dict) or set(data) != {"colour", "label", "knots"}:
        raise QuipuError(f"{where}: cord must be an object with colour, label, knots")
    if not isinstance(data["colour"], str) or not isinstance(data["label"], str):
        raise QuipuError(f"{where}: colour and label must be strs")
    if not isinstance(data["knots"], list):
        raise QuipuError(f"{where}: knots must be a list")
    knots = []
    for i, kd in enumerate(data["knots"]):
        if not isinstance(kd, dict) or set(kd) != {"kind", "place", "turns", "colour"}:
            raise QuipuError(
                f"{where} knot {i}: must be an object with kind, place, turns, colour"
            )
        knot = Knot(
            kind=kd["kind"], place=kd["place"], turns=kd["turns"], colour=kd["colour"]
        )
        _validate_knot(knot, f"{where} knot {i}")
        knots.append(knot)
    cord = Cord(colour=data["colour"], knots=knots, label=data["label"])
    _cord_value(cord, where, max_place=None)  # duplicate places / checksums
    return cord


def from_dict(data) -> Quipu:
    """Rebuild a Quipu from :func:`to_dict` output; strict validation.

    Structural malformation raises QuipuError. A damaged-but-well-formed
    quipu (e.g. one cord cut, a slipped knot) is accepted here and
    reported by :func:`decode`, so recovery stays possible.
    """
    if not isinstance(data, dict) or set(data) != {
        "fields",
        "record_count",
        "cords",
        "summary",
    }:
        raise QuipuError(
            "quipu must be an object with fields, record_count, cords, summary"
        )
    fields, record_count = data["fields"], data["record_count"]
    if (
        not isinstance(fields, list)
        or any(not isinstance(f, str) or not f for f in fields)
        or len(set(fields)) != len(fields)
    ):
        raise QuipuError("fields must be a list of unique non-empty strs")
    if not _is_int(record_count) or record_count < 0:
        raise QuipuError("record_count must be a non-negative int")
    if not isinstance(data["cords"], list):
        raise QuipuError("cords must be a list")
    if len(data["cords"]) > record_count * len(fields):
        raise QuipuError("more cords than record_count x fields allows")
    cords = [_cord_from_dict(c, f"cord {i}") for i, c in enumerate(data["cords"])]
    for i, cord in enumerate(cords):
        value, _ = _cord_value(cord, f"cord {i}", max_place=5)
        if value > MAX_VALUE:
            raise QuipuError(f"cord {i}: value {value} exceeds {MAX_VALUE}")
    summary = None
    if data["summary"] is not None:
        summary = _cord_from_dict(data["summary"], "summary cord")
        if summary.colour != _SUMMARY_COLOUR:
            raise QuipuError("summary cord colour must be 'summary'")
    return Quipu(cords=cords, summary=summary, fields=list(fields), record_count=record_count)


def physical_size(quipu: Quipu) -> dict:
    """Size model: 0.30 m per cord + 0.02 m per knot (cluster spacing),
    counting the summary cord. ``serialized_bytes`` is the compact-JSON
    size of :func:`to_dict`."""
    _check_quipu_shape(quipu)
    all_cords = list(quipu.cords) + ([quipu.summary] if quipu.summary else [])
    knots = sum(len(c.knots) for c in all_cords)
    return {
        "knots": knots,
        "cords": len(all_cords),
        "cord_metres": round(0.30 * len(all_cords) + 0.02 * knots, 4),
        "serialized_bytes": len(
            json.dumps(to_dict(quipu), separators=(",", ":")).encode()
        ),
        "model": "0.30 m per cord + 0.02 m per knot, summary cord included",
    }


# ------------------------------------------------------------ damage helpers
# All pure: they return a new Quipu and never mutate the input.

def _checked_index(quipu: Quipu, index, what: str = "cord") -> int:
    _check_quipu_shape(quipu)
    if not _is_int(index) or not 0 <= index < len(quipu.cords):
        raise QuipuError(f"{what} index {index!r} out of range")
    return index


def cut_cord(quipu: Quipu, index: int) -> Quipu:
    """New Quipu with cord ``index`` removed (summary untouched)."""
    _checked_index(quipu, index)
    damaged = copy.deepcopy(quipu)
    del damaged.cords[index]
    return damaged


def slip_knot(quipu: Quipu, cord_index: int, knot_index: int, delta: int) -> Quipu:
    """New Quipu with one knot's turns shifted by ``delta``, clamped 1..9.

    The checksum knot is untouched (slipping it is a no-op copy). A
    units knot that slips across 1 turn changes kind accordingly
    (figure8 <-> long), as a physically re-tied knot would.
    """
    _checked_index(quipu, cord_index)
    if not _is_int(delta):
        raise QuipuError("delta must be an int")
    knots = quipu.cords[cord_index].knots
    if not _is_int(knot_index) or not 0 <= knot_index < len(knots):
        raise QuipuError(f"knot index {knot_index!r} out of range")
    damaged = copy.deepcopy(quipu)
    knot = damaged.cords[cord_index].knots[knot_index]
    if knot.kind == "checksum":
        return damaged
    knot.turns = max(1, min(9, knot.turns + delta))
    if knot.place == 0:
        knot.kind = "figure8" if knot.turns == 1 else "long"
    return damaged


def fade_colour(quipu: Quipu, cord_index: int) -> Quipu:
    """New Quipu with cord ``cord_index``'s colour (cord and knots)
    faded; the label is kept, so it still decodes."""
    _checked_index(quipu, cord_index)
    damaged = copy.deepcopy(quipu)
    cord = damaged.cords[cord_index]
    cord.colour = _FADED
    for knot in cord.knots:
        knot.colour = _FADED
    return damaged


def fade_label(quipu: Quipu, cord_index: int) -> Quipu:
    """New Quipu with cord ``cord_index``'s label faded; colour kept."""
    _checked_index(quipu, cord_index)
    damaged = copy.deepcopy(quipu)
    damaged.cords[cord_index].label = ""
    return damaged
