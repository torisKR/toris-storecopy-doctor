"""Real entry-point contracts for explicit, bounded text-file configurations."""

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
MAX_CONFIG = 4 * 1024 * 1024
MAX_FILE = 256000


def inline_one(listings):
    return {"schema_version": 1, "stores": {"google_play": {
        "required_locales": ["en-US"], "listings": listings,
    }}}


def as_config(inline):
    result = copy.deepcopy(inline)
    result["file_schema_version"] = result.pop("schema_version")
    return result


def wire(data):
    return json.dumps(data, ensure_ascii=True).encode("ascii")


def snapshot(root):
    return {
        p.relative_to(root).as_posix(): (p.stat().st_mtime_ns, hashlib.sha256(p.read_bytes()).hexdigest())
        for p in root.rglob("*") if p.is_file() and not p.is_symlink()
    }


class FilesContract(unittest.TestCase):
    calls = 0

    @classmethod
    def tearDownClass(cls):
        print(f"StoreCopy text-file contract: {cls.calls} actual CLI subprocesses.")

    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(prefix="storecopy-files-private-")
        self.addCleanup(self.temp.cleanup)
        self.base = Path(self.temp.name)
        self.root = self.base / "maps"
        self.root.mkdir()

    def write(self, relative, contents):
        path = self.root / relative
        path.parent.mkdir(parents=True, exist_ok=True)
        if not isinstance(contents, bytes):
            contents = wire(contents)
        path.write_bytes(contents)
        return path

    def run_cli(self, *args):
        type(self).calls += 1
        return subprocess.run([sys.executable, "-B", "-m", "storecopy_doctor", *map(str, args)],
                              cwd=ROOT, capture_output=True, timeout=30)

    def result(self, *args):
        p = self.run_cli(*args)
        return p.returncode, p.stdout, p.stderr

    def equivalents(self, config, inline, expected):
        original = snapshot(self.base)
        for mode in (None, "text", "json", "html"):
            opts = [] if mode is None else ["--output", mode]
            a = self.result("check-files", config, *opts)
            b = self.result("check", inline, *opts)
            self.assertEqual(expected, a[0], a[2])
            self.assertEqual(a, b)
            self.assertEqual(b"", a[2])
            self.assertNotIn(b"PRIVATE_COPY", a[1])
            self.assertNotIn(b"PRIVATE_PATH", a[1])
            self.assertNotIn(str(config).encode("utf-8"), a[1])
            self.assertNotIn(str(inline).encode("utf-8"), a[1])
        self.assertEqual(original, snapshot(self.base))

    def refusal(self, config, message=None, *, mode="json"):
        status, out, err = self.result("check-files", config, "--output", mode)
        self.assertEqual((2, b""), (status, out), err)
        self.assertTrue(err.startswith(b"Invalid file configuration:"), err)
        self.assertNotIn(b"PRIVATE_PATH", err)
        self.assertNotIn(b"PRIVATE_COPY", err)
        self.assertNotIn(str(self.base).encode("utf-8"), err)
        self.assertNotIn(b"Traceback", err)
        if message is not None:
            self.assertIn(message, err)
        return err

    def test_checked_in_bilingual_sample_and_mode_parity(self):
        config_path = ROOT / "examples/files/config.json"
        config = json.loads(config_path.read_bytes())
        manifest = copy.deepcopy(config)
        manifest["schema_version"] = manifest.pop("file_schema_version")
        for section in manifest["stores"].values():
            for listing in section["listings"].values():
                for field, value in listing.items():
                    listing[field] = (config_path.parent / value).read_bytes().decode("utf-8")
        inline = self.write("inline.json", manifest)
        self.equivalents(config_path, inline, 0)
        status, raw, err = self.result("check-files", config_path, "--output", "json")
        self.assertEqual((0, b""), (status, err))
        self.assertEqual({"stores": 2, "required_locales": 4, "listings": 4,
                          "fields_measured": 14, "name_pairs": 2, "findings": 0},
                         json.loads(raw)["summary"])

    def test_raw_unicode_crlf_and_empty_missing_states(self):
        values = {"app_name": "PRIVATE_COPY🙂\r\n", "full_description": ""}
        sources = {"app_name": "PRIVATE_PATH/Name.txt", "full_description": "empty.txt"}
        for field, value in values.items():
            self.write(sources[field], value.encode("utf-8"))
        inline_data = inline_one({"en-US": values})
        config_data = as_config(inline_one({"en-US": sources}))
        config, inline = self.write("map.json", config_data), self.write("inline.json", inline_data)
        self.equivalents(config, inline, 1)
        status, raw, _ = self.result("check-files", config, "--output=json")
        self.assertEqual(1, status)
        report = json.loads(raw)
        self.assertEqual(["SINGLE_LINE_BREAK", "BLANK_FIELD", "MISSING_FIELD"],
                         [f["code"] for f in report["findings"]])
        rows = {r["field"]: r for r in report["fields"]}
        self.assertEqual([len(values["app_name"]), len(values["app_name"].encode("utf-16-le"))//2,
                          len(values["app_name"].encode("utf-8"))],
                         [rows["app_name"][k] for k in ("code_points","utf16_units","utf8_bytes")])
        self.assertEqual((True, True, 0),
                         (rows["full_description"]["present"], rows["full_description"]["blank"],
                          rows["full_description"]["code_points"]))
        self.assertEqual((False, None, None),
                         (rows["short_description"]["present"], rows["short_description"]["blank"],
                          rows["short_description"]["code_points"]))
        # Missing mapped files are structural errors, not omitted-field findings.
        self.write("map.json", as_config(inline_one({"en-US": {**sources,
            "short_description": "PRIVATE_PATH_absent.txt"}})))
        for mode in ("text", "json", "html"):
            self.refusal(config, b"could not read referenced text", mode=mode)

    def test_no_guessing_discovery_and_missing_listing(self):
        self.write("PRIVATE_PATH/unused.txt", b"PRIVATE_COPY")
        data = inline_one({})
        config = self.write("empty-map.json", as_config(data))
        inline = self.write("inline.json", data)
        self.equivalents(config, inline, 1)
        _, raw, _ = self.result("check-files", config, "--output", "json")
        report = json.loads(raw)
        self.assertEqual([], report["fields"])
        self.assertEqual(["MISSING_LOCALE"], [f["code"] for f in report["findings"]])

    def test_all_path_syntax_preflight_before_any_mapped_file_read(self):
        invalid_paths = (
            "", ".", "..", "../PRIVATE_PATH.txt", "/PRIVATE_PATH.txt",
            "PRIVATE_PATH//field.txt", "PRIVATE_PATH/./field.txt", "PRIVATE_PATH/../field.txt",
            "PRIVATE_PATH\\field.txt", "PRIVATE_PATH:field.txt", "C:/PRIVATE_PATH.txt",
            "//PRIVATE_PATH/field.txt", "PRIVATE_PATH/field.txt:stream",
            "PRIVATE_PATH/field.txt.", "PRIVATE_PATH /field.txt", "PRIVATE_PATH/field.txt ",
            "PRIVATE_PATH/.field.txt", "PRIVATE_PATH/NUL.txt", "PRIVATE_PATH/CON.x.txt",
            "PRIVATE_PATH/COM1/field.txt", "PRIVATE_PATH/LPT0.txt", "PRIVATE_PATH/PRN.txt",
            "PRIVATE_PATH/field.json", "PRIVATE_PATH/한.txt", "PRIVATE_PATH/f\x00.txt",
            "PRIVATE_PATH/" + "x"*125 + ".txt", "/".join(["a"]*16+["field.txt"]),
            "/".join(["x"*110]*5+["field.txt"]), "PRIVATE_PATH/%2e%2e/field.txt",
        )
        for ref in invalid_paths:
            with self.subTest(ref=ref):
                # Earlier sorted field has a missing file. Syntax for the
                # later field must be rejected before the former is read.
                config = self.write("map.json", as_config(inline_one({"en-US": {
                    "app_name": "PRIVATE_PATH_absent.txt", "short_description": ref,
                }})))
                self.assertIn(b"google_play / en-US / short_description",
                              self.refusal(config, b"portable relative .txt path"))
        self.write("Safe_Name-1.TXT", b"Valid")
        inline = self.write("inline.json", inline_one({"en-US": {"app_name": "Valid"}}))
        config = self.write("map.json", as_config(inline_one({"en-US": {"app_name": "Safe_Name-1.TXT"}})))
        self.equivalents(config, inline, 1)

    def test_links_nonregular_leaf_and_parent_rejected(self):
        outside = self.base / "PRIVATE_PATH_outside.txt"
        outside.write_bytes(b"PRIVATE_COPY")
        self.write("ordinary.txt", b"PRIVATE_COPY")
        (self.root / "directory.txt").mkdir()
        self.write("notdir.txt", b"not a directory")
        cases = [("directory.txt", b"unlinked regular file"),
                 ("notdir.txt/child.txt", b"ordinary directory")]
        # On Windows these operations may be unavailable for a standard user.
        try:
            (self.root / "leaf.txt").symlink_to(outside)
        except (OSError, NotImplementedError):
            pass
        else:
            cases.append(("leaf.txt", b"unlinked regular file"))
        try:
            (self.root / "linked").symlink_to(self.base, target_is_directory=True)
        except (OSError, NotImplementedError):
            pass
        else:
            cases.append(("linked/PRIVATE_PATH_outside.txt", b"ordinary directory"))
        try:
            os.link(outside, self.root / "hard.txt")
        except (OSError, NotImplementedError):
            pass
        else:
            cases.append(("hard.txt", b"unlinked regular file"))
        if hasattr(os, "mkfifo"):
            os.mkfifo(self.root / "fifo.txt")
            cases.append(("fifo.txt", b"unlinked regular file"))
        for ref, message in cases:
            with self.subTest(ref=ref):
                config = self.write("map.json", as_config(inline_one({"en-US": {"app_name": ref}})))
                self.refusal(config, message)
        for path in [self.root / "directory.txt", self.root / "missing.json"]:
            self.refusal(path)

    def test_late_invalid_utf8_and_size_file_boundaries(self):
        self.write("good.txt", b"Draft")
        config = self.write("map.json", as_config(inline_one({"en-US": {
            "app_name": "good.txt", "short_description": "late.txt",
        }})))
        for raw, message in (
            (b"\xef\xbb\xbftext", b"UTF-8 without a BOM"),
            (b"\xff", b"valid UTF-8"),
            (b"\xed\xa0\x80", b"valid UTF-8"),
            (b"x"*(MAX_FILE+1), b"256000 byte"),
            (b"x"*64001, b"64000 code point"),
        ):
            self.write("late.txt", raw)
            for mode in ("text", "json", "html"):
                self.assertIn(b"google_play / en-US / short_description",
                              self.refusal(config, message, mode=mode))
        value = "🙂"*64000
        self.write("late.txt", value.encode("utf-8"))
        inline = self.write("inline.json", inline_one({"en-US": {
            "app_name": "Draft", "short_description": value,
        }}))
        self.equivalents(config, inline, 1)
        # A literal UTF-8 NUL is valid scalar data and remains a control finding.
        self.write("late.txt", b"a\x00b")
        inline = self.write("inline.json", inline_one({"en-US": {
            "app_name": "Draft", "short_description": "a\x00b",
        }}))
        self.equivalents(config, inline, 1)

    def test_aggregate_reference_limit_repeated_file(self):
        # 16 references × 256000 = 4096000. Last reference is 98304 bytes.
        # Each repeated reference counts, regardless of inode/identical contents.
        self.write("big.txt", ("🙂"*64000).encode("utf-8"))
        remaining = MAX_CONFIG - 16*MAX_FILE
        self.write("tail.txt", ("🙂"*(remaining//4)).encode("utf-8"))
        listings = {f"en-{i:03d}": {"app_name":"big.txt", "short_description":"big.txt",
                                    "full_description":"big.txt"} for i in range(5)}
        listings["en-005"] = {"app_name":"big.txt","full_description":"tail.txt"}
        config = self.write("map.json", as_config(inline_one(listings)))
        before = snapshot(self.base)
        code, stdout, err = self.result("check-files", config, "--output=json")
        self.assertEqual((1, b""), (code, err))
        self.assertEqual(17, json.loads(stdout)["summary"]["fields_measured"])
        self.assertEqual(before, snapshot(self.base))
        self.write("tail.txt", ("🙂"*(remaining//4)).encode("utf-8")+b"x")
        self.refusal(config, b"4 MiB aggregate")
        # Oversize first file/invalid UTF-8 must never produce partial report.
        self.write("big.txt", b"\xff")
        self.refusal(config, b"valid UTF-8")

    def test_configuration_schema_and_existing_modes(self):
        base = as_config(inline_one({"en-US": {}}))
        config = self.write("map.json", base)
        inline = self.write("inline.json", inline_one({"en-US": {}}))
        self.equivalents(config, inline, 1)
        self.refusal(inline, b"file_schema_version")
        self.assertEqual((2, b""), self.result("check", config, "--output=json")[:2])
        self.assertEqual((2, b""), self.result("compare", config, config, "--output=json")[:2])
        exact = wire(base)
        self.write("map.json", exact+b" "*(MAX_CONFIG-len(exact)))
        self.equivalents(config, inline, 1)
        bads = [wire(base)+b" "*(MAX_CONFIG-len(exact)+1),b"{",b"\xff",b"\xef\xbb\xbf"+exact,
                b'{"file_schema_version":1,"file_schema_version":1}',wire({**base,"schema_version":1}),
                wire({**base,"file_schema_version":True}), wire({**base,"PRIVATE_PATH":{}}),
                wire(as_config(inline_one({"en-US":{"unknown":"field.txt"}}))),
                wire(as_config(inline_one({"en-US":{"app_name":123}})))]
        for value in bads:
            self.write("map.json", value)
            self.refusal(config)
        for args in (("check-files",), ("check-files", config, inline),
                     ("check-files", config,"--output","xml"),
                     ("check-files", config,"--output=json","--output=text"),
                     ("check-files",config,"--PRIVATE_PATH"), ("check-files",config,"--output")):
            self.assertEqual((2,b"",b"Invalid arguments. See --help.\n"), self.result(*args))
        self.write("map.json", base)
        expected = self.result("check-files", config, "--output=json")
        self.assertEqual(expected, self.result("check-files","--output=json",config))
        self.assertEqual(expected, self.result("check-files","--output=json","--",config))

    def test_output_failure(self):
        config = self.write("map.json", as_config(inline_one({})))
        if Path("/dev/full").exists():
            with open("/dev/full", "wb") as sink:
                type(self).calls += 1
                process = subprocess.run([sys.executable,"-B","-m","storecopy_doctor",
                    "check-files",str(config),"--output","html"],cwd=ROOT,
                    stdout=sink,stderr=subprocess.PIPE,timeout=30)
            self.assertEqual((2,b"Could not write output.\n"), (process.returncode,process.stderr))


if __name__ == "__main__":
    unittest.main()
