"""Actual required-field handoff contract, independent slot model and privacy."""

from collections import Counter
import copy
import hashlib
import json
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest


ROOT = Path(__file__).resolve().parents[1]
EXAMPLES = ROOT / "examples/handoff"
# Independent expected local required-slot table. Do not import the policy.
RULES = {
    "google_play": {"app_name": ("code_points",None,30), "full_description": ("code_points",None,4000),
                    "short_description": ("code_points",None,80)},
    "app_store": {"app_name": ("code_points",2,30), "description": ("code_points",None,4000),
                  "keywords": ("utf8_bytes",None,100)},
}
COUNTS = ("required_field_slots","present_nonblank_slots","listing_missing_slots",
          "field_absent_slots","blank_slots","tasks")
STATES = {"listing_missing":"listing_missing_slots","field_absent":"field_absent_slots","blank":"blank_slots"}


def snapshot(root):
    return {p.relative_to(root).as_posix(): (p.stat().st_mtime_ns,hashlib.sha256(p.read_bytes()).hexdigest())
            for p in root.rglob("*") if p.is_file()}


class HandoffContract(unittest.TestCase):
    calls = 0

    @classmethod
    def tearDownClass(cls):
        print(f"StoreCopy handoff contract: {cls.calls} actual CLI/wrapper/archive subprocesses.")

    def setUp(self):
        temp = tempfile.TemporaryDirectory(prefix="storecopy-handoff-private-")
        self.addCleanup(temp.cleanup)
        self.base = Path(temp.name).resolve()
        self.project = self.base / "project space"
        shutil.copytree(EXAMPLES,self.project)
        self.inline = self.project / "inline.json"
        self.files = self.project / "files.json"
        self.serial = 0

    def process(self,args,cwd=ROOT):
        type(self).calls += 1
        p=subprocess.run(args,cwd=cwd,capture_output=True,timeout=60)
        return p.returncode,p.stdout,p.stderr

    def cli(self,*args,launcher=None,cwd=ROOT):
        return self.process([*(launcher or [sys.executable,"-B","-m","storecopy_doctor"]),*map(str,args)],cwd)

    def put(self,data):
        self.serial+=1
        path=self.project/f"config-{self.serial}.json"
        path.write_bytes(data if isinstance(data,bytes) else json.dumps(data,ensure_ascii=True).encode("ascii"))
        return path

    def filemap(self,data):
        self.serial+=1
        folder=self.project/f"synthetic-{self.serial}"
        folder.mkdir()
        mapped=copy.deepcopy(data);mapped["file_schema_version"]=mapped.pop("schema_version")
        count=0
        for section in mapped["stores"].values():
            for listing in section["listings"].values():
                for field,value in listing.items():
                    count+=1;name=f"PRIVATE_PATH-{count}.txt"
                    (folder/name).write_bytes(value.encode("utf-8"));listing[field]=name
        p=folder/"files.json";p.write_text(json.dumps(mapped,ensure_ascii=True),encoding="ascii")
        return p

    def refuse(self,path,mode,*args,launcher=None):
        result=self.cli("plan-handoff",path,"--mode",mode,*args,launcher=launcher)
        self.assertEqual((2,b""),result[:2],result)
        self.assertTrue(result[2].endswith(b"\n"))
        for marker in (b"PRIVATE_COPY",b"PRIVATE_PATH",b"Traceback",str(self.project).encode()):
            self.assertNotIn(marker,result[2])
        return result

    def oracle(self,path,mode,expected_status):
        before=snapshot(self.project)
        # Reference the actual existing check, and independently derive
        # expected slots from explicit synthetic scope and local rule table.
        existing=self.cli("check" if mode=="inline" else "check-files",path,"--output=json")
        raw=self.cli("plan-handoff",path,"--mode",mode,"--output=json")
        text=self.cli("plan-handoff",path,f"--mode={mode}")
        self.assertEqual((expected_status,b""),(existing[0],existing[2]))
        self.assertEqual((expected_status,b""),(raw[0],raw[2]),raw)
        self.assertEqual((expected_status,b""),(text[0],text[2]),text)
        self.assertEqual(raw,self.cli("plan-handoff","--output","json",f"--mode={mode}","--",path))
        self.assertEqual(text,self.cli("plan-handoff",path,"--mode",mode,"--output=text"))

        model=json.loads(path.read_bytes())
        ref=json.loads(existing[1])
        actual_fields={(r["store"],r["locale"],r["field"]):r for r in ref["fields"]}
        rows=[];tasks=[];totals={k:0 for k in COUNTS}
        for store,cfg in sorted(model["stores"].items()):
            rules=dict(RULES[store])
            if store=="app_store" and cfg.get("release_type")=="update":
                rules["whats_new"]=("code_points",None,4000)
            declared=set(cfg["required_locales"]);supplied=cfg["listings"]
            for locale in sorted(declared|set(supplied)):
                has=locale in supplied
                counts={k:0 for k in COUNTS}
                for field,(unit,lo,hi) in sorted(rules.items()):
                    counts["required_field_slots"]+=1
                    if not has:
                        self.assertNotIn((store,locale,field),actual_fields)
                        state="listing_missing"
                    else:
                        row=actual_fields[(store,locale,field)]
                        self.assertTrue(row["required"])
                        self.assertEqual((unit,lo,hi),(row["budget_unit"],row["min"],row["max"]))
                        if field not in supplied[locale]:
                            self.assertFalse(row["present"]);state="field_absent"
                        else:
                            value=supplied[locale][field]
                            if mode=="files": value=(path.parent/value).read_bytes().decode("utf-8")
                            self.assertEqual(value.strip()=="",row["blank"])
                            if value.strip()=="":state="blank"
                            else:
                                counts["present_nonblank_slots"]+=1
                                continue
                    counts[STATES[state]]+=1;counts["tasks"]+=1
                    tasks.append({"store":store,"locale":locale,"field":field,"state":state,
                                  "budget_unit":unit,"min":lo,"max":hi})
                rows.append({"store":store,"locale":locale,"required_locale":locale in declared,
                             "listing_present":has,**counts})
                for k in COUNTS:totals[k]+=counts[k]
        codes=Counter(f["code"] for f in ref["findings"])
        expected={"schema_version":1,"report_type":"required_field_handoff","profile":ref["profile"],
                  "status":ref["status"],"store_acceptance_checked":False,
                  "summary":{"stores":ref["summary"]["stores"],"required_locales":ref["summary"]["required_locales"],
                             "supplied_listings":ref["summary"]["listings"],"locale_rows":len(rows),
                             "missing_required_listings":sum(not row["listing_present"] for row in rows),**totals,
                             "original_findings":ref["summary"]["findings"]},
                  "locale_coverage":rows,"tasks":tasks,
                  "original_finding_codes":[{"code":c,"count":codes[c]} for c in sorted(codes)]}
        self.assertEqual(expected,json.loads(raw[1]))
        self.assertEqual(len(tasks),totals["tasks"])
        self.assertEqual(totals["required_field_slots"],totals["present_nonblank_slots"]+totals["tasks"])
        self.assertEqual(totals["tasks"],sum(totals[k] for k in STATES.values()))
        self.assertIn(f"Original check status: {ref['status']} ({len(ref['findings'])} findings).".encode(),text[1])
        self.assertIn(f"Total required-field tasks: {len(tasks)}".encode(),text[1])
        for item in tasks:
            self.assertIn(f"  {item['store']} / {item['locale']} / {item['field']}: {item['state']};".encode(),text[1])
        for payload in (raw[1],text[1]):
            for marker in (b"PRIVATE_COPY",b"PRIVATE_PATH",str(self.project).encode(),b'"detail"',b'"path"',b'"copy"'):
                self.assertNotIn(marker,payload)
        self.assertEqual(before,snapshot(self.project))
        return expected,raw,text

    def test_documented_locale_expansion_and_filemap_exact(self):
        result,raw,text=self.oracle(self.inline,"inline",1)
        other,files_raw,files_text=self.oracle(self.files,"files",1)
        self.assertEqual((result,raw,text),(other,files_raw,files_text))
        self.assertEqual((17,5,7,4,1,12,9),tuple(result["summary"][k] for k in
                        (*COUNTS,"original_findings")))
        self.assertEqual({"BLANK_FIELD":1,"MISSING_FIELD":4,"MISSING_LOCALE":2,"NAME_MISMATCH":1,"OVER_LIMIT":1},
                         {r["code"]:r["count"] for r in result["original_finding_codes"]})
        self.assertEqual(5,len(result["locale_coverage"]))
        self.assertFalse(next(r for r in result["locale_coverage"] if r["locale"]=="ja-JP")["required_locale"])
        self.assertTrue(all(t["field"] not in ("subtitle","promotional_text") for t in result["tasks"]))

    def test_update_initial_and_omitted_release_type(self):
        doc={"schema_version":1,"stores":{"app_store":{"required_locales":["ko","en-US"],
                         "listings":{"ko":{"app_name":"기록","description":"Copy","keywords":"notes"}}}}}
        initial,raw,text=self.oracle(self.put(doc),"inline",1)
        self.assertEqual((6,3,3,1),(initial["summary"]["required_field_slots"],initial["summary"]["tasks"],
                                   initial["summary"]["listing_missing_slots"],initial["summary"]["original_findings"]))
        doc["stores"]["app_store"]["release_type"]="initial"
        _,explicit,explicit_text=self.oracle(self.put(doc),"inline",1)
        self.assertEqual((raw,text),(explicit,explicit_text))
        doc["stores"]["app_store"]["release_type"]="update"
        update,_,_=self.oracle(self.put(doc),"inline",1)
        self.assertEqual((8,5,4,2),(update["summary"]["required_field_slots"],update["summary"]["tasks"],
                                   update["summary"]["listing_missing_slots"],update["summary"]["original_findings"]))
        self.assertEqual({("ko","field_absent"),("en-US","listing_missing")},
            {(r["locale"],r["state"]) for r in update["tasks"] if r["field"]=="whats_new"})

    def test_no_tasks_can_still_have_findings_and_clean_case(self):
        doc={"schema_version":1,"stores":{
            "google_play":{"required_locales":["ko-KR"],"listings":{"ko-KR":{"app_name":"x"*31,
                "short_description":"PRIVATE_COPY","full_description":"Copy"}}},
            "app_store":{"required_locales":["ko"],"release_type":"initial","listings":{"ko":{
                "app_name":"Different","description":"Copy","keywords":"한"*34,"subtitle":"Optional\n"}}}},
            "name_pairs":[{"google_play":"ko-KR","app_store":"ko"}]}
        result,_,_=self.oracle(self.put(doc),"inline",1)
        self.assertEqual((6,6,0,4),(result["summary"]["required_field_slots"],
             result["summary"]["present_nonblank_slots"],result["summary"]["tasks"],result["summary"]["original_findings"]))
        self.assertEqual([],result["tasks"])
        doc["stores"]["google_play"]["listings"]["ko-KR"]["app_name"]="Local"
        apple=doc["stores"]["app_store"]["listings"]["ko"];apple["app_name"]="Local";apple["keywords"]="notes";del apple["subtitle"]
        result,_,_=self.oracle(self.filemap(doc),"files",0)
        self.assertEqual(0,result["summary"]["tasks"])
        self.assertEqual([],result["original_finding_codes"])

    def test_raw_blank_state_and_present_nonblank_hygiene(self):
        doc={"schema_version":1,"stores":{"google_play":{"required_locales":["en-US","ko-KR"],
          "listings":{"en-US":{"app_name":"\u00a0\u3000","short_description":"\r\n","full_description":"\t"},
                      "ko-KR":{"app_name":"\u200b","short_description":"\x00PRIVATE_COPY","full_description":""}}}}}
        a=self.oracle(self.put(doc),"inline",1)
        b=self.oracle(self.filemap(doc),"files",1)
        self.assertEqual(a,b)
        self.assertEqual((6,2,4),(a[0]["summary"]["required_field_slots"],
                                     a[0]["summary"]["present_nonblank_slots"],a[0]["summary"]["blank_slots"]))
        self.assertTrue(all(t["state"]=="blank" for t in a[0]["tasks"]))

    def test_max_declared_plus_additional_scope_and_order(self):
        labels=[f"en-{i:03d}" for i in range(64)]
        extra=[f"ja-{i:03d}" for i in range(64)]
        doc={"schema_version":1,"stores":{}}
        for store in ("google_play","app_store"):
            doc["stores"][store]={"required_locales":list(reversed(labels)),
                                  "listings":{k:{} for k in reversed(extra)}}
            if store=="app_store":doc["stores"][store]["release_type"]="update"
        report,raw,text=self.oracle(self.put(doc),"inline",1)
        self.assertEqual((256,128,896,896,448,448,576),tuple(report["summary"][k] for k in
                         ("locale_rows","missing_required_listings","required_field_slots","tasks",
                          "listing_missing_slots","field_absent_slots","original_findings")))
        doc["stores"]=dict(reversed(list(doc["stores"].items())))
        for section in doc["stores"].values():
            section["required_locales"].reverse()
            section["listings"]=dict(reversed(list(section["listings"].items())))
        _,again,again_text=self.oracle(self.put(doc),"inline",1)
        self.assertEqual((raw,text),(again,again_text))

    def test_wrong_modes_invalid_inputs_and_unsupported_options(self):
        self.refuse(self.inline,"files","--output=json")
        self.refuse(self.files,"inline","--output=json")
        for raw in (b"{PRIVATE_COPY",b"\xff",b"\xef\xbb\xbf{}",b'{"a":1,"a":2}',b"["*4096,
                    b" "*(4*1024*1024+1)):
            path=self.put(raw)
            self.refuse(path,"inline","--output=json");self.refuse(path,"files")
        for args in ([],[self.inline],[self.inline,"--mode=auto"],[self.inline,"--mode=inline","--mode=files"],
                     [self.inline,"--mode=inline","--output=csv"],[self.inline,"--mode=inline","--output=html"],
                     [self.inline,"--mode=inline","--output=text","--output=json"],
                     [self.inline,"--mode=inline","--fail-on=new-or-worsened"],[self.inline,self.files,"--mode=inline"],
                     ["--mode=inline","-PRIVATE_PATH"],["--mode=inline","--"]):
            self.assertEqual((2,b"",b"Invalid arguments. See --help.\n"),self.cli("plan-handoff",*args))
        runner=self.base/"runner";runner.mkdir()
        result=self.process([sys.executable,"-B",str(ROOT/"examples/ci/preflight.py"),"--mode=plan-handoff",
          f"--input={self.inline}",f"--runner-temp={runner}","--name=handoff","--output=json"])
        self.assertEqual((2,b"",b"Invalid preflight arguments. See --help.\n"),result)
        self.assertEqual([],list(runner.iterdir()))

    def test_late_file_error_no_partial_report_and_no_directory_discovery(self):
        driver="""
import os,sys
from pathlib import Path
root=Path(sys.argv[1]);sys.argv=["storecopy_doctor",*sys.argv[2:]]
def audit(event,args):
    if event in ("os.listdir","os.scandir"):
        v=args[0] if args else None
        if isinstance(v,(str,bytes,os.PathLike)):
            p=Path(os.fsdecode(v))
            if p.is_absolute() and (p==root or root in p.parents):
                raise RuntimeError("unexpected input directory discovery")
sys.addaudithook(audit)
from storecopy_doctor.cli import main
raise SystemExit(main())
"""
        actual=self.cli("plan-handoff",self.files,"--mode=files","--output=json")
        guarded=self.cli("plan-handoff",self.files,"--mode=files","--output=json",
                        launcher=[sys.executable,"-B","-c",driver,str(self.project)])
        self.assertEqual(actual,guarded)
        last=self.project/"text/field-3.txt";last.write_bytes(b"\xffPRIVATE_COPY")
        self.refuse(self.files,"files","--output=json")
        last.unlink();self.refuse(self.files,"files","--output=json")

    def test_portable_archive_and_literal_path(self):
        archive=self.base/"storecopy.pyz"
        self.assertEqual((0,b"",b""),self.process([sys.executable,"-B",str(ROOT/"scripts/build_zipapp.py"),
                                                   "--output",str(archive)],self.base))
        portable=[sys.executable,"-B",str(archive)]
        literal=self.project/"-handoff.json";literal.write_bytes(self.files.read_bytes())
        for fmt in ("json","text"):
            args=["plan-handoff","--mode=files",f"--output={fmt}","--","-handoff.json"]
            self.assertEqual(self.cli("plan-handoff",literal,"--mode=files",f"--output={fmt}"),
                             self.cli(*args,launcher=portable,cwd=self.project))
        self.assertEqual(self.refuse(self.inline,"files"), self.refuse(self.inline,"files",launcher=portable))
