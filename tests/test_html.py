"""Actual CLI contracts for the self-contained HTML presentation."""

import copy
import hashlib
from html.parser import HTMLParser
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest


ROOT = Path(__file__).resolve().parents[1]
STORES = {"google_play": "Google Play", "app_store": "App Store"}
SUMMARY_KEYS = ("stores", "required_locales", "listings", "fields_measured",
                "name_pairs", "findings")
VOID = {"meta", "col", "br", "hr", "input", "link", "img", "area", "base", "embed",
        "param", "source", "track", "wbr"}


class Node:
    def __init__(self, tag, attrs=()):
        self.tag = tag
        self.attrs = dict(attrs)
        self.children = []

    def nodes(self, tag=None, cls=None):
        found = []
        for child in self.children:
            if isinstance(child, Node):
                if ((tag is None or child.tag == tag)
                        and (cls is None or cls in child.attrs.get("class", "").split())):
                    found.append(child)
                found.extend(child.nodes(tag, cls))
        return found

    def text(self):
        return "".join(c.text() if isinstance(c, Node) else c for c in self.children)

    def one(self, tag=None, cls=None):
        matches = self.nodes(tag, cls)
        if len(matches) != 1:
            raise AssertionError(f"expected one {tag}/{cls}, got {len(matches)}")
        return matches[0]


class Document(HTMLParser):
    def __init__(self, wire):
        super().__init__(convert_charrefs=True)
        self.root = Node("document")
        self.stack = [self.root]
        self.feed(wire.decode("utf-8"))
        self.close()
        if len(self.stack) != 1:
            raise AssertionError("unclosed generated markup")

    def handle_starttag(self, tag, attrs):
        node = Node(tag, attrs)
        self.stack[-1].children.append(node)
        if tag not in VOID:
            self.stack.append(node)

    def handle_endtag(self, tag):
        if self.stack[-1].tag != tag:
            raise AssertionError(f"unexpected closing tag {tag}")
        self.stack.pop()

    def handle_data(self, data):
        self.stack[-1].children.append(data)


def digest(path):
    return path.stat().st_mtime_ns, hashlib.sha256(path.read_bytes()).hexdigest()


class HTMLContract(unittest.TestCase):
    calls = 0

    @classmethod
    def tearDownClass(cls):
        print(f"StoreCopy HTML contract: {cls.calls} actual CLI subprocesses.")

    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(prefix="storecopy-html-contract-")
        self.addCleanup(self.temp.cleanup)
        self.base = Path(self.temp.name)
        self.sequence = 0

    def write(self, data):
        self.sequence += 1
        path = self.base / f"private-copy-{self.sequence}.json"
        if not isinstance(data, bytes):
            data = json.dumps(data, ensure_ascii=True).encode("ascii")
        path.write_bytes(data)
        return path

    def invoke(self, *args):
        type(self).calls += 1
        return subprocess.run([sys.executable, "-B", "-m", "storecopy_doctor", *map(str, args)],
                              cwd=ROOT, capture_output=True, timeout=30)

    def check(self, path, mode, status):
        before = digest(path)
        result = self.invoke("check", path, "--output", mode)
        self.assertEqual((status, b""), (result.returncode, result.stderr), result.stderr)
        self.assertEqual(before, digest(path))
        self.assertTrue(result.stdout.endswith(b"\n"))
        self.assertNotIn(b"\r\n", result.stdout)
        self.assertNotIn(str(path).encode("utf-8"), result.stdout)
        self.assertFalse(list(self.base.rglob("__pycache__")))
        return result.stdout

    def section(self, root, key):
        sections = [s for s in root.nodes("section") if s.attrs.get("aria-labelledby") == key+"-title"]
        self.assertEqual(1, len(sections))
        return sections[0]

    def location(self, actual, expected):
        self.assertEqual(STORES[expected["store"]], actual.one(cls="store-name").text())
        self.assertEqual(expected["locale"], actual.one(cls="locale-id").text())
        if expected["field"] is None:
            self.assertFalse(actual.nodes(cls="field-id"))
            self.assertEqual("Entire listing", actual.one(cls="whole-listing").text())
        else:
            self.assertEqual(expected["field"], actual.one(cls="field-id").text())

    def validate(self, raw, report):
        self.assertTrue(raw.startswith(b"<!doctype html>"))
        self.assertNotIn(b"\r", raw)
        root = Document(raw).root
        self.assertEqual("en", root.one("html").attrs["lang"])
        self.assertIn("StoreCopy Doctor", root.one("title").text())
        status = "No local findings" if report["status"] == "clean" else "Local findings to review"
        self.assertEqual(status, root.one(cls="status").text())
        self.assertIn("Store acceptance checked: no.", root.one(cls="disclaimer").text())
        self.assertIn(report["profile"], root.one(cls="profile").text())
        self.assertIn("No normalization.", root.one("header").text())
        for key in SUMMARY_KEYS:
            self.assertEqual(str(report["summary"][key]), root.one(cls="summary-"+key).text())
        ids = [n.attrs["id"] for n in root.nodes() if "id" in n.attrs]
        self.assertEqual(len(set(ids)), len(ids))
        for anchor in root.nodes("a"):
            self.assertIn(anchor.attrs["href"], ("#summary-title", "#findings-title", "#fields-title"))
            self.assertIn(anchor.attrs["href"][1:], ids)
        for bad in ("script", "img", "iframe", "svg", "object", "embed", "link", "form", "base"):
            self.assertFalse(root.nodes(bad), bad)
        self.assertFalse(any("src" in n.attrs or any(k.lower().startswith("on") for k in n.attrs)
                             for n in root.nodes()))
        meta = [n for n in root.nodes("meta")
                if n.attrs.get("http-equiv") == "Content-Security-Policy"]
        self.assertEqual(1, len(meta))
        self.assertIn("default-src 'none'", meta[0].attrs["content"])
        css = root.one("style").text()
        self.assertIn("@media print", css)
        self.assertIn("prefers-color-scheme:dark", css)
        self.assertNotIn("url(", css)
        for key in ("findings", "fields"):
            section = self.section(root, key)
            h2 = section.one("h2")
            self.assertEqual(key+"-title", h2.attrs["id"])
            self.assertEqual("-1", h2.attrs["tabindex"])
            records = report[key]
            self.assertTrue(h2.text().endswith(f"({len(records)})"))
            if not records:
                self.assertFalse(section.nodes("table"))
                self.assertTrue(section.one(cls="empty-note").text())
                continue
            table = section.one("table")
            self.assertEqual(h2.attrs["id"], table.attrs["aria-labelledby"])
            self.assertEqual(key+"-hint", table.attrs["aria-describedby"])
            rows = table.one("tbody").nodes("tr")
            self.assertEqual(len(records), len(rows))
            for expected, actual in zip(records, rows):
                self.assertEqual("row", actual.one("th").attrs["scope"])
                self.location(actual, expected)
                if key == "findings":
                    self.assertEqual(expected["code"], actual.one(cls="finding-code").text())
                    self.assertEqual(expected["detail"], actual.one(cls="finding-detail").text())
                    if expected["peer_store"] is None:
                        self.assertFalse(actual.nodes(cls="peer"))
                    else:
                        self.assertEqual(STORES[expected["peer_store"]],
                                         actual.one(cls="peer-store").text())
                        self.assertEqual(expected["peer_locale"], actual.one(cls="peer-locale").text())
                else:
                    requirement = "Required" if expected["required"] else "Optional"
                    if not expected["present"]:
                        state = "missing" if expected["required"] else "absent"
                        verdict = "No value to count."
                        self.assertFalse(actual.nodes(cls="metrics"))
                        self.assertIn("Not measured", actual.one(cls="measurement-none").text())
                    else:
                        state = "blank" if expected["blank"] else "present"
                        for count in ("code_points", "utf16_units", "utf8_bytes"):
                            self.assertEqual(str(expected[count]), actual.one(cls="metric-"+count).text())
                        self.assertEqual(str(expected[expected["budget_unit"]]),
                                         actual.one(cls="primary").one("dd").text())
                        observed = expected[expected["budget_unit"]]
                        if expected["blank"]:
                            verdict = "Count-budget check skipped (blank)."
                        elif observed > expected["max"]:
                            verdict = "Above local count maximum."
                        elif expected["min"] is not None and observed < expected["min"]:
                            verdict = "Below local count minimum."
                        else:
                            verdict = "Within local count budget."
                    unit = "code points" if expected["budget_unit"] == "code_points" else "UTF-8 bytes"
                    minimum, maximum = expected["min"], expected["max"]
                    budget = (f"up to {maximum} {unit}" if minimum is None
                              else f"{minimum} to {maximum} {unit}")
                    self.assertEqual(f"{requirement} / {state}", actual.one(cls="field-state").text())
                    self.assertEqual(budget, actual.one(cls="budget-range").text())
                    self.assertEqual(verdict, actual.one(cls="budget-result").text())

    def check_both(self, path, status):
        report = json.loads(self.check(path, "json", status))
        actual = self.check(path, "html", status)
        self.assertEqual(actual, self.check(path, "html", status))
        self.validate(actual, report)
        return actual

    def test_actual_examples(self):
        for filename, status in (("clean.json", 0), ("findings.json", 1)):
            html = self.check_both(ROOT / "examples" / filename, status)
            self.assertNotIn(b"Sandstar Notes", html)
            self.assertNotIn(b"ABCDEFGHIJKLMNOPQRSTUVWXYZ12345", html)

    def test_empty_fields_and_untrusted_copy_never_rendered(self):
        data = {"schema_version": 1, "stores": {"google_play": {
            "required_locales": ["ko-KR"], "listings": {}
        }}}
        self.check_both(self.write(data), 1)
        data["stores"]["google_play"]["listings"]["ko-KR"] = {
            "app_name": "Local draft",
            "short_description": "<script>PRIVATE_COPY_Z9X7</script>&",
            "full_description": "Local prose <img src=x> PRIVATE_COPY_Z9X7",
        }
        html = self.check_both(self.write(data), 0)
        self.assertNotIn(b"PRIVATE_COPY_Z9X7", html)
        self.assertNotIn(b"<script>", html)
        self.assertNotIn(b"&lt;script&gt;", html)

    def test_unicode_and_exact_budget_presentation(self):
        data = {"schema_version": 1, "stores": {
            "app_store": {"release_type": "update", "required_locales": ["ko"], "listings": {
                "ko": {"app_name": "앱", "subtitle": "👩\u200d💻 e\u0301",
                       "description": "   ", "keywords": "가" * 33 + "a",
                       "whats_new": "그림"}
            }},
            "google_play": {"required_locales": ["ko-KR"], "listings": {
                "ko-KR": {"app_name": "그림" * 16, "short_description": "짧은 설명",
                          "full_description": "그림을 설명합니다."}
            }}}, "name_pairs": [{"google_play": "ko-KR", "app_store": "ko"}]}
        html = self.check_both(self.write(data), 1)
        for expected in (b"Below local count minimum.", b"Above local count maximum.",
                         b"Count-budget check skipped (blank).", b"up to 100 UTF-8 bytes",
                         b"Within local count budget."):
            self.assertIn(expected, html)

    def test_large_complete_report_and_deterministic_order(self):
        locales = [f"zz-{chr(65+i//26)}{chr(65+i%26)}" for i in range(32)]
        data = {"schema_version": 1, "stores": {"google_play": {
            "required_locales": locales, "listings": {
                loc: {"app_name": "Local draft", "short_description": "Short",
                      "full_description": "Draft."} for loc in locales
            }}
        }}
        for loc in locales[:20]:
            data["stores"]["google_play"]["listings"][loc]["short_description"] = "가" * 81
        first = self.check_both(self.write(data), 1)
        def reverse(value):
            if isinstance(value, dict):
                return {key: reverse(item) for key, item in reversed(list(value.items()))}
            if isinstance(value, list):
                return [reverse(item) for item in reversed(value)]
            return value
        self.assertEqual(first, self.check(self.write(reverse(data)), "html", 1))

    def test_invalid_html_atomic_and_safe(self):
        for payload in (b'{"schema_version":1', b'\xef\xbb\xbf{}',
                        b'{"PRIVATE_KEY_SENTINEL":true}', b'{"schema_version":1,"schema_version":1}'):
            path = self.write(payload)
            before = digest(path)
            result = self.invoke("check", path, "--output", "html")
            self.assertEqual((2, b""), (result.returncode, result.stdout))
            self.assertTrue(result.stderr)
            self.assertNotIn(b"Traceback", result.stderr)
            self.assertNotIn(b"PRIVATE_KEY_SENTINEL", result.stderr)
            self.assertNotIn(str(path).encode("utf-8"), result.stderr)
            self.assertEqual(before, digest(path))
        bad_args = self.invoke("check", self.base / "private-path", "--output", "html", "--output", "json")
        self.assertEqual((2, b""), (bad_args.returncode, bad_args.stdout))
        self.assertNotIn(b"private-path", bad_args.stderr)

    def test_failed_html_output(self):
        reader, writer = os.pipe()
        os.close(reader)
        try:
            type(self).calls += 1
            actual = subprocess.run(
                [sys.executable, "-B", "-m", "storecopy_doctor", "check",
                 str(ROOT / "examples" / "clean.json"), "--output", "html"],
                cwd=ROOT, stdout=writer, stderr=subprocess.PIPE, timeout=30)
        finally:
            os.close(writer)
        self.assertEqual((2, b"Could not write output.\n"),
                         (actual.returncode, actual.stderr))


if __name__ == "__main__":
    unittest.main()
