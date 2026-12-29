"""Real entry-point contracts for metadata-only before/after comparisons."""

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
METRICS = ("code_points", "utf16_units", "utf8_bytes")
MAX_INPUT_BYTES = 4 * 1024 * 1024


def example(name):
    return json.loads((ROOT / "examples" / (name + ".json")).read_text(encoding="utf-8"))


def single(store="google_play", locales=("en-US",), listings=None, **extra):
    return {"schema_version": 1, "stores": {store: {
        "required_locales": list(locales),
        "listings": listings if listings is not None else {},
        **extra,
    }}}


def digest(path):
    return path.stat().st_mtime_ns, hashlib.sha256(path.read_bytes()).hexdigest()


def field_key(row):
    return row["store"], row["locale"], row["field"]


def finding_key(row):
    return (row["store"], row["locale"], row["field"] or "", row["code"],
            row["peer_store"] or "", row["peer_locale"] or "")


def reverse_objects(value):
    if isinstance(value, dict):
        return {k: reverse_objects(v) for k, v in reversed(tuple(value.items()))}
    if isinstance(value, list):
        return [reverse_objects(v) for v in reversed(value)]
    return value


class CompareContract(unittest.TestCase):
    calls = 0

    @classmethod
    def tearDownClass(cls):
        print(f"StoreCopy comparison contract: {cls.calls} actual CLI subprocesses.")

    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(prefix="storecopy-private-compare-")
        self.addCleanup(self.temp.cleanup)
        self.base = Path(self.temp.name)
        self.counter = 0

    def write(self, data, name=None):
        self.counter += 1
        path = self.base / (name or f"PRIVATE_INPUT_{self.counter}.json")
        if not isinstance(data, bytes):
            data = json.dumps(data, ensure_ascii=True).encode("ascii")
        path.write_bytes(data)
        return path

    def run_cli(self, *args, cwd=ROOT):
        type(self).calls += 1
        return subprocess.run([sys.executable, "-B", "-m", "storecopy_doctor", *map(str, args)],
                              cwd=cwd, capture_output=True, timeout=30)

    def compare(self, before, after, status, mode="json"):
        original = {p: digest(p) for p in (before, after)}
        names = sorted(p.name for p in self.base.iterdir())
        result = self.run_cli("compare", before, after, "--output", mode)
        self.assertEqual((status, b""), (result.returncode, result.stderr), result.stderr)
        self.assertTrue(result.stdout.endswith(b"\n"))
        self.assertNotIn(b"\r\n", result.stdout)
        self.assertNotIn(b"PRIVATE_INPUT", result.stdout)
        self.assertNotIn(b"PRIVATE_COPY", result.stdout)
        self.assertNotIn(str(before).encode("utf-8"), result.stdout)
        self.assertNotIn(str(after).encode("utf-8"), result.stdout)
        self.assertEqual(original, {p: digest(p) for p in original})
        self.assertEqual(names, sorted(p.name for p in self.base.iterdir()))
        return result.stdout

    def checks(self, before, after):
        results = [self.run_cli("check", path, "--output", "json") for path in (before, after)]
        for result in results:
            self.assertIn(result.returncode, (0, 1))
            self.assertEqual(b"", result.stderr)
        return [json.loads(result.stdout) for result in results]

    def validate_from_checks(self, comparison, before, after):
        """Independent equation/oracle using actual legacy check reports."""
        old, new = self.checks(before, after)
        self.assertEqual(1, comparison["schema_version"])
        self.assertEqual("comparison", comparison["report_type"])
        self.assertEqual(new["profile"], comparison["profile"])
        self.assertEqual(new["status"], comparison["status"])
        self.assertEqual(new["counting"], comparison["counting"])
        self.assertIs(False, comparison["cross_draft_content_compared"])
        self.assertIs(False, comparison["counting"]["store_acceptance_checked"])
        old_fields = {field_key(row): row for row in old["fields"]}
        new_fields = {field_key(row): row for row in new["fields"]}
        fields = comparison["fields"]
        self.assertEqual(sorted(set(old_fields) | set(new_fields)), [field_key(row) for row in fields])
        for row in fields:
            key = field_key(row)
            for side, originals in (("before", old_fields), ("after", new_fields)):
                source = originals.get(key)
                value = row[side]
                if source is None:
                    self.assertEqual("listing_missing", value["state"])
                    self.assertTrue(all(value[m] is None for m in METRICS))
                else:
                    state = ("field_absent" if not source["present"] else
                             "blank" if source["blank"] else "present")
                    self.assertEqual(state, value["state"])
                    self.assertEqual([source[m] for m in METRICS], [value[m] for m in METRICS])
                    for name in ("required", "min", "max", "budget_unit"):
                        self.assertEqual(source[name], row[name])
            for metric in METRICS:
                a, b = row["before"][metric], row["after"][metric]
                expected = b-a if a is not None and b is not None else None
                self.assertEqual(expected, row["delta"][metric])
            self.assertEqual(row["before"] != row["after"], row["measurement_changed"])
        old_findings = {finding_key(row): row for row in old["findings"]}
        new_findings = {finding_key(row): row for row in new["findings"]}
        for group, expected in (
            ("new", set(new_findings)-set(old_findings)),
            ("removed", set(old_findings)-set(new_findings)),
            ("retained", set(new_findings)&set(old_findings)),
        ):
            found = comparison["findings"][group]
            self.assertEqual(sorted(expected), [finding_key(row) for row in found])
            for row in found:
                key = finding_key(row)
                self.assertEqual(old_findings.get(key, {}).get("detail"), row["before_detail"])
                self.assertEqual(new_findings.get(key, {}).get("detail"), row["after_detail"])
            self.assertEqual(len(expected), comparison["summary"][group+"_findings"])
        s = comparison["summary"]
        self.assertEqual(old["summary"]["findings"], s["before_findings"])
        self.assertEqual(new["summary"]["findings"], s["after_findings"])
        self.assertEqual(s["before_findings"], s["removed_findings"]+s["retained_findings"])
        self.assertEqual(s["after_findings"], s["new_findings"]+s["retained_findings"])
        self.assertEqual(len(fields), s["field_rows"])
        self.assertEqual(sum(r["measurement_changed"] for r in fields),
                         s["field_measurement_changed"])
        self.assertEqual(len(comparison["listings"]), s["listing_rows"])
        self.assertEqual(sum(r["before_present"] != r["after_present"] for r in comparison["listings"]),
                         s["listing_presence_changed"])

    def test_examples_both_directions_same_draft_and_text(self):
        bad, good = self.write(example("findings")), self.write(example("clean"))
        for before, after, status, counts in (
            (bad, good, 0, (10, 0, 0, 10, 0)),
            (good, bad, 1, (0, 10, 10, 0, 0)),
            (bad, bad, 1, (10, 10, 0, 0, 10)),
            (good, good, 0, (0, 0, 0, 0, 0)),
        ):
            result = json.loads(self.compare(before, after, status))
            self.validate_from_checks(result, before, after)
            s = result["summary"]
            self.assertEqual(counts, tuple(s[k] for k in
                ("before_findings", "after_findings", "new_findings", "removed_findings", "retained_findings")))
            wire = self.compare(before, after, status, "text")
            default = self.run_cli("compare", before, after)
            self.assertEqual((status, wire, b""), (default.returncode, default.stdout, default.stderr))
            self.assertIn(b"unchanged measurements do not mean unchanged copy", wire)
            self.assertIn(b"Store acceptance checked: no.", wire)
            self.assertIn(b"n/a when either value is not measured", wire)
            for group in ("new", "removed", "retained"):
                for row in result["findings"][group]:
                    self.assertIn(("["+row["code"]+"]").encode(), wire)
            for token in (b"Sandstar Notes", b"ABCDEFGHIJKLMNOPQRSTUVWXYZ12345", "모래별 노트".encode()):
                self.assertNotIn(token, wire)

    def test_missing_listing_field_and_blank_not_conflated(self):
        old = single(locales=("en-US", "ko-KR", "ja-JP", "fr-FR"), listings={
            "en-US": {"app_name": "", "short_description": " ", "full_description": "x"},
            "ja-JP": {},
        })
        new = single(locales=("en-US", "ko-KR", "ja-JP", "fr-FR"), listings={
            "en-US": {"app_name": "x", "full_description": ""},
            "ko-KR": {},
        })
        before, after = self.write(old), self.write(new)
        result = json.loads(self.compare(before, after, 1))
        self.validate_from_checks(result, before, after)
        presence = {row["locale"]: (row["before_present"], row["after_present"]) for row in result["listings"]}
        self.assertEqual({"en-US": (True, True), "ko-KR": (False, True),
                          "ja-JP": (True, False), "fr-FR": (False, False)}, presence)
        fields = {(row["locale"], row["field"]): row for row in result["fields"]}
        self.assertNotIn(("fr-FR", "app_name"), fields)
        self.assertEqual(("listing_missing", "field_absent"),
                         tuple(fields[("ko-KR", "app_name")][s]["state"] for s in ("before", "after")))
        self.assertEqual(("field_absent", "listing_missing"),
                         tuple(fields[("ja-JP", "app_name")][s]["state"] for s in ("before", "after")))
        self.assertEqual("blank", fields[("en-US", "app_name")]["before"]["state"])
        self.assertEqual(1, fields[("en-US", "app_name")]["delta"]["code_points"])
        self.assertIsNone(fields[("en-US", "short_description")]["delta"]["code_points"])
        self.assertEqual(-1, fields[("en-US", "full_description")]["delta"]["code_points"])

    def test_equal_counts_are_not_copy_equality_and_signed_raw_unicode_deltas(self):
        old = example("clean")
        new = copy.deepcopy(old)
        # Change equal-width names on both stores, same-count content elsewhere.
        old["stores"]["google_play"]["listings"]["en-US"]["app_name"] = "PRIVATE_COPY_OLD"
        old["stores"]["app_store"]["listings"]["en-US"]["app_name"] = "PRIVATE_COPY_OLD"
        new["stores"]["google_play"]["listings"]["en-US"]["app_name"] = "PRIVATE_COPY_NEW"
        new["stores"]["app_store"]["listings"]["en-US"]["app_name"] = "PRIVATE_COPY_NEW"
        before, after = self.write(old), self.write(new)
        result = json.loads(self.compare(before, after, 0))
        self.assertEqual(0, result["summary"]["field_measurement_changed"])
        self.assertIs(False, result["cross_draft_content_compared"])
        # Raw composed/decomposed strings and supplementary scalars.
        old["stores"]["app_store"]["listings"]["en-US"]["keywords"] = "가🙂"
        new["stores"]["app_store"]["listings"]["en-US"]["keywords"] = "가a"
        before, after = self.write(old), self.write(new)
        result = json.loads(self.compare(before, after, 0))
        self.validate_from_checks(result, before, after)
        row = next(r for r in result["fields"] if r["store"] == "app_store"
                   and r["locale"] == "en-US" and r["field"] == "keywords")
        self.assertEqual({"code_points": 1, "utf16_units": 0, "utf8_bytes": 0}, row["delta"])
        self.assertEqual("utf8_bytes", row["budget_unit"])

    def test_finding_identity_includes_peer_and_not_detail(self):
        old, new = example("findings"), example("findings")
        # Existing name mismatch stays but overage detail changes. Create another
        # mismatch with distinct peer while holding the exact pair scope fixed.
        for manifest in (old, new):
            manifest["name_pairs"].append({"google_play": "en-US", "app_store": "ko"})
        new["stores"]["google_play"]["listings"]["en-US"]["app_name"] += "Z"
        new["stores"]["app_store"]["listings"]["ko"]["app_name"] = new["stores"]["google_play"]["listings"]["en-US"]["app_name"]
        before, after = self.write(old), self.write(new)
        result = json.loads(self.compare(before, after, 1))
        self.validate_from_checks(result, before, after)
        retained = next(r for r in result["findings"]["retained"]
                        if r["code"] == "OVER_LIMIT" and r["store"] == "google_play")
        self.assertNotEqual(retained["before_detail"], retained["after_detail"])
        self.assertIn("31", retained["before_detail"])
        self.assertIn("32", retained["after_detail"])
        self.assertEqual("ko", next(r for r in result["findings"]["removed"]
                                   if r["code"] == "NAME_MISMATCH")["peer_locale"])
        self.assertEqual("en-US", next(r for r in result["findings"]["retained"]
                                      if r["code"] == "NAME_MISMATCH")["peer_locale"])

    def test_scope_rules_and_determinism(self):
        a = example("clean")
        # Additional supplied labels must remain in scope, but their fields may change.
        a["stores"]["google_play"]["listings"]["ja-JP"] = {}
        b = reverse_objects(a)
        before, after = self.write(a), self.write(b)
        wire = self.compare(before, after, 1)
        self.assertEqual(wire, self.compare(after, before, 1))
        self.assertEqual(0, json.loads(wire)["summary"]["field_measurement_changed"])
        self.assertEqual(["ja-JP"], json.loads(wire)["scope"]["stores"]["google_play"]["additional_locales"])
        for mutation in ("remove-store", "required", "extra", "release", "pair"):
            c = copy.deepcopy(a)
            if mutation == "remove-store":
                del c["stores"]["app_store"]
                del c["name_pairs"]
            elif mutation == "required":
                c["stores"]["google_play"]["required_locales"].append("fr-FR")
            elif mutation == "extra":
                del c["stores"]["google_play"]["listings"]["ja-JP"]
            elif mutation == "release":
                c["stores"]["app_store"]["release_type"] = "initial"
            else:
                c["name_pairs"].pop()
            changed = self.write(c)
            for x, y in ((before, changed), (changed, before)):
                result = self.run_cli("compare", x, y, "--output", "json")
                self.assertEqual((2, b""), (result.returncode, result.stdout))
                self.assertIn(b"same local comparison scope", result.stderr)
                reason = {"remove-store": b"configured stores differ",
                          "required": b"required locale sets differ",
                          "extra": b"additional locale sets differ",
                          "release": b"effective App Store release types differ",
                          "pair": b"explicit name-pair sets differ"}[mutation]
                self.assertIn(reason, result.stderr)
                self.assertNotIn(b"PRIVATE_INPUT", result.stderr)
        # Omitted release type and initial have identical local requirement scope;
        # omitted vs explicitly empty name_pairs and array/key order are equivalent.
        a = example("clean")
        a["stores"]["app_store"]["release_type"] = "initial"
        a["name_pairs"] = []
        b = reverse_objects(a)
        del b["stores"]["app_store"]["release_type"]
        del b["name_pairs"]
        before, after = self.write(a), self.write(b)
        result = json.loads(self.compare(before, after, 0))
        self.assertEqual(0, result["summary"]["field_measurement_changed"])

    def test_atomic_invalid_inputs_options_and_exact_size(self):
        data = single(listings={})
        valid = self.write(data)
        raw = json.dumps(data).encode("ascii")
        exact = self.write(raw + b" "*(MAX_INPUT_BYTES-len(raw)))
        self.assertEqual(self.compare(valid, valid, 1), self.compare(exact, exact, 1))
        report = self.run_cli("check", valid, "--output", "json").stdout
        invalids = [b"{", b"\xef\xbb\xbf"+raw, raw+b" PRIVATE_COPY",
                    b'{"schema_version":1,"schema_version":1}', b"\xff",
                    raw.decode().encode("utf-16-le"),
                    raw+b" "*(MAX_INPUT_BYTES-len(raw)+1), report, b"[]"]
        paths = [self.write(value) for value in invalids]
        paths.extend((self.base / "PRIVATE_INPUT_missing", self.base))
        if hasattr(os, "symlink"):
            link = self.base / "PRIVATE_INPUT_link"
            try:
                link.symlink_to(valid)
            except OSError:
                pass  # Windows permissions can prohibit creating a symlink.
            else:
                paths.append(link)
        for invalid in paths:
            for role, x, y in (("before", invalid, valid), ("after", valid, invalid)):
                result = self.run_cli("compare", x, y, "--output", "json")
                self.assertEqual((2, b""), (result.returncode, result.stdout))
                self.assertIn(("Invalid "+role+" manifest:").encode(), result.stderr)
                self.assertNotIn(b"PRIVATE_INPUT", result.stderr)
                self.assertNotIn(b"PRIVATE_COPY", result.stderr)
        for args in (("compare",), ("compare", valid), ("compare", valid, valid, valid),
                     ("compare", valid, valid, "--output", "html"),
                     ("compare", valid, valid, "--output", "json", "--output=text"),
                     ("compare", valid, valid, "--output"), ("compare", "", valid),
                     ("compare", valid, valid, "--PRIVATE_INPUT"),
                     ("compare", "--output=xml", valid, valid)):
            result = self.run_cli(*args)
            self.assertEqual((2, b"", b"Invalid arguments. See --help.\n"),
                             (result.returncode, result.stdout, result.stderr))
        expected = self.compare(valid, valid, 1)
        for args in (("compare", "--output=json", valid, valid),
                     ("compare", valid, "--output", "json", valid),
                     ("compare", "--output=json", "--", valid, valid)):
            result = self.run_cli(*args)
            self.assertEqual((1, expected, b""), (result.returncode, result.stdout, result.stderr))

    def test_large_two_store_required_and_additional_scope(self):
        required = [f"en-{i:03d}" for i in range(64)]
        extra = [f"fr-{i:03d}" for i in range(32)]
        old = {"schema_version": 1, "stores": {}}
        new = copy.deepcopy(old)
        for store in ("google_play", "app_store"):
            for target, locales in ((old, required[:32]+extra), (new, required[32:]+extra)):
                target["stores"][store] = {"required_locales": required,
                    "listings": {label: {} for label in locales}}
        before, after = self.write(old), self.write(new)
        result = json.loads(self.compare(before, after, 1))
        self.validate_from_checks(result, before, after)
        self.assertEqual(192, result["summary"]["listing_rows"])
        self.assertEqual(128, result["summary"]["listing_presence_changed"])
        self.assertEqual(864, result["summary"]["field_rows"])
        self.assertEqual(576, result["summary"]["field_measurement_changed"])

    def test_output_failure(self):
        path = self.write(single())
        # Output failure is distinct from local findings. Only /dev/full is
        # used where available (portable native jobs still test other contracts).
        if Path("/dev/full").exists():
            with open("/dev/full", "wb") as sink:
                type(self).calls += 1
                result = subprocess.run([sys.executable, "-B", "-m", "storecopy_doctor",
                    "compare", str(path), str(path), "--output", "json"],
                    cwd=ROOT, stdout=sink, stderr=subprocess.PIPE, timeout=30)
            self.assertEqual((2, b"Could not write output.\n"), (result.returncode, result.stderr))


if __name__ == "__main__":
    unittest.main()
