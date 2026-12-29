"""Actual portfolio gate and metadata-only comparison contract."""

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
EXAMPLE = ROOT / "examples/batch_compare"
COUNTS = ("before_findings", "after_findings", "new_findings", "removed_findings",
          "retained_findings", "listing_rows", "listing_presence_changed", "field_rows",
          "field_measurement_changed")
GATE = ("after_findings", "new_findings", "worsened_retained_limits",
        "retained_limits_not_worsened", "changed_unscored_retained",
        "unchanged_unscored_retained", "triggering_findings")
GROUPS = ("new", "removed", "retained")


def snapshot(root):
    return {p.relative_to(root).as_posix(): (p.stat().st_mtime_ns, hashlib.sha256(p.read_bytes()).hexdigest())
            for p in root.rglob("*") if p.is_file() and not p.is_symlink()}


def code_rows(groups):
    return [{"code": code, "before": groups["removed"][code] + groups["retained"][code],
             "after": groups["new"][code] + groups["retained"][code],
             "new": groups["new"][code], "removed": groups["removed"][code],
             "retained": groups["retained"][code]}
            for code in sorted(set().union(*(g.keys() for g in groups.values())))]


class CompareBatchContract(unittest.TestCase):
    calls = 0

    @classmethod
    def tearDownClass(cls):
        print(f"StoreCopy compare-batch contract: {cls.calls} actual CLI/wrapper/archive subprocesses.")

    def setUp(self):
        tmp = tempfile.TemporaryDirectory(prefix="storecopy-compare-batch-private-")
        self.addCleanup(tmp.cleanup)
        self.base = Path(tmp.name).resolve()
        self.project = self.base / "project space"
        shutil.copytree(EXAMPLE, self.project)
        self.before = self.project / "before/portfolio.json"
        self.after = self.project / "after/portfolio.json"
        self.oracle_root = self.base / "oracle"
        self.oracle_root.mkdir()
        self.serial = 0

    def process(self, args, cwd=ROOT):
        type(self).calls += 1
        p = subprocess.run(args, cwd=cwd, capture_output=True, timeout=60)
        return p.returncode, p.stdout, p.stderr

    def cli(self, *args, launcher=None, cwd=ROOT):
        return self.process([*(launcher or [sys.executable, "-B", "-m", "storecopy_doctor"]),
                             *map(str, args)], cwd=cwd)

    def put(self, folder, data):
        self.serial += 1
        path = folder / f"oracle-config-{self.serial}.json"
        path.write_bytes(data if isinstance(data, bytes) else json.dumps(data, ensure_ascii=True).encode("ascii"))
        return path

    def refuse(self, left, right, *args, launcher=None):
        actual = self.cli("compare-batch", left, right, *args, launcher=launcher)
        self.assertEqual((2, b""), actual[:2], actual)
        self.assertTrue(actual[2].endswith(b"\n"))
        for token in (b"PRIVATE_PATH", b"PRIVATE_COPY", b"Traceback", str(self.base).encode()):
            self.assertNotIn(token, actual[2])
        return actual

    def inline(self, root, entry):
        # Test-only explicit read of synthetic content to obtain a reference
        # via the existing single-draft compare CLI, including mixed modes.
        path = root / entry["path"]
        data = json.loads(path.read_bytes())
        if entry["mode"] == "files":
            data["schema_version"] = data.pop("file_schema_version")
            for section in data["stores"].values():
                for listing in section["listings"].values():
                    for field, relative in listing.items():
                        listing[field] = (path.parent / relative).read_bytes().decode("utf-8")
        return self.put(self.oracle_root, data)

    def oracle(self, before, after, basis, expected_exit):
        before_snapshot = snapshot(self.project)
        actual = self.cli("compare-batch", before, after, "--output=json", f"--fail-on={basis}")
        text = self.cli("compare-batch", before, after, f"--fail-on={basis}")
        self.assertEqual((expected_exit, b""), (actual[0], actual[2]), actual)
        self.assertEqual((expected_exit, b""), (text[0], text[2]), text)
        if basis == "after":
            self.assertEqual(actual, self.cli("compare-batch", before, after, "--output=json"))
            self.assertEqual(text, self.cli("compare-batch", before, after))
        self.assertEqual(actual, self.cli("compare-batch", "--output", "json", "--fail-on", basis,
                                         "--", before, after))
        old = sorted(json.loads(before.read_bytes())["drafts"], key=lambda r: r["id"])
        new = sorted(json.loads(after.read_bytes())["drafts"], key=lambda r: r["id"])
        all_rows = []
        all_groups = {group: Counter() for group in GROUPS}
        totals = {k: 0 for k in COUNTS}
        gate_keys = GATE if basis == "new-or-worsened" else ("after_findings", "triggering_findings")
        gate_totals = {k: 0 for k in gate_keys}
        triggers = 0
        for a, b in zip(old, new):
            self.assertEqual(a["id"], b["id"])
            reference = self.cli("compare", self.inline(before.parent,a), self.inline(after.parent,b),
                                 "--output=json", f"--fail-on={basis}")
            self.assertIn(reference[0], (0,1), reference)
            self.assertEqual(b"",reference[2])
            report = json.loads(reference[1])
            per_group = {group:Counter(f["code"] for f in report["findings"][group]) for group in GROUPS}
            summary = report["summary"]
            if basis == "after":
                g = {"basis":"after","exit_code":reference[0],"after_findings":summary["after_findings"],
                     "triggering_findings":summary["after_findings"]}
            else:
                g = {"basis":"new-or-worsened","exit_code":reference[0],
                     **{k:report["gate"][k] for k in gate_keys}}
            all_rows.append({"id":a["id"],"before_mode":a["mode"],"after_mode":b["mode"],
                             "status":report["status"],"summary":summary,
                             "finding_codes":code_rows(per_group),"gate":g})
            for k in COUNTS:totals[k]+=summary[k]
            for k in gate_keys:gate_totals[k]+=g[k]
            for group in GROUPS:all_groups[group].update(per_group[group])
            triggers+=reference[0]
            self.assertIn(f"  {a['id']} ({a['mode']} -> {b['mode']}): after {report['status']}.".encode(),text[1])
        clean = sum(r["status"]=="clean" for r in all_rows)
        result={"schema_version":1,"report_type":"batch_comparison","profile":report["profile"],
                "status":"findings" if totals["after_findings"] else "clean",
                "store_acceptance_checked":False,"cross_draft_content_compared":False,
                "summary":{"drafts":len(all_rows),"after_clean_drafts":clean,
                           "after_finding_drafts":len(all_rows)-clean,**totals},
                "drafts":all_rows,"finding_codes":code_rows(all_groups),
                "gate":{"basis":basis,"exit_code":int(triggers>0),"triggering_drafts":triggers,**gate_totals}}
        self.assertEqual(result,json.loads(actual[1]))
        self.assertIn(f"After status: {result['status']}".encode(),text[1])
        self.assertIn(f"Gate exit {expected_exit}".encode(),text[1])
        for payload in (actual[1],text[1]):
            for marker in (b"PRIVATE_COPY",b"PRIVATE_PATH",str(self.project).encode(),
                           b'"locale"',b'"detail"',b'"path"',b'"field"',b'"worsened_limits"'):
                self.assertNotIn(marker,payload)
            for entry in old+new:self.assertNotIn(entry["path"].encode(),payload)
        self.assertEqual(before_snapshot,snapshot(self.project))
        return result,actual,text

    def test_documented_compensating_changes_and_mixed_mode(self):
        for basis in ("after","new-or-worsened"):
            report,_,_=self.oracle(self.before,self.after,basis,1)
            self.assertEqual((2,2,2,2,0),tuple(report["summary"][k] for k in COUNTS[:5]))
            self.assertEqual(1,report["gate"]["triggering_drafts"])
            self.assertEqual([0,1],[r["gate"]["exit_code"] for r in report["drafts"]])
            self.assertEqual(("inline","files"),(report["drafts"][1]["before_mode"],
                                                report["drafts"][1]["after_mode"]))
        self.oracle(self.after,self.before,"new-or-worsened",1)

    def test_same_after_debt_gate_zero_and_clean_zero(self):
        result,_,_=self.oracle(self.after,self.after,"new-or-worsened",0)
        self.assertEqual(("findings",2,0),(result["status"],result["summary"]["after_findings"],
                                            result["gate"]["triggering_findings"]))
        self.assertEqual(1,result["gate"]["retained_limits_not_worsened"])
        self.assertEqual(1,result["gate"]["unchanged_unscored_retained"])
        self.oracle(self.after,self.after,"after",1)
        data=json.loads(self.after.read_bytes());data["drafts"]=[e for e in data["drafts"] if e["id"]=="planner"]
        clean=self.put(self.after.parent,data)
        self.oracle(clean,clean,"new-or-worsened",0)
        self.oracle(clean,clean,"after",0)

    def test_retained_worsening_not_offset_by_other_app_improvement(self):
        entries=[]
        # Keep exact same identities, but widen one UTF-8 keyword debt while
        # improving another code-point debt; both remain above local limits.
        for side,play,apple in (("before",34,102),("after",31,103)):
            folder=self.project/side/"apps"
            google={"schema_version":1,"stores":{"google_play":{"required_locales":["ko-KR"],
                "listings":{"ko-KR":{"app_name":"x"*play,"short_description":"Brief"}}}}}
            # Missing full description is retained unscored. Apple keywords:
            # same 34 Korean scalars before, one ASCII byte added after.
            ios={"schema_version":1,"stores":{"app_store":{"required_locales":["ko"],"release_type":"initial",
                "listings":{"ko":{"app_name":"좋아요","description":"Copy",
                                 "keywords":"한"*34+("a" if apple==103 else "")}}}}}
            p=folder/"planner/draft.json";p.write_text(json.dumps(google),encoding="ascii")
            q=folder/"puzzle/ios.json";q.write_text(json.dumps(ios),encoding="ascii")
            entries.append(self.put(self.project/side,{"batch_schema_version":1,"drafts":[
                {"id":"planner","mode":"inline","path":"apps/planner/draft.json"},
                {"id":"puzzle","mode":"inline","path":"apps/puzzle/ios.json"}]}))
        result,_,_=self.oracle(*entries,"new-or-worsened",1)
        self.assertEqual((3,3,0,0,3),tuple(result["summary"][k] for k in COUNTS[:5]))
        self.assertEqual((1,1,1,1),tuple(result["gate"][k] for k in
                         ("triggering_findings","worsened_retained_limits","retained_limits_not_worsened",
                          "unchanged_unscored_retained")))
        self.assertEqual([0,1],[r["gate"]["exit_code"] for r in result["drafts"]])

    def test_order_and_missing_required_locale_restore_with_same_scope(self):
        old=json.loads(self.before.read_bytes());new=json.loads(self.after.read_bytes())
        for root,data in ((self.before.parent,old),(self.after.parent,new)):
            p=root/"apps/planner/draft.json";m=json.loads(p.read_bytes())
            sec=m["stores"]["google_play"];sec["required_locales"].append("en-US")
            if root==self.after.parent:
                sec["listings"]["en-US"]={"app_name":"App","short_description":"Brief","full_description":"Copy"}
            p.write_text(json.dumps(m),encoding="ascii")
        a,b=self.put(self.before.parent,old),self.put(self.after.parent,new)
        result,raw,text=self.oracle(a,b,"new-or-worsened",1)
        self.assertEqual(1,result["summary"]["listing_presence_changed"])
        old["drafts"].reverse();new["drafts"].reverse()
        _,again,again_text=self.oracle(self.put(self.before.parent,old),self.put(self.after.parent,new),
                                       "new-or-worsened",1)
        self.assertEqual((raw,text),(again,again_text))

    def test_max_eight_and_same_physical_across_sides(self):
        directory=self.project/"shared";directory.mkdir()
        entries=[]
        for i in range(8):
            p=directory/f"draft-{i}.json";p.write_text(json.dumps({"schema_version":1,"stores":{
                "google_play":{"required_locales":["ko-KR"],"listings":{"ko-KR":{
                    "app_name":"x"*31,"short_description":"Brief","full_description":"Copy"}}}}}),encoding="ascii")
            entries.append({"id":f"app-{i}","mode":"inline","path":p.name})
        before=self.put(directory,{"batch_schema_version":1,"drafts":entries})
        after=self.put(directory,{"batch_schema_version":1,"drafts":list(reversed(entries))})
        # oracle snapshots project, and test-only oracle files remain outside.
        result,_,_=self.oracle(before,after,"new-or-worsened",0)
        self.assertEqual((8,8,8),(result["summary"]["drafts"],result["summary"]["after_findings"],
                                   result["summary"]["retained_findings"]))
        self.refuse(before,self.put(directory,{"batch_schema_version":1,"drafts":entries+
                                        [{"id":"extra","mode":"inline","path":"extra.json"}]}))

    def test_scope_mismatches_late_invalid_and_id_set(self):
        before=json.loads(self.before.read_bytes());after=json.loads(self.after.read_bytes())
        mismatch=copy.deepcopy(after);mismatch["drafts"][0]["id"]="new-app"
        self.assertIn(b"same draft ID set",self.refuse(self.before,self.put(self.after.parent,mismatch))[2])
        mismatch=copy.deepcopy(after);mismatch["drafts"].pop()
        self.assertIn(b"same draft ID set",self.refuse(self.before,self.put(self.after.parent,mismatch))[2])
        # The earlier planner pair is valid; mismatch late in puzzle only.
        p=self.after.parent/"apps/puzzle/config.json";original=json.loads(p.read_bytes())
        variants=[]
        d=copy.deepcopy(original);d["stores"]["app_store"]["release_type"]="update";variants.append((d,b"release types differ"))
        d=copy.deepcopy(original);d["stores"]["app_store"]["required_locales"].append("en-US");variants.append((d,b"required locale sets differ"))
        d=copy.deepcopy(original);d["stores"]["app_store"]["listings"]["ja"]={};variants.append((d,b"additional locale sets differ"))
        d={"file_schema_version":1,"stores":{"google_play":{"required_locales":["ko"],"listings":{}}}}
        variants.append((d,b"configured stores differ"))
        for data,reason in variants:
            p.write_text(json.dumps(data),encoding="ascii")
            result=self.refuse(self.before,self.after,"--output=json")
            self.assertIn(b"draft puzzle",result[2]);self.assertIn(reason,result[2])
        p.write_text(json.dumps(original),encoding="ascii")
        (p.parent/"description.txt").unlink()
        self.assertIn(b"draft puzzle: invalid after files input",self.refuse(self.before,self.after)[2])
        q=self.before.parent/"apps/puzzle/draft.json";q.write_bytes(b"{PRIVATE_COPY")
        self.assertIn(b"draft puzzle: invalid before inline input",self.refuse(self.before,self.after)[2])

    def test_name_pair_scope_change_refused(self):
        data={"schema_version":1,"stores":{"google_play":{"required_locales":["ko-KR"],"listings":{}},
              "app_store":{"required_locales":["ko"],"listings":{}}}}
        entries=[]
        for side in ("before","after"):
            directory=self.project/side
            m=copy.deepcopy(data)
            if side=="after":m["name_pairs"]=[{"google_play":"ko-KR","app_store":"ko"}]
            p=self.put(directory,m)
            entries.append(self.put(directory,{"batch_schema_version":1,"drafts":[
                {"id":"paired","mode":"inline","path":p.name}]}))
        result=self.refuse(*entries)
        self.assertIn(b"explicit name-pair sets differ",result[2])

    def test_both_sides_preflight_before_child_reads_and_no_discovery(self):
        driver="""
import os,sys
from pathlib import Path
root=Path(sys.argv[1]);phase=sys.argv[2]
sys.argv=["storecopy_doctor",*sys.argv[3:]]
original=Path.lstat
def guard(self):
    if phase=="syntax" and root in self.parents and "apps" in self.parts:
        raise RuntimeError("unexpected path probe")
    return original(self)
Path.lstat=guard
def audit(event,args):
    if event in ("open","os.listdir","os.scandir"):
        value=args[0] if args else None
        if isinstance(value,(str,bytes,os.PathLike)):
            path=Path(os.fsdecode(value))
            if path.is_absolute() and root in path.parents and "apps" in path.parts:
                if phase!="success" or event!="open":
                    raise RuntimeError("unexpected child input open or discovery")
sys.addaudithook(audit)
from storecopy_doctor.cli import main
raise SystemExit(main())
"""
        guarded=[sys.executable,"-B","-c",driver,str(self.project)]
        d=json.loads(self.after.read_bytes());d["drafts"][0]["path"]="../PRIVATE_PATH.json"
        result=self.refuse(self.before,self.put(self.after.parent,d),launcher=guarded+["syntax"])
        self.assertIn(b"after batch: draft puzzle: path must be a portable relative JSON path",result[2])
        d=json.loads(self.after.read_bytes());d["drafts"][0]["path"]="apps/puzzle/PRIVATE_PATH-missing.json"
        result=self.refuse(self.before,self.put(self.after.parent,d),launcher=guarded+["physical"])
        self.assertIn(b"after batch: draft puzzle: could not inspect explicit draft input",result[2])
        normal=self.cli("compare-batch",self.before,self.after,"--output=json")
        self.assertEqual(normal,self.cli("compare-batch",self.before,self.after,"--output=json",
                                        launcher=guarded+["success"]))

    def test_invalid_config_paths_mixed_gate_args_and_wrapper_refusal(self):
        self.refuse(self.before,self.put(self.after.parent,b"\xef\xbb\xbf{}"))
        self.refuse(self.put(self.before.parent,b"{PRIVATE_COPY"),self.after)
        d=json.loads(self.after.read_bytes())
        d["drafts"][0]["path"]="apps/puzzle/PRIVATE_PATH.txt"
        self.refuse(self.before,self.put(self.after.parent,d))
        d=json.loads(self.after.read_bytes());d["drafts"][0]["path"]=d["drafts"][1]["path"].upper()
        self.refuse(self.before,self.put(self.after.parent,d))
        for args in ([],[self.before],[self.before,self.after,"extra"],[self.before,self.after,"--output=csv"],
                     [self.before,self.after,"--output=html"],[self.before,self.after,"--fail-on=new"],
                     [self.before,self.after,"--fail-on=after","--fail-on=new-or-worsened"],
                     [self.before,self.after,"--output=text","--output=json"],["--"],
                     ["-PRIVATE_PATH",self.after]):
            self.assertEqual((2,b"",b"Invalid arguments. See --help.\n"),self.cli("compare-batch",*args))
        runner=self.base/"runner";runner.mkdir()
        result=self.process([sys.executable,"-B",str(ROOT/"examples/ci/preflight.py"),"--mode=compare-batch",
          f"--before={self.before}",f"--after={self.after}",f"--runner-temp={runner}","--name=batch","--output=json"])
        self.assertEqual((2,b"",b"Invalid preflight arguments. See --help.\n"),result)
        self.assertEqual([],list(runner.iterdir()))

    def test_zipapp_and_literal_paths(self):
        archive=self.base/"storecopy.pyz"
        self.assertEqual((0,b"",b""),self.process([sys.executable,"-B",str(ROOT/"scripts/build_zipapp.py"),
                                                   "--output",str(archive)],self.base))
        portable=[sys.executable,"-B",str(archive)]
        old=self.before.parent/"-before.json";old.write_bytes(self.before.read_bytes())
        new=self.after.parent/"-after.json";new.write_bytes(self.after.read_bytes())
        for basis in ("after","new-or-worsened"):
            for fmt in ("text","json"):
                args=["compare-batch",f"--fail-on={basis}",f"--output={fmt}","--",old,new]
                self.assertEqual(self.cli(*args),self.cli(*args,launcher=portable,cwd=self.base))
        self.assertEqual(self.refuse(old,self.base/"missing.json"),
                         self.refuse(old,self.base/"missing.json",launcher=portable))
