"""Real deterministic source-only archive builds and standalone CLI parity."""

import hashlib
import importlib.util
import json
import os
from pathlib import Path
import shutil
import stat
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch
import zipfile


ROOT = Path(__file__).resolve().parents[1]
SCRIPT = ROOT / "scripts/build_zipapp.py"
SOURCES = (
    "LICENSE", "storecopy_doctor/__init__.py", "storecopy_doctor/__main__.py",
    "storecopy_doctor/android_release_notes.py",
    "storecopy_doctor/batch.py", "storecopy_doctor/batch_compare.py", "storecopy_doctor/cli.py", "storecopy_doctor/compare.py", "storecopy_doctor/fastlane_plan.py",
    "storecopy_doctor/file_adapter.py",
    "storecopy_doctor/handoff.py", "storecopy_doctor/html_report.py", "storecopy_doctor/line_review.py", "storecopy_doctor/parser.py", "storecopy_doctor/policy.py",
)
BOOTSTRAP = b"from storecopy_doctor.cli import main\n\nraise SystemExit(main())\n"
ENTRIES = sorted((*SOURCES, "__main__.py"))


def snapshot(root):
    return {p.relative_to(root).as_posix(): (p.stat().st_mtime_ns, hashlib.sha256(p.read_bytes()).hexdigest())
            for p in root.rglob("*") if p.is_file() and not p.is_symlink()}


class ZipappContract(unittest.TestCase):
    calls = 0

    @classmethod
    def tearDownClass(cls):
        print(f"StoreCopy zipapp contract: {cls.calls} actual builder/CLI/archive subprocesses.")

    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory(prefix="storecopy-zipapp-private-")
        self.addCleanup(self.tmp.cleanup)
        self.base=Path(self.tmp.name)
        self.caller=self.base/"caller space"
        self.output=self.base/"output space"
        self.caller.mkdir()
        self.output.mkdir()
        self.index=0
        self.env=dict(os.environ)
        self.env.pop("PYTHONPATH",None)

    def process(self,args,cwd=None):
        type(self).calls+=1
        p=subprocess.run(args,cwd=cwd or self.caller,env=self.env,capture_output=True,timeout=30)
        return p.returncode,p.stdout,p.stderr

    def build(self,path,script=SCRIPT):
        return self.process([sys.executable,"-B",str(script),f"--output={path}"])

    def successful(self,path,script=SCRIPT):
        self.assertEqual((0,b"",b""),self.build(path,script))
        target=Path(path)
        if not target.is_absolute():
            target=self.caller/target
        self.assertTrue(target.is_file())
        return target

    def refuse(self,path,script=SCRIPT,expected=None):
        result=self.build(path,script)
        self.assertEqual((2,b""),result[:2],result[2])
        self.assertNotIn(b"PRIVATE_PATH",result[2])
        self.assertNotIn(b"PRIVATE_COPY",result[2])
        self.assertNotIn(str(self.base).encode("utf-8"),result[2])
        self.assertNotIn(b"Traceback",result[2])
        if expected is not None:self.assertIn(expected,result[2])
        return result

    def donor(self):
        self.index+=1
        root=self.base/f"source-{self.index}"
        for name in ("scripts/build_zipapp.py",*SOURCES):
            dest=root/name
            dest.parent.mkdir(parents=True,exist_ok=True)
            shutil.copyfile(ROOT/name,dest)
        return root

    def verify_archive(self,path,source=ROOT):
        with zipfile.ZipFile(path) as archive:
            self.assertEqual(ENTRIES,archive.namelist())
            self.assertIsNone(archive.testzip())
            self.assertEqual(b"",archive.comment)
            for info in archive.infolist():
                self.assertEqual((1980,1,1,0,0,0),info.date_time)
                self.assertEqual(zipfile.ZIP_STORED,info.compress_type)
                self.assertEqual(3,info.create_system)
                self.assertEqual((20,20),(info.create_version,info.extract_version))
                self.assertEqual((stat.S_IFREG|0o644)<<16,info.external_attr)
                self.assertEqual((0,0,b"",b""),(info.internal_attr,info.flag_bits,info.extra,info.comment))
                expected=BOOTSTRAP if info.filename=="__main__.py" else (source/info.filename).read_bytes()
                self.assertEqual(expected,archive.read(info))
                self.assertEqual(len(expected),info.file_size)
                self.assertEqual(info.file_size,info.compress_size)

    def test_exact_allowlist_archive_metadata_and_repeatable_bytes(self):
        # The builder's output list is explicit, but the test checks that it
        # still covers the complete set of current runtime source modules.
        actual=sorted("storecopy_doctor/"+p.name for p in (ROOT/"storecopy_doctor").glob("*.py"))
        self.assertEqual(sorted(n for n in SOURCES if n.startswith("storecopy_doctor/")),actual)
        original=snapshot(ROOT/"storecopy_doctor")
        a=self.successful(self.output/"first.pyz")
        b=self.successful(self.output/"second.pyz")
        self.assertEqual(a.read_bytes(),b.read_bytes())
        self.verify_archive(a)
        self.verify_archive(b)
        self.assertEqual(original,snapshot(ROOT/"storecopy_doctor"))
        self.assertEqual(["first.pyz","second.pyz"],sorted(p.name for p in self.output.iterdir()))

    def test_no_unlisted_private_files_and_source_mtime_independence(self):
        root=self.donor()
        (root/"storecopy_doctor"/"PRIVATE_PATH_unused.json").write_bytes(b"PRIVATE_COPY_NOT_ALLOWED")
        (root/"storecopy_doctor"/"__pycache__").mkdir()
        (root/"storecopy_doctor"/"__pycache__"/"unused.pyc").write_bytes(b"PRIVATE_COPY_BYTECODE")
        (root/"examples").mkdir()
        (root/"examples"/"PRIVATE_PATH_listing.json").write_bytes(b"PRIVATE_COPY_EXAMPLE")
        original=self.successful(self.output/"original.pyz")
        for name in SOURCES:
            os.utime(root/name,(1_234_567_890,1_234_567_890))
        before=snapshot(root)
        b=self.successful(self.output/"donor.pyz",root/"scripts/build_zipapp.py")
        self.assertEqual(original.read_bytes(),b.read_bytes())
        self.verify_archive(b,root)
        self.assertNotIn(b"PRIVATE_COPY",b.read_bytes())
        self.assertEqual(before,snapshot(root))

    def test_run_standalone_after_donor_removed_all_current_cli_modes(self):
        donor=self.donor()
        archive=self.successful(self.output/"standalone.pyz",donor/"scripts/build_zipapp.py")
        shutil.rmtree(donor)
        self.assertFalse(donor.exists())
        shutil.copytree(ROOT/"examples",self.caller/"examples")
        invalid=self.caller/"PRIVATE_PATH_invalid.json"
        invalid.write_bytes(b"{PRIVATE_COPY")
        scope=self.caller/"scope.json"
        changed=json.loads((self.caller/"examples/gate/improved.json").read_bytes())
        changed["stores"]["google_play"]["required_locales"].append("ja-JP")
        scope.write_text(json.dumps(changed),encoding="utf-8")
        before=snapshot(self.caller)
        examples=self.caller/"examples"
        calls=[["--help"],["--version"],[],["bad-command"],["check"],["compare"],["check-files"],["compare-files"]]
        for cmd,paths in (("check",(examples/"clean.json",examples/"findings.json",examples/"line-review/inline.json",invalid)),
                          ("check-files",(examples/"files/config.json",examples/"files/before.json",invalid))):
            for path in paths:
                for mode in (None,"text","json","html","line-review-json"):
                    calls.append([cmd,str(path)]+([] if mode is None else ["--output",mode]))
        pairs=(("compare",examples/"gate/before.json",examples/"gate/improved.json"),
               ("compare",examples/"gate/before.json",examples/"gate/worsened.json"),
               ("compare-files",examples/"files/before.json",examples/"files/before.json"),
               ("compare-files",examples/"files/config.json",examples/"files/before.json"))
        for cmd,left,right in pairs:
            for mode in (None,"text","json"):
                for gate in (None,"after","new-or-worsened"):
                    calls.append([cmd,str(left),str(right)]+([] if mode is None else ["--output",mode])
                                 +([] if gate is None else ["--fail-on",gate]))
        for path in (examples/"android-release-notes/exact.json",
                     examples/"android-release-notes/allow-default.json", invalid):
            for mode in (None, "text", "json"):
                calls.append(["check-android-release-notes", str(path)]
                             + ([] if mode is None else ["--output", mode]))
        calls.extend((["compare",str(examples/"gate/before.json"),str(scope),"--fail-on=new-or-worsened","--output=json"],
                      ["compare",str(invalid),str(examples/"gate/before.json"),"--output=json"],
                      ["compare-files",str(examples/"files/before.json"),str(invalid),"--output=json"],
                      ["compare",str(examples/"gate/before.json"),str(examples/"gate/improved.json"),"--output=html"],
                      ["check",str(examples/"clean.json"),"--fail-on=after"]))
        for args in calls:
            direct=self.process([sys.executable,"-B","-m","storecopy_doctor",*args],cwd=ROOT)
            portable=self.process([sys.executable,"-B",str(archive),*args],cwd=self.caller)
            self.assertEqual(direct,portable,args)
            self.assertIn(portable[0],(0,1,2))
            self.assertNotIn(b"PRIVATE_COPY",portable[1]+portable[2])
            self.assertNotIn(b"PRIVATE_PATH",portable[1]+portable[2])
        # Relative inputs resolve under the invoking directory, not archive
        # location, just as they do for the original module.
        direct=self.process([sys.executable,"-B","-m","storecopy_doctor","check-files",
                             str(examples/"files/config.json"),"--output=json"],cwd=ROOT)
        portable=self.process([sys.executable,"-B",str(archive),"check-files",
                               "examples/files/config.json","--output=json"],cwd=self.caller)
        self.assertEqual(direct,portable)
        self.assertEqual(before,snapshot(self.caller))

    def test_output_is_explicit_new_path_and_never_overwrites(self):
        good=self.successful(self.output/"existing.pyz")
        original=good.read_bytes()
        self.refuse(good,expected=b"already exists")
        self.assertEqual(original,good.read_bytes())
        (self.output/"directory.pyz").mkdir()
        self.refuse(self.output/"directory.pyz",expected=b"already exists")
        try:
            (self.output/"dangling.pyz").symlink_to(self.base/"missing")
        except (OSError,NotImplementedError):
            pass
        else:
            self.refuse(self.output/"dangling.pyz",expected=b"already exists")
            self.assertTrue((self.output/"dangling.pyz").is_symlink())
        for name in ("bad.zip","bad.PYZ","PRIVATE_PATH:out.pyz","con.pyz","COM1.other.pyz",
                     ".hidden.pyz","space name.pyz","a"*97+".pyz"):
            self.refuse(self.output/name,expected=b"portable .pyz filename")
        self.refuse(self.base/"PRIVATE_PATH_missing"/"new.pyz")
        file_parent=self.base/"PRIVATE_PATH_regular";file_parent.write_bytes(b"PRIVATE_COPY")
        self.refuse(file_parent/"new.pyz")
        linked_parent=self.base/"linked parent"
        try:
            linked_parent.symlink_to(self.output,target_is_directory=True)
        except (OSError,NotImplementedError):
            pass
        else:
            self.refuse(linked_parent/"new.pyz",expected=b"ordinary directory")
        command=[sys.executable,"-B",str(SCRIPT),f"--output={self.output/'new.pyz'}"]
        for args in (command+["--output=PRIVATE_PATH.pyz"],command+["--PRIVATE_PATH"],
                     [sys.executable,"-B",str(SCRIPT)]):
            result=self.process(args)
            self.assertEqual((2,b"",b"Invalid build arguments. See --help.\n"),result)
        self.assertFalse((self.output/"new.pyz").exists())
        self.assertEqual([],list(self.output.glob(".storecopy-zipapp-*")))

    def test_relative_output_and_path_parent_spaces(self):
        output=self.successful("relative.pyz")
        self.assertEqual(self.caller/"relative.pyz",output)
        self.verify_archive(output)
        self.assertEqual(["relative.pyz"],[p.name for p in self.caller.iterdir()])

    def test_source_refusals_no_package_execution_or_private_read(self):
        # These are synthetic donor trees. The real source checkout is never
        # edited. Every source failure must precede output publication.
        root=self.donor()
        (root/"storecopy_doctor/cli.py").unlink()
        self.refuse(self.output/"missing.pyz",root/"scripts/build_zipapp.py",b"allowlisted source")
        root=self.donor()
        (root/"storecopy_doctor/cli.py").write_bytes(b"x"*(1024*1024+1))
        self.refuse(self.output/"over.pyz",root/"scripts/build_zipapp.py",b"1 MiB")
        root=self.donor()
        for name in SOURCES[:5]:
            (root/name).write_bytes(b"x"*(1024*1024))
        self.refuse(self.output/"total.pyz",root/"scripts/build_zipapp.py",b"4 MiB")
        outside=self.base/"PRIVATE_PATH_outside.py";outside.write_bytes(b"PRIVATE_COPY")
        root=self.donor()
        source=root/"storecopy_doctor/cli.py";source.unlink()
        try:
            source.symlink_to(outside)
        except (OSError,NotImplementedError):
            pass
        else:
            self.refuse(self.output/"linked.pyz",root/"scripts/build_zipapp.py",b"unlinked regular")
        root=self.donor()
        source=root/"storecopy_doctor/cli.py";source.unlink()
        try:
            os.link(outside,source)
        except (OSError,NotImplementedError):
            pass
        else:
            self.refuse(self.output/"hard.pyz",root/"scripts/build_zipapp.py",b"unlinked regular")
        root=self.donor()
        other=root/"outside-package"
        (root/"storecopy_doctor").rename(other)
        try:
            (root/"storecopy_doctor").symlink_to(other,target_is_directory=True)
        except (OSError,NotImplementedError):
            pass
        else:
            self.refuse(self.output/"parent.pyz",root/"scripts/build_zipapp.py",b"ordinary directory")
        self.assertEqual([],list(self.output.iterdir()))

    def test_concurrent_same_output_one_winner_and_no_partial(self):
        target=self.output/"race.pyz"
        command=[sys.executable,"-B",str(SCRIPT),f"--output={target}"]
        processes=[subprocess.Popen(command,cwd=self.caller,env=self.env,stdout=subprocess.PIPE,stderr=subprocess.PIPE)
                   for _ in range(2)]
        self.addCleanup(lambda:[p.kill() for p in processes if p.poll() is None])
        type(self).calls+=2
        outcomes=[]
        for p in processes:
            out,err=p.communicate(timeout=30)
            outcomes.append((p.returncode,out,err))
        self.assertEqual([0,2],sorted(r[0] for r in outcomes))
        self.assertIn((0,b"",b""),outcomes)
        self.assertNotIn(str(self.output).encode(),next(r for r in outcomes if r[0]==2)[2])
        self.verify_archive(target)
        self.assertEqual(["race.pyz"],[p.name for p in self.output.iterdir()])

    def test_atomic_link_failure_and_post_link_cleanup_rollback(self):
        spec=importlib.util.spec_from_file_location("storecopy_zipapp_builder",SCRIPT)
        module=importlib.util.module_from_spec(spec);spec.loader.exec_module(module)
        target=self.output/"fault.pyz"
        with patch.object(module.os,"link",side_effect=OSError("PRIVATE_PATH synthetic unsupported filesystem")):
            with self.assertRaisesRegex(module.BuildError,"exclusive hardlink"):
                module.publish(target,b"complete synthetic archive bytes")
        self.assertEqual([],list(self.output.iterdir()))
        real_unlink=Path.unlink
        failed=[False]
        def temporary_cleanup_error(path,*args,**kwargs):
            if path.name.startswith(".storecopy-zipapp-") and not failed[0]:
                failed[0]=True
                raise OSError("PRIVATE_PATH synthetic cleanup failure")
            return real_unlink(path,*args,**kwargs)
        with patch.object(Path,"unlink",temporary_cleanup_error):
            with self.assertRaisesRegex(module.BuildError,"exclusive hardlink"):
                module.publish(target,b"complete synthetic archive bytes")
        self.assertTrue(failed[0])
        self.assertEqual([],list(self.output.iterdir()))

    def test_archive_output_error_status_two(self):
        if Path("/dev/full").exists():
            archive=self.successful(self.output/"failure.pyz")
            with open("/dev/full","wb") as sink:
                type(self).calls+=1
                process=subprocess.run([sys.executable,"-B",str(archive),"check",
                    str(ROOT/"examples/clean.json"),"--output=json"],cwd=self.caller,env=self.env,
                    stdout=sink,stderr=subprocess.PIPE,timeout=30)
            self.assertEqual((2,b"Could not write output.\n"),(process.returncode,process.stderr))


if __name__=="__main__":
    unittest.main()
