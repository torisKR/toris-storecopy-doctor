"""Real comparison CI wrapper, exact retained reports and shell status gate."""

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
WRAPPER = ROOT / "examples/ci/preflight.py"
WORKFLOW = ROOT / "examples/ci/storecopy-compare-preflight.yml"
GATE = "new-or-worsened"


def wire(value):
    return json.dumps(value, ensure_ascii=True).encode("ascii")


def snapshot(directory):
    return {p.relative_to(directory).as_posix(): (p.stat().st_mtime_ns, hashlib.sha256(p.read_bytes()).hexdigest())
            for p in directory.rglob("*") if p.is_file() and not p.is_symlink()}


def draft(name="Draft", short="Brief", full="Copy"):
    listing = {}
    for field,value in (("app_name",name),("short_description",short),("full_description",full)):
        if value is not None:
            listing[field]=value
    return {"schema_version":1,"stores":{"google_play":{
        "required_locales":["en-US"],"listings":{"en-US":listing}}}}


class ComparePreflightContract(unittest.TestCase):
    calls = 0

    @classmethod
    def tearDownClass(cls):
        print(f"StoreCopy compare preflight contract: {cls.calls} actual wrapper/CLI/shell subprocesses.")

    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory(prefix="storecopy-comparison-preflight-private-")
        self.addCleanup(self.tmp.cleanup)
        self.base=Path(self.tmp.name)
        self.caller=self.base/"caller"
        self.runner=self.base/"runner temp"
        self.caller.mkdir()
        self.runner.mkdir()
        self.index=0

    def new_id(self):
        self.index+=1
        return f"case-{self.index}"

    def write(self,data,name=None):
        path=self.caller/(name or (self.new_id()+".json"))
        path.write_bytes(data if isinstance(data,bytes) else wire(data))
        return path

    def filemap(self,data):
        directory=self.caller/("file map "+self.new_id())
        directory.mkdir()
        mapped=copy.deepcopy(data)
        mapped["file_schema_version"]=mapped.pop("schema_version")
        number=0
        for section in mapped["stores"].values():
            for listing in section["listings"].values():
                for field,value in listing.items():
                    name=f"PRIVATE_PATH_{number}.txt"
                    number+=1
                    (directory/name).write_bytes(value.encode("utf-8"))
                    listing[field]=name
        path=directory/"config.json"
        path.write_bytes(wire(mapped))
        return path

    def process(self,command,cwd=None,env=None):
        type(self).calls+=1
        p=subprocess.run(command,cwd=cwd or self.caller,env=env,capture_output=True,timeout=30)
        return p.returncode,p.stdout,p.stderr

    def absolute(self,path):
        path=Path(path)
        return path if path.is_absolute() else self.caller/path

    def reference(self,mode,before,after,fail_on=None,fmt="json"):
        command=[sys.executable,"-B","-m","storecopy_doctor",mode,"--output",fmt]
        if fail_on is not None:
            command.extend(("--fail-on",fail_on))
        command.extend(("--",str(self.absolute(before)),str(self.absolute(after))))
        return self.process(command,cwd=ROOT)

    def command(self,mode,before,after,name,fail_on=None,fmt="json",runner=None):
        args=[sys.executable,"-B",str(WRAPPER),f"--mode={mode}",f"--before={before}",f"--after={after}",
              f"--runner-temp={runner if runner is not None else self.runner}",f"--name={name}",f"--output={fmt}"]
        if fail_on is not None:
            args.append(f"--fail-on={fail_on}")
        return args

    def verify(self,mode,before,after,status,fail_on=None,fmt="json",name=None):
        name=name or self.new_id()
        reference=self.reference(mode,before,after,fail_on,fmt)
        self.assertEqual(status,reference[0],reference[2])
        previous=snapshot(self.caller)
        actual=self.process(self.command(mode,before,after,name,fail_on,fmt))
        self.assertEqual((status,b"",reference[2]),actual)
        target=self.runner/name
        if status in (0,1):
            file=target/("report."+("txt" if fmt=="text" else "json"))
            self.assertEqual([file.name],[p.name for p in target.iterdir()])
            raw=file.read_bytes()
            self.assertEqual(reference[1],raw)
            self.assertNotIn(b"PRIVATE_COPY",raw)
            self.assertNotIn(b"PRIVATE_PATH",raw)
            self.assertNotIn(str(self.base).encode("utf-8"),raw)
            if fmt=="json":
                report=json.loads(raw)
                self.assertEqual("comparison",report["report_type"])
                self.assertIs(False,report["counting"]["store_acceptance_checked"])
                self.assertIs(False,report["cross_draft_content_compared"])
                if fail_on==GATE:
                    self.assertEqual(status,report["gate"]["exit_code"])
                    self.assertEqual(report["summary"]["after_findings"],report["gate"]["after_findings"])
                else:
                    self.assertNotIn("gate",report)
            else:
                self.assertIn(b"After status:",raw)
                if fail_on==GATE:
                    self.assertIn(f"Gate exit code: {status}".encode(),raw)
        else:
            self.assertFalse(target.exists())
            self.assertFalse(target.is_symlink())
            self.assertNotIn(b"PRIVATE_PATH",actual[2])
            self.assertNotIn(b"PRIVATE_COPY",actual[2])
            self.assertNotIn(str(self.base).encode("utf-8"),actual[2])
            self.assertNotIn(b"Traceback",actual[2])
        self.assertEqual(previous,snapshot(self.caller))
        return target

    def test_inline_and_file_comparison_gates_all_supported_outputs(self):
        a,b,c=(ROOT/"examples/gate"/name for name in ("before.json","improved.json","worsened.json"))
        map_bad=ROOT/"examples/files/before.json"
        map_good=ROOT/"examples/files/config.json"
        source_before=snapshot(ROOT/"examples")
        cases=(("compare",a,b,GATE,0),("compare",a,c,GATE,1),
               ("compare",a,b,None,1),("compare",a,b,"after",1),
               ("compare-files",map_bad,map_bad,GATE,0),
               ("compare-files",map_bad,map_good,GATE,0),
               ("compare-files",map_good,map_bad,GATE,1),
               ("compare-files",map_bad,map_bad,None,1),
               ("compare-files",map_bad,map_bad,"after",1))
        for mode,before,after,gate,status in cases:
            for fmt in ("text","json"):
                with self.subTest(mode=mode,gate=gate,status=status,fmt=fmt):
                    target=self.verify(mode,before,after,status,gate,fmt)
                    if fmt=="json" and before==a and after==b and gate==GATE:
                        report=json.loads((target/"report.json").read_bytes())
                        self.assertEqual("findings",report["status"])
                        self.assertEqual(2,report["summary"]["after_findings"])
                        self.assertEqual(0,report["gate"]["exit_code"])
                        self.assertEqual(2,len(report["findings"]["retained"]))
        self.assertEqual(source_before,snapshot(ROOT/"examples"))

    def test_default_after_and_explicit_after_report_identical(self):
        a,b=(ROOT/"examples/gate"/name for name in ("before.json","improved.json"))
        first=self.verify("compare",a,b,1)
        second=self.verify("compare",a,b,1,"after")
        self.assertEqual((first/"report.json").read_bytes(),(second/"report.json").read_bytes())
        command=[sys.executable,"-B",str(WRAPPER),"--mode=compare",f"--before={a}",f"--after={b}",
                 f"--runner-temp={self.runner}","--name=defaults"]
        self.assertEqual((1,b"",b""),self.process(command))
        self.assertEqual((first/"report.json").read_bytes(),(self.runner/"defaults/report.json").read_bytes())

    def test_literal_two_paths_independent_filemap_roots_and_no_caller_edit(self):
        old=draft(name="x"*31,short="PRIVATE_COPY")
        new=draft(name="x"*32,short="PRIVATE_COPY")
        before=self.write(old,"-old with spaces $(PRIVATE_PATH).json")
        after=self.write(new,"-new with spaces $(PRIVATE_PATH).json")
        inline=self.verify("compare",before.name,after.name,1,GATE)
        fa,fb=self.filemap(old),self.filemap(new)
        self.assertNotEqual(fa.parent,fb.parent)
        mapped=self.verify("compare-files",fa.relative_to(self.caller),fb.relative_to(self.caller),1,GATE)
        self.assertEqual((inline/"report.json").read_bytes(),(mapped/"report.json").read_bytes())
        gate=json.loads((mapped/"report.json").read_bytes())["gate"]
        self.assertEqual((1,0,1),tuple(gate[k] for k in ("triggering_findings","new_findings","worsened_retained_limits")))

    def test_role_specific_invalid_scope_and_mode_conflicts_never_publish(self):
        good=self.write(draft())
        malformed=self.write(b"{PRIVATE_COPY")
        missing=self.caller/"PRIVATE_PATH_absent.json"
        changed=draft()
        changed["stores"]["google_play"]["required_locales"].append("ja-JP")
        scope=self.write(changed)
        good_map=self.filemap(draft())
        bad_map=self.filemap(draft())
        config=json.loads(bad_map.read_bytes())
        filename=config["stores"]["google_play"]["listings"]["en-US"]["short_description"]
        (bad_map.parent/filename).write_bytes(b"\xff")
        scope_map=self.filemap(changed)
        for mode,valid,invalid in (("compare",good,malformed),("compare",good,missing),
                                   ("compare",good,scope),("compare",good,good_map),
                                   ("compare-files",good_map,bad_map),("compare-files",good_map,scope_map),
                                   ("compare-files",good_map,good)):
            for before,after in ((valid,invalid),(invalid,valid)):
                for fmt in ("text","json"):
                    self.verify(mode,before,after,2,GATE,fmt)
        self.assertEqual([],list(self.runner.iterdir()))

    def test_mixed_arguments_duplicates_and_html_refusal(self):
        a,b=(ROOT/"examples/gate"/name for name in ("before.json","improved.json"))
        good=self.command("compare",a,b,"new",GATE)
        wrapper=[sys.executable,"-B",str(WRAPPER),f"--runner-temp={self.runner}","--name=new"]
        invalid=[good+[f"--input={a}"],good+["--fail-on=after"],good+["--before=PRIVATE_PATH"],
                 good+["--after=PRIVATE_PATH"],good+["--output=text"],good+["--PRIVATE_PATH"],
                 self.command("compare",a,b,"new",GATE,"html"),
                 self.command("compare-files",a,b,"new","bad"),
                 self.command("compare","",b,"new",GATE),
                 self.command("compare",a,"","new",GATE),
                 wrapper+["--mode=compare",f"--before={a}"],
                 wrapper+["--mode=compare-files",f"--after={b}"],
                 wrapper+["--mode=compare",f"--input={a}"],
                 wrapper+["--mode=inline",f"--input={a}","--fail-on=after"],
                 wrapper+["--mode=files",f"--input={a}","--fail-on="+GATE],
                 wrapper+["--mode=inline",f"--input={a}",f"--before={a}"],
                 wrapper+["--mode=files",f"--input={a}","--after="]]
        for command in invalid:
            status,out,err=self.process(command)
            self.assertEqual((2,b"",b"Invalid preflight arguments. See --help.\n"),(status,out,err))
        self.assertEqual([],list(self.runner.iterdir()))

    def test_stale_and_same_id_race_gate_zero_report(self):
        a,b,c=(ROOT/"examples/gate"/name for name in ("before.json","improved.json","worsened.json"))
        original=self.verify("compare",a,b,0,GATE,name="stale")
        old=snapshot(self.runner)
        stale=self.process(self.command("compare",a,c,"stale",GATE))
        self.assertEqual((2,b""),stale[:2])
        self.assertIn(b"already exists",stale[2])
        self.assertEqual(old,snapshot(self.runner))
        cmd=self.command("compare",a,b,"race",GATE)
        processes=[subprocess.Popen(cmd,cwd=self.caller,stdout=subprocess.PIPE,stderr=subprocess.PIPE) for _ in range(2)]
        self.addCleanup(lambda:[p.kill() for p in processes if p.poll() is None])
        type(self).calls+=2
        outcomes=[]
        for p in processes:
            out,err=p.communicate(timeout=30);outcomes.append((p.returncode,out,err))
        self.assertEqual([0,2],sorted(r[0] for r in outcomes))
        self.assertIn((0,b"",b""),outcomes)
        failure=next(r for r in outcomes if r[0]==2)
        self.assertNotIn(str(self.runner).encode("utf-8"),failure[2])
        self.assertEqual((original/"report.json").read_bytes(),(self.runner/"race/report.json").read_bytes())
        self.assertEqual(["report.json"],[p.name for p in (self.runner/"race").iterdir()])

    def test_output_target_cannot_enter_caller_or_source(self):
        a,b=(ROOT/"examples/gate"/name for name in ("before.json","improved.json"))
        for root in (self.caller,ROOT):
            status,out,err=self.process(self.command("compare",a,b,"forbidden",GATE,runner=root))
            self.assertEqual((2,b""),(status,out))
            self.assertIn(b"outside source and caller",err)
            self.assertFalse((root/"forbidden").exists())

    def test_workflow_template_trust_pins_and_exact_gate(self):
        source=WORKFLOW.read_text(encoding="utf-8")
        for ref in ("actions/checkout@3d3c42e5aac5ba805825da76410c181273ba90b1",
                    "actions/setup-python@6d4fd22b20465ccc0f7354476588e8df7c9ca0e0",
                    "actions/upload-artifact@ea165f8d65b6e75b540449e92b4886f43607fa02"):
            self.assertIn(ref,source)
        self.assertIn("github.ref == 'refs/heads/main'",source)
        self.assertIn("contents: read",source)
        self.assertIn("persist-credentials: false",source)
        self.assertIn("STORECOPY_FAIL_ON: new-or-worsened",source)
        self.assertIn("!cancelled() && (steps.storecopy.outputs['exit-code'] == '0' || steps.storecopy.outputs['exit-code'] == '1')",source)
        self.assertIn("runner.temp }}/storecopy-compare-preflight/report.json",source)
        for forbidden in ("pull_request_target","pull_request:","secrets.","eval ","continue-on-error:"):
            self.assertNotIn(forbidden,source)

    @unittest.skipUnless(os.name=="posix" and shutil.which("bash"),"POSIX Bash comparison workflow-block replay")
    def test_actual_comparison_workflow_shell_gate_and_full_after_findings(self):
        source=WORKFLOW.read_text(encoding="utf-8").splitlines()
        start=source.index("        run: |")+1
        end=next(i for i in range(start,len(source)) if not source[i].startswith("          "))
        block="\n".join(line[10:] for line in source[start:end])+"\n"
        bin_dir=self.base/"bin";bin_dir.mkdir()
        (bin_dir/"python").symlink_to(Path(sys.executable))
        a,b,c=(ROOT/"examples/gate"/name for name in ("before.json","improved.json","worsened.json"))
        map_bad=ROOT/"examples/files/before.json";map_good=ROOT/"examples/files/config.json"
        missing=self.caller/"PRIVATE_PATH_absent.json"
        cases=(("compare",a,b,GATE,0,False),("compare",a,c,GATE,1,False),
               ("compare",a,b,"after",1,False),("compare",a,missing,GATE,2,False),
               ("compare-files",map_bad,map_bad,GATE,0,False),
               ("compare-files",map_good,map_bad,GATE,1,False),
               ("compare-files",map_bad,missing,GATE,2,False),
               ("compare",a,b,GATE,2,True))
        for index,(mode,before,after,gate,status,stale) in enumerate(cases):
            runner=self.base/f"workflow-{index}";runner.mkdir()
            outputs=self.base/f"outputs-{index}.txt"
            report=runner/"storecopy-compare-preflight/report.json"
            if stale:
                report.parent.mkdir();report.write_bytes(b"STALE REPORT")
            env=dict(os.environ,STORECOPY_MODE=mode,STORECOPY_BEFORE=str(before),STORECOPY_AFTER=str(after),
                     STORECOPY_FAIL_ON=gate,RUNNER_TEMP=str(runner),GITHUB_OUTPUT=str(outputs),
                     PATH=str(bin_dir)+os.pathsep+os.environ.get("PATH",""))
            result=self.process(["bash","--noprofile","--norc","-e","-o","pipefail","-c",block],cwd=ROOT,env=env)
            self.assertEqual((status,b""),result[:2],result[2])
            self.assertEqual(f"exit-code={status}\n".encode(),outputs.read_bytes())
            # This is a local model of the literal noncancelled workflow gate.
            # No hosted upload is performed during a native test.
            retain=outputs.read_text().strip().split("=",1)[1] in ("0","1")
            if retain:
                self.assertEqual(self.reference(mode,before,after,gate)[1],report.read_bytes())
                model=json.loads(report.read_bytes())
                self.assertGreater(model["summary"]["after_findings"],0)
                if gate==GATE:
                    self.assertEqual(status,model["gate"]["exit_code"])
                else:
                    self.assertNotIn("gate",model)
            elif stale:
                self.assertEqual(b"STALE REPORT",report.read_bytes())
            else:
                self.assertFalse(report.parent.exists())


if __name__=="__main__":
    unittest.main()
