"""Real CLI checks for the opt-in, raw-findings-preserving line-break view."""

from collections import Counter
import copy
import hashlib
import json
from pathlib import Path
import re
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
SAMPLE = ROOT / "examples/line-review/inline.json"
FORMAT = "line-review-json"


def identity(row):
    return row["store"], row["locale"], row["field"]


def snapshot(folder):
    return {p.relative_to(folder).as_posix(): (hashlib.sha256(p.read_bytes()).hexdigest(), p.stat().st_mtime_ns)
            for p in folder.rglob("*") if p.is_file()}


def lengths(value):
    return {"blank": not value.strip(), "code_points": len(value),
            "utf16_units": len(value.encode("utf-16-le")) // 2,
            "utf8_bytes": len(value.encode("utf-8"))}


def oracle(data, raw):
    # Independent match iterator, not the implementation's CR/LF count algorithm.
    links = {identity(f) for f in raw["findings"] if f["code"] == "SINGLE_LINE_BREAK"}
    fields = {identity(r): r for r in raw["fields"]}
    rows = []
    for store, locale, field in sorted(links):
        measured = fields[store, locale, field]
        text = data["stores"][store]["listings"][locale][field]
        sequences = list(re.finditer(r"\r\n|\r|\n", text))
        assert sequences
        matches = Counter(m.group() for m in sequences)
        projection = None
        if len(sequences) != 1:
            classification = "multiple_or_mixed"
        elif sequences[0].end() != len(text):
            classification = "nonterminal_single"
        elif sequences[0].group() == "\r":
            classification = "single_terminal_cr"
        else:
            ending = sequences[0].group()
            classification = "single_terminal_crlf" if ending == "\r\n" else "single_terminal_lf"
            changed = lengths(text[:sequences[0].start()])
            amount = changed[measured["budget_unit"]]
            state = ("blank_not_measured" if changed["blank"] else
                     "over_local_budget" if amount > measured["max"] else
                     "under_local_budget" if measured["min"] is not None and amount < measured["min"] else
                     "within_local_budget")
            projection = {"removed_code_points": len(ending), **changed, "budget_state": state}
        rows.append({"store": store, "locale": locale, "field": field,
                     "required": measured["required"], "raw": lengths(text),
                     "budget": {"unit": measured["budget_unit"], "min": measured["min"], "max": measured["max"]},
                     "cr_count": matches["\r"] + matches["\r\n"],
                     "lf_count": matches["\n"] + matches["\r\n"],
                     "crlf_count": matches["\r\n"], "line_break_sequences": len(sequences),
                     "classification": classification, "projection": projection})
    counts = Counter(f["code"] for f in raw["findings"])
    projected = sum(r["projection"] is not None for r in rows)
    return {"schema_version": 1, "report_type": "single_line_break_review", "profile": raw["profile"],
            "status": raw["status"], "store_acceptance_checked": False,
            "projection_assumption": "remove_exactly_one_terminal_lf_or_crlf_only",
            "summary": {"original_findings": len(raw["findings"]), "affected_fields": len(rows),
                        "projected_fields": projected, "without_projection": len(rows)-projected},
            "original_finding_codes": [{"code": code, "count": counts[code]} for code in sorted(counts)],
            "rows": rows}


class LineReviewContract(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory(prefix="storecopy-private-line-review ")
        self.addCleanup(tmp.cleanup)
        self.base = Path(tmp.name)
        self.index = 0

    def put(self, value):
        self.index += 1
        path = self.base / f"PRIVATE_PATH-{self.index}.json"
        path.write_bytes(value if isinstance(value, bytes) else json.dumps(value, ensure_ascii=True).encode("ascii"))
        return path

    def filemap(self, doc):
        self.index += 1
        folder = self.base / f"input-{self.index}"
        folder.mkdir()
        mapped = copy.deepcopy(doc)
        mapped["file_schema_version"] = mapped.pop("schema_version")
        n = 0
        for cfg in mapped["stores"].values():
            for values in cfg["listings"].values():
                for field, text in values.items():
                    n += 1
                    name = f"PRIVATE_PATH-{n}.txt"
                    (folder / name).write_bytes(text.encode("utf-8"))
                    values[field] = name
        path = folder / "map.json"
        path.write_text(json.dumps(mapped, ensure_ascii=True), encoding="ascii")
        return path

    def run_cli(self, *args):
        result = subprocess.run([sys.executable, "-B", "-m", "storecopy_doctor", *map(str, args)],
                                cwd=ROOT, capture_output=True, timeout=45)
        return result.returncode, result.stdout, result.stderr

    def check(self, doc, command="check", path=None):
        if path is None:
            path = self.put(doc) if command == "check" else self.filemap(doc)
        before = snapshot(self.base)
        status, raw, err = self.run_cli(command, path, "--output", "json")
        self.assertIn(status, (0, 1)); self.assertEqual(err, b"")
        result = self.run_cli(command, path, "--output", FORMAT)
        self.assertEqual((result[0], result[2]), (status, b""))
        self.assertEqual(result, self.run_cli(command, "--output="+FORMAT, "--", path))
        self.assertEqual(snapshot(self.base), before)
        actual = json.loads(result[1]); self.assertEqual(actual, oracle(doc, json.loads(raw)))
        self.assertEqual(result[1], (json.dumps(actual, ensure_ascii=True, indent=2)+"\n").encode("ascii"))
        for payload in (result[1], result[2]):
            self.assertNotIn(b"PRIVATE_COPY", payload)
            self.assertNotIn(b"PRIVATE_PATH", payload)
            self.assertNotIn(str(path).encode(), payload)
            self.assertNotIn(b'"detail"', payload)
        self.assertEqual(actual["status"], "findings" if result[0] else "clean")
        return actual, result

    def refuse(self, *args):
        got = self.run_cli(*args)
        self.assertEqual((got[0], got[1]), (2, b""), got)
        self.assertTrue(got[2].endswith(b"\n"))
        for value in (b"PRIVATE_PATH", b"PRIVATE_COPY", str(self.base).encode(), b"Traceback"):
            self.assertNotIn(value, got[2])

    def test_documented_sample_and_actual_filemap_parity(self):
        doc = json.loads(SAMPLE.read_bytes())
        actual, inline = self.check(doc, path=SAMPLE)
        other, files = self.check(doc, command="check-files")
        self.assertEqual((actual, inline), (other, files))
        self.assertEqual(actual["summary"], {"original_findings": 8, "affected_fields": 7,
                                            "projected_fields": 4, "without_projection": 3})
        rows = {identity(r): r for r in actual["rows"]}
        self.assertEqual(rows["app_store", "en-US", "app_name"]["projection"]["budget_state"],
                         "under_local_budget")
        self.assertEqual(rows["app_store", "en-US", "keywords"]["projection"]["utf8_bytes"], 99)
        self.assertEqual(rows["app_store", "en-US", "subtitle"]["projection"]["budget_state"],
                         "blank_not_measured")
        self.assertIsNone(rows["google_play", "ko-KR", "short_description"]["projection"])
        clean = self.run_cli("check", ROOT / "examples/clean.json", "--output", FORMAT)
        self.assertEqual(clean[0], 0); self.assertEqual(json.loads(clean[1])["rows"], [])
        others = self.run_cli("check-files", ROOT / "examples/files/before.json", "--output", FORMAT)
        self.assertEqual(others[0], 1)
        self.assertEqual(json.loads(others[1])["summary"], {"original_findings": 4, "affected_fields": 0,
                                                            "projected_fields": 0, "without_projection": 0})

    def test_break_sequence_positions_and_hypothetical_budget_edges(self):
        examples = ["text\n", "text\r\n", "text\r", "\ntext", "te\r\nxt", "te\rxt", "text\n\n",
                    "text\r\r\n", "\ntext\r\n", "\n", "\r\n", " \t\n", "A"*30+"\n", "A"*31+"\r\n",
                    "PRIVATE_COPY\u200b\n", "🚀\r\n", "x\x00\n", "A\n ", "single", "text\u2028", "\r"]
        labels = [f"en-{i:03d}" for i in range(len(examples))]
        doc = {"schema_version": 1, "stores": {"google_play": {"required_locales": labels,
                "listings": {loc: {"app_name": text, "short_description": "short", "full_description": "a\nparagraph\n"}
                             for loc, text in zip(labels, examples)}}}}
        model, _ = self.check(doc)
        same, _ = self.check(doc, command="check-files")
        self.assertEqual(model, same)
        cases = {r["locale"]: r for r in model["rows"]}
        self.assertEqual(cases[labels[12]]["projection"]["budget_state"], "within_local_budget")
        self.assertEqual(cases[labels[13]]["projection"]["budget_state"], "over_local_budget")
        self.assertEqual(cases[labels[15]]["projection"]["utf16_units"], 2)
        self.assertEqual(cases[labels[15]]["projection"]["utf8_bytes"], 4)
        for excluded in (labels[18], labels[19]): self.assertNotIn(excluded, cases)
        self.assertTrue(all(r["field"] == "app_name" for r in model["rows"]))
        # Raw cross-store name mismatch and control finding are not projected away.
        both = {"schema_version": 1, "stores": {"google_play": {"required_locales": ["ko-KR"], "listings": {"ko-KR": {"app_name": "same\n", "short_description": "short", "full_description": "desc"}}},
            "app_store": {"required_locales": ["ko"], "listings": {"ko": {"app_name": "same", "keywords": "한"*34+"\r\n", "subtitle": "\t\n", "description": "desc"}}}},
            "name_pairs": [{"google_play": "ko-KR", "app_store": "ko"}]}
        report,_ = self.check(both)
        self.assertEqual({x["code"]: x["count"] for x in report["original_finding_codes"]},
                         {"CONTROL_CHARACTER": 1, "NAME_MISMATCH": 1, "OVER_LIMIT": 1, "SINGLE_LINE_BREAK": 3})
        row = next(r for r in report["rows"] if r["field"]=="keywords")
        self.assertEqual((row["projection"]["utf8_bytes"], row["projection"]["budget_state"]), (102, "over_local_budget"))

    def test_bounded_full_scope_determinism_and_no_model_mutation(self):
        labels = [f"en-{i:03d}" for i in range(64)]
        doc = {"schema_version": 1, "stores": {}}
        for store, fields in (("google_play", ("app_name", "short_description")),
                              ("app_store", ("app_name", "keywords", "subtitle"))):
            doc["stores"][store] = {"required_locales": labels, "listings": {
                locale: {field: "PRIVATE_COPY\r\n" for field in fields} for locale in labels}}
        original = copy.deepcopy(doc)
        actual, wire = self.check(doc)
        self.assertEqual(doc, original)
        self.assertEqual((actual["summary"]["affected_fields"], actual["summary"]["projected_fields"]), (320, 320))
        self.assertLess(len(wire[1]), 512*1024)
        reorder = copy.deepcopy(doc);reorder["stores"] = dict(reversed(list(reorder["stores"].items())))
        for section in reorder["stores"].values():
            section["required_locales"].reverse();section["listings"] = dict(reversed(list(section["listings"].items())))
        self.assertEqual(self.check(reorder), (actual, wire))

    def test_reuses_validated_model_and_reads_each_explicit_reference_once(self):
        from storecopy_doctor import cli, file_adapter, line_review, policy

        doc = json.loads(SAMPLE.read_bytes())
        path = self.filemap(doc)
        mapped = json.loads(path.read_bytes())
        reference_count = sum(len(fields) for cfg in mapped["stores"].values()
                              for fields in cfg["listings"].values())
        frozen = snapshot(self.base)
        loaded = []
        reports = []
        real_loader = file_adapter.load_file_manifest
        real_report = policy.build_report

        def load(selected):
            model = real_loader(selected)
            loaded.append(model)
            return model

        def raw(model):
            self.assertIs(model, loaded[0])
            report = real_report(model)
            reports.append(report)
            return report

        with patch.object(file_adapter, "load_file_manifest", side_effect=load) as loader, \
                patch.object(file_adapter, "read_json_file", wraps=file_adapter.read_json_file) as config, \
                patch.object(file_adapter, "_read_text", wraps=file_adapter._read_text) as reads, \
                patch.object(policy, "build_report", side_effect=raw) as build, \
                patch.object(line_review, "build_line_review", wraps=line_review.build_line_review) as review, \
                patch.object(cli, "write_bytes") as writer:
            self.assertEqual(cli.main(["check-files", str(path), "--output", FORMAT]), 1)
        self.assertEqual((loader.call_count, config.call_count, reads.call_count,
                          build.call_count, review.call_count, writer.call_count),
                         (1, 1, reference_count, 1, 1, 1))
        self.assertIs(review.call_args.args[0], loaded[0])
        self.assertIs(review.call_args.args[1], reports[0])
        self.assertEqual(loaded[0]["stores"], doc["stores"])
        self.assertEqual(json.loads(writer.call_args.args[1]), oracle(doc, reports[0]))
        self.assertEqual(snapshot(self.base), frozen)

    def test_portable_actual_file_map_with_affected_fields(self):
        doc = json.loads(SAMPLE.read_bytes())
        path = self.filemap(doc)
        the_report, direct = self.check(doc, command="check-files", path=path)
        archive = self.base / "line-review.pyz"
        build = subprocess.run([sys.executable, "-B", str(ROOT / "scripts/build_zipapp.py"),
                                "--output", str(archive)], cwd=ROOT, capture_output=True, timeout=30)
        self.assertEqual((build.returncode, build.stdout, build.stderr), (0, b"", b""))
        before = snapshot(self.base)
        portable = subprocess.run([sys.executable, "-B", str(archive), "check-files", str(path),
                                   "--output", FORMAT], cwd=self.base, capture_output=True, timeout=30)
        self.assertEqual((portable.returncode, portable.stdout, portable.stderr), direct)
        self.assertEqual(json.loads(portable.stdout), the_report)
        self.assertEqual(snapshot(self.base), before)

    def test_invalid_input_and_modes_are_atomic(self):
        bad = self.put(b'{PRIVATE_COPY'); original = snapshot(self.base)
        for args in (("check", bad, "--output", FORMAT), ("check-files", bad, "--output", FORMAT),
                     ("check", self.base/"PRIVATE_PATH-absent.json", "--output", FORMAT),
                     ("compare", SAMPLE, SAMPLE, "--output", FORMAT),
                     ("compare-files", SAMPLE, SAMPLE, "--output", FORMAT),
                     ("check-batch", SAMPLE, "--output", FORMAT),
                     ("compare-batch", SAMPLE, SAMPLE, "--output", FORMAT),
                     ("plan-handoff", SAMPLE, "--mode", "inline", "--output", FORMAT),
                     ("plan-fastlane", SAMPLE, "--output", FORMAT),
                     ("check", SAMPLE, "--output", FORMAT, "--output", "json"),
                     ("check", SAMPLE, "--output", FORMAT, "--fail-on", "after")):
            self.refuse(*args)
        self.assertEqual(original, snapshot(self.base))
        doc = json.loads(SAMPLE.read_bytes()); path = self.filemap(doc)
        mapped = json.loads(path.read_bytes()); rel = mapped["stores"]["google_play"]["listings"]["ko-KR"]["full_description"]
        (path.parent/rel).write_bytes(b"\xffPRIVATE_COPY")
        frozen = snapshot(self.base)
        self.refuse("check-files", path, "--output", FORMAT)
        self.assertEqual(frozen, snapshot(self.base))


if __name__ == "__main__":
    unittest.main()
