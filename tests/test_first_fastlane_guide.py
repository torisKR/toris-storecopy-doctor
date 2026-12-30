"""Replay the real first-use guide off the source tree, including map alias pitfalls."""
import json
import os
from pathlib import Path
import re
import shlex
import shutil
import subprocess
import sys
import tempfile
import unittest
import zipfile


ROOT = Path(__file__).resolve().parents[1]
GUIDE = ROOT / "docs/FIRST_FASTLANE_CHECK.md"
SECTIONS = ("setup", "version", "before", "edit", "after", "gate", "restore",
            "sharedarchive", "sharedsource")
MAP_COMMAND = "python -B -c"
EXPECTED_FINDINGS = (
    ("OVER_LIMIT", "app_store", "ko", "keywords"),
    ("OVER_LIMIT", "google_play", "ko-KR", "short_description"),
)


def snapshot(root, include_times=True):
    return {
        p.relative_to(root).as_posix(): (
            (p.stat().st_mtime_ns, p.read_bytes()) if include_times else p.read_bytes()
        )
        for p in root.rglob("*") if p.is_file()
    }


def identities(findings):
    return tuple((row["code"], row["store"], row["locale"], row["field"]) for row in findings)


class FirstFastlaneGuide(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        text = GUIDE.read_text(encoding="utf-8")
        sections = re.findall(r"<!-- tested: ([a-z]+) -->\n```sh\n(.*?)\n```", text, re.S)
        if tuple(name for name, _ in sections) != SECTIONS:
            raise AssertionError("The documented executable stages changed")
        cls.commands = {name: [shlex.split(line) for line in block.splitlines() if line.strip()]
                        for name, block in sections}

    def setUp(self):
        tmp = tempfile.TemporaryDirectory(prefix="storecopy first use 한글 ")
        self.addCleanup(tmp.cleanup)
        self.parent = Path(tmp.name).resolve()
        self.donor = self.parent / "fresh checkout"
        self.donor.mkdir()
        shutil.copytree(ROOT / "storecopy_doctor", self.donor / "storecopy_doctor")
        shutil.copytree(ROOT / "scripts", self.donor / "scripts")
        shutil.copytree(ROOT / "examples/fastlane", self.donor / "examples/fastlane")
        shutil.copytree(ROOT / "examples/shared-apple", self.donor / "examples/shared-apple")
        shutil.copyfile(ROOT / "LICENSE", self.donor / "LICENSE")
        self.app = self.parent / "storecopy-first-use"
        self.env = dict(os.environ)
        self.env.pop("PYTHONPATH", None)
        self.env["PYTHONDONTWRITEBYTECODE"] = "1"

    def call(self, args, cwd, expected=0):
        self.assertEqual(args[0], "python")
        result = subprocess.run([sys.executable, *args[1:]], cwd=cwd, env=self.env,
                                capture_output=True, timeout=30)
        self.assertEqual(result.returncode, expected, (args, result.stdout, result.stderr))
        self.assertEqual(result.stderr, b"")
        self.assertNotIn(str(self.parent).encode("utf-8"), result.stdout)
        return result.stdout

    def stage(self, name, codes, cwd=None):
        args = self.commands[name]
        self.assertEqual(len(args), len(codes))
        return [self.call(cmd, cwd or self.app, code) for cmd, code in zip(args, codes)]

    def test_documented_portable_recipe_regression_snapshot_and_restore(self):
        source_before = snapshot(self.donor)
        shared_source = self.stage("sharedsource", [0, 0], cwd=self.donor)
        self.assertEqual(source_before, snapshot(self.donor))
        self.stage("setup", [0, 0], cwd=self.donor)
        self.assertEqual(source_before, snapshot(self.donor))
        archive = self.app / "storecopy-doctor.pyz"
        archive_bytes = archive.read_bytes()
        # Confirm actual archive members, not a sibling import or external
        # script. Existing zipapp unit tests cover the full fixed allowlist.
        with zipfile.ZipFile(archive) as z:
            self.assertIsNone(z.testzip())
            self.assertIn("__main__.py", z.namelist())
            for member in z.namelist():
                if member != "__main__.py":
                    self.assertEqual(z.read(member), (self.donor / member).read_bytes())
            self.assertNotIn("examples/fastlane/config.json", z.namelist())
            self.assertNotIn("examples/shared-apple/config.json", z.namelist())
        shutil.rmtree(self.donor)
        self.assertFalse(self.donor.exists())
        self.assertRegex(self.stage("version", [0])[0].strip(), rb"^[0-9]+\.[0-9]+\.[0-9]+$")
        before = self.app / "before/fastlane"
        after = self.app / "after/fastlane"
        frozen_metadata = snapshot(before / "metadata")
        self.assertEqual(snapshot(before / "metadata", False), snapshot(after / "metadata", False))
        self.assertEqual(before.joinpath("config.json").read_bytes(), after.joinpath("config.json").read_bytes())

        clean = json.loads(self.stage("before", [0, 0])[1])
        self.assertEqual((clean["summary"]["listings"], clean["summary"]["fields_measured"],
                          clean["summary"]["findings"]), (2, 9, 0))
        self.assertEqual(clean["findings"], [])
        frozen_before = snapshot(before)

        # An apparent "before" map saved in the mutable after tree is not
        # a snapshot. Save it before editing to demonstrate the pitfall.
        before_map_cmd = self.commands["before"][0]
        self.assertTrue(" ".join(before_map_cmd).startswith(MAP_COMMAND))
        self.assertEqual(before_map_cmd[-2:], ["before/fastlane/config.json", "before/fastlane/local-map.json"])
        stale_cmd = before_map_cmd[:-2] + ["after/fastlane/config.json", "after/fastlane/stale-map.json"]
        self.call(stale_cmd, self.app)
        self.assertEqual((before / "local-map.json").read_bytes(), (after / "stale-map.json").read_bytes())

        # Replay the user-facing synthetic modification and check exactly.
        self.stage("edit", [0])
        self.assertEqual(frozen_metadata, snapshot(before / "metadata"))
        after_text = self.stage("after", [0, 1])[1]
        self.assertIn(b"[OVER_LIMIT] app_store / ko / keywords: Local utf8_bytes count 102 exceeds maximum 100.", after_text)
        self.assertIn(b"[OVER_LIMIT] google_play / ko-KR / short_description: Local code_points count 81 exceeds maximum 80.", after_text)
        self.assertNotIn(("가" * 34).encode("utf-8"), after_text)
        self.assertEqual((after / "stale-map.json").read_bytes(), (after / "local-map.json").read_bytes())
        after_check = json.loads(self.call(
            ["python", "-B", "storecopy-doctor.pyz", "check-files", "after/fastlane/local-map.json",
             "--output", "json"], self.app, 1))
        self.assertEqual(identities(after_check["findings"]), EXPECTED_FINDINGS)
        fields = {(r["store"], r["field"]): r for r in after_check["fields"]}
        apple = fields["app_store", "keywords"]
        play = fields["google_play", "short_description"]
        self.assertEqual((apple["code_points"], apple["utf8_bytes"], apple["max"], apple["budget_unit"]),
                         (34, 102, 100, "utf8_bytes"))
        self.assertEqual((play["code_points"], play["utf8_bytes"], play["max"], play["budget_unit"]),
                         (81, 243, 80, "code_points"))

        gate = json.loads(self.stage("gate", [1])[0])
        self.assertEqual((gate["summary"]["before_findings"], gate["summary"]["after_findings"],
                          gate["summary"]["new_findings"], gate["gate"]["triggering_findings"],
                          gate["gate"]["exit_code"]), (0, 2, 2, 2, 1))
        self.assertIs(gate["cross_draft_content_compared"], False)
        self.assertEqual(identities(gate["findings"]["new"]), EXPECTED_FINDINGS)

        # Different maps in the same edited tree give retained findings,
        # not a regression snapshot. This intentional gate0 is not clean.
        stale = json.loads(self.call(["python", "-B", "storecopy-doctor.pyz",
                                      "compare-files", "after/fastlane/stale-map.json",
                                      "after/fastlane/local-map.json", "--fail-on",
                                      "new-or-worsened", "--output", "json"], self.app))
        self.assertEqual((stale["summary"]["before_findings"], stale["summary"]["after_findings"],
                          stale["summary"]["retained_findings"], stale["gate"]["exit_code"]),
                         (2, 2, 2, 0))
        self.assertEqual(identities(stale["findings"]["retained"]), EXPECTED_FINDINGS)
        self.assertEqual(stale["status"], "findings")

        # The direct map helper refuses to overwrite the existing file.
        original_map = (before / "local-map.json").read_bytes()
        attempted = subprocess.run([sys.executable, *before_map_cmd[1:]], cwd=self.app,
                                   env=self.env, capture_output=True, timeout=30)
        self.assertNotEqual(attempted.returncode, 0)
        self.assertEqual((before / "local-map.json").read_bytes(), original_map)

        restored = self.stage("restore", [0, 0, 0])
        self.assertEqual(json.loads(restored[1])["summary"]["findings"], 0)
        result = json.loads(restored[2])
        self.assertEqual((result["summary"]["before_findings"], result["summary"]["after_findings"],
                          result["gate"]["exit_code"]), (0, 0, 0))
        self.assertEqual(frozen_before, snapshot(before))
        self.assertEqual(snapshot(before / "metadata", False), snapshot(after / "metadata", False))
        self.assertEqual(archive.read_bytes(), archive_bytes)
        self.assertFalse(self.donor.exists())

        shared = self.app / "shared-apple"
        shared_before = snapshot(shared)
        self.assertEqual(len(shared_before), 6)
        config = json.loads((shared / "config.json").read_bytes())
        listings = config["stores"]["app_store"]["listings"]
        self.assertEqual(len(listings), 2)
        for key, name in (("app_name", "name.txt"), ("keywords", "keywords.txt"),
                          ("whats_new", "release_notes.txt")):
            self.assertEqual({listing[key] for listing in listings.values()},
                             {"metadata/default/" + name})
        self.assertEqual({"metadata/en-US/description.txt", "metadata/ko/description.txt"},
                         {listing["description"] for listing in listings.values()})
        shared_archive = self.stage("sharedarchive", [0, 0])
        self.assertEqual(shared_source, shared_archive)
        copy_report, task_report = map(json.loads, shared_archive)
        self.assertEqual((copy_report["summary"]["listings"],
                          copy_report["summary"]["fields_measured"],
                          copy_report["summary"]["findings"]), (2, 8, 0))
        self.assertEqual((task_report["summary"]["required_field_slots"],
                          task_report["summary"]["present_nonblank_slots"],
                          task_report["summary"]["tasks"],
                          task_report["summary"]["original_findings"]), (8, 8, 0, 0))
        self.assertEqual(copy_report["findings"], [])
        self.assertEqual(task_report["tasks"], [])
        self.assertEqual(shared_before, snapshot(shared))
        self.assertEqual(archive.read_bytes(), archive_bytes)
        self.assertFalse(self.donor.exists())


if __name__ == "__main__":
    unittest.main()
