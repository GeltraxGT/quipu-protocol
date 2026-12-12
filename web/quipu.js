"use strict";
/* Quipu Protocol demo — in-browser simulation, zero external resources.
   Mirrors the core model: digit by knot kind/place/turns, field by cord
   colour + label, checksum knot per cord, summary cord = grand total. */

const PALETTE = ["crimson", "ochre", "indigo", "green", "violet", "teal", "brown", "rose"];
const COLOUR_HEX = {
  crimson: "#b03030", ochre: "#c98a1b", indigo: "#35508f", green: "#4d7c3a",
  violet: "#6d4a9e", teal: "#1f7a72", brown: "#7a4a21", rose: "#c25e7e",
  summary: "#2b2118", faded: "#9a9186"
};
const MAX_VALUE = 999999;

function checksumTurns(value) {
  const digitSum = String(value).split("").reduce((a, d) => a + Number(d), 0);
  return (value * 7 + digitSum) % 9 + 1;
}

function knotsFor(value, colour) {
  if (!Number.isInteger(value) || value < 0) throw new Error("value out of range: " + value);
  const knots = [];
  const digits = String(value);
  for (let i = 0; i < digits.length; i++) {
    const place = digits.length - 1 - i;
    const digit = Number(digits[i]);
    if (digit === 0) continue; // zero digit = no knot at that place
    if (place === 0 && digit === 1) knots.push({ kind: "figure8", place: 0, turns: 1, colour });
    else if (place === 0) knots.push({ kind: "long", place: 0, turns: digit, colour });
    else knots.push({ kind: "single", place, turns: digit, colour });
  }
  knots.push({ kind: "checksum", place: -1, turns: checksumTurns(value), colour });
  return knots;
}

function encodeRecords(records) {
  if (!Array.isArray(records)) throw new Error("records must be a list");
  const fields = [];
  for (const r of records) for (const k of Object.keys(r)) if (!fields.includes(k)) fields.push(k);
  const cords = [];
  let total = 0;
  records.forEach((record, ri) => {
    fields.forEach((field, fi) => {
      const value = record[field];
      if (!Number.isInteger(value) || value < 0 || value > MAX_VALUE) {
        throw new Error("record " + (ri + 1) + " field " + field + ": need a whole number 0–" + MAX_VALUE);
      }
      const colour = PALETTE[fi % PALETTE.length];
      cords.push({ colour, label: field, record: ri, field, cut: false, knots: knotsFor(value, colour) });
      total += value;
    });
  });
  const summary = { colour: "summary", label: "summary", cut: false, knots: knotsFor(total, "summary") };
  return { fields, record_count: records.length, cords, summary };
}

function cordValue(cord) {
  let value = 0, check = null;
  for (const k of cord.knots) {
    if (k.kind === "checksum") check = k.turns;
    else value += k.turns * Math.pow(10, k.place);
  }
  return { value, check, checksumOk: check === checksumTurns(value) };
}

function toDict(q) {
  const cord = (c) => ({
    colour: c.colour, label: c.label,
    knots: c.cut ? [] : c.knots.map((k) => ({ kind: k.kind, place: k.place, turns: k.turns, colour: k.colour }))
  });
  return { fields: q.fields, record_count: q.record_count, cords: q.cords.map(cord), summary: cord(q.summary) };
}

/* Decode the (possibly damaged) quipu. Returns {status, message, records}
   with status one of "ok" | "detected" | "recovered" — always in words. */
function decodeQuipu(q, recover) {
  const summary = cordValue(q.summary);
  if (q.summary.cut || !summary.checksumOk) {
    return { status: "detected", records: null,
      message: "Detected, not recoverable: the summary cord itself is damaged, so there is no trusted total to rebuild from." };
  }
  const slots = q.cords.map((cord, i) => {
    if (cord.cut) return { i, cord, state: "cut", value: null };
    const r = cordValue(cord);
    if (!q.fields.includes(cord.label)) return { i, cord, state: "unknown-label", value: r.value };
    return { i, cord, state: r.checksumOk ? "ok" : "checksum-mismatch", value: r.value };
  });
  const bad = slots.filter((s) => s.state !== "ok");
  const goodSum = slots.filter((s) => s.state === "ok").reduce((a, s) => a + s.value, 0);
  const faded = slots.filter((s) => s.cord.colour === "faded" && s.state === "ok");

  if (bad.length === 0) {
    if (goodSum !== summary.value) {
      return { status: "detected", records: null,
        message: "Detected: every checksum passes but the cords sum to " + goodSum +
          " while the summary cord says " + summary.value + ". Something was re-tied consistently — the summary caught it." };
    }
    const records = rebuild(q, slots.map((s) => s.value));
    return { status: "ok", records,
      message: "All " + slots.length + " cords pass their checksum and sum to the summary total " +
        summary.value + "." + (faded.length
          ? " " + faded.length + " cord(s) have faded colour but still decode from their written label."
          : "") };
  }

  const describe = bad.map((s) => "cord " + (s.i + 1) + " (" + s.cord.label + ", record " +
    (s.cord.record + 1) + ") is " + s.state.replace(/-/g, " ")).join("; ");
  if (bad.length === 1 && recover) {
    const rebuilt = summary.value - goodSum;
    if (rebuilt >= 0 && rebuilt <= MAX_VALUE) {
      const values = slots.map((s) => (s === bad[0] ? rebuilt : s.value));
      return { status: "recovered", records: rebuild(q, values),
        message: "Detected and recovered: " + describe + ". Rebuilt its value arithmetically as " +
          "summary " + summary.value + " − sum of the intact cords " + goodSum + " = " + rebuilt +
          ". Arithmetic, not magic — two damaged cords would be unrecoverable." };
    }
    return { status: "detected", records: null,
      message: "Detected, not recoverable: " + describe + ", and summary − intact cords = " +
        rebuilt + " is outside 0–" + MAX_VALUE + "." };
  }
  return { status: "detected", records: null,
    message: "Detected: " + describe + ". " + (bad.length > 1
      ? "More than one damaged cord cannot be rebuilt from a single summary total."
      : "Recovery is switched off; tick “Attempt recovery” to rebuild it from the summary cord.") };
}

function rebuild(q, values) {
  const records = [];
  for (let r = 0; r < q.record_count; r++) {
    const rec = {};
    q.fields.forEach((f, fi) => { rec[f] = values[r * q.fields.length + fi]; });
    records.push(rec);
  }
  return records;
}

function physicalSize(q) {
  const present = q.cords.filter((c) => !c.cut).concat(q.summary.cut ? [] : [q.summary]);
  const knots = present.reduce((a, c) => a + c.knots.length, 0);
  return { knots, cords: present.length, metres: 0.30 * present.length + 0.02 * knots };
}

if (typeof module !== "undefined" && module.exports) {
  module.exports = { checksumTurns, knotsFor, encodeRecords, cordValue, toDict, decodeQuipu, physicalSize };
}

/* ---------------- browser UI ---------------- */
if (typeof document !== "undefined") {
  const SAMPLE = [
    { maize: 1204, beans: 87, cloth: 9 },
    { maize: 305, beans: 101, cloth: 42 },
    { maize: 0, beans: 640, cloth: 1 }
  ];
  let records = JSON.parse(JSON.stringify(SAMPLE));
  let quipu = encodeRecords(records);
  let selected = 0;
  const $ = (id) => document.getElementById(id);
  const reducedMotion = window.matchMedia("(prefers-reduced-motion: reduce)").matches;
  if (reducedMotion) document.body.classList.add("reduced-motion");

  function renderRecords() {
    const fields = Object.keys(records[0] || SAMPLE[0]);
    let html = "<table><thead><tr><th>Record</th>" +
      fields.map((f) => "<th>" + f + "</th>").join("") + "<th></th></tr></thead><tbody>";
    records.forEach((r, ri) => {
      html += "<tr><th scope=\"row\">" + (ri + 1) + "</th>" + fields.map((f) =>
        "<td><input type=\"number\" min=\"0\" max=\"" + MAX_VALUE + "\" step=\"1\" value=\"" + r[f] +
        "\" data-record=\"" + ri + "\" data-field=\"" + f + "\" aria-label=\"Record " + (ri + 1) +
        " " + f + "\"></td>").join("") +
        "<td>" + (records.length > 1
          ? "<button type=\"button\" data-remove=\"" + ri + "\">Remove</button>" : "") + "</td></tr>";
    });
    $("records").innerHTML = html + "</tbody></table>";
    $("records").querySelectorAll("input").forEach((input) => {
      input.addEventListener("input", () => {
        const v = Number(input.value);
        if (!Number.isInteger(v) || v < 0 || v > MAX_VALUE || input.value === "") {
          $("input-error").hidden = false;
          $("input-error").textContent = "Values must be whole numbers 0–" + MAX_VALUE +
            " (negatives are rejected). Cords unchanged.";
          return;
        }
        $("input-error").hidden = true;
        records[Number(input.dataset.record)][input.dataset.field] = v;
        quipu = encodeRecords(records); // editing re-ties a fresh, undamaged quipu
        renderAll();
      });
    });
    $("records").querySelectorAll("[data-remove]").forEach((b) => {
      b.addEventListener("click", () => {
        records.splice(Number(b.dataset.remove), 1);
        quipu = encodeRecords(records); selected = 0; renderRecords(); renderAll();
      });
    });
  }

  function knotSvg(k, x, y, colour) {
    const hex = COLOUR_HEX[colour] || "#333";
    const label = "<text x=\"" + (x + 16) + "\" y=\"" + (y + 4) + "\" font-size=\"11\" fill=\"#2b2118\">" +
      k.turns + "</text>";
    if (k.kind === "long") {
      const h = 16 + k.turns * 3;
      return "<g class=\"knot\"><rect x=\"" + (x - 8) + "\" y=\"" + (y - h / 2) + "\" width=\"16\" height=\"" +
        h + "\" rx=\"8\" fill=\"" + hex + "\" stroke=\"#2b2118\"/>" + label + "</g>";
    }
    if (k.kind === "figure8") {
      return "<g class=\"knot\"><circle cx=\"" + x + "\" cy=\"" + (y - 7) + "\" r=\"7\" fill=\"" + hex +
        "\" stroke=\"#2b2118\"/><circle cx=\"" + x + "\" cy=\"" + (y + 7) + "\" r=\"7\" fill=\"" + hex +
        "\" stroke=\"#2b2118\"/>" + label + "</g>";
    }
    if (k.kind === "checksum") {
      return "<g class=\"knot\"><circle cx=\"" + x + "\" cy=\"" + y + "\" r=\"11\" fill=\"#fffdf7\" " +
        "stroke=\"" + hex + "\" stroke-width=\"3\"/><circle cx=\"" + x + "\" cy=\"" + y +
        "\" r=\"6\" fill=\"none\" stroke=\"" + hex + "\" stroke-width=\"2\"/>" + label +
        "<text x=\"" + x + "\" y=\"" + (y + 30) + "\" font-size=\"10\" text-anchor=\"middle\" " +
        "fill=\"#6b5d4f\">check</text></g>";
    }
    return "<g class=\"knot\"><circle cx=\"" + x + "\" cy=\"" + y + "\" r=\"" + (6 + k.turns) +
      "\" fill=\"" + hex + "\" stroke=\"#2b2118\"/>" + label + "</g>";
  }

  function renderCords() {
    const all = quipu.cords.concat([quipu.summary]);
    const spacing = 96, width = Math.max(640, all.length * spacing + 40);
    const maxPlace = Math.max(2, ...all.flatMap((c) => c.knots.map((k) => k.place)));
    const yFor = (place) => place === -1 ? 118 + (maxPlace + 1) * 46 : 118 + (maxPlace - place) * 46;
    const height = yFor(-1) + 56;
    let svg = "<path d=\"M10,44 Q" + (width / 2) + ",60 " + (width - 10) +
      ",44\" fill=\"none\" stroke=\"#2b2118\" stroke-width=\"5\" stroke-linecap=\"round\"/>" +
      "<text x=\"14\" y=\"30\" font-size=\"12\" fill=\"#6b5d4f\">main cord</text>";
    all.forEach((cord, i) => {
      const x = 56 + i * spacing;
      const hex = COLOUR_HEX[cord.colour] || "#333";
      const isSummary = i === all.length - 1;
      const bottom = cord.cut ? 104 : yFor(-1) + 18;
      svg += "<g " + (isSummary ? "" :
        "tabindex=\"0\" role=\"button\" data-cord=\"" + i + "\" aria-label=\"Select cord " + (i + 1) +
        ", " + cord.label + ", record " + (cord.record + 1) + (cord.cut ? ", cut" : "") + "\"") + ">" +
        (i === selected && !isSummary
          ? "<circle cx=\"" + x + "\" cy=\"50\" r=\"13\" fill=\"none\" stroke=\"#8a4b1f\" stroke-width=\"3\"/>" : "") +
        "<line class=\"cord-line\" x1=\"" + x + "\" y1=\"50\" x2=\"" + x + "\" y2=\"" + bottom +
        "\" stroke=\"" + hex + "\" stroke-width=\"" + (isSummary ? 5 : 3.5) + "\"" +
        (cord.colour === "faded" || cord.cut ? " stroke-dasharray=\"5 4\"" : "") + "/>" +
        "<text x=\"" + x + "\" y=\"86\" font-size=\"12\" font-weight=\"bold\" text-anchor=\"middle\" " +
        "fill=\"#2b2118\">" + cord.label + "</text>" +
        "<text x=\"" + x + "\" y=\"100\" font-size=\"10\" text-anchor=\"middle\" fill=\"#6b5d4f\">" +
        (isSummary ? "grand total" : "record " + (cord.record + 1) + " · " + cord.colour) + "</text>";
      if (cord.cut) {
        svg += "<text x=\"" + x + "\" y=\"128\" font-size=\"12\" text-anchor=\"middle\" fill=\"#a11f1f\">✂ cut</text>";
      } else {
        for (const k of cord.knots) svg += knotSvg(k, x, yFor(k.place), cord.colour);
      }
      svg += "</g>";
    });
    const el = $("quipu-svg");
    el.setAttribute("viewBox", "0 0 " + width + " " + height);
    el.innerHTML = svg;
    el.setAttribute("aria-label", "Quipu with " + quipu.cords.length +
      " data cords and one summary cord hanging from a main cord. " +
      quipu.cords.filter((c) => c.cut).length + " cord(s) cut.");
    el.querySelectorAll("[data-cord]").forEach((g) => {
      const pick = () => { selected = Number(g.dataset.cord); renderAll(); };
      g.addEventListener("click", pick);
      g.addEventListener("keydown", (e) => {
        if (e.key === "Enter" || e.key === " ") { e.preventDefault(); pick(); }
      });
    });

    $("cord-list").innerHTML = "<h3>Cords in words</h3><ul>" + all.map((cord, i) => {
      const isSummary = i === all.length - 1;
      if (cord.cut) return "<li>Cord " + (i + 1) + " (" + cord.label + "): <strong>cut</strong> — knots gone.</li>";
      const knots = cord.knots.map((k) => k.kind === "checksum"
        ? "checksum knot, " + k.turns + " turns"
        : k.kind + " knot at place " + k.place + ", " + k.turns + " turns").join("; ");
      return "<li>" + (isSummary ? "Summary cord" : "Cord " + (i + 1)) + " — " + cord.label +
        (isSummary ? "" : ", record " + (cord.record + 1)) + ", colour " + cord.colour +
        (i === selected && !isSummary ? " <strong>(selected for damage)</strong>" : "") +
        ": " + knots + ".</li>";
    }).join("") + "</ul>";

    const sel = $("cord-select");
    sel.innerHTML = quipu.cords.map((c, i) =>
      "<option value=\"" + i + "\">Cord " + (i + 1) + " — " + c.label + ", record " +
      (c.record + 1) + (c.cut ? " (cut)" : "") + "</option>").join("");
    sel.value = String(Math.min(selected, quipu.cords.length - 1));
  }

  function renderCounters() {
    const size = physicalSize(quipu);
    const qBytes = JSON.stringify(toDict(quipu)).length;
    const jBytes = JSON.stringify(records).length;
    $("c-knots").textContent = size.knots;
    $("c-cords").textContent = size.cords;
    $("c-metres").textContent = size.metres.toFixed(2) + " m";
    $("c-qbytes").textContent = qBytes;
    $("c-jbytes").textContent = jBytes;
    $("c-ratio").textContent = qBytes > jBytes
      ? "quipu loses: " + (qBytes / jBytes).toFixed(1) + "× the JSON size"
      : "quipu is smaller here (" + (jBytes / qBytes).toFixed(1) + "×)";
  }

  function runDecode(note) {
    const result = decodeQuipu(quipu, $("recover").checked);
    const verdict = $("verdict");
    verdict.className = "verdict " + result.status;
    verdict.textContent = "Decode verdict — " + result.status.toUpperCase() + ": " +
      (note ? note + " " : "") + result.message;
    $("decoded").textContent = result.records
      ? JSON.stringify(result.records, null, 2)
      : "(no records returned — damage detected, nothing silently guessed)";
  }

  function renderAll(note) { renderCords(); renderCounters(); runDecode(note); }

  $("cord-select").addEventListener("change", (e) => { selected = Number(e.target.value); renderAll(); });
  $("recover").addEventListener("change", () => runDecode());
  $("decode").addEventListener("click", () => runDecode());
  $("cut").addEventListener("click", () => {
    const cord = quipu.cords[selected];
    if (cord.cut) return runDecode("That cord is already cut.");
    cord.cut = true;
    renderAll("Cut cord " + (selected + 1) + " (" + cord.label + ").");
  });
  $("slip").addEventListener("click", () => {
    const cord = quipu.cords[selected];
    if (cord.cut) return runDecode("A cut cord has no knot to slip.");
    const knot = cord.knots.find((k) => k.kind !== "checksum" && k.turns < 9);
    if (!knot) return runDecode("No knot on that cord can slip further (value 0, or every knot already at 9 turns).");
    knot.turns += 1; // checksum knot deliberately untouched
    if (knot.kind === "figure8") knot.kind = "long";
    renderAll("Slipped a knot on cord " + (selected + 1) + " (" + cord.label + ") to " +
      knot.turns + " turns at place " + knot.place + "; its checksum knot was not touched.");
  });
  $("fade").addEventListener("click", () => {
    const cord = quipu.cords[selected];
    if (cord.cut) return runDecode("A cut cord cannot fade.");
    cord.colour = "faded"; // label kept
    cord.knots.forEach((k) => { k.colour = "faded"; });
    renderAll("Faded the colour of cord " + (selected + 1) + " (" + cord.label + "); its label remains.");
  });
  $("repair").addEventListener("click", () => {
    quipu = encodeRecords(records);
    renderAll("Re-tied a fresh quipu from the sample records.");
  });
  $("add-record").addEventListener("click", () => {
    if (records.length >= 6) return runDecode("Sample is capped at 6 records so the cords stay readable.");
    const blank = {}; Object.keys(records[0]).forEach((f) => { blank[f] = 0; });
    records.push(blank); quipu = encodeRecords(records);
    renderRecords(); renderAll();
  });
  $("reset-records").addEventListener("click", () => {
    records = JSON.parse(JSON.stringify(SAMPLE));
    quipu = encodeRecords(records); selected = 0;
    renderRecords(); renderAll();
  });

  renderRecords();
  renderAll();
  $("loading").hidden = true;
}
