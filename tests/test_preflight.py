"""Real local wrapper, report byte contract and workflow-like status gate."""

import hashlib
import importlib.util
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch


ROOT = Path(__file__).resolve().parents[1]
WRAPPER = ROOT / "examples/ci/preflight.py"
WORKFLOW = ROOT / "examples/ci/storecopy-preflight.yml"
EXTENSIONS = {"text": "txt", "json": "json", "html": "html"}


def wire(value):
    return json.dumps(value, ensure_ascii=True).encode("ascii")


def snapshot(directory):
    return {p.relative_to(directory).as_posix(): (p.stat().st_mtime_ns, hashlib.sha256(p.read_bytes()).hexdigest())
            for p in directory.rglob("*") if p.is_file() and not p.is_symlink()}


class PreflightContract(unittest.TestCase):
    calls = 0

    @classmethod
    def tearDownClass(cls):
        print(f"StoreCopy preflight contract: {cls.calls} actual wrapper/CLI/shell subprocesses.")

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(prefix="storecopy-preflight-private-")
        self.addCleanup(self.tmp.cleanup)
        self.base = Path(self.tmp.name)
        self.caller = self.base / "caller"
        self.runner = self.base / "runner temp"
        self.caller.mkdir()
        self.runner.mkdir()
        self.index = 0

    def process(self, command, cwd=None, env=None):
        type(self).calls += 1
        process = subprocess.run(command,cwd=cwd or self.caller,env=env,capture_output=True,timeout=30)
        return process.returncode,process.stdout,process.stderr

    def new_id(self):
        self.index+=1
        return f"test-{self.index}"

    def args(self, mode, path, name, fmt="json", runner=None):
        return [sys.executable,"-B",str(WRAPPER),f"--mode={mode}",f"--input={path}",
                f"--runner-temp={runner if runner is not None else self.runner}",f"--name={name}",f"--output={fmt}"]

    def old_cli(self, mode, path, fmt):
        command="check" if mode=="inline" else "check-files"
        path=Path(path)
        if not path.is_absolute():path=self.caller/path
        return self.process([sys.executable,"-B","-m","storecopy_doctor",command,
                             "--output",fmt,"--",str(path)],cwd=ROOT)

    def invoke(self, mode, path, status, fmt="json", name=None):
        name=name or self.new_id()
        reference=self.old_cli(mode,path,fmt)
        self.assertEqual(status,reference[0],reference[2])
        original=snapshot(self.caller)
        actual=self.process(self.args(mode,path,name,fmt))
        self.assertEqual((status,b"",reference[2]),actual)
        target=self.runner/name
        if status in (0,1):
            report=target/("report."+EXTENSIONS[fmt])
            self.assertEqual([report.name], sorted(p.name for p in target.iterdir()))
            self.assertEqual(reference[1],report.read_bytes())
            self.assertNotIn(b"PRIVATE_COPY",report.read_bytes())
            self.assertNotIn(b"PRIVATE_PATH",report.read_bytes())
        else:
            self.assertFalse(target.exists())
            self.assertFalse(target.is_symlink())
        self.assertEqual(original,snapshot(self.caller))
        return target

    def refusal(self, command, expected=None):
        status,out,err=self.process(command)
        self.assertEqual((2,b""),(status,out),err)
        self.assertNotIn(b"PRIVATE_PATH",err)
        self.assertNotIn(b"PRIVATE_COPY",err)
        self.assertNotIn(str(self.base).encode("utf-8"),err)
        self.assertNotIn(b"Traceback",err)
        if expected is not None:self.assertIn(expected,err)
        return err

    def test_inline_and_file_maps_all_output_modes(self):
        cases=(("inline",ROOT/"examples/clean.json",0),("inline",ROOT/"examples/findings.json",1),
               ("files",ROOT/"examples/files/config.json",0),("files",ROOT/"examples/files/before.json",1))
        original=snapshot(ROOT/"examples")
        for mode,path,status in cases:
            for fmt in ("text","json","html"):
                with self.subTest(mode=mode,status=status,fmt=fmt):
                    self.invoke(mode,path,status,fmt)
        self.assertEqual(original,snapshot(ROOT/"examples"))

    def test_invalid_late_input_and_wrong_modes_never_create_report_dir(self):
        malformed=self.caller/"PRIVATE_PATH_bad.json"
        malformed.write_bytes(b'{PRIVATE_COPY')
        missing=self.caller/"PRIVATE_PATH_missing.json"
        config=self.caller/"map.json"
        config.write_bytes(wire({"file_schema_version":1,"stores":{"google_play":{
            "required_locales":["en-US"],"listings":{"en-US":{"app_name":"good.txt","short_description":"late.txt"}}}}}))
        (self.caller/"good.txt").write_bytes(b"PRIVATE_COPY")
        (self.caller/"late.txt").write_bytes(b"\xff")
        for mode,path in (("inline",malformed),("inline",missing),("files",config),
                          ("inline",ROOT/"examples/files/config.json"),("files",ROOT/"examples/clean.json")):
            for fmt in ("text","json","html"):
                self.invoke(mode,path,2,fmt)
        self.assertEqual([],list(self.runner.iterdir()))

    def test_literal_path_and_caller_relative_input(self):
        data=json.loads((ROOT/"examples/clean.json").read_bytes())
        path=self.caller/"-copy with spaces $(PRIVATE_PATH).json"
        path.write_bytes(wire(data))
        # The name intentionally begins with a dash and includes shell syntax.
        # No shell is used and the argument remains a literal filesystem path.
        self.invoke("inline",path.name,0)
        file_root=self.caller/"file map space"
        file_root.mkdir()
        (file_root/"name.txt").write_bytes(b"PRIVATE_COPY")
        config=file_root/"listing map.json"
        config.write_bytes(wire({"file_schema_version":1,"stores":{"google_play":{
            "required_locales":["en-US"],"listings":{"en-US":{"app_name":"name.txt"}}}}}))
        self.invoke("files",config.relative_to(self.caller),1,"html")

    def test_fresh_exclusive_directory_and_no_caller_or_source_output(self):
        valid=ROOT/"examples/clean.json"
        old=self.invoke("inline",valid,0,name="stale")
        before=snapshot(self.runner)
        self.refusal(self.args("inline",ROOT/"examples/findings.json","stale"),b"already exists")
        self.assertEqual(before,snapshot(self.runner))
        (self.runner/"occupied").write_bytes(b"PRIVATE_COPY")
        self.refusal(self.args("inline",valid,"occupied"),b"already exists")
        try:
            (self.runner/"dangling").symlink_to(self.base/"missing")
        except (OSError,NotImplementedError):
            pass
        else:
            self.refusal(self.args("inline",valid,"dangling"),b"already exists")
            self.assertTrue((self.runner/"dangling").is_symlink())
        self.refusal(self.args("inline",valid,"caller-output",runner=self.caller),b"outside source and caller")
        self.refusal(self.args("inline",valid,"source-output",runner=ROOT),b"outside source and caller")
        self.assertFalse((self.caller/"caller-output").exists())
        self.assertFalse((ROOT/"source-output").exists())
        self.assertTrue((old/"report.json").is_file())

    def test_runner_root_and_identifier_validation(self):
        valid=ROOT/"examples/clean.json"
        missing=self.base/"PRIVATE_PATH_missing"
        file=self.base/"PRIVATE_PATH_file";file.write_bytes(b"PRIVATE_COPY")
        for root in ("relative-root",missing,file):
            self.refusal(self.args("inline",valid,"new",runner=root))
        link=self.base/"linked"
        try:
            link.symlink_to(self.runner,target_is_directory=True)
        except (OSError,NotImplementedError):
            pass
        else:
            self.refusal(self.args("inline",valid,"new",runner=link),b"ordinary directory")
        for name in ("","../PRIVATE_PATH","/PRIVATE_PATH","a/b","a:b","a\\b","UPPER","a.","a ",
                     "con","com1","lpt0","a"*49,"PRIVATE_PATH"):
            self.refusal(self.args("inline",valid,name),b"portable lowercase ASCII")
        self.assertEqual([],list(self.runner.iterdir()))

    def test_concurrent_same_id_one_winner_and_exact_report(self):
        valid=ROOT/"examples/clean.json"
        cmd=self.args("inline",valid,"race")
        processes=[subprocess.Popen(cmd,cwd=self.caller,stdout=subprocess.PIPE,stderr=subprocess.PIPE)
                   for _ in range(2)]
        self.addCleanup(lambda: [p.kill() for p in processes if p.poll() is None])
        type(self).calls+=2
        results=[]
        for p in processes:
            out,err=p.communicate(timeout=30)
            results.append((p.returncode,out,err))
        self.assertEqual([0,2],sorted(r[0] for r in results))
        self.assertEqual((0,b"",b""),next(r for r in results if r[0]==0))
        failed=next(r for r in results if r[0]==2)
        self.assertEqual(b"",failed[1])
        self.assertNotIn(str(self.runner).encode("utf-8"),failed[2])
        status,expected,err=self.old_cli("inline",valid,"json")
        self.assertEqual((0,b""),(status,err))
        self.assertEqual(expected,(self.runner/"race/report.json").read_bytes())
        self.assertEqual(["report.json"],[x.name for x in (self.runner/"race").iterdir()])

    def test_atomic_publication_failure_cleanup(self):
        # Exercise the actual publisher with a controlled IO failure after the
        # complete temporary report is present. Never weaken the real race test.
        spec=importlib.util.spec_from_file_location("storecopy_preflight_wrapper",WRAPPER)
        module=importlib.util.module_from_spec(spec);spec.loader.exec_module(module)
        target=self.runner/"failure"
        def refused_replace(path,dest):
            self.assertEqual(target/".report.tmp",path)
            self.assertEqual(target/"report.json",dest)
            self.assertEqual(b"complete content-free report",path.read_bytes())
            raise OSError("PRIVATE_PATH artificial IO error")
        with patch.object(Path,"replace",refused_replace):
            with self.assertRaisesRegex(module.PreflightError,"Could not retain"):
                module.publish(target,"json",b"complete content-free report")
        self.assertFalse(target.exists())

    def test_argument_refusal_and_defaults(self):
        valid=ROOT/"examples/clean.json";cmd=self.args("inline",valid,"new")
        for args in (cmd+["--output=html"],cmd+["--mode=files"],cmd+["--input=PRIVATE_PATH"],
                     cmd+["--name=other"],cmd+["--runner-temp=PRIVATE_PATH"],cmd+["--PRIVATE_PATH"],
                     [sys.executable,"-B",str(WRAPPER)],self.args("bad",valid,"x"),
                     self.args("inline","PRIVATE_PATH","x","xml"),self.args("inline","","x")):
            self.refusal(args,b"Invalid preflight arguments")
        self.assertEqual([],list(self.runner.iterdir()))
        args=[sys.executable,"-B",str(WRAPPER),"--mode=inline",f"--input={valid}",f"--runner-temp={self.runner}"]
        self.assertEqual((0,b"",b""),self.process(args))
        status,expected,err=self.old_cli("inline",valid,"json")
        self.assertEqual((0,b""),(status,err))
        self.assertEqual(expected,(self.runner/"storecopy-preflight/report.json").read_bytes())

    def test_closed_stderr_preserves_invalid_exit_two(self):
        cmd=self.args("inline",self.caller/"PRIVATE_PATH_absent.json","closed")
        process=subprocess.Popen(cmd,cwd=self.caller,stdout=subprocess.PIPE,stderr=subprocess.PIPE)
        type(self).calls+=1
        process.stderr.close()
        process.stderr=None
        out,_=process.communicate(timeout=30)
        self.assertEqual((2,b""),(process.returncode,out))
        self.assertFalse((self.runner/"closed").exists())

    def test_workflow_template_pins_and_status_gate(self):
        source=WORKFLOW.read_text(encoding="utf-8")
        for reference in ("actions/checkout@3d3c42e5aac5ba805825da76410c181273ba90b1",
                          "actions/setup-python@6d4fd22b20465ccc0f7354476588e8df7c9ca0e0",
                          "actions/upload-artifact@ea165f8d65b6e75b540449e92b4886f43607fa02"):
            self.assertIn(reference,source)
        self.assertIn("contents: read",source)
        self.assertIn("persist-credentials: false",source)
        self.assertIn("github.ref == 'refs/heads/main'",source)
        self.assertNotIn("pull_request_target",source)
        self.assertNotIn("pull_request:",source)
        self.assertNotIn("continue-on-error:",source)
        self.assertIn("!cancelled() && (steps.storecopy.outputs['exit-code'] == '0' || steps.storecopy.outputs['exit-code'] == '1')",source)
        self.assertIn("runner.temp }}/storecopy-preflight/report.json",source)
        self.assertNotIn("eval ",source)
        self.assertNotIn("secrets.",source)

    @unittest.skipUnless(os.name=="posix" and shutil.which("bash"),"POSIX Bash workflow-block replay")
    def test_actual_workflow_shell_status_and_artifact_gate(self):
        # Run the exact template shell block, not an imitation of its status
        # handling. A synthetic GITHUB_OUTPUT and temp dir stand in for the runner;
        # the conditional artifact upload itself is not a hosted GitHub run.
        source=WORKFLOW.read_text(encoding="utf-8").splitlines()
        start=source.index("        run: |")+1
        end=next(i for i in range(start,len(source)) if not source[i].startswith("          "))
        block="\n".join(line[10:] for line in source[start:end])+"\n"
        bin_dir=self.base/"bin";bin_dir.mkdir()
        (bin_dir/"python").symlink_to(Path(sys.executable))
        for mode,path,expected in (("inline",ROOT/"examples/clean.json",0),
                                   ("files",ROOT/"examples/files/before.json",1),
                                   ("files",self.caller/"PRIVATE_PATH_missing.json",2)):
            runner=self.base/f"workflow-{expected}";runner.mkdir()
            outputs=self.base/f"outputs-{expected}.txt"
            env=dict(os.environ,STORECOPY_MODE=mode,STORECOPY_INPUT=str(path),
                     RUNNER_TEMP=str(runner),GITHUB_OUTPUT=str(outputs),
                     PATH=str(bin_dir)+os.pathsep+os.environ.get("PATH",""))
            result=self.process(["bash","--noprofile","--norc","-e","-o","pipefail","-c",block],
                                cwd=ROOT,env=env)
            self.assertEqual(expected,result[0],result[2])
            self.assertEqual(b"",result[1])
            self.assertEqual(f"exit-code={expected}\n".encode(),outputs.read_bytes())
            # Check the exact gate states (not cancelled): upload only 0/1.
            should_upload=outputs.read_text().strip().split("=",1)[1] in ("0","1")
            report=runner/"storecopy-preflight/report.json"
            self.assertEqual(should_upload,report.is_file())
            if should_upload:
                self.assertEqual(self.old_cli(mode,path,"json")[1],report.read_bytes())
            else:
                self.assertFalse((runner/"storecopy-preflight").exists())


if __name__ == "__main__":
    unittest.main()
