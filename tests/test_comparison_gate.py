"""Actual opt-in local debt gate, preserving the existing after-draft report."""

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
GATE = "new-or-worsened"


def wire(value):
    return json.dumps(value, ensure_ascii=True).encode("ascii")


def google(name="Draft", short="Brief", full="Copy"):
    listing = {}
    for field, value in (("app_name", name), ("short_description", short), ("full_description", full)):
        if value is not None:
            listing[field] = value
    return {"schema_version": 1, "stores": {"google_play": {
        "required_locales": ["en-US"],"listings": {"en-US": listing},
    }}}


def apple(name="Draft", keywords="notes", description="Copy"):
    listing = {}
    for field, value in (("app_name", name), ("keywords", keywords), ("description", description)):
        if value is not None:
            listing[field] = value
    return {"schema_version": 1, "stores": {"app_store": {
        "required_locales": ["en-US"],"listings": {"en-US": listing},
    }}}


def snapshot(root):
    return {p.relative_to(root).as_posix(): (p.stat().st_mtime_ns, hashlib.sha256(p.read_bytes()).hexdigest())
            for p in root.rglob("*") if p.is_file()}


def reverse_objects(value):
    if type(value) is dict:
        return {k: reverse_objects(v) for k,v in reversed(tuple(value.items()))}
    if type(value) is list:
        return [reverse_objects(v) for v in reversed(value)]
    return value


class ComparisonGateContract(unittest.TestCase):
    calls = 0

    @classmethod
    def tearDownClass(cls):
        print(f"StoreCopy comparison gate contract: {cls.calls} actual CLI subprocesses.")

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(prefix="storecopy-regression-gate-private-")
        self.addCleanup(self.tmp.cleanup)
        self.base = Path(self.tmp.name)
        self.index = 0

    def write(self, data):
        self.index += 1
        path = self.base / f"PRIVATE_PATH_{self.index}.json"
        path.write_bytes(data if isinstance(data,bytes) else wire(data))
        return path

    def filemap(self, data):
        self.index += 1
        root = self.base / f"PRIVATE_PATH_files_{self.index}"
        root.mkdir()
        config = copy.deepcopy(data)
        config["file_schema_version"] = config.pop("schema_version")
        for section in config["stores"].values():
            for listing in section["listings"].values():
                for field,value in listing.items():
                    index=len(list(root.iterdir()))
                    name=f"PRIVATE_PATH_{index}.txt"
                    (root/name).write_bytes(value.encode("utf-8"))
                    listing[field]=name
        path=root/"map.json"
        path.write_bytes(wire(config))
        return path

    def cli(self,*args):
        type(self).calls+=1
        p=subprocess.run([sys.executable,"-B","-m","storecopy_doctor",*map(str,args)],
                         cwd=ROOT,capture_output=True,timeout=30)
        return p.returncode,p.stdout,p.stderr

    def gated(self,command,before,after,expected_exit):
        previous=snapshot(self.base)
        baseline=self.cli(command,before,after,"--output=json")
        self.assertIn(baseline[0],(0,1))
        self.assertEqual(b"",baseline[2])
        self.assertEqual(baseline,self.cli(command,before,after,"--output=json","--fail-on=after"))
        code,raw,err=self.cli(command,before,after,"--output=json","--fail-on",GATE)
        self.assertEqual((expected_exit,b""),(code,err),err)
        self.assertNotIn(b"PRIVATE_PATH",raw)
        self.assertNotIn(b"PRIVATE_COPY",raw)
        result=json.loads(raw)
        gate=result.pop("gate")
        self.assertEqual(json.loads(baseline[1]),result)
        self.assertEqual(GATE,gate["basis"])
        self.assertEqual(expected_exit,gate["exit_code"])
        self.assertEqual(result["summary"]["after_findings"],gate["after_findings"])
        self.assertEqual(result["summary"]["new_findings"],gate["new_findings"])
        self.assertEqual(result["summary"]["retained_findings"],
                         gate["worsened_retained_limits"]+gate["retained_limits_not_worsened"]
                         +gate["changed_unscored_retained"]+gate["unchanged_unscored_retained"])
        self.assertEqual(gate["triggering_findings"],gate["new_findings"]+
                         gate["worsened_retained_limits"]+gate["changed_unscored_retained"])
        self.assertEqual(gate["worsened_retained_limits"],len(gate["worsened_limits"]))
        self.assertEqual(gate["changed_unscored_retained"],len(gate["changed_unscored_details"]))
        self.assertIs(False,result["counting"]["store_acceptance_checked"])
        self.assertIs(False,result["cross_draft_content_compared"])
        status,text,err=self.cli(command,before,after,"--fail-on="+GATE)
        self.assertEqual((expected_exit,b""),(status,err))
        self.assertEqual((status,text,err),self.cli(command,before,after,"--output=text","--fail-on="+GATE))
        self.assertIn(f"After status: {result['status']} ({gate['after_findings']} local findings).".encode(),text)
        self.assertIn(f"Gate exit code: {expected_exit} ({gate['triggering_findings']} triggering findings).".encode(),text)
        self.assertIn(b"not a clean draft or store approval",text)
        self.assertIn(b"Unscored findings have no measured severity",text)
        self.assertNotIn(b"PRIVATE_PATH",text)
        self.assertNotIn(b"PRIVATE_COPY",text)
        # Default text is preserved when the opt-in section is removed.
        start=text.index(b"\nLocal exit gate:")
        end=text.index(b"\nComparison scope:",start)
        self.assertEqual(self.cli(command,before,after)[1],text[:start]+text[end:])
        self.assertEqual(previous,snapshot(self.base))
        return result,gate

    def test_checked_in_gradual_cleanup_and_numeric_worsening(self):
        base=ROOT/"examples/gate/before.json"
        better=ROOT/"examples/gate/improved.json"
        worse=ROOT/"examples/gate/worsened.json"
        result,gate=self.gated("compare",base,better,0)
        self.assertEqual("findings",result["status"])
        self.assertEqual(2,gate["after_findings"])
        self.assertEqual(1,gate["retained_limits_not_worsened"])
        self.assertEqual(1,gate["unchanged_unscored_retained"])
        result,gate=self.gated("compare",base,worse,1)
        self.assertEqual(0,gate["new_findings"])
        self.assertEqual(1,gate["worsened_retained_limits"])
        self.assertEqual({"code":"OVER_LIMIT","store":"google_play","locale":"en-US","field":"app_name",
                          "peer_store":None,"peer_locale":None,"budget_unit":"code_points",
                          "before_distance":3,"after_distance":4,"distance_increase":1},gate["worsened_limits"][0])
        self.gated("compare",worse,base,0)

    def test_new_identity_and_existing_findings_are_not_hidden(self):
        bad=ROOT/"examples/findings.json";good=ROOT/"examples/clean.json"
        result,gate=self.gated("compare",bad,bad,0)
        self.assertEqual("findings",result["status"])
        self.assertEqual(10,gate["after_findings"])
        self.assertEqual(3,gate["retained_limits_not_worsened"])
        self.assertEqual(7,gate["unchanged_unscored_retained"])
        self.assertEqual(0,gate["triggering_findings"])
        result,gate=self.gated("compare",good,bad,1)
        self.assertEqual(10,gate["new_findings"])
        self.assertEqual(10,gate["triggering_findings"])
        result,gate=self.gated("compare",bad,good,0)
        self.assertEqual("clean",result["status"])
        self.assertEqual(0,gate["after_findings"])

    def test_numeric_unit_bytes_vs_contextual_code_points_and_utf16(self):
        # App Store keyword budget uses bytes, so fewer code points can be worse.
        before=self.write(apple(keywords="a"*101))
        after=self.write(apple(keywords="가"*34))
        _,gate=self.gated("compare",before,after,1)
        row=gate["worsened_limits"][0]
        self.assertEqual(("utf8_bytes",1,2),(row["budget_unit"],row["before_distance"],row["after_distance"]))
        self.gated("compare",after,before,0)
        # Google name budget uses code points, not UTF-8 bytes or UTF-16 units.
        before=self.write(google(name="x"*31))
        after=self.write(google(name="🙂"*31))
        result,gate=self.gated("compare",before,after,0)
        row=next(r for r in result["fields"] if r["field"]=="app_name")
        self.assertEqual((0,31,93),tuple(row["delta"][k] for k in ("code_points","utf16_units","utf8_bytes")))
        self.assertEqual(1,gate["retained_limits_not_worsened"])
        self.assertEqual(0,gate["worsened_retained_limits"])
        # Largest scalar count permitted by the parser, exact distance.
        before=self.write(google(full="x"*4001))
        after=self.write(google(full="x"*64000))
        _,gate=self.gated("compare",before,after,1)
        self.assertEqual((1,60000,59999),tuple(gate["worsened_limits"][0][k] for k in
            ("before_distance","after_distance","distance_increase")))

    def test_under_limit_equal_and_blank_missing_transitions(self):
        low=self.write(apple(name="a"))
        same=self.write(apple(name="🙂"))
        blank=self.write(apple(name=""))
        missing=self.write(apple(name=None))
        fixed=self.write(apple(name="OK"))
        _,gate=self.gated("compare",low,same,0)
        self.assertEqual(1,gate["retained_limits_not_worsened"])
        # With minimum two, one nonblank code point is the only current
        # UNDER_LIMIT distance; zero is a distinct BLANK_FIELD identity.
        for before,after,new_code in ((low,blank,"BLANK_FIELD"),(blank,low,"UNDER_LIMIT"),
                                      (blank,missing,"MISSING_FIELD")):
            result,gate=self.gated("compare",before,after,1)
            self.assertEqual([new_code],[r["code"] for r in result["findings"]["new"]])
            self.assertEqual(1,gate["new_findings"])
        result,gate=self.gated("compare",low,fixed,0)
        self.assertEqual(0,gate["after_findings"])

    def test_decrease_total_but_numeric_regression_still_fails(self):
        old=google(name="x"*31,short="",full=None)
        new=google(name="x"*32,short="Brief",full="Copy")
        before,after=self.write(old),self.write(new)
        result,gate=self.gated("compare",before,after,1)
        self.assertLess(result["summary"]["after_findings"],result["summary"]["before_findings"])
        self.assertEqual(0,gate["new_findings"])
        self.assertEqual(1,gate["worsened_retained_limits"])

    def test_unscored_predicates_and_changed_detail_fallback(self):
        before=self.write(google(name="PRIVATE_COPY\n",short="a\x00"))
        after=self.write(google(name="PRIVATE_COPY\n\n",short="a\x00\x00"))
        result,gate=self.gated("compare",before,after,0)
        self.assertEqual(2,gate["unchanged_unscored_retained"])
        self.assertEqual({"SINGLE_LINE_BREAK","CONTROL_CHARACTER"},{r["code"] for r in result["findings"]["retained"]})
        # The current local profile emits fixed nonnumeric details. Exercise
        # the conservative future-detail fallback on an internally generated
        # report model, not a user-supplied report or an invented CLI finding.
        from storecopy_doctor.compare import with_regression_gate
        internal=copy.deepcopy(result)
        internal["findings"]["retained"][0]["after_detail"]="Synthetic changed internal diagnostic."
        extended=with_regression_gate(internal)
        self.assertNotIn("gate",internal)
        self.assertEqual(1,extended["gate"]["exit_code"])
        self.assertEqual(1,extended["gate"]["changed_unscored_retained"])
        self.assertEqual(1,extended["gate"]["unchanged_unscored_retained"])
        self.assertEqual(1,extended["gate"]["triggering_findings"])
        self.assertEqual(extended["gate"]["changed_unscored_details"][0]["code"],
                         internal["findings"]["retained"][0]["code"])

    def test_compare_files_matches_inline_and_order_is_deterministic(self):
        old=google(name="x"*31,short="",full="Draft")
        new=google(name="x"*32,short="Brief",full=None)
        before,after=self.write(old),self.write(new)
        a,b=self.filemap(old),self.filemap(new)
        self.assertEqual(self.cli("compare",before,after,"--fail-on="+GATE,"--output=json"),
                         self.cli("compare-files",a,b,"--fail-on="+GATE,"--output=json"))
        result,gate=self.gated("compare-files",a,b,1)
        self.assertEqual((1,1,2),(gate["new_findings"],gate["worsened_retained_limits"],gate["triggering_findings"]))
        reordered=b.parent/"reordered.json"
        reordered.write_bytes(wire(reverse_objects(json.loads(b.read_bytes()))))
        self.assertEqual(self.cli("compare-files",a,b,"--fail-on="+GATE,"--output=json"),
                         self.cli("compare-files",a,reordered,"--fail-on="+GATE,"--output=json"))
        self.gated("compare-files",b,a,1)  # a previous blank is a new identity, not silent improvement.

    def test_atomic_scope_invalid_input_and_option_refusals(self):
        before=self.write(google())
        changed=google();changed["stores"]["google_play"]["required_locales"].append("ja-JP")
        after=self.write(changed)
        for command,a,b in (("compare",before,after),("compare-files",self.filemap(google()),self.filemap(changed))):
            for x,y in ((a,b),(b,a)):
                self.assertEqual(self.cli(command,x,y,"--output=json"),
                                 self.cli(command,x,y,"--fail-on="+GATE,"--output=json"))
        malformed=self.write(b"{PRIVATE_COPY")
        for x,y in ((before,malformed),(malformed,before)):
            expected=self.cli("compare",x,y,"--output=json")
            actual=self.cli("compare",x,y,"--fail-on="+GATE,"--output=json")
            self.assertEqual(expected,actual)
            self.assertEqual((2,b""),actual[:2])
            self.assertNotIn(b"PRIVATE_COPY",actual[2])
        good=self.filemap(google())
        bad=self.filemap(google())
        model=json.loads(bad.read_bytes())
        late=model["stores"]["google_play"]["listings"]["en-US"]["short_description"]
        (bad.parent/late).write_bytes(b"\xff")
        for x,y in ((good,bad),(bad,good)):
            actual=self.cli("compare-files",x,y,"--fail-on="+GATE,"--output=json")
            self.assertEqual(self.cli("compare-files",x,y,"--output=json"),actual)
            self.assertEqual((2,b""),actual[:2])
            self.assertNotIn(b"PRIVATE_PATH",actual[2])
        for args in (("check",before,"--fail-on="+GATE),("check-files",good,"--fail-on=after"),
                     ("compare",before,before,"--fail-on"),("compare",before,before,"--fail-on=new"),
                     ("compare",before,before,"--fail-on="+GATE,"--fail-on=after"),
                     ("compare-files",good,good,"--fail-on="+GATE,"--output=html"),
                     ("compare",before,before,"--fail-on=PRIVATE_PATH")):
            self.assertEqual((2,b"",b"Invalid arguments. See --help.\n"),self.cli(*args))
        expected=self.cli("compare",before,before,"--fail-on="+GATE,"--output=json")
        self.assertEqual(expected,self.cli("compare","--fail-on="+GATE,"--output=json","--",before,before))
        self.assertEqual(expected,self.cli("compare",before,"--fail-on",GATE,before,"--output=json"))

    def test_output_failure_remains_exit_two(self):
        before=self.write(google(name="x"*31))
        if Path("/dev/full").exists():
            with open("/dev/full","wb") as sink:
                type(self).calls+=1
                p=subprocess.run([sys.executable,"-B","-m","storecopy_doctor","compare",str(before),str(before),
                                  "--fail-on="+GATE,"--output=json"],cwd=ROOT,stdout=sink,stderr=subprocess.PIPE,timeout=30)
            self.assertEqual((2,b"Could not write output.\n"),(p.returncode,p.stderr))


if __name__=="__main__":
    unittest.main()
