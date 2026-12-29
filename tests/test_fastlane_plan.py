"""Actual CLI coverage for the explicit metadata-only Fastlane map planner."""

import copy
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest


ROOT = Path(__file__).resolve().parents[1]
EXAMPLE = ROOT / "examples/fastlane"
# Independent expected names, not imported from the implementation.
PLAY = {"app_name": "title.txt", "short_description": "short_description.txt",
        "full_description": "full_description.txt"}
APPLE = {"app_name": "name.txt", "description": "description.txt",
         "keywords": "keywords.txt", "subtitle": "subtitle.txt",
         "promotional_text": "promotional_text.txt", "whats_new": "release_notes.txt"}


def snapshot(root):
    return {p.relative_to(root).as_posix(): (p.stat().st_mtime_ns, p.read_bytes())
            for p in root.rglob("*") if p.is_file() and not p.is_symlink()}


class FastlanePlanContract(unittest.TestCase):
    calls = 0

    @classmethod
    def tearDownClass(cls):
        print(f"StoreCopy Fastlane plan: {cls.calls} actual CLI subprocesses.")

    def setUp(self):
        tmp = tempfile.TemporaryDirectory(prefix="storecopy-plan-private-")
        self.addCleanup(tmp.cleanup)
        self.base = Path(tmp.name).resolve()
        self.project = self.base / "project space"
        shutil.copytree(EXAMPLE, self.project)
        self.config = self.project / "config.json"
        self.data = json.loads(self.config.read_bytes())
        self.serial = 0

    def cli(self, *args, launcher=None, cwd=ROOT):
        type(self).calls += 1
        p = subprocess.run(
            (launcher or [sys.executable, "-B", "-m", "storecopy_doctor"])
            + list(map(str, args)), cwd=cwd, capture_output=True, timeout=30)
        return p.returncode, p.stdout, p.stderr

    def put(self, obj):
        self.serial += 1
        path = self.project / f"plan-{self.serial}.json"
        path.write_text(json.dumps(obj, ensure_ascii=True), encoding="ascii")
        return path

    def refuse(self, path, *args):
        result = self.cli("plan-fastlane", path, *args)
        self.assertEqual((2, b""), result[:2], result)
        self.assertTrue(result[2].endswith(b"\n"))
        for private in (b"PRIVATE_PATH", b"PRIVATE_COPY", b"Traceback",
                        str(self.base).encode("utf-8")):
            self.assertNotIn(private, result[2])
        return result

    def plan(self, path=None, launcher=None):
        p = path or self.config
        before = snapshot(self.project)
        result = self.cli("plan-fastlane", p, launcher=launcher)
        self.assertEqual(0, result[0], result)
        self.assertEqual(b"", result[2])
        self.assertEqual(before, snapshot(self.project))
        self.assertTrue(result[1].endswith(b"\n"))
        self.assertNotIn(str(self.project).encode("utf-8"), result[1])
        self.assertNotIn(b"PRIVATE_COPY", result[1])
        return json.loads(result[1]), result[1]

    def check_plan(self, mapped, expected_status):
        path = self.put(mapped)
        inline = {"schema_version": 1, "stores": copy.deepcopy(mapped["stores"])}
        if "name_pairs" in mapped:
            inline["name_pairs"] = mapped["name_pairs"]
        for section in inline["stores"].values():
            for fields in section["listings"].values():
                for field, target in fields.items():
                    fields[field] = (self.project / target).read_bytes().decode("utf-8")
        direct = self.put(inline)
        before = snapshot(self.project)
        for output in ("text", "json", "html"):
            a = self.cli("check-files", path, "--output", output)
            b = self.cli("check", direct, "--output", output)
            self.assertEqual(a, b)
            self.assertEqual(expected_status, a[0], a)
            self.assertEqual(b"", a[2])
            self.assertNotIn(b"PRIVATE_COPY", a[1])
            if output == "json":
                report = json.loads(a[1])
        self.assertEqual(before, snapshot(self.project))
        return report

    def test_documented_bilingual_clean_and_missing_locale(self):
        mapped, _ = self.plan()
        self.assertEqual({"file_schema_version", "stores", "name_pairs"}, mapped.keys())
        self.assertEqual(1, mapped["file_schema_version"])
        self.assertEqual(self.data["name_pairs"], mapped["name_pairs"])
        expected = {
            "google_play": {"required_locales": ["ko-KR"], "listings": {"ko-KR":
                {field: f"metadata/android/ko-KR/{file}" for field, file in PLAY.items()}}},
            "app_store": {"release_type": "update", "required_locales": ["ko"],
                "listings": {"ko": {field: f"metadata/ko/{file}" for field, file in APPLE.items()}}},
        }
        self.assertEqual(expected, mapped["stores"])
        report = self.check_plan(mapped, 0)
        self.assertEqual((2, 9, 0), (report["summary"]["listings"],
                                    report["summary"]["fields_measured"], len(report["findings"])))
        missing, _ = self.plan(self.project / "missing-locale.json")
        self.assertEqual(expected["google_play"]["listings"], missing["stores"]["google_play"]["listings"])
        report = self.check_plan(missing, 1)
        self.assertEqual([("MISSING_LOCALE", "en-US")],
                         [(f["code"], f["locale"]) for f in report["findings"]])

    def test_empty_directory_absent_leaf_blank_file_and_unlisted_content(self):
        (self.project / "metadata/android/en-US").mkdir()
        (self.project / "metadata/ko/keywords.txt").write_bytes(b"")
        (self.project / "metadata/ko/release_notes.txt").unlink()
        (self.project / "metadata/default").mkdir()
        (self.project / "metadata/default/release_notes.txt").write_bytes(b"PRIVATE_COPY")
        (self.project / "metadata/ko/support_url.txt").write_bytes(b"PRIVATE_COPY")
        (self.project / "metadata/ko/review_information").mkdir()
        (self.project / "metadata/ko/review_information/demo_password.txt").write_bytes(b"PRIVATE_COPY")
        (self.project / "metadata/android/ko-KR/changelogs").mkdir()
        (self.project / "metadata/android/ko-KR/changelogs/default.txt").write_bytes(b"PRIVATE_COPY")
        data = json.loads((self.project / "missing-locale.json").read_bytes())
        mapped, _ = self.plan(self.put(data))
        self.assertEqual({}, mapped["stores"]["google_play"]["listings"]["en-US"])
        apple = mapped["stores"]["app_store"]["listings"]["ko"]
        self.assertNotIn("whats_new", apple)
        self.assertEqual("metadata/ko/keywords.txt", apple["keywords"])
        report = self.check_plan(mapped, 1)
        rows = {(r["store"], r["locale"], r["field"]): r for r in report["fields"]}
        self.assertIs(rows[("app_store", "ko", "keywords")]["blank"], True)
        self.assertIs(rows[("app_store", "ko", "whats_new")]["present"], False)
        self.assertFalse(any(f["code"] == "MISSING_LOCALE" and f["locale"] == "en-US"
                             for f in report["findings"]))

    def test_only_explicit_declared_paths_no_text_open_or_scan(self):
        # A real CLI process with a non-mutating audit hook. It observes
        # neither source text open nor directory enumeration beneath metadata.
        driver = """
import os, sys
from pathlib import Path
root = Path(sys.argv[1])
sys.argv = ["storecopy_doctor", *sys.argv[2:]]
def audit(event, args):
    if event in ("open", "os.listdir", "os.scandir"):
        value = args[0] if args else None
        if isinstance(value, (str, bytes, os.PathLike)):
            path = Path(os.fsdecode(value))
            if path.is_absolute() and (path == root or root in path.parents):
                raise RuntimeError("metadata access forbidden for this proof")
sys.addaudithook(audit)
from storecopy_doctor.cli import main
raise SystemExit(main())
"""
        first = self.cli("plan-fastlane", self.config)
        leaf = self.project / "metadata/ko/name.txt"
        leaf.write_bytes(b"\xff\xfePRIVATE_COPY")
        # Encoding is intentionally not checked by a metadata-only plan.
        guarded = self.cli("plan-fastlane", self.config,
            launcher=[sys.executable, "-B", "-c", driver, str(self.project / "metadata")])
        self.assertEqual(first, guarded)
        mapped = json.loads(guarded[1])
        checked = self.cli("check-files", self.put(mapped), "--output", "json")
        self.assertEqual((2, b""), checked[:2])
        self.assertNotIn(b"PRIVATE_COPY", checked[2])

    def test_stable_order_and_explicit_single_store_initial(self):
        data = copy.deepcopy(self.data)
        for store, locales in (("google_play", ["en-US", "ko-KR"]),
                               ("app_store", ["en-US", "ko"])):
            data["stores"][store]["required_locales"] = locales
        data["name_pairs"].append({"google_play": "en-US", "app_store": "en-US"})
        _, raw = self.plan(self.put(data))
        data["stores"] = dict(reversed(list(data["stores"].items())))
        for section in data["stores"].values():
            section["required_locales"].reverse()
        data["name_pairs"].reverse()
        self.assertEqual(raw, self.plan(self.put(data))[1])
        del data["stores"]["google_play"]
        del data["name_pairs"]
        data["stores"]["app_store"]["required_locales"] = ["ko"]
        data["stores"]["app_store"]["release_type"] = "initial"
        (self.project / "metadata/ko/release_notes.txt").unlink()
        mapped, _ = self.plan(self.put(data))
        self.assertEqual("initial", mapped["stores"]["app_store"]["release_type"])
        self.check_plan(mapped, 0)

    def test_invalid_schema_paths_before_metadata_probes(self):
        cases = []
        for value in [True, 0, 2, "1", None]:
            data = copy.deepcopy(self.data); data["fastlane_schema_version"] = value; cases.append(data)
        for value in [None, "", ".", "../PRIVATE_PATH", "metadata//android", "/PRIVATE_PATH",
                      "C:/PRIVATE_PATH", "metadata\\android", "metadata/CON", "metadata/a.",
                      "metadata/a b", "metadata/a*", "metadata/" + "x"*129,
                      "/".join(["x"]*15), "/".join(["a"*128]*4)]:
            data = copy.deepcopy(self.data); data["stores"]["google_play"]["metadata_path"] = value; cases.append(data)
        for key, value in [("listings", {}), ("fields", ["title"]), ("credentials", "PRIVATE_COPY")]:
            data = copy.deepcopy(self.data); data["stores"]["google_play"][key] = value; cases.append(data)
        for value in [[], ["ko-KR", "ko-KR"], ["default"], ["ko-KR", "CON"], ["con"], ["ko-KR"]*65]:
            data = copy.deepcopy(self.data); data["stores"]["google_play"]["required_locales"] = value; cases.append(data)
        data = copy.deepcopy(self.data); del data["stores"]["app_store"]["release_type"]; cases.append(data)
        data = copy.deepcopy(self.data); data["stores"]["app_store"]["release_type"] = "PRIVATE_COPY"; cases.append(data)
        data = copy.deepcopy(self.data); data["name_pairs"][0]["app_store"] = "en-US"; cases.append(data)
        data = copy.deepcopy(self.data); data["stores"]["PRIVATE_PATH"] = {}; cases.append(data)
        data = copy.deepcopy(self.data); data["PRIVATE_PATH"] = "PRIVATE_COPY"; cases.append(data)
        for i, data in enumerate(cases):
            with self.subTest(case=i):
                self.refuse(self.put(data))
        # Invalid config syntax is refused before any valid relative root probe.
        raw = self.base / "PRIVATE_PATH-invalid.json"
        for payload in (b"\xef\xbb\xbf{}", b"\xff", b'{"a":1,"a":2}', b"["*4096, b" "* (4*1024*1024+1)):
            raw.write_bytes(payload)
            self.refuse(raw)
        # A late invalid path in the other store must be refused before any
        # valid metadata root is inspected (configuration read is allowed).
        driver = """
import sys
from pathlib import Path
root = Path(sys.argv[1])
sys.argv = ["storecopy_doctor", *sys.argv[2:]]
original = Path.lstat
def guard(self):
    if self == root or root in self.parents:
        raise RuntimeError("metadata probe must not start")
    return original(self)
Path.lstat = guard
from storecopy_doctor.cli import main
raise SystemExit(main())
"""
        late = copy.deepcopy(self.data)
        late["stores"]["google_play"]["metadata_path"] = "../PRIVATE_PATH"
        guarded = self.cli("plan-fastlane", self.put(late),
            launcher=[sys.executable, "-B", "-c", driver, str(self.project / "metadata")])
        self.assertEqual((2,b""), guarded[:2])
        self.assertIn(b"portable relative text-reference limits", guarded[2])

        for args in ([], ["--output", "json", self.config], [self.config, "extra"],
                     ["--fail-on", "after", self.config], ["--"], ["-PRIVATE_PATH"]):
            p = self.cli("plan-fastlane", *args)
            self.assertEqual((2, b"", b"Invalid arguments. See --help.\n"), p)

    def test_missing_root_wrong_directory_leaf_and_size_limits(self):
        data = copy.deepcopy(self.data)
        data["stores"]["app_store"]["metadata_path"] = "PRIVATE_PATH-missing"
        self.refuse(self.put(data))
        leaf = self.project / "metadata/ko/keywords.txt"
        leaf.unlink(); leaf.mkdir()
        self.refuse(self.config)
        leaf.rmdir(); leaf.write_bytes(b"x"*256001)
        self.refuse(self.config)
        leaf.write_bytes(b"x"*256000)
        self.plan()
        # Exact aggregate metadata byte boundary, then +1.
        data = {"fastlane_schema_version": 1, "stores": {"app_store":
            {"metadata_path": "metadata", "required_locales": ["aa","ab","ac"],
             "release_type": "initial"}}}
        for locale in ("aa", "ab", "ac"):
            folder = self.project / "metadata" / locale
            folder.mkdir()
            for filename in APPLE.values():
                (folder / filename).write_bytes(b"x"*0)
        leaves = [self.project / "metadata" / locale / name
                  for locale in ("aa", "ab", "ac") for name in APPLE.values()]
        for p in leaves[:16]:
            p.write_bytes(b"x"*256000)
        leaves[16].write_bytes(b"x"*(4*1024*1024-16*256000))
        self.plan(self.put(data))
        with leaves[16].open("ab") as f:
            f.write(b"x")
        self.refuse(self.put(data))

    def test_links_and_nonregular_explicit_locations_refuse(self):
        leaf = self.project / "metadata/ko/keywords.txt"
        leaf.unlink()
        target = self.base / "PRIVATE_PATH-outside.txt"
        target.write_bytes(b"PRIVATE_COPY")
        try:
            os.link(target, leaf)
        except OSError:
            self.skipTest("hardlinks not supported by fixture filesystem")
        self.refuse(self.config)
        leaf.unlink()
        if hasattr(os, "mkfifo"):
            os.mkfifo(leaf)
            self.refuse(self.config)
            leaf.unlink()
        try:
            leaf.symlink_to(target)
        except OSError:
            self.skipTest("symlinks unavailable in this runner")
        self.refuse(self.config)
        leaf.unlink()
        leaf.symlink_to(self.base / "missing-target")
        self.refuse(self.config)
        leaf.unlink()
        folder = self.project / "metadata/ko"
        shutil.rmtree(folder)
        folder.symlink_to(self.base, target_is_directory=True)
        self.refuse(self.config)
        folder.unlink()
        (self.project / "metadata/android").rename(self.project / "metadata/other")
        (self.project / "metadata/android").symlink_to(self.project / "metadata/other", target_is_directory=True)
        self.refuse(self.config)

    def test_max_declared_locales_and_fields_with_zipapp(self):
        # 64 locale labels per store, 576 supported paths, all ordinary.
        data = {"fastlane_schema_version": 1, "stores": {
            "google_play": {"metadata_path": "metadata/android", "required_locales": []},
            "app_store": {"metadata_path": "metadata", "required_locales": [], "release_type": "update"}}}
        for store, names in (("google_play", PLAY), ("app_store", APPLE)):
            section = data["stores"][store]
            for i in range(64):
                locale = f"en-{i:03}"
                section["required_locales"].append(locale)
                folder = self.project / section["metadata_path"] / locale
                folder.mkdir()
                for field, filename in names.items():
                    (folder / filename).write_bytes(b"Local" if field != "keywords" else b"notes")
        config = self.put(data)
        mapped, raw = self.plan(config)
        self.assertEqual(576, sum(len(fields) for section in mapped["stores"].values()
                                  for fields in section["listings"].values()))
        report = self.check_plan(mapped, 0)
        self.assertEqual((128, 576), (report["summary"]["listings"], report["summary"]["fields_measured"]))
        archive = self.base / "standalone.pyz"
        p = subprocess.run([sys.executable, "-B", str(ROOT / "scripts/build_zipapp.py"),
                            "--output", str(archive)], cwd=self.base, capture_output=True, timeout=30)
        self.assertEqual((0,b"",b""), (p.returncode,p.stdout,p.stderr))
        result = self.cli("plan-fastlane", config, launcher=[sys.executable,"-B",str(archive)], cwd=self.base)
        self.assertEqual((0, raw, b""), result)
        literal = self.project / "-scope.json"
        literal.write_bytes(config.read_bytes())
        self.assertEqual((0, raw, b""), self.cli("plan-fastlane", "--", "-scope.json",
                         launcher=[sys.executable,"-B",str(archive)], cwd=self.project))
