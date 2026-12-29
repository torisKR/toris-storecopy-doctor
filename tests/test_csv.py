"""Actual metadata-only CSV contract, spreadsheet-safe cells and wrapper parity."""

import copy
import csv
import hashlib
import io
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile
import unittest


ROOT = Path(__file__).resolve().parents[1]
HEADER = (
    "record_type", "csv_schema_version", "report_schema_version", "profile", "status",
    "store_acceptance_checked", "store", "locale", "field", "peer_store", "peer_locale",
    "field_state", "required", "present", "blank", "code_points", "utf16_units",
    "utf8_bytes", "budget_unit", "min", "max", "finding_code",
    "stores", "required_locales", "listings", "fields_measured", "name_pairs", "findings",
)
FIELD_COLUMNS = ("required", "present", "blank", "code_points", "utf16_units",
                 "utf8_bytes", "budget_unit", "min", "max")
SUMMARY_COLUMNS = ("stores", "required_locales", "listings", "fields_measured", "name_pairs", "findings")
SAFE = re.compile(r"(?:[A-Za-z][A-Za-z0-9_.-]*|[0-9]+)?")


def scalar(value):
    if value is None:
        return ""
    if type(value) is bool:
        return "true" if value else "false"
    return str(value)


def state(row):
    return "absent" if not row["present"] else "blank" if row["blank"] else "present"


def snapshot(root):
    return {p.relative_to(root).as_posix(): (p.stat().st_mtime_ns, hashlib.sha256(p.read_bytes()).hexdigest())
            for p in root.rglob("*") if p.is_file()}


class CSVContract(unittest.TestCase):
    calls = 0

    @classmethod
    def tearDownClass(cls):
        print(f"StoreCopy CSV contract: {cls.calls} actual CLI/wrapper/zipapp subprocesses.")

    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory(prefix="storecopy-csv-private-")
        self.addCleanup(self.tmp.cleanup)
        self.base=Path(self.tmp.name)
        self.caller=self.base/"caller"
        self.runner=self.base/"runner"
        self.caller.mkdir()
        self.runner.mkdir()
        self.index=0

    def process(self,args,cwd=None):
        type(self).calls+=1
        p=subprocess.run(args,cwd=cwd or ROOT,capture_output=True,timeout=30)
        return p.returncode,p.stdout,p.stderr

    def cli(self,*args):
        return self.process([sys.executable,"-B","-m","storecopy_doctor",*map(str,args)])

    def write(self,data):
        self.index+=1
        path=self.caller/f"PRIVATE_PATH_{self.index}.json"
        path.write_bytes(data if isinstance(data,bytes) else json.dumps(data,ensure_ascii=True).encode("ascii"))
        return path

    def filemap(self,data):
        self.index+=1
        directory=self.caller/f"PRIVATE_PATH_map_{self.index}"
        directory.mkdir()
        config=copy.deepcopy(data)
        config["file_schema_version"]=config.pop("schema_version")
        counter=0
        for section in config["stores"].values():
            for listing in section["listings"].values():
                for field,value in listing.items():
                    filename=f"PRIVATE_PATH_{counter}.txt"
                    counter+=1
                    (directory/filename).write_bytes(value.encode("utf-8"))
                    listing[field]=filename
        path=directory/"config.json"
        path.write_text(json.dumps(config,ensure_ascii=True),encoding="utf-8")
        return path

    def validate(self,payload,report):
        self.assertTrue(payload.endswith(b"\n"))
        self.assertNotIn(b"\r",payload)
        self.assertFalse(payload.startswith(b"\xef\xbb\xbf"))
        text=payload.decode("ascii")
        reader=csv.DictReader(io.StringIO(text,newline=""))
        self.assertEqual(HEADER,tuple(reader.fieldnames))
        rows=list(reader)
        self.assertEqual(1+len(report["fields"])+len(report["findings"]),len(rows))
        self.assertEqual(["summary"]+["field"]*len(report["fields"])+["finding"]*len(report["findings"]),
                         [row["record_type"] for row in rows])
        for row in rows:
            self.assertEqual(set(HEADER),set(row))
            self.assertTrue(all(type(value) is str and SAFE.fullmatch(value) is not None
                                for value in row.values()))
            self.assertEqual(("1",str(report["schema_version"]),report["profile"],report["status"],"false"),
                             tuple(row[k] for k in ("csv_schema_version","report_schema_version","profile","status",
                                                    "store_acceptance_checked")))
        summary=rows[0]
        self.assertEqual({k:str(report["summary"][k]) for k in SUMMARY_COLUMNS},
                         {k:summary[k] for k in SUMMARY_COLUMNS})
        self.assertTrue(all(summary[k]=="" for k in HEADER[6:22]))
        by_location={}
        for actual,expected in zip(rows[1:1+len(report["fields"])],report["fields"]):
            key=tuple(expected[k] for k in ("store","locale","field"))
            self.assertEqual(key,tuple(actual[k] for k in ("store","locale","field")))
            self.assertEqual(state(expected),actual["field_state"])
            self.assertEqual({k:scalar(expected[k]) for k in FIELD_COLUMNS},
                             {k:actual[k] for k in FIELD_COLUMNS})
            self.assertTrue(all(actual[k]=="" for k in ("peer_store","peer_locale","finding_code",*SUMMARY_COLUMNS)))
            by_location[key]=expected
        for actual,expected in zip(rows[1+len(report["fields"]):],report["findings"]):
            for k in ("store","locale","field","peer_store","peer_locale"):
                self.assertEqual(scalar(expected[k]),actual[k])
            self.assertEqual(expected["code"],actual["finding_code"])
            self.assertTrue(all(actual[k]=="" for k in SUMMARY_COLUMNS))
            if expected["field"] is None:
                self.assertEqual("MISSING_LOCALE",expected["code"])
                self.assertEqual("listing_missing",actual["field_state"])
                self.assertTrue(all(actual[k]=="" for k in FIELD_COLUMNS))
            else:
                field=by_location[tuple(expected[k] for k in ("store","locale","field"))]
                self.assertEqual(state(field),actual["field_state"])
                self.assertEqual({k:scalar(field[k]) for k in FIELD_COLUMNS},
                                 {k:actual[k] for k in FIELD_COLUMNS})
        return rows

    def actual(self,command,path,expected):
        before=snapshot(self.caller)
        reference=self.cli(command,path,"--output=json")
        actual=self.cli(command,path,"--output","csv")
        self.assertEqual((expected,b""),(reference[0],reference[2]))
        self.assertEqual((expected,b""),(actual[0],actual[2]))
        self.assertEqual(actual,self.cli(command,"--output=csv","--",path))
        self.assertNotIn(b"PRIVATE_COPY",actual[1])
        self.assertNotIn(b"PRIVATE_PATH",actual[1])
        self.assertNotIn(str(path).encode("utf-8"),actual[1])
        report=json.loads(reference[1])
        rows=self.validate(actual[1],report)
        self.assertEqual(before,snapshot(self.caller))
        return rows,actual[1],report

    def test_examples_checked_in_inline_and_file_maps(self):
        before=snapshot(ROOT/"examples")
        for command,path,status,fields,findings in (
            ("check",ROOT/"examples/clean.json",0,18,0),
            ("check",ROOT/"examples/findings.json",1,15,10),
            ("check-files",ROOT/"examples/files/config.json",0,18,0),
            ("check-files",ROOT/"examples/files/before.json",1,15,4),
        ):
            rows,_,report=self.actual(command,path,status)
            self.assertEqual((fields,findings),(len(report["fields"]),len(report["findings"])))
            self.assertEqual(1+fields+findings,len(rows))
        self.assertEqual(before,snapshot(ROOT/"examples"))

    def test_raw_formula_like_copy_absent_blank_and_multiple_peer_findings(self):
        data={"schema_version":1,"stores":{
            "google_play":{"required_locales":["en-001","ko-KR","may"],"listings":{
                "en-001":{"app_name":"PRIVATE_COPY"+("x"*31)+"\n","short_description":"=SUM(1,2)",
                          "full_description":"@PRIVATE_COPY\t,\r\n"},
                "may":{"app_name":"+PRIVATE_COPY","short_description":"", "full_description":"-PRIVATE_COPY"},
            }},
            "app_store":{"required_locales":["ko","zh-Hans-CN"],"listings":{
                "ko":{"app_name":"Different","description":"\tPRIVATE_COPY","keywords":"가"*34},
                "zh-Hans-CN":{"app_name":"Another","description":"Copy","keywords":"notes"},
            }}}, "name_pairs":[{"google_play":"en-001","app_store":"ko"},
                              {"google_play":"en-001","app_store":"zh-Hans-CN"}]}
        inline=self.write(data);config=self.filemap(data)
        rows,payload,report=self.actual("check",inline,1)
        mapped=self.actual("check-files",config,1)
        self.assertEqual(payload,mapped[1])
        self.assertNotIn(b"=SUM",payload)
        self.assertNotIn(b"@PRIVATE_COPY",payload)
        issues=[r for r in rows if r["record_type"]=="finding"]
        self.assertEqual({"ko","zh-Hans-CN"},{r["peer_locale"] for r in issues if r["finding_code"]=="NAME_MISMATCH"})
        missing=next(r for r in issues if r["finding_code"]=="MISSING_LOCALE")
        self.assertEqual(("ko-KR","listing_missing",""),(missing["locale"],missing["field_state"],missing["field"]))
        self.assertEqual("",missing["code_points"])
        fields={(r["store"],r["locale"],r["field"]):r for r in rows if r["record_type"]=="field"}
        blank=fields[("google_play","may","short_description")]
        self.assertEqual(("blank","true","0"),(blank["field_state"],blank["blank"],blank["code_points"]))
        absent=fields[("app_store","ko","subtitle")]
        self.assertEqual(("absent","false","",""),(absent["field_state"],absent["present"],absent["blank"],absent["code_points"]))
        self.assertTrue(any(r["finding_code"]=="OVER_LIMIT" and r["budget_unit"]=="utf8_bytes"
                            and r["utf8_bytes"]=="102" for r in issues))
        self.assertEqual(len(report["findings"]),len(issues))

    def test_no_supplied_listing_still_produces_summary_and_missing_rows(self):
        data={"schema_version":1,"stores":{"google_play":{
            "required_locales":["ko-KR","en-US"],"listings":{}}}}
        rows,_,_=self.actual("check",self.write(data),1)
        self.assertEqual(["summary","finding","finding"],[r["record_type"] for r in rows])
        self.assertEqual(["en-US","ko-KR"],[r["locale"] for r in rows[1:]])
        self.assertTrue(all(r["field_state"]=="listing_missing" for r in rows[1:]))

    def test_fail_closed_on_unexpected_internal_values_not_quote_or_transform(self):
        from storecopy_doctor.cli import render_csv
        _,_,report=self.actual("check",ROOT/"examples/findings.json",1)
        for value in ("=CMD","+X","-X","@X","\tX","\nX","\rX"," X","Ｘ","private copy",""):
            changed=copy.deepcopy(report);changed["fields"][0]["locale"]=value
            with self.assertRaises(ValueError):
                render_csv(changed)
        changed=copy.deepcopy(report);changed["fields"][0]["code_points"]=-1
        with self.assertRaises(ValueError):
            render_csv(changed)
        changed=copy.deepcopy(report);changed["findings"][0]["detail"]="=PRIVATE_COPY raw diagnostic"
        self.assertEqual(render_csv(report),render_csv(changed))
        # Unexpected whole-listing identity is not mapped ambiguously.
        changed=copy.deepcopy(report);changed["findings"][0]["field"]=None
        with self.assertRaises(ValueError):
            render_csv(changed)

    def test_invalid_input_and_comparison_csv_refused_atomically(self):
        malformed=self.write(b"{PRIVATE_COPY")
        invalid_locale=self.write({"schema_version":1,"stores":{"google_play":{
            "required_locales":["=PRIVATE_COPY"],"listings":{}}}})
        for command,path in (("check",malformed),("check",invalid_locale),("check-files",malformed),
                             ("check-files",ROOT/"examples/clean.json")):
            old=self.cli(command,path,"--output=json")
            csv_result=self.cli(command,path,"--output=csv")
            self.assertEqual(old,csv_result)
            self.assertEqual((2,b""),csv_result[:2])
            self.assertNotIn(b"PRIVATE_COPY",csv_result[2])
        a=ROOT/"examples/gate/before.json";b=ROOT/"examples/gate/improved.json"
        for args in (("compare",a,b,"--output=csv"),("compare-files",ROOT/"examples/files/before.json",
                     ROOT/"examples/files/config.json","--output=csv","--fail-on=new-or-worsened"),
                     ("check",a,"--output=csv","--output=json")):
            self.assertEqual((2,b"",b"Invalid arguments. See --help.\n"),self.cli(*args))

    def test_wrapper_csv_exact_reports_invalid_atomic_and_comparison_refusal(self):
        wrapper=ROOT/"examples/ci/preflight.py"
        for i,(mode,path,status) in enumerate((("inline",ROOT/"examples/clean.json",0),
                                              ("inline",ROOT/"examples/findings.json",1),
                                              ("files",ROOT/"examples/files/before.json",1),
                                              ("inline",self.write(b"{PRIVATE_COPY"),2))):
            name=f"case-{i}"
            reference=self.cli("check" if mode=="inline" else "check-files",path,"--output=csv")
            args=[sys.executable,"-B",str(wrapper),f"--mode={mode}",f"--input={path}",
                  f"--runner-temp={self.runner}",f"--name={name}","--output=csv"]
            actual=self.process(args,cwd=self.caller)
            self.assertEqual((status,b"",reference[2]),actual)
            if status in (0,1):
                target=self.runner/name/"report.csv"
                self.assertEqual(reference[1],target.read_bytes())
                self.assertEqual(["report.csv"],[p.name for p in target.parent.iterdir()])
            else:
                self.assertFalse((self.runner/name).exists())
        before=snapshot(self.runner)
        stale=[sys.executable,"-B",str(wrapper),"--mode=inline",f"--input={ROOT/'examples/findings.json'}",
               f"--runner-temp={self.runner}","--name=case-0","--output=csv"]
        result=self.process(stale,cwd=self.caller)
        self.assertEqual((2,b""),result[:2])
        self.assertEqual(before,snapshot(self.runner))
        comparison=[sys.executable,"-B",str(wrapper),"--mode=compare",f"--before={ROOT/'examples/gate/before.json'}",
                    f"--after={ROOT/'examples/gate/improved.json'}",f"--runner-temp={self.runner}",
                    "--name=comparison","--output=csv"]
        self.assertEqual((2,b"",b"Invalid preflight arguments. See --help.\n"),
                         self.process(comparison,cwd=self.caller))
        self.assertFalse((self.runner/"comparison").exists())

    def test_portable_zipapp_csv_parity(self):
        archive=self.runner/"storecopy.pyz"
        self.assertEqual((0,b"",b""),self.process([sys.executable,"-B",str(ROOT/"scripts/build_zipapp.py"),
                                                   f"--output={archive}"],cwd=self.caller))
        for command,path in (("check",ROOT/"examples/findings.json"),("check-files",ROOT/"examples/files/config.json")):
            expected=self.cli(command,path,"--output=csv")
            archive_result=self.process([sys.executable,"-B",str(archive),command,str(path),"--output=csv"],cwd=self.caller)
            self.assertEqual(expected,archive_result)

    def test_fastlane_plan_to_csv_wrapper_and_portable_entrypoint(self):
        # The planner emits only relative file references. The generated map
        # belongs beside the config, and check-files performs the actual read.
        source=self.caller/"fastlane"
        shutil.copytree(ROOT/"examples/fastlane",source)
        archive=self.runner/"storecopy.pyz"
        self.assertEqual((0,b"",b""),self.process([sys.executable,"-B",
            str(ROOT/"scripts/build_zipapp.py"),f"--output={archive}"],cwd=self.caller))
        portable=[sys.executable,"-B",str(archive)]
        wrapper=ROOT/"examples/ci/preflight.py"
        before=snapshot(source)
        for i,(name,status) in enumerate((("config.json",0),("missing-locale.json",1))):
            config=source/name
            plan=self.cli("plan-fastlane",config)
            self.assertEqual((0,b""),(plan[0],plan[2]))
            self.assertEqual(plan,self.process([*portable,"plan-fastlane",str(config)],cwd=self.caller))
            self.assertEqual((2,b"",b"Invalid arguments. See --help.\n"),
                             self.cli("plan-fastlane",config,"--output=csv"))
            mapped=source/f"planned-{i}.json"
            mapped.write_bytes(plan[1])
            rows,payload,report=self.actual("check-files",mapped,status)
            self.assertEqual((2,9,status),(report["summary"]["listings"],
                                         report["summary"]["fields_measured"],
                                         len(report["findings"])))
            if status:
                finding=rows[-1]
                self.assertEqual(("finding","MISSING_LOCALE","en-US","listing_missing",""),
                    tuple(finding[k] for k in ("record_type","finding_code","locale","field_state","code_points")))
            for fmt in ("text","json","html","csv"):
                self.assertEqual(self.cli("check-files",mapped,f"--output={fmt}"),
                                 self.process([*portable,"check-files",str(mapped),f"--output={fmt}"],cwd=self.caller))
            target=f"fastlane-{i}"
            args=[sys.executable,"-B",str(wrapper),"--mode=files",f"--input={mapped}",
                  f"--runner-temp={self.runner}",f"--name={target}","--output=csv"]
            self.assertEqual((status,b"",b""),self.process(args,cwd=self.caller))
            self.assertEqual(payload,(self.runner/target/"report.csv").read_bytes())
            self.assertEqual(["report.csv"],[p.name for p in (self.runner/target).iterdir()])
            mapped.unlink()
        self.assertEqual(before,snapshot(source))

    def test_output_failure_exit_two(self):
        if Path("/dev/full").exists():
            with open("/dev/full","wb") as sink:
                type(self).calls+=1
                p=subprocess.run([sys.executable,"-B","-m","storecopy_doctor","check",
                                  str(ROOT/"examples/clean.json"),"--output=csv"],
                                 cwd=ROOT,stdout=sink,stderr=subprocess.PIPE,timeout=30)
            self.assertEqual((2,b"Could not write output.\n"),(p.returncode,p.stderr))


if __name__=="__main__":
    unittest.main()
