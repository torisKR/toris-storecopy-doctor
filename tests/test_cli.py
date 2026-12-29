"""Contract tests run the public module entry point in real subprocesses."""

import copy
import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest


ROOT = Path(__file__).resolve().parents[1]
PROFILE = "storecopy-local-2026-12-29"
MAX_INPUT_BYTES = 4 * 1024 * 1024
TOP_KEYS = ["schema_version", "profile", "status", "counting", "summary", "fields", "findings"]
ROW_KEYS = ["store", "locale", "field", "required", "present", "blank",
            "code_points", "utf16_units", "utf8_bytes", "budget_unit", "max", "min"]
FINDING_KEYS = ["code", "store", "locale", "field", "detail", "peer_store", "peer_locale"]
LIMITS = {
    "google_play": {"app_name": 30, "short_description": 80, "full_description": 4000},
    "app_store": {"app_name": 30, "subtitle": 30, "description": 4000,
                  "keywords": 100, "promotional_text": 170, "whats_new": 4000},
}


def listing(store):
    if store == "google_play":
        return {"app_name": "Local Draft", "short_description": "A small sample.",
                "full_description": "Today and tomorrow."}
    return {"app_name": "Local Draft", "subtitle": "Small sample",
            "description": "Today and tomorrow.", "keywords": "sample,notes",
            "promotional_text": "A sample note.", "whats_new": "Updated spacing."}


def manifest(store):
    block = {"required_locales": ["en-US"], "listings": {"en-US": listing(store)}}
    if store == "app_store":
        block["release_type"] = "update"
    return {"schema_version": 1, "stores": {store: block}}


def raw_json(data):
    return (json.dumps(data, ensure_ascii=True, indent=2) + "\n").encode("ascii")


def finding_key(f):
    return (f["store"], f["locale"], f["field"] or "", f["code"],
            f["peer_store"] or "", f["peer_locale"] or "")


def observed_counts(value):
    return len(value), len(value.encode("utf-16-le")) // 2, len(value.encode("utf-8"))


def row_values(row):
    return row["code_points"], row["utf16_units"], row["utf8_bytes"]


def digest(path):
    return path.stat().st_mtime_ns, hashlib.sha256(path.read_bytes()).hexdigest()


class CLIContract(unittest.TestCase):
    invocations = 0

    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(prefix="storecopy-private-fixtures-")
        self.addCleanup(self.temp.cleanup)
        self.folder = Path(self.temp.name)
        self.sequence = 0

    @classmethod
    def tearDownClass(cls):
        print(f"StoreCopy CLI contract: {cls.invocations} real subprocess invocations.")

    def put(self, payload):
        self.sequence += 1
        path = self.folder / f"private-draft-{self.sequence}.json"
        path.write_bytes(payload)
        return path

    def run_cli(self, *args, **kwargs):
        type(self).invocations += 1
        return subprocess.run(
            [sys.executable, "-B", "-m", "storecopy_doctor", *map(str, args)],
            cwd=ROOT, capture_output=True, timeout=30, **kwargs
        )

    def checked(self, path, output="json", status=0):
        before = digest(path)
        result = self.run_cli("check", path, "--output", output)
        self.assertEqual(status, result.returncode, (result.stdout, result.stderr))
        self.assertEqual(b"", result.stderr)
        self.assertTrue(result.stdout.endswith(b"\n"))
        self.assertNotIn(b"\r\n", result.stdout)
        self.assertEqual(before, digest(path))
        self.assertNotIn(str(path).encode("utf-8"), result.stdout)
        self.assertFalse(list(self.folder.rglob("__pycache__")))
        return result.stdout

    def report(self, data, status=0):
        return self.parse_report(self.checked(self.put(raw_json(data)), status=status), status)

    def parse_report(self, wire, status):
        self.assertTrue(wire.isascii(), "JSON should be ASCII escaped")
        document = json.loads(wire)
        self.assertEqual(TOP_KEYS, list(document))
        self.assertEqual(1, document["schema_version"])
        self.assertEqual(PROFILE, document["profile"])
        self.assertEqual("clean" if status == 0 else "findings", document["status"])
        self.assertEqual({"character_budget": "code_points", "keyword_budget": "utf8_bytes",
                          "normalization": "none", "store_acceptance_checked": False},
                         document["counting"])
        self.assertEqual(len(document["findings"]), document["summary"]["findings"])
        self.assertEqual(wire, (json.dumps(document, ensure_ascii=True, indent=2)
                                + "\n").encode("ascii"))
        row_keys = [(x["store"], x["locale"], x["field"]) for x in document["fields"]]
        self.assertEqual(sorted(row_keys), row_keys)
        for row in document["fields"]:
            self.assertEqual(ROW_KEYS, list(row))
            self.assertIsInstance(row["required"], bool)
            self.assertIsInstance(row["present"], bool)
            if not row["present"]:
                self.assertIsNone(row["blank"])
                self.assertEqual((None, None, None), row_values(row))
        for finding in document["findings"]:
            self.assertEqual(FINDING_KEYS, list(finding))
            self.assertIsInstance(finding["detail"], str)
        self.assertEqual(sorted(document["findings"], key=finding_key), document["findings"])
        return document

    def fatal(self, *args, forbidden=()):
        result = self.run_cli(*args)
        self.assertEqual(2, result.returncode, (result.stdout, result.stderr))
        self.assertEqual(b"", result.stdout)
        self.assertTrue(result.stderr.endswith(b"\n"), result.stderr)
        self.assertNotIn(b"Traceback", result.stderr)
        for item in forbidden:
            self.assertNotIn(str(item).encode("utf-8"), result.stderr)
        return result

    def test_documented_examples_json_and_text(self):
        clean = ROOT / "examples" / "clean.json"
        bad = ROOT / "examples" / "findings.json"
        good = self.parse_report(self.checked(clean), 0)
        self.assertEqual({"stores": 2, "required_locales": 4, "listings": 4,
                          "fields_measured": 16, "name_pairs": 2, "findings": 0}, good["summary"])
        self.assertEqual(18, len(good["fields"]))
        self.assertEqual([], good["findings"])
        warning = self.parse_report(self.checked(bad, status=1), 1)
        self.assertEqual({"stores": 2, "required_locales": 4, "listings": 3,
                          "fields_measured": 10, "name_pairs": 2, "findings": 10},
                         warning["summary"])
        self.assertEqual(15, len(warning["fields"]))
        expected = [
            ("app_store", "en-US", "app_name", "UNDER_LIMIT", "", ""),
            ("app_store", "en-US", "description", "BLANK_FIELD", "", ""),
            ("app_store", "en-US", "keywords", "OVER_LIMIT", "", ""),
            ("app_store", "en-US", "subtitle", "SINGLE_LINE_BREAK", "", ""),
            ("app_store", "en-US", "whats_new", "MISSING_FIELD", "", ""),
            ("google_play", "en-US", "app_name", "NAME_MISMATCH", "app_store", "en-US"),
            ("google_play", "en-US", "app_name", "OVER_LIMIT", "", ""),
            ("google_play", "en-US", "full_description", "MISSING_FIELD", "", ""),
            ("google_play", "en-US", "short_description", "BLANK_FIELD", "", ""),
            ("google_play", "ko-KR", "", "MISSING_LOCALE", "", ""),
        ]
        self.assertEqual(expected, [finding_key(f) for f in warning["findings"]])
        for path, status in ((clean, 0), (bad, 1)):
            explicit = self.checked(path, "text", status)
            default = self.run_cli("check", path)
            self.assertEqual((status, explicit, b""), (default.returncode, default.stdout, default.stderr))
            self.assertIn(b"Store acceptance checked: no.", explicit)
            self.assertIn(b"code points", explicit)
            self.assertIn(b"UTF-8 bytes", explicit)
            self.assertIn(b"Local findings:", explicit)
            for content in ("Sandstar Notes", "모래별 노트", "ABCDEFGHIJKLMNOPQRSTUVWXYZ12345", "Short\nline"):
                self.assertNotIn(content.encode("utf-8"), explicit)
            if status:
                for code in {f["code"] for f in warning["findings"]}:
                    self.assertIn(code.encode("ascii"), explicit)

    def test_every_local_maximum_equality_and_one_over(self):
        for store, fields in LIMITS.items():
            for field, maximum in fields.items():
                with self.subTest(store=store, field=field):
                    at = "가" * 33 + "a" if field == "keywords" else "글" * maximum
                    above = at + ("b" if field == "keywords" else "글")
                    for value, code in ((at, 0), (above, 1)):
                        data = manifest(store)
                        data["stores"][store]["listings"]["en-US"][field] = value
                        report = self.report(data, code)
                        row = next(r for r in report["fields"] if r["field"] == field)
                        self.assertEqual(observed_counts(value), row_values(row))
                        self.assertEqual(maximum, row["max"])
                        self.assertEqual("utf8_bytes" if field == "keywords" else "code_points",
                                         row["budget_unit"])
                        self.assertEqual(["OVER_LIMIT"] if code else [],
                                         [f["code"] for f in report["findings"]])
                        if code:
                            self.assertEqual(field, report["findings"][0]["field"])

    def test_unicode_counts_raw_names_and_extra_locale(self):
        google = manifest("google_play")["stores"]["google_play"]
        apple = manifest("app_store")["stores"]["app_store"]
        g = google["listings"]["en-US"]
        a = apple["listings"]["en-US"]
        g["app_name"] = "Café"
        a["app_name"] = "Cafe\u0301"
        g["short_description"] = "그림 👩\u200d💻 A"
        a["keywords"] = "키워드,안녕"
        google["listings"]["zh-Hans"] = {
            "app_name": "每日记录", "short_description": "本地示例",
            "full_description": "记录想法。"
        }
        data = {"schema_version": 1, "stores": {"google_play": google, "app_store": apple},
                "name_pairs": [{"google_play": "en-US", "app_store": "en-US"}]}
        result = self.report(data, 1)
        self.assertEqual(["NAME_MISMATCH"], [f["code"] for f in result["findings"]])
        self.assertEqual(3, result["summary"]["listings"])
        self.assertEqual(2, result["summary"]["required_locales"])
        for row in result["fields"]:
            value = data["stores"][row["store"]]["listings"][row["locale"]].get(row["field"])
            if value is not None:
                self.assertEqual(observed_counts(value), row_values(row), row)

    def test_optional_fields_and_release_type(self):
        for release_type in ("initial", None, "update"):
            data = manifest("app_store")
            block = data["stores"]["app_store"]
            if release_type is None:
                del block["release_type"]
            else:
                block["release_type"] = release_type
            fields = block["listings"]["en-US"]
            del fields["whats_new"]
            del fields["subtitle"]
            fields["promotional_text"] = "   "
            result = self.report(data, int(release_type == "update"))
            whats_new = next(r for r in result["fields"] if r["field"] == "whats_new")
            subtitle = next(r for r in result["fields"] if r["field"] == "subtitle")
            promo = next(r for r in result["fields"] if r["field"] == "promotional_text")
            self.assertEqual(release_type == "update", whats_new["required"])
            self.assertFalse(whats_new["present"])
            self.assertFalse(subtitle["required"])
            self.assertFalse(subtitle["present"])
            self.assertTrue(promo["present"])
            self.assertTrue(promo["blank"])
            self.assertEqual((3, 3, 3), row_values(promo))
            self.assertEqual(["MISSING_FIELD"] if release_type == "update" else [],
                             [f["code"] for f in result["findings"]])
        at = manifest("app_store")
        at["stores"]["app_store"]["listings"]["en-US"]["app_name"] = "앱이"
        self.assertEqual([], self.report(at)["findings"])
        at["stores"]["app_store"]["listings"]["en-US"]["app_name"] = "앱"
        result = self.report(at, 1)
        self.assertEqual(["UNDER_LIMIT"], [f["code"] for f in result["findings"]])

    def test_missing_locale_is_not_cascaded(self):
        data = manifest("google_play")
        data["stores"]["google_play"]["listings"] = {}
        report = self.report(data, 1)
        self.assertEqual([], report["fields"])
        self.assertEqual([("google_play", "en-US", "", "MISSING_LOCALE", "", "")],
                         [finding_key(f) for f in report["findings"]])

    def test_local_hygiene_single_line_and_multiline(self):
        google = manifest("google_play")["stores"]["google_play"]
        apple = manifest("app_store")["stores"]["app_store"]
        google["listings"]["en-US"].update(
            app_name="\r\n", short_description="hello\tworld", full_description="Line\t\r\nnext")
        apple["listings"]["en-US"].update(
            subtitle="hello\n\x00", description="word\x1fmore", keywords="foo\x85bar",
            promotional_text="A\tline\r\n", whats_new="A\tline\n")
        data = {"schema_version": 1, "stores": {"google_play": google, "app_store": apple}}
        report = self.report(data, 1)
        wanted = [
            ("app_store", "en-US", "description", "CONTROL_CHARACTER"),
            ("app_store", "en-US", "keywords", "CONTROL_CHARACTER"),
            ("app_store", "en-US", "subtitle", "CONTROL_CHARACTER"),
            ("app_store", "en-US", "subtitle", "SINGLE_LINE_BREAK"),
            ("google_play", "en-US", "app_name", "BLANK_FIELD"),
            ("google_play", "en-US", "app_name", "SINGLE_LINE_BREAK"),
            ("google_play", "en-US", "short_description", "CONTROL_CHARACTER"),
        ]
        self.assertEqual(wanted, [finding_key(f)[:4] for f in report["findings"]])

    def test_deterministic_reordered_manifest(self):
        data = json.loads((ROOT / "examples" / "findings.json").read_bytes())
        def reverse(value):
            if isinstance(value, dict):
                return {k: reverse(v) for k, v in reversed(list(value.items()))}
            if isinstance(value, list):
                return [reverse(x) for x in reversed(value)]
            return value
        a = self.put(raw_json(data))
        b = self.put(raw_json(reverse(data)))
        for output in ("json", "text"):
            self.assertEqual(self.checked(a, output, 1), self.checked(b, output, 1))

    def test_safe_atomic_invalid_inputs(self):
        valid = manifest("google_play")
        invalids = [
            b'{"schema_version":1,"stores":{',
            b'{"schema_version":1,"schema_version":1,"stores":{}}',
            b"\xef\xbb\xbf" + raw_json(valid),
            b"\xff\xfe\x00\x00",
            b'{"schema_version":NaN,"stores":{}}',
        ]
        unknown = copy.deepcopy(valid)
        unknown["PRIVATE_COPY_SENTINEL"] = "DO_NOT_ECHO"
        invalids.append(raw_json(unknown))
        surrogate = copy.deepcopy(valid)
        surrogate["stores"]["google_play"]["listings"]["en-US"]["app_name"] = "\ud800"
        invalids.append(raw_json(surrogate))
        wrong = copy.deepcopy(valid)
        wrong["schema_version"] = True
        invalids.append(raw_json(wrong))
        for body in invalids:
            path = self.put(body)
            before = digest(path)
            for output in ("json", "text"):
                self.fatal("check", path, "--output", output,
                           forbidden=(path, "PRIVATE_COPY_SENTINEL", "DO_NOT_ECHO"))
                self.assertEqual(before, digest(path))

    def test_explicit_regular_file_and_limit(self):
        directory = self.folder / "private directory"
        directory.mkdir()
        missing = self.folder / "private missing.json"
        for path in (directory, missing):
            self.fatal("check", path, "--output", "json", forbidden=(path,))
        raw = raw_json(manifest("google_play"))
        exact = self.put(raw + b" " * (MAX_INPUT_BYTES - len(raw)))
        self.parse_report(self.checked(exact), 0)
        over = self.put(exact.read_bytes() + b" ")
        self.fatal("check", over, "--output", "json", forbidden=(over,))
        link = self.folder / "private-link.json"
        try:
            link.symlink_to(exact)
        except (OSError, NotImplementedError):
            # Windows hosts without developer-mode symlink privileges still
            # exercise regular/nonregular and byte-limit contracts above.
            pass
        else:
            self.fatal("check", link, "--output", "json", forbidden=(link, exact))

    def test_help_version_and_argument_refusals(self):
        help_result = self.run_cli("--help")
        self.assertEqual(0, help_result.returncode)
        self.assertEqual(b"", help_result.stderr)
        self.assertIn(b"check PATH [--output text|json]", help_result.stdout)
        self.assertIn(b"No uploads", help_result.stdout)
        version = self.run_cli("--version")
        self.assertEqual((0, b"0.1.0\n", b""), (version.returncode, version.stdout, version.stderr))
        path = self.put(raw_json(manifest("google_play")))
        for args in ((), ("bad-command-PRIVATE_SENTINEL",), ("check",),
                     ("check", path, "--output", "PRIVATE_SENTINEL"),
                     ("check", path, "--output", "json", "--output", "text"),
                     ("check", path, "--PRIVATE_SENTINEL"),
                     ("check", path, "PRIVATE_SENTINEL"), ("--help", "PRIVATE_SENTINEL"),
                     ("check", path, "--output")):
            self.fatal(*args, forbidden=(path, "PRIVATE_SENTINEL"))
        literal = self.run_cli("check", "--output=json", "--", path)
        self.assertEqual(0, literal.returncode, literal.stderr)
        self.parse_report(literal.stdout, 0)

    def test_private_copy_not_echoed_in_report_modes(self):
        marker = "PRIVATE_COPY_LITERAL_Z9X7"
        data = manifest("google_play")
        fields = data["stores"]["google_play"]["listings"]["en-US"]
        fields["full_description"] = marker + " local prose"
        fields["app_name"] = marker * 2
        path = self.put(raw_json(data))
        for output in ("text", "json"):
            wire = self.checked(path, output, 1)
            self.assertIn(b"OVER_LIMIT", wire)
            self.assertNotIn(marker.encode("ascii"), wire)

    def test_broken_pipe_no_traceback(self):
        # Close the reader before launching the child, rather than racing it.
        path = self.put(raw_json(manifest("google_play")))
        before = digest(path)
        reader, writer = os.pipe()
        os.close(reader)
        try:
            type(self).invocations += 1
            result = subprocess.run(
                [sys.executable, "-B", "-m", "storecopy_doctor", "check", str(path), "--output", "json"],
                cwd=ROOT, stdout=writer, stderr=subprocess.PIPE, timeout=30)
        finally:
            os.close(writer)
        self.assertEqual(2, result.returncode)
        self.assertEqual(b"Could not write output.\n", result.stderr)
        self.assertEqual(before, digest(path))

    @unittest.skipUnless(os.name != "nt" and Path("/dev/full").is_char_device(),
                         "requires a local failing output device")
    def test_failed_output_no_traceback_or_retry(self):
        path = self.put(raw_json(manifest("google_play")))
        before = digest(path)
        type(self).invocations += 1
        with Path("/dev/full").open("wb") as output:
            result = subprocess.run(
                [sys.executable, "-B", "-m", "storecopy_doctor", "check", str(path), "--output", "json"],
                cwd=ROOT, stdout=output, stderr=subprocess.PIPE, timeout=30)
        self.assertEqual(2, result.returncode)
        self.assertEqual(b"Could not write output.\n", result.stderr)
        self.assertEqual(before, digest(path))


if __name__ == "__main__":
    unittest.main()
