"""Real local batch CLI: explicit scope, independent report reduction and refusals."""

from collections import Counter
import copy
import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest


ROOT = Path(__file__).resolve().parents[1]
EXAMPLES = ROOT / "examples/batch"
COUNTS = ("stores", "required_locales", "listings", "fields_measured", "name_pairs", "findings")


def snapshot(root):
    return {p.relative_to(root).as_posix(): (p.stat().st_mtime_ns, hashlib.sha256(p.read_bytes()).hexdigest())
            for p in root.rglob("*") if p.is_file() and not p.is_symlink()}


def code_rows(counts):
    return [{"code": k, "count": counts[k]} for k in sorted(counts)]


class BatchContract(unittest.TestCase):
    calls = 0

    @classmethod
    def tearDownClass(cls):
        print(f"StoreCopy batch contract: {cls.calls} actual CLI/wrapper/archive subprocesses.")

    def setUp(self):
        temp = tempfile.TemporaryDirectory(prefix="storecopy-batch-private-")
        self.addCleanup(temp.cleanup)
        self.base = Path(temp.name).resolve()
        self.project = self.base / "project space"
        shutil.copytree(EXAMPLES, self.project)
        self.config = self.project / "portfolio.json"
        self.data = json.loads(self.config.read_bytes())
        self.serial = 0

    def process(self, args, cwd=ROOT):
        type(self).calls += 1
        proc = subprocess.run(args, cwd=cwd, capture_output=True, timeout=60)
        return proc.returncode, proc.stdout, proc.stderr

    def cli(self, *args, launcher=None, cwd=ROOT):
        launch = launcher or [sys.executable, "-B", "-m", "storecopy_doctor"]
        return self.process([*launch, *map(str, args)], cwd)

    def put(self, data):
        self.serial += 1
        p = self.project / f"batch-{self.serial}.json"
        p.write_bytes(data if isinstance(data, bytes) else json.dumps(data, ensure_ascii=True).encode("ascii"))
        return p

    def refuse(self, path, *args, launcher=None):
        actual = self.cli("check-batch", path, *args, launcher=launcher)
        self.assertEqual((2, b""), actual[:2], actual)
        self.assertTrue(actual[2].endswith(b"\n"))
        for sentinel in (b"PRIVATE_COPY", b"PRIVATE_PATH", b"Traceback", str(self.base).encode()):
            self.assertNotIn(sentinel, actual[2])
        return actual

    def oracle(self, config, expect):
        before = snapshot(self.project)
        raw = self.cli("check-batch", config, "--output=json")
        text = self.cli("check-batch", config)
        self.assertEqual((expect, b""), (raw[0], raw[2]), raw)
        self.assertEqual((expect, b""), (text[0], text[2]), text)
        self.assertEqual(raw, self.cli("check-batch", "--output", "json", "--", config))
        self.assertEqual(text, self.cli("check-batch", config, "--output=text"))
        result = json.loads(raw[1])
        entries = json.loads(config.read_bytes())["drafts"]
        rows = []
        totals = {k: 0 for k in COUNTS}
        codes = Counter()
        for entry in sorted(entries, key=lambda e: e["id"]):
            command = "check" if entry["mode"] == "inline" else "check-files"
            p = self.cli(command, config.parent / entry["path"], "--output=json")
            self.assertIn(p[0], (0, 1))
            self.assertEqual(b"", p[2])
            report = json.loads(p[1])
            local = Counter(f["code"] for f in report["findings"])
            rows.append({"id": entry["id"], "mode": entry["mode"], "status": report["status"],
                         "summary": report["summary"], "finding_codes": code_rows(local)})
            self.assertIn(f"  {entry['id']} ({entry['mode']}): {report['status']}, {len(report['findings'])} findings.".encode(),
                          text[1])
            for key in COUNTS:
                totals[key] += report["summary"][key]
            codes.update(local)
        clean = sum(r["status"] == "clean" for r in rows)
        expected = {
            "schema_version": 1, "report_type": "batch", "profile": report["profile"],
            "status": "findings" if expect else "clean", "store_acceptance_checked": False,
            "summary": {"drafts": len(rows), "clean_drafts": clean, "finding_drafts": len(rows) - clean, **totals},
            "drafts": rows, "finding_codes": code_rows(codes),
        }
        self.assertEqual(expected, result)
        for part in (raw[1], text[1]):
            self.assertNotIn(b"PRIVATE_COPY", part)
            self.assertNotIn(b"PRIVATE_PATH", part)
            self.assertNotIn(str(self.project).encode(), part)
            for entry in entries:
                self.assertNotIn(entry["path"].encode(), part)
        self.assertEqual(before, snapshot(self.project))
        return result, raw, text

    def test_documented_mixed_and_clean_only(self):
        result, _, _ = self.oracle(self.config, 1)
        self.assertEqual({"drafts": 2, "clean_drafts": 1, "finding_drafts": 1, "stores": 2,
                          "required_locales": 3, "listings": 2, "fields_measured": 6,
                          "name_pairs": 0, "findings": 3}, result["summary"])
        self.assertEqual([{"code": c, "count": 1} for c in
                          ("BLANK_FIELD", "MISSING_FIELD", "MISSING_LOCALE")], result["finding_codes"])
        result, _, _ = self.oracle(self.project / "clean-only.json", 0)
        self.assertEqual([], result["finding_codes"])

    def test_all_finding_types_aggregate_and_order(self):
        data = copy.deepcopy(self.data)
        doc = {
            "schema_version": 1, "stores": {
                "google_play": {"required_locales": ["ko-KR", "en-US"], "listings": {"ko-KR": {
                    "app_name": "PRIVATE_COPY" + "x"*31 + "\n", "short_description": "\x00PRIVATE_COPY",
                    "full_description": ""}}},
                "app_store": {"required_locales": ["ko", "ja"], "release_type": "update", "listings": {
                    "ko": {"app_name": "A", "description": "PRIVATE_COPY", "keywords": "한"*34}}}},
            "name_pairs": [{"google_play": "ko-KR", "app_store": "ko"}],
        }
        p = self.project / "apps" / "planner" / "PRIVATE_PATH-extra.json"
        p.write_text(json.dumps(doc, ensure_ascii=True), encoding="ascii")
        data["drafts"].append({"id": "extra", "mode": "inline", "path": p.relative_to(self.project).as_posix()})
        result, raw, text = self.oracle(self.put(data), 1)
        self.assertEqual({"BLANK_FIELD", "CONTROL_CHARACTER", "MISSING_FIELD", "MISSING_LOCALE",
                          "NAME_MISMATCH", "OVER_LIMIT", "SINGLE_LINE_BREAK", "UNDER_LIMIT"},
                         {r["code"] for r in result["finding_codes"]})
        data["drafts"].reverse()
        _, again, again_text = self.oracle(self.put(data), 1)
        self.assertEqual((raw, text), (again, again_text))

    def test_max_eight_distinct_maps_may_share_references(self):
        directory = self.project / "shared"
        directory.mkdir()
        (directory / "shared.txt").write_bytes("공유 문구".encode())
        entries = []
        for i in range(8):
            config = {"file_schema_version": 1, "stores": {"google_play": {
                "required_locales": ["ko-KR"], "listings": {"ko-KR": {
                    "app_name": "shared.txt", "short_description": "shared.txt", "full_description": "shared.txt"}}}}}
            p = directory / f"draft-{i}.json"
            p.write_text(json.dumps(config), encoding="ascii")
            entries.append({"id": f"app-{i}", "mode": "files", "path": p.relative_to(self.project).as_posix()})
        result, _, _ = self.oracle(self.put({"batch_schema_version":1,"drafts":entries}),0)
        self.assertEqual((8,8,8,24),(result["summary"]["drafts"],result["summary"]["stores"],
                                     result["summary"]["listings"],result["summary"]["fields_measured"]))
        self.refuse(self.put({"batch_schema_version": 1, "drafts": entries +
                             [{"id":"ninth","mode":"files","path":"ninth.json"}]}))

    def test_schema_lexical_and_usage_refused_atomically(self):
        cases = []
        for version in (0, 2, True, "1", None):
            d=copy.deepcopy(self.data);d["batch_schema_version"]=version;cases.append(d)
        for entries in ([], {}, None, [None], [self.data["drafts"][0]]*9):
            cases.append({"batch_schema_version":1,"drafts":entries})
        for field, values in (
            ("id", ["", "PRIVATE_COPY", "9app", "a b", "a/b", "a"*49, "앱", None]),
            ("mode", ["auto","check","file","PRIVATE_COPY",None]),
            ("path", [None,"",".","../PRIVATE_PATH.json","/PRIVATE_PATH.json","a//b.json","a\\b.json",
                      "C:/PRIVATE_PATH.json","a/CON.json","a/a .json","a/a*.json","a/.json",
                      "a/a.txt","a/a.json.","a/"+"x"*129+".json","/".join(["a"]*16)+"/x.json",
                      "/".join(["a"*128]*4)+"/x.json"]),
        ):
            for value in values:
                d=copy.deepcopy(self.data);d["drafts"][1][field]=value;cases.append(d)
        d=copy.deepcopy(self.data);d["drafts"][1]["id"]=d["drafts"][0]["id"];cases.append(d)
        d=copy.deepcopy(self.data);d["drafts"][1]["path"]=d["drafts"][0]["path"];cases.append(d)
        d=copy.deepcopy(self.data);d["drafts"][1]["path"]=d["drafts"][0]["path"].upper();cases.append(d)
        d=copy.deepcopy(self.data);d["drafts"][0]["extra"]="PRIVATE_COPY";cases.append(d)
        d=copy.deepcopy(self.data);del d["drafts"][0]["mode"];cases.append(d)
        d=copy.deepcopy(self.data);d["extra"]="PRIVATE_COPY";cases.append(d)
        for i,data in enumerate(cases):
            with self.subTest(case=i): self.refuse(self.put(data), "--output=json")
        for raw in (b"\xef\xbb\xbf{}",b"\xff",b'{"batch_schema_version":1,"batch_schema_version":1,"drafts":[]}',
                    b'{"batch_schema_version":1.0,"drafts":[]}', b"["*4096):
            self.refuse(self.put(raw))
        for args in ([], [self.config,"extra"], [self.config,"--output=html"], [self.config,"--output=csv"],
                     [self.config,"--output=invalid"], [self.config,"--output=json","--output=text"],
                     [self.config,"--fail-on=after"], ["--"], ["-PRIVATE_PATH"]):
            self.assertEqual((2,b"",b"Invalid arguments. See --help.\n"),self.cli("check-batch",*args))
        self.assertEqual((0,b""),(self.cli("check-batch","--help")[0],self.cli("check-batch","--help")[2]))

    def test_complete_schema_and_physical_preflight_before_open(self):
        # Guard all explicit draft lstat and open calls in a real CLI process.
        # Phase 1: late invalid syntax refuses before probing any draft entry.
        # Phase 2: missing late physical leaf refuses before an earlier open.
        driver = """
import os,sys
from pathlib import Path
root=Path(sys.argv[1]);mode=sys.argv[2]
sys.argv=["storecopy_doctor",*sys.argv[3:]]
original=Path.lstat
def guard(self):
    if mode=="syntax" and root in self.parents:
        raise RuntimeError("unexpected draft path probe")
    return original(self)
Path.lstat=guard
def audit(event,args):
    if event in ("open","os.listdir","os.scandir"):
        value=args[0] if args else None
        if isinstance(value,(str,bytes,os.PathLike)):
            path=Path(os.fsdecode(value))
            if path.is_absolute() and (path==root or root in path.parents):
                raise RuntimeError("unexpected draft open or enumeration")
sys.addaudithook(audit)
from storecopy_doctor.cli import main
raise SystemExit(main())
"""
        guarded=[sys.executable,"-B","-c",driver,str(self.project/"apps")]
        syntax=copy.deepcopy(self.data)
        syntax["drafts"][0]["path"]="apps/../PRIVATE_PATH.json"
        result=self.refuse(self.put(syntax),launcher=guarded+["syntax"])
        self.assertIn(b"portable relative JSON path",result[2])
        physical=copy.deepcopy(self.data)
        physical["drafts"][0]["path"]="apps/puzzle/PRIVATE_PATH-missing.json"
        result=self.refuse(self.put(physical),launcher=guarded+["physical"])
        self.assertIn(b"draft puzzle: could not inspect explicit draft input",result[2])

        no_scan = """
import os,sys
from pathlib import Path
root=Path(sys.argv[1]);sys.argv=["storecopy_doctor",*sys.argv[2:]]
def audit(event,args):
    if event in ("os.listdir","os.scandir"):
        value=args[0] if args else None
        if isinstance(value,(str,bytes,os.PathLike)):
            path=Path(os.fsdecode(value))
            if path.is_absolute() and (path==root or root in path.parents):
                raise RuntimeError("unexpected directory discovery")
sys.addaudithook(audit)
from storecopy_doctor.cli import main
raise SystemExit(main())
"""
        normal=self.cli("check-batch",self.config,"--output=json")
        proof=self.cli("check-batch",self.config,"--output=json",
                       launcher=[sys.executable,"-B","-c",no_scan,str(self.project)])
        self.assertEqual(normal,proof)

    def test_late_invalid_json_wrong_mode_missing_text_and_self(self):
        early=self.project / "apps/planner/draft.json"
        prior=self.cli("check",early,"--output=json")
        self.assertEqual(0,prior[0])
        data=copy.deepcopy(self.data)
        p=self.project/"apps/puzzle/config.json"
        original=p.read_bytes()
        for raw in (b"{PRIVATE_COPY", b"\xef\xbb\xbf{}", b"\xff", b'{"x":1,"x":2}'):
            p.write_bytes(raw)
            result=self.refuse(self.config,"--output=json")
            self.assertIn(b"draft puzzle: invalid files input",result[2])
        p.write_bytes(original)
        data["drafts"][0]["mode"]="inline"
        self.assertIn(b"draft puzzle: invalid inline input",self.refuse(self.put(data))[2])
        (p.parent/"description.txt").unlink()
        self.assertIn(b"draft puzzle: invalid files input",self.refuse(self.config)[2])
        loop=self.project/"loop.json"
        loop.write_text(json.dumps({"batch_schema_version":1,
                                    "drafts":[{"id":"self","mode":"inline","path":"loop.json"}]}),encoding="ascii")
        self.assertIn(b"draft inputs must be distinct",self.refuse(loop)[2])
        # No new wrapper mode and no report can substitute for a draft input.
        self.assertEqual((2,b""),self.cli("check",self.config,"--output=json")[:2])
        runner=self.base/"runner";runner.mkdir()
        result=self.process([sys.executable,"-B",str(ROOT/"examples/ci/preflight.py"),"--mode=check-batch",
          f"--input={self.config}",f"--runner-temp={runner}","--name=batch","--output=json"])
        self.assertEqual((2,b"",b"Invalid preflight arguments. See --help.\n"),result)
        self.assertEqual([],list(runner.iterdir()))

    def test_bounded_config_and_draft_json(self):
        raw=self.config.read_bytes()
        self.config.write_bytes(raw+b" "*(4*1024*1024-len(raw)))
        self.assertEqual(1,self.cli("check-batch",self.config,"--output=json")[0])
        self.config.write_bytes(self.config.read_bytes()+b" ")
        self.refuse(self.config)
        self.config.write_bytes(raw)
        draft=self.project/"apps/planner/draft.json";base=draft.read_bytes()
        draft.write_bytes(base+b" "*(4*1024*1024-len(base)))
        self.assertEqual(1,self.cli("check-batch",self.config,"--output=json")[0])
        draft.write_bytes(draft.read_bytes()+b" ")
        self.assertIn(b"draft planner: draft JSON exceeds",self.refuse(self.config)[2])

    def test_links_nonregular_and_missing_ordinary_paths(self):
        p=self.project/"apps/planner/draft.json"
        original=p.read_bytes()
        p.unlink();self.refuse(self.config)
        p.mkdir();self.refuse(self.config);p.rmdir()
        outside=self.base/"PRIVATE_PATH-outside.json";outside.write_bytes(original)
        if hasattr(os,"mkfifo"):
            os.mkfifo(p);self.refuse(self.config);p.unlink()
        try:
            os.link(outside,p)
        except OSError:
            self.skipTest("hardlinks unsupported by fixture filesystem")
        self.refuse(self.config);p.unlink()
        try:
            p.symlink_to(outside)
        except OSError:
            self.skipTest("symlinks unavailable in this runner")
        self.refuse(self.config);p.unlink()
        p.symlink_to(self.base/"missing-target");self.refuse(self.config);p.unlink()
        p.write_bytes(original)
        folder=p.parent;shutil.rmtree(folder);folder.symlink_to(self.base,target_is_directory=True)
        self.refuse(self.config)

    def test_portable_archive_and_literal_batch_path(self):
        archive=self.base/"storecopy.pyz"
        self.assertEqual((0,b"",b""),self.process([sys.executable,"-B",str(ROOT/"scripts/build_zipapp.py"),
                                                  "--output",str(archive)],self.base))
        portable=[sys.executable,"-B",str(archive)]
        literal=self.project/"-batch.json";literal.write_bytes(self.config.read_bytes())
        for fmt in ("text","json"):
            self.assertEqual(self.cli("check-batch",literal,"--output",fmt),
                self.cli("check-batch","--output",fmt,"--","-batch.json",launcher=portable,cwd=self.project))
        self.assertEqual(self.refuse(self.project/"missing.json"),
                         self.refuse(self.project/"missing.json",launcher=portable))
