import pathlib
import re
import shutil
import subprocess
import unittest

ROOT = pathlib.Path(__file__).resolve().parent.parent
WEB = ROOT / "web"


class DemoFiles(unittest.TestCase):
    def test_files_exist(self):
        for name in ("index.html", "quipu.js", "style.css"):
            self.assertTrue((WEB / name).is_file(), name)

    def test_no_external_resources(self):
        for name in ("index.html", "quipu.js", "style.css"):
            text = (WEB / name).read_text(encoding="utf-8")
            # Inline data: URIs (the favicon) fetch nothing; its SVG
            # namespace identifier is a name, not a request.
            text = re.sub(r"\"data:[^\"]+\"", '"data:"', text)
            self.assertNotRegex(text, r"https?://", name)
            self.assertNotRegex(text, r"(?:src|href)\s*=\s*[\"']//", name)
            self.assertNotIn("@import", text, name)
            self.assertNotIn("url(", text.replace(" ", ""), name)

    def test_only_local_assets_referenced(self):
        html = (WEB / "index.html").read_text(encoding="utf-8")
        refs = [r for r in re.findall(r"(?:src|href)=\"([^\"]+)\"", html)
                if not r.startswith("data:")]
        self.assertEqual(sorted(refs), ["quipu.js", "style.css"])

    def test_simulation_label_and_honesty(self):
        html = (WEB / "index.html").read_text(encoding="utf-8")
        self.assertIn("In-browser simulation", html)
        self.assertIn("not a claim of", html)
        self.assertIn("historical accuracy", html)
        self.assertIn("lose on size", html)

    def test_required_controls_and_states(self):
        html = (WEB / "index.html").read_text(encoding="utf-8")
        for token in (
            'id="loading"', 'id="cut"', 'id="slip"', 'id="fade"',
            'id="decode"', 'id="verdict"', 'aria-live="polite"',
            'id="c-knots"', 'id="c-metres"', 'id="c-qbytes"', 'id="c-jbytes"',
            "Cut cord", "Slip a knot", "Fade colour",
        ):
            self.assertIn(token, html)

    def test_accessibility_hooks(self):
        html = (WEB / "index.html").read_text(encoding="utf-8")
        js = (WEB / "quipu.js").read_text(encoding="utf-8")
        css = (WEB / "style.css").read_text(encoding="utf-8")
        self.assertIn("prefers-reduced-motion", css)
        self.assertIn("prefers-reduced-motion", js)
        self.assertIn(":focus-visible", css)
        self.assertIn('role="img"', html)
        self.assertIn("aria-label", js)
        # Status is words, not colour alone.
        for word in ('"ok"', '"detected"', '"recovered"'):
            self.assertIn(word, js)

    def test_js_logic_via_node(self):
        node = shutil.which("node")
        if not node:
            self.skipTest("node not available")
        script = r"""
const q = require(process.argv[1]);
const assert = require("assert");
const records = [{maize:1204,beans:87,cloth:9},{maize:0,beans:101,cloth:1}];
let quipu = q.encodeRecords(records);
assert.strictEqual(quipu.cords.length, 6);
assert.strictEqual(q.cordValue(quipu.summary).value, 1402);
let r = q.decodeQuipu(quipu, true);
assert.strictEqual(r.status, "ok");
assert.deepStrictEqual(r.records, records);
// zero digit = no data knot, only checksum
assert.deepStrictEqual(quipu.cords[3].knots.map(k=>k.kind), ["checksum"]);
// figure-8 for units 1, long for units 9
assert.ok(quipu.cords[5].knots.some(k=>k.kind==="figure8"&&k.turns===1));
assert.ok(quipu.cords[2].knots.some(k=>k.kind==="long"&&k.turns===9));
// cut one cord -> recovered from summary; without recovery -> detected
quipu.cords[0].cut = true;
r = q.decodeQuipu(quipu, true);
assert.strictEqual(r.status, "recovered");
assert.deepStrictEqual(r.records, records);
assert.strictEqual(q.decodeQuipu(quipu, false).status, "detected");
// slip a knot -> detected/recovered, never silently ok
quipu = q.encodeRecords(records);
quipu.cords[1].knots[0].turns += 1;
assert.notStrictEqual(q.decodeQuipu(quipu, false).status, "ok");
assert.strictEqual(q.decodeQuipu(quipu, true).status, "recovered");
// faded colour still decodes via label
quipu = q.encodeRecords(records);
quipu.cords[0].colour = "faded";
r = q.decodeQuipu(quipu, true);
assert.strictEqual(r.status, "ok");
assert.match(r.message, /faded/);
// two damaged cords -> detected, no guess
quipu.cords[0].cut = true; quipu.cords[1].cut = true;
r = q.decodeQuipu(quipu, true);
assert.strictEqual(r.status, "detected");
assert.strictEqual(r.records, null);
// range/type errors
assert.throws(() => q.encodeRecords([{a:-1}]));
assert.throws(() => q.encodeRecords([{a:1000000}]));
assert.throws(() => q.encodeRecords([{a:1.5}]));
// counters: quipu JSON honestly larger than records JSON for the sample
const size = q.physicalSize(q.encodeRecords(records));
assert.ok(size.knots > 6 && size.metres > 0);
assert.ok(JSON.stringify(q.toDict(q.encodeRecords(records))).length >
          JSON.stringify(records).length);
console.log("node demo logic ok");
"""
        proc = subprocess.run(
            [node, "-e", script, str(WEB / "quipu.js")],
            capture_output=True, text=True, timeout=30,
        )
        self.assertEqual(proc.returncode, 0, proc.stdout + proc.stderr)
        self.assertIn("node demo logic ok", proc.stdout)


if __name__ == "__main__":
    unittest.main()
