"""Real offline CLI contracts for one explicit Android release-note version."""

import copy
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest


ROOT = Path(__file__).resolve().parents[1]
COMMAND = "check-android-release-notes"
EXAMPLE = ROOT / "examples/android-release-notes"


def snapshot(root):
    return {p.relative_to(root).as_posix(): (p.stat().st_mtime_ns, p.read_bytes())
            for p in root.rglob("*") if p.is_file() and not p.is_symlink()}


class AndroidReleaseNoteContract(unittest.TestCase):
    calls = 0

    @classmethod
    def tearDownClass(cls):
        print(f"StoreCopy Android release notes: {cls.calls} actual CLI subprocesses.")

    def setUp(self):
        tmp = tempfile.TemporaryDirectory(prefix="storecopy-release-private-")
        self.addCleanup(tmp.cleanup)
        self.base = Path(tmp.name).resolve()
        self.meta = self.base / "PRIVATE_PATH_metadata"
        self.meta.mkdir()
        self.config = self.base / "PRIVATE_PATH_config.json"
        self.data = {"release_notes_schema_version": 1,
                     "metadata_path": self.meta.name, "version_code": 42,
                     "required_locales": ["ko-KR", "en-US"]}
        self.save()

    def save(self, data=None):
        self.config.write_text(json.dumps(self.data if data is None else data), encoding="ascii")

    def locale(self, locale):
        path = self.meta / locale
        path.mkdir(parents=True, exist_ok=True)
        return path

    def leaf(self, locale, filename, value):
        parent = self.locale(locale) / "changelogs"
        parent.mkdir(exist_ok=True)
        path = parent / filename
        path.write_bytes(value.encode("utf-8") if type(value) is str else value)
        return path

    def process(self, *args, launcher=None, cwd=ROOT):
        type(self).calls += 1
        result = subprocess.run(
            (launcher or [sys.executable, "-B", "-m", "storecopy_doctor"])
            + list(map(str, args)), cwd=cwd, capture_output=True, timeout=30)
        for private in (b"PRIVATE_PATH", b"PRIVATE_COPY", b"Traceback",
                        str(self.base).encode("utf-8")):
            self.assertNotIn(private, result.stdout + result.stderr)
        return result.returncode, result.stdout, result.stderr

    def report(self, status=0, path=None, launcher=None):
        result = self.process(COMMAND, path or self.config, "--output=json", launcher=launcher)
        self.assertEqual(status, result[0], result)
        self.assertEqual(b"", result[2])
        self.assertTrue(result[1].endswith(b"\n"))
        self.assertNotIn(b"\r\n", result[1])
        self.assertLess(len(result[1]), 64 * 1024)
        report = json.loads(result[1])
        self.assertEqual("android_release_notes", report["report_type"])
        self.assertEqual("clean" if status == 0 else "findings", report["status"])
        self.assertIs(report["store_acceptance_checked"], False)
        self.assertEqual((500, "code_points"), (report["max"], report["budget_unit"]))
        self.assertEqual(len(report["findings"]), report["summary"]["findings"])
        self.assertEqual(sorted(r["locale"] for r in report["locales"]),
                         [r["locale"] for r in report["locales"]])
        return report, result

    def refusal(self, contains=None, *argv):
        before = self.config.read_bytes() if self.config.is_file() else None
        result = self.process(COMMAND, *(argv or (self.config, "--output", "json")))
        self.assertEqual((2, b""), result[:2], result)
        self.assertTrue(result[2].endswith(b"\n"))
        if contains is not None:
            self.assertIn(contains, result[2])
        if before is not None:
            self.assertEqual(before, self.config.read_bytes())
        return result

    def rows(self, report):
        return {r["locale"]: r for r in report["locales"]}

    def findings(self, report):
        return [(r["locale"], r["code"]) for r in report["findings"]]

    def test_documented_two_policies_and_sorted_summary(self):
        strict, _ = self.report(1, EXAMPLE / "exact.json")
        self.assertEqual([("en-US", "MISSING_VERSION_NOTE")], self.findings(strict))
        allowed, _ = self.report(0, EXAMPLE / "allow-default.json")
        self.assertEqual((1, 1, 0),
            tuple(allowed["summary"][k] for k in ("version_selected", "default_selected", "findings")))
        self.assertEqual("version", self.rows(allowed)["ko-KR"]["selection"])
        self.assertEqual("default", self.rows(allowed)["en-US"]["selection"])
        self.assertEqual(42, allowed["version_code"])

    def test_each_distinct_missing_state_and_null_counts(self):
        self.data["required_locales"] = ["ja-JP", "fr-FR", "ko-KR", "en-US"]
        self.save()
        self.locale("fr-FR")
        (self.locale("ja-JP") / "changelogs").mkdir()
        self.leaf("ko-KR", "42.txt", "PRIVATE_COPY_001")
        before = snapshot(self.base)
        report, output = self.report(1)
        self.assertEqual([("en-US", "MISSING_LOCALE"),
                          ("fr-FR", "MISSING_CHANGELOG_DIRECTORY"),
                          ("ja-JP", "MISSING_VERSION_NOTE")], self.findings(report))
        rows = self.rows(report)
        for label, state in (("en-US", "locale_missing"), ("fr-FR", "changelog_directory_missing"),
                             ("ja-JP", "version_missing")):
            self.assertEqual(state, rows[label]["state"])
            self.assertEqual([None] * 4, [rows[label][key] for key in
                             ("selection", "code_points", "utf16_units", "utf8_bytes")])
        self.assertEqual((4, 1, 0, 1, 1, 1, 0, 0, 3), tuple(report["summary"].values()))
        self.data["required_locales"].reverse()
        self.save()
        reordered, second = self.report(1)
        self.assertEqual(output, second)
        self.assertEqual(report, reordered)
        self.data["required_locales"].reverse()
        self.save()
        before.pop(self.config.name)
        after = snapshot(self.base); after.pop(self.config.name)
        self.assertEqual(before, after)

    def test_exact_precedence_blank_shadows_and_only_explicit_fallback(self):
        exact = self.leaf("ko-KR", "42.txt", " \t\r\n\u2003")
        self.leaf("ko-KR", "default.txt", "PRIVATE_COPY_GOOD")
        self.leaf("en-US", "default.txt", "PRIVATE_COPY_OTHER")
        strict, _ = self.report(1)
        self.assertEqual([("en-US", "MISSING_VERSION_NOTE"), ("ko-KR", "BLANK_NOTE")],
                         self.findings(strict))
        self.data["fallback_policy"] = "allow-default"; self.save()
        allowed, _ = self.report(1)
        self.assertEqual([("ko-KR", "BLANK_NOTE")], self.findings(allowed))
        rows = self.rows(allowed)
        self.assertEqual(("version", "blank", 5),
                         tuple(rows["ko-KR"][k] for k in ("selection", "state", "code_points")))
        self.assertEqual(("default", "present"),
                         tuple(rows["en-US"][k] for k in ("selection", "state")))
        exact.unlink()
        allowed, _ = self.report()
        self.assertEqual(2, allowed["summary"]["default_selected"])
        (self.meta / "en-US/changelogs/default.txt").write_bytes(b"")
        blank, _ = self.report(1)
        self.assertEqual([("en-US", "BLANK_NOTE")], self.findings(blank))
        self.assertEqual("default", self.rows(blank)["en-US"]["selection"])

    def test_raw_unicode_multiline_exact_and_over_budget(self):
        self.data["required_locales"] = ["ko-KR"]; self.save()
        # 500 code points across non-BMP, combining, ZWJ, CRLF and whitespace.
        unit = "한\U0001f469\u200d\U0001f4bbe\u0301\r\n"
        exact = "PRIVATE_COPY_" + unit * 60
        exact += "a" * (500 - len(exact))
        path = self.leaf("ko-KR", "42.txt", exact)
        for value in (exact, exact + " ", "\r\n" + "x" * 498, " " * 501):
            with self.subTest(length=len(value), blank=not value.strip()):
                path.write_bytes(value.encode("utf-8"))
                before = snapshot(self.base)
                status = int(not value.strip() or len(value) > 500)
                report, _ = self.report(status)
                row = self.rows(report)["ko-KR"]
                self.assertEqual((len(value), len(value.encode("utf-16-le")) // 2,
                                  len(value.encode("utf-8"))),
                                 tuple(row[k] for k in ("code_points", "utf16_units", "utf8_bytes")))
                expected = []
                if not value.strip():
                    expected.append(("ko-KR", "BLANK_NOTE"))
                if len(value) > 500:
                    expected.append(("ko-KR", "OVER_LIMIT"))
                self.assertEqual(expected, self.findings(report))
                text = self.process(COMMAND, self.config)
                self.assertEqual(status, text[0])
                self.assertEqual(b"", text[2])
                self.assertIn(b"Store acceptance checked: no", text[1])
                self.assertEqual(before, snapshot(self.base))

    def test_ignored_history_fallback_and_unlisted_no_scan_or_network(self):
        self.data["required_locales"] = ["ko-KR", "en-US"]
        self.data["fallback_policy"] = "allow-default"; self.save()
        exact = self.leaf("ko-KR", "42.txt", "PRIVATE_COPY_ORDINARY")
        fallback = self.leaf("en-US", "default.txt", "PRIVATE_COPY_FALLBACK")
        self.leaf("ko-KR", "default.txt", b"\xffPRIVATE_COPY")
        self.leaf("ko-KR", "41.txt", b"x" * 300000)
        self.leaf("ja-JP", "42.txt", b"\xffPRIVATE_COPY")
        expected, ordinary = self.report()
        # In an actual subprocess, forbid opening other metadata leaves, any
        # directory enumeration in the metadata tree, and socket activity.
        driver = """
import os,sys
from pathlib import Path
root=Path(sys.argv[1]); approved={Path(sys.argv[2]),Path(sys.argv[3])}
sys.argv=["storecopy_doctor",*sys.argv[4:]]
def audit(event,args):
    if event.startswith("socket."):
        raise RuntimeError("unexpected networking")
    if event in ("open","os.scandir","os.listdir"):
        value=args[0] if args else None
        if isinstance(value,(str,bytes,os.PathLike)):
            path=Path(os.fsdecode(value))
            if path==root or root in path.parents:
                if event!="open" or path not in approved:
                    raise RuntimeError("unexpected metadata access")
sys.addaudithook(audit)
from storecopy_doctor.cli import main
raise SystemExit(main())
"""
        got, guarded = self.report(launcher=[sys.executable, "-B", "-c", driver,
                                             str(self.meta), str(exact), str(fallback)])
        self.assertEqual(expected, got)
        self.assertEqual(ordinary, guarded)

    def test_invalid_selected_content_and_no_partial_fallback(self):
        self.data["fallback_policy"] = "allow-default"; self.save()
        self.leaf("en-US", "42.txt", "PRIVATE_COPY_GOOD")
        self.leaf("ko-KR", "default.txt", "PRIVATE_COPY_FALLBACK")
        for value, expected in ((b"\xef\xbb\xbfPRIVATE_COPY", b"BOM"),
                                 (b"\xffPRIVATE_COPY", b"valid UTF-8"),
                                 (b"\xed\xa0\x80", b"valid UTF-8"),
                                 (b"x" * 64001, b"64000"),
                                 (b"x" * 256001, b"256000")):
            with self.subTest(expected=expected):
                self.leaf("ko-KR", "42.txt", value)
                before = snapshot(self.base)
                self.refusal(expected)
                self.assertEqual(before, snapshot(self.base))
        # Missing exact, invalid selected fallback is also a refusal.
        (self.meta / "ko-KR/changelogs/42.txt").unlink()
        self.leaf("ko-KR", "default.txt", b"\xffPRIVATE_COPY")
        self.refusal(b"valid UTF-8")
        # Exact-only need not even read a malformed default.
        self.data["fallback_policy"] = "exact-only"; self.save()
        report, _ = self.report(1)
        self.assertEqual([("ko-KR", "MISSING_VERSION_NOTE")], self.findings(report))

    def test_unreadable_exact_not_replaced_by_fallback(self):
        self.data["required_locales"] = ["ko-KR"]
        self.data["fallback_policy"] = "allow-default"; self.save()
        exact = self.leaf("ko-KR", "42.txt", "PRIVATE_COPY_ORDINARY")
        self.leaf("ko-KR", "default.txt", "PRIVATE_COPY_FALLBACK")
        # Portable simulated access error at the actual CLI's open boundary.
        # This avoids elevated-user and Windows chmod differences.
        driver = """
import os,sys
from pathlib import Path
blocked=Path(sys.argv[1]);sys.argv=["storecopy_doctor",*sys.argv[2:]]
def audit(event,args):
    if event=="open" and isinstance(args[0],(str,bytes,os.PathLike)):
        if Path(os.fsdecode(args[0]))==blocked:
            raise PermissionError("PRIVATE_PATH")
sys.addaudithook(audit)
from storecopy_doctor.cli import main
raise SystemExit(main())
"""
        result = self.process(COMMAND, self.config, "--output=json",
                              launcher=[sys.executable, "-B", "-c", driver, str(exact)])
        self.assertEqual((2, b""), result[:2])
        self.assertIn(b"could not read referenced text", result[2])

    def test_refuse_nonregular_directory_hardlink_and_linked_paths(self):
        self.data["required_locales"] = ["ko-KR"]
        self.data["fallback_policy"] = "allow-default"
        self.save()
        exact = self.leaf("ko-KR", "42.txt", "PRIVATE_COPY")
        default = self.leaf("ko-KR", "default.txt", "PRIVATE_COPY_OK")
        exact.unlink()
        exact.mkdir()
        self.refusal(b"unlinked regular file")
        exact.rmdir()
        target = self.base / "PRIVATE_PATH_external.txt"
        target.write_bytes(b"PRIVATE_COPY")
        try:
            os.link(target, exact)
        except (OSError, NotImplementedError):
            pass
        else:
            self.refusal(b"unlinked regular file")
            exact.unlink()
        if hasattr(os, "mkfifo"):
            try:
                os.mkfifo(exact)
            except OSError:
                pass
            else:
                self.refusal(b"unlinked regular file")
                exact.unlink()
        try:
            exact.symlink_to(target)
        except (OSError, NotImplementedError):
            return  # Link creation may require privileges on Windows.
        self.refusal(b"unlinked regular file"); exact.unlink()
        exact.symlink_to(self.base / "absent")
        self.refusal(b"unlinked regular file"); exact.unlink()
        default.unlink(); default.symlink_to(target)
        self.refusal(b"unlinked regular file"); default.unlink()
        # A linked ancestor must be rejected before leaf selection.
        notes = exact.parent
        notes.rmdir()
        outside = self.base / "PRIVATE_PATH_notes"
        outside.mkdir()
        (outside / "42.txt").write_bytes(b"PRIVATE_COPY")
        try:
            notes.symlink_to(outside, target_is_directory=True)
        except (OSError, NotImplementedError):
            return
        self.refusal(b"ordinary and unlinked")
        notes.unlink()
        self.meta.rename(self.base / "moved")
        self.meta.symlink_to(self.base / "moved", target_is_directory=True)
        self.refusal(b"ordinary and unlinked")

    def test_config_schema_path_and_version_boundaries(self):
        self.leaf("ko-KR", "42.txt", "PRIVATE_COPY")
        self.leaf("en-US", "42.txt", "PRIVATE_COPY")
        for key, values in (
            ("release_notes_schema_version", [True, "1", 0, 2]),
            ("metadata_path", ["", "..", "/absolute", "a/..", "a//b", "a\\b",
                               "CON", "x.", "x" * 129, "/".join(["x"] * 14),
                               "a" * 120 + "/" + "b" * 120 + "/" + "c" * 120 + "/" + "d" * 120 + "/long-tail",
                               1]),
            ("version_code", [True, False, 0, -1, 2_100_000_001, "42", "042", "\u0664\u0662"]),
            ("required_locales", [None, [], ["en-US", "en-US"], ["en_US"], ["../x"], ["con"],
                                  ["aa"] * 65, ["en-us"], [1]]),
            ("fallback_policy", [None, True, [], "default", "ALLOW-DEFAULT"]),
        ):
            for value in values:
                with self.subTest(key=key, value=value):
                    data = copy.deepcopy(self.data); data[key] = value; self.save(data)
                    self.refusal()
        for key in self.data:
            data = self.data.copy(); del data[key]; self.save(data); self.refusal()
        data = {**self.data, "PRIVATE_COPY": "PRIVATE_PATH"}; self.save(data); self.refusal()
        for raw in (b"{", b"\xff", b"\xef\xbb\xbf{}", b'{"version_code":1,"version_code":2}',
                    b'{"version_code":1.0}', b'{"version_code":1e2}', b'{"version_code":01}',
                    b'{"version_code":999999999999999999999999999999}', b'{"version_code":NaN}',
                    b" " * (4 * 1024 * 1024 + 1)):
            self.config.write_bytes(raw); self.refusal()
        for version in (1, 2_100_000_000):
            data = {**self.data, "version_code": version}
            self.save(data)
            self.leaf("ko-KR", f"{version}.txt", "PRIVATE_COPY")
            self.leaf("en-US", f"{version}.txt", "PRIVATE_COPY")
            report, _ = self.report()
            self.assertEqual(version, report["version_code"])
        data = {**self.data, "metadata_path": "missing"}
        self.save(data); self.refusal(b"existing ordinary directory")
        self.save()
        for argv in (
            (self.config, "--output", "html"), (self.config, "--output=csv"),
            (self.config, "--output=line-review-json"), (self.config, "--fail-on=after"),
            (self.config, "--mode=files"), (self.config, "--output=json", "--output=text"),
            (self.config, self.config), ("--output",), ("--",), ("--unknown",),
        ):
            self.refusal(b"Invalid arguments", *argv)
        help_result = self.process(COMMAND, "--help")
        self.assertEqual(0, help_result[0])
        self.assertIn(COMMAND.encode(), help_result[1])
        special = self.base / "-local.json"; special.write_bytes(self.config.read_bytes())
        actual = self.process(COMMAND, "--output=json", "--", special.name, cwd=self.base,
                              launcher=[sys.executable, "-B", str(self._archive())])
        _, ordinary = self.report()
        self.assertEqual(ordinary, actual)

    def _archive(self):
        archive = self.base / "storecopy-test.pyz"
        r = subprocess.run([sys.executable, "-B", str(ROOT / "scripts/build_zipapp.py"),
                            "--output", str(archive)], cwd=ROOT, capture_output=True, timeout=30)
        self.assertEqual((0, b"", b""), (r.returncode, r.stdout, r.stderr))
        return archive

    def test_64_locale_output_bound_and_total_text_boundary(self):
        labels = [f"a{chr(ord('a')+i)}" for i in range(26)] + [
            f"b{chr(ord('a')+i)}" for i in range(26)] + [f"c{chr(ord('a')+i)}" for i in range(12)]
        self.data["required_locales"] = labels; self.save()
        for label in labels:
            self.leaf(label, "42.txt", " " * 501)
        report, _ = self.report(1)
        self.assertEqual(64, len(report["locales"]))
        self.assertEqual(128, len(report["findings"]))
        self.assertEqual((64, 64, 64),
                         tuple(report["summary"][k] for k in
                               ("version_selected", "blank_notes", "over_limit_notes")))
        self.data["required_locales"] = labels[:17]; self.save()
        for label in labels[:16]:
            self.leaf(label, "42.txt", "\U0001f600" * 64000)
        last = self.leaf(labels[16], "42.txt", "\U0001f600" * 24576)
        report, _ = self.report(1)
        self.assertEqual(4 * 1024 * 1024, sum(row["utf8_bytes"] for row in report["locales"]))
        with last.open("ab") as out:
            out.write(b"x")
        self.refusal(b"4 MiB aggregate")


if __name__ == "__main__":
    unittest.main()
