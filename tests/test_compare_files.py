"""Actual entry-point integration: two independent explicit text-file maps."""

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
MAX_TOTAL = 4 * 1024 * 1024
MAX_FILE = 256000


def draft(listings, required=("en-US",)):
    return {"schema_version": 1, "stores": {"google_play": {
        "required_locales": list(required), "listings": listings,
    }}}


def two_store():
    return {"schema_version": 1, "stores": {
        "google_play": {"required_locales": ["en-US", "ko-KR"], "listings": {
            "en-US": {"app_name": "Draft", "short_description": "Short", "full_description": "Text"},
            "ko-KR": {"app_name": "초안", "short_description": "짧게", "full_description": "문구"},
        }},
        "app_store": {"required_locales": ["en-US", "ko"], "listings": {
            "en-US": {"app_name": "Draft", "description": "Text", "keywords": "draft"},
            "ko": {"app_name": "초안", "description": "문구", "keywords": "기록"},
        }},
    }, "name_pairs": [{"google_play": "en-US", "app_store": "en-US"},
                      {"google_play": "ko-KR", "app_store": "ko"}]}


def wire(data):
    return json.dumps(data, ensure_ascii=True).encode("ascii")


def snapshot(root):
    return {p.relative_to(root).as_posix(): (p.stat().st_mtime_ns, hashlib.sha256(p.read_bytes()).hexdigest())
            for p in root.rglob("*") if p.is_file() and not p.is_symlink()}


def reverse_objects(value):
    if type(value) is dict:
        return {k: reverse_objects(v) for k, v in reversed(tuple(value.items()))}
    if type(value) is list:
        return [reverse_objects(v) for v in reversed(value)]
    return value


class CompareFilesContract(unittest.TestCase):
    calls = 0

    @classmethod
    def tearDownClass(cls):
        print(f"StoreCopy compare-files contract: {cls.calls} actual CLI subprocesses.")

    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(prefix="storecopy-compare-files-private-")
        self.addCleanup(self.temp.cleanup)
        self.base = Path(self.temp.name)
        self.index = 0

    def run_cli(self, *args):
        type(self).calls += 1
        result = subprocess.run([sys.executable, "-B", "-m", "storecopy_doctor", *map(str, args)],
                                cwd=ROOT, capture_output=True, timeout=30)
        return result.returncode, result.stdout, result.stderr

    def write_inline(self, model):
        self.index += 1
        path = self.base / f"PRIVATE_PATH_inline_{self.index}.json"
        path.write_bytes(wire(model))
        return path

    def make_map(self, model):
        self.index += 1
        directory = self.base / f"PRIVATE_PATH_map_{self.index}"
        directory.mkdir()
        data = copy.deepcopy(model)
        data["file_schema_version"] = data.pop("schema_version")
        references = {}
        for section in data["stores"].values():
            for listing in section["listings"].values():
                for field, value in listing.items():
                    if value not in references:
                        filename = f"PRIVATE_PATH_{len(references)}.txt"
                        (directory / filename).write_bytes(value.encode("utf-8"))
                        references[value] = filename
                    listing[field] = references[value]
        path = directory / "config.json"
        path.write_bytes(wire(data))
        return path

    def unpack_sample(self, path):
        config = json.loads(path.read_bytes())
        config["schema_version"] = config.pop("file_schema_version")
        for section in config["stores"].values():
            for listing in section["listings"].values():
                for field, value in listing.items():
                    listing[field] = (path.parent / value).read_bytes().decode("utf-8")
        return config

    def parity(self, before, after, inline_before, inline_after, status):
        old = snapshot(self.base)
        sample_old = {p: (p.stat().st_mtime_ns, hashlib.sha256(p.read_bytes()).hexdigest())
                      for p in (before, after)}
        report = None
        for mode in (None, "text", "json"):
            opts = [] if mode is None else ["--output", mode]
            actual = self.run_cli("compare-files", before, after, *opts)
            reference = self.run_cli("compare", inline_before, inline_after, *opts)
            self.assertEqual(reference, actual)
            self.assertEqual(status, actual[0], actual[2])
            self.assertEqual(b"", actual[2])
            self.assertNotIn(b"PRIVATE_PATH", actual[1])
            self.assertNotIn(b"PRIVATE_COPY", actual[1])
            self.assertNotIn(str(before).encode("utf-8"), actual[1])
            self.assertNotIn(str(after).encode("utf-8"), actual[1])
            if mode == "json":
                report = json.loads(actual[1])
                self.assertIs(False, report["cross_draft_content_compared"])
                self.assertIs(False, report["counting"]["store_acceptance_checked"])
        self.assertEqual(old, snapshot(self.base))
        self.assertEqual(sample_old, {p: (p.stat().st_mtime_ns, hashlib.sha256(p.read_bytes()).hexdigest())
                                     for p in sample_old})
        return report

    def refuse(self, before, after, role, expected, mode="json"):
        code, out, err = self.run_cli("compare-files", before, after, "--output", mode)
        self.assertEqual((2, b""), (code, out), err)
        self.assertTrue(err.startswith(f"Invalid {role} file configuration:".encode()), err)
        self.assertIn(expected, err)
        self.assertNotIn(b"PRIVATE_PATH", err)
        self.assertNotIn(b"PRIVATE_COPY", err)
        self.assertNotIn(str(self.base).encode("utf-8"), err)
        self.assertNotIn(b"Traceback", err)
        return err

    def test_checked_in_before_after_sample_and_reverse(self):
        before = ROOT / "examples/files/before.json"
        after = ROOT / "examples/files/config.json"
        a = self.write_inline(self.unpack_sample(before))
        b = self.write_inline(self.unpack_sample(after))
        report = self.parity(before, after, a, b, 0)
        self.assertEqual({"before_findings": 4, "after_findings": 0, "new_findings": 0,
                          "removed_findings": 4, "retained_findings": 0, "listing_rows": 4,
                          "listing_presence_changed": 1, "field_rows": 18,
                          "field_measurement_changed": 5}, report["summary"])
        self.assertEqual({"OVER_LIMIT", "NAME_MISMATCH", "MISSING_LOCALE", "BLANK_FIELD"},
                         {r["code"] for r in report["findings"]["removed"]})
        rev = self.parity(after, before, b, a, 1)
        self.assertEqual(4, rev["summary"]["new_findings"])
        same = self.parity(after, after, b, b, 0)
        self.assertEqual(0, same["summary"]["field_measurement_changed"])

    def test_independent_roots_raw_metrics_states_and_retained_findings(self):
        old, new = two_store(), two_store()
        for data, name in ((old, "PRIVATE_COPY_A"), (new, "PRIVATE_COPY_B")):
            data["stores"]["google_play"]["listings"]["en-US"]["app_name"] = name
            data["stores"]["app_store"]["listings"]["en-US"]["app_name"] = name
        a = old["stores"]["app_store"]["listings"]["en-US"]
        b = new["stores"]["app_store"]["listings"]["en-US"]
        a["keywords"], b["keywords"] = "가🙂", "가a"
        a["description"], b["description"] = "q\r\n", ""
        a["subtitle"], b["subtitle"] = "x\n", "xx\r\n"
        g = old["stores"]["google_play"]["listings"]
        del g["ko-KR"]
        del new["stores"]["google_play"]["listings"]["en-US"]["short_description"]
        a["promotional_text"] = ""
        before, after = self.make_map(old), self.make_map(new)
        self.assertNotEqual(before.parent, after.parent)
        self.assertEqual(json.loads(before.read_bytes())["stores"]["google_play"]["listings"]["en-US"]["app_name"],
                         json.loads(after.read_bytes())["stores"]["google_play"]["listings"]["en-US"]["app_name"])
        inline_a, inline_b = self.write_inline(old), self.write_inline(new)
        report = self.parity(before, after, inline_a, inline_b, 1)
        rows = {(r["store"], r["locale"], r["field"]): r for r in report["fields"]}
        self.assertFalse(rows[("google_play","en-US","app_name")]["measurement_changed"])
        self.assertEqual({"code_points": 1, "utf16_units": 0, "utf8_bytes": 0},
                         rows[("app_store","en-US","keywords")]["delta"])
        self.assertEqual("blank", rows[("app_store","en-US","promotional_text")]["before"]["state"])
        self.assertEqual("field_absent", rows[("app_store","en-US","promotional_text")]["after"]["state"])
        self.assertEqual("listing_missing", rows[("google_play","ko-KR","app_name")]["before"]["state"])
        self.assertIsNone(rows[("google_play","en-US","short_description")]["delta"]["code_points"])
        self.assertIn("SINGLE_LINE_BREAK", [r["code"] for r in report["findings"]["retained"]])
        # Config ordering and filenames themselves are irrelevant to local scope.
        reordered = after.parent / "reordered.json"
        reordered.write_bytes(wire(reverse_objects(json.loads(after.read_bytes()))))
        self.assertEqual(self.run_cli("compare-files", before, after, "--output=json"),
                         self.run_cli("compare-files", before, reordered, "--output=json"))

    def test_same_scope_across_different_file_names_and_equal_counts(self):
        old = draft({"en-US": {"app_name": "Sample", "short_description": "Brief", "full_description": "Draft"}})
        new = copy.deepcopy(old)
        new["stores"]["google_play"]["listings"]["en-US"]["full_description"] = "Other"
        before, after = self.make_map(old), self.make_map(new)
        data = json.loads(after.read_bytes())
        listing = data["stores"]["google_play"]["listings"]["en-US"]
        previous = after.parent / listing["app_name"]
        changed = after.parent / "new-name.txt"
        previous.rename(changed)
        listing["app_name"] = changed.name
        after.write_bytes(wire(data))
        report = self.parity(before, after, self.write_inline(old), self.write_inline(new), 0)
        self.assertEqual(0, report["summary"]["field_measurement_changed"])

    def test_scope_mismatch_uses_existing_diagnostic_and_no_partial_output(self):
        old = two_store()
        before, inline_before = self.make_map(old), self.write_inline(old)
        for mutation in ("stores", "required", "additional", "release", "pairs"):
            new = copy.deepcopy(old)
            if mutation == "stores":
                del new["stores"]["app_store"]
                del new["name_pairs"]
            elif mutation == "required":
                new["stores"]["google_play"]["required_locales"].append("ja-JP")
            elif mutation == "additional":
                new["stores"]["google_play"]["listings"]["ja-JP"] = {}
            elif mutation == "release":
                new["stores"]["app_store"]["release_type"] = "update"
            else:
                new["name_pairs"].pop()
            after, inline_after = self.make_map(new), self.write_inline(new)
            for a,b,c,d in ((before,after,inline_before,inline_after),
                            (after,before,inline_after,inline_before)):
                for mode in ("text","json"):
                    actual = self.run_cli("compare-files",a,b,"--output",mode)
                    expected = self.run_cli("compare",c,d,"--output",mode)
                    self.assertEqual(actual, expected)
                    self.assertEqual((2,b""), actual[:2])
                    self.assertIn(b"same local comparison scope", actual[2])
                    self.assertNotIn(b"PRIVATE_PATH", actual[2])

    def test_role_specific_late_failure_and_mixed_input_refusal(self):
        valid = self.make_map(draft({"en-US": {"app_name": "PRIVATE_COPY", "short_description": "ok"}}))
        bad = self.make_map(draft({"en-US": {"app_name": "PRIVATE_COPY", "short_description": "ok"}}))
        model = json.loads(bad.read_bytes())
        refs = model["stores"]["google_play"]["listings"]["en-US"]
        late = bad.parent / refs["short_description"]
        tests = [(None,b"could not read referenced text"), (b"\xff",b"valid UTF-8"),
                 (b"\xef\xbb\xbftext",b"UTF-8 without a BOM"),
                 (b"a"*64001,b"64000 code point"), (b"a"*256001,b"256000 byte")]
        for raw, message in tests:
            if raw is None:
                late.unlink()
            else:
                late.write_bytes(raw)
            for role,a,b in (("before",bad,valid),("after",valid,bad)):
                for mode in ("text","json"):
                    err = self.refuse(a,b,role,message,mode)
                    self.assertIn(b"google_play / en-US / short_description",err)
        refs["short_description"] = "../PRIVATE_PATH_outside.txt"
        bad.write_bytes(wire(model))
        self.refuse(valid,bad,"after",b"portable relative .txt path")
        inline = self.write_inline(draft({}))
        for role,a,b in (("before",inline,valid),("after",valid,inline)):
            self.refuse(a,b,role,b"file_schema_version")
        corrupt = self.base/"PRIVATE_PATH_invalid.json"
        corrupt.write_bytes(b'{')
        self.refuse(valid,corrupt,"after",b"valid JSON")
        self.refuse(self.base/"PRIVATE_PATH_missing.json",valid,"before",b"could not read manifest")

    def test_link_checks_apply_to_either_map(self):
        good = self.make_map(draft({"en-US": {"app_name":"Draft"}}))
        bad = self.make_map(draft({"en-US": {"app_name":"Draft"}}))
        outside = self.base / "PRIVATE_PATH_outside.txt"
        outside.write_bytes(b"PRIVATE_COPY")
        model = json.loads(bad.read_bytes())
        listing = model["stores"]["google_play"]["listings"]["en-US"]
        refs = []
        (bad.parent / "directory.txt").mkdir()
        refs.append("directory.txt")
        try:
            (bad.parent / "linked.txt").symlink_to(outside)
        except (OSError, NotImplementedError):
            pass
        else:
            refs.append("linked.txt")
        try:
            os.link(outside,bad.parent / "hard.txt")
        except (OSError, NotImplementedError):
            pass
        else:
            refs.append("hard.txt")
        for ref in refs:
            listing["app_name"] = ref
            bad.write_bytes(wire(model))
            self.refuse(bad,good,"before",b"unlinked regular file")
            self.refuse(good,bad,"after",b"unlinked regular file")

    def test_per_map_aggregate_and_config_bounds_independent(self):
        def large_map():
            model = draft({f"en-{i:03d}": {"app_name":"big.txt","short_description":"big.txt","full_description":"big.txt"}
                           for i in range(5)})
            model["stores"]["google_play"]["listings"]["en-005"] = {"app_name":"big.txt","full_description":"tail.txt"}
            self.index += 1
            directory = self.base / f"bound-{self.index}"
            directory.mkdir()
            (directory/"big.txt").write_bytes(("🙂"*64000).encode("utf-8"))
            tail=(directory/"tail.txt")
            tail.write_bytes(("🙂"*((MAX_TOTAL-16*MAX_FILE)//4)).encode("utf-8"))
            model["file_schema_version"] = model.pop("schema_version")
            path=directory/"config.json"
            path.write_bytes(wire(model))
            return path,tail
        a,tail_a=large_map()
        b,tail_b=large_map()
        before=snapshot(self.base)
        code,raw,err=self.run_cli("compare-files",a,b,"--output=json")
        self.assertEqual((1,b""),(code,err))
        summary=json.loads(raw)["summary"]
        self.assertEqual(0,summary["field_measurement_changed"])
        self.assertEqual(summary["before_findings"],summary["retained_findings"])
        self.assertEqual(before,snapshot(self.base))
        for role, tail, x,y in (("before",tail_a,a,b),("after",tail_b,a,b)):
            content=tail.read_bytes()
            tail.write_bytes(content+b"x")
            self.refuse(x,y,role,b"4 MiB aggregate")
            tail.write_bytes(content)
        clean=self.make_map(draft({}))
        other=self.make_map(draft({}))
        for path in (clean,other):
            data=path.read_bytes()
            path.write_bytes(data+b" "*(MAX_TOTAL-len(data)))
        self.assertEqual(1,self.run_cli("compare-files",clean,other,"--output=json")[0])
        content=other.read_bytes()
        other.write_bytes(content+b" ")
        self.refuse(clean,other,"after",b"4 MiB input limit")
        self.refuse(other,clean,"before",b"4 MiB input limit")

    def test_usage_and_stdout_failure(self):
        a=self.make_map(draft({}))
        b=self.make_map(draft({}))
        for args in (("compare-files",),("compare-files",a),("compare-files",a,b,a),
                     ("compare-files",a,b,"--output=html"),
                     ("compare-files",a,b,"--output=json","--output=text"),
                     ("compare-files",a,b,"--output"),("compare-files","",b),
                     ("compare-files",a,b,"--PRIVATE_PATH")):
            self.assertEqual((2,b"",b"Invalid arguments. See --help.\n"),self.run_cli(*args))
        expected=self.run_cli("compare-files",a,b,"--output=json")
        self.assertEqual(expected,self.run_cli("compare-files","--output=json",a,b))
        self.assertEqual(expected,self.run_cli("compare-files",a,"--output","json",b))
        self.assertEqual(expected,self.run_cli("compare-files","--output=json","--",a,b))
        status,help_text,err=self.run_cli("compare-files","--help")
        self.assertEqual((0,b""),(status,err))
        self.assertIn(b"compare-files BEFORE AFTER",help_text)
        if Path("/dev/full").exists():
            with open("/dev/full","wb") as sink:
                type(self).calls+=1
                process=subprocess.run([sys.executable,"-B","-m","storecopy_doctor","compare-files",str(a),str(b),
                    "--output","json"],cwd=ROOT,stdout=sink,stderr=subprocess.PIPE,timeout=30)
            self.assertEqual((2,b"Could not write output.\n"),(process.returncode,process.stderr))


if __name__ == "__main__":
    unittest.main()
