"""End-to-end contract probes across parser, local profile and actual CLI."""
import copy
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest


SOURCE = Path(__file__).resolve().parents[1]
PLAY_FIELDS = {"app_name": 30, "short_description": 80, "full_description": 4000}
APPLE_FIELDS = {"app_name": 30, "subtitle": 30, "description": 4000,
                "keywords": 100, "promotional_text": 170, "whats_new": 4000}


def clean_manifest():
    # Realistic original synthetic app copy. Required scopes are explicit,
    # including a different Korean locale spelling across the two stores.
    return {"schema_version": 1, "stores": {
        "google_play": {"required_locales": ["ko-KR"], "listings": {"ko-KR": {
            "app_name": "하루 산책", "short_description": "매일 걷기를 기록해요.",
            "full_description": "목표를 설정하고 산책 시간을 기록하세요."}}},
        "app_store": {"required_locales": ["ko"], "release_type": "update", "listings": {"ko": {
            "app_name": "하루 산책", "subtitle": "나만의 산책 기록", "description": "산책 시간을 기록하세요.",
            "keywords": "산책,걷기,기록", "promotional_text": "오늘 새로운 목표를 세워 보세요.",
            "whats_new": "기록 화면의 읽기 편의성을 개선했어요."}}}},
        "name_pairs": [{"google_play": "ko-KR", "app_store": "ko"}]}


class IntegratedContract(unittest.TestCase):
    def actual(self, base, value, expected):
        path = base / "local-listing.json"
        path.write_text(json.dumps(value, ensure_ascii=False), encoding="utf-8")
        before = (path.read_bytes(), path.stat().st_mtime_ns)
        proc = subprocess.run(
            [sys.executable, "-B", "-m", "storecopy_doctor", "check", str(path), "--output", "json"],
            cwd=SOURCE, capture_output=True, check=False, timeout=30)
        self.assertEqual(proc.returncode, expected, (proc.stdout, proc.stderr))
        self.assertEqual(proc.stderr, b"")
        self.assertEqual((path.read_bytes(), path.stat().st_mtime_ns), before)
        self.assertNotIn(str(path).encode("utf-8"), proc.stdout)
        return json.loads(proc.stdout), proc.stdout

    def test_local_profile_every_field_exact_boundary_through_entrypoint(self):
        with tempfile.TemporaryDirectory(prefix="storecopy-cross-profile-") as name:
            base = Path(name).resolve()
            for store, fields in (("google_play", PLAY_FIELDS), ("app_store", APPLE_FIELDS)):
                locale = "ko-KR" if store == "google_play" else "ko"
                for field, limit in fields.items():
                    with self.subTest(store=store, field=field):
                        # Remove the explicit name pair when deliberately
                        # varying one field independently.
                        manifest = clean_manifest()
                        del manifest["name_pairs"]
                        copy_fields = manifest["stores"][store]["listings"][locale]
                        if field == "keywords":
                            exact = "한" * 33 + "a"  # 34 code points, 100 UTF-8 bytes
                        else:
                            exact = "한" * limit   # raw non-ASCII code point budget
                        copy_fields[field] = exact
                        report, raw = self.actual(base, manifest, 0)
                        row = next(r for r in report["fields"] if
                                   (r["store"], r["locale"], r["field"]) == (store, locale, field))
                        self.assertEqual(row["code_points"], len(exact))
                        self.assertEqual(row["utf8_bytes"], len(exact.encode("utf-8")))
                        self.assertEqual(row["utf16_units"], len(exact.encode("utf-16-le")) // 2)
                        self.assertEqual(row["max"], limit)
                        self.assertEqual(row["budget_unit"], "utf8_bytes" if field == "keywords" else "code_points")
                        self.assertEqual(report["findings"], [])
                        self.assertNotIn(json.dumps(exact, ensure_ascii=True)[1:-1].encode("ascii"), raw)
                        copy_fields[field] += "b"
                        result, _ = self.actual(base, manifest, 1)
                        self.assertEqual([(f["store"], f["locale"], f["field"], f["code"])
                                          for f in result["findings"]], [(store, locale, field, "OVER_LIMIT")])

    def test_cross_store_exact_pair_and_required_coverage_without_guessing(self):
        with tempfile.TemporaryDirectory(prefix="storecopy-cross-pair-") as name:
            base = Path(name).resolve()
            data = clean_manifest()
            data["stores"]["google_play"]["required_locales"].append("en-US")
            # Different raw Unicode spellings are a deliberate exact pair
            # mismatch, not a claim about language correctness.
            data["stores"]["google_play"]["listings"]["ko-KR"]["app_name"] = "Cafe\u0301"
            data["stores"]["app_store"]["listings"]["ko"]["app_name"] = "Café"
            # Extra supplied locale is not an error solely for being extra,
            # but its local required fields are still checked.
            data["stores"]["google_play"]["listings"]["ja-JP"] = {"app_name": "散歩メモ"}
            rep, _ = self.actual(base, data, 1)
            self.assertEqual({(f["store"], f["locale"], f["field"], f["code"])
                              for f in rep["findings"]}, {
                ("google_play", "en-US", None, "MISSING_LOCALE"),
                ("google_play", "ja-JP", "short_description", "MISSING_FIELD"),
                ("google_play", "ja-JP", "full_description", "MISSING_FIELD"),
                ("google_play", "ko-KR", "app_name", "NAME_MISMATCH"),
            })
            pair = next(f for f in rep["findings"] if f["code"] == "NAME_MISMATCH")
            self.assertEqual((pair["peer_store"], pair["peer_locale"]), ("app_store", "ko"))
            self.assertFalse(any(r["locale"] == "en-US" for r in rep["fields"]))

    def test_update_requirement_and_raw_emoji_measure_without_value_disclosure(self):
        with tempfile.TemporaryDirectory(prefix="storecopy-cross-unicode-") as name:
            base = Path(name).resolve()
            data = clean_manifest()
            del data["name_pairs"]
            apple = data["stores"]["app_store"]["listings"]["ko"]
            del apple["whats_new"]
            raw_value = "COPY_SENTINEL_731\U0001f469\u200d\U0001f4bb-e\u0301"
            apple["subtitle"] = raw_value
            rep, raw = self.actual(base, data, 1)
            self.assertEqual([f["code"] for f in rep["findings"]], ["MISSING_FIELD"])
            row = next(r for r in rep["fields"] if r["store"] == "app_store" and r["field"] == "subtitle")
            self.assertEqual((row["code_points"], row["utf16_units"], row["utf8_bytes"]),
                             (len(raw_value), len(raw_value.encode("utf-16-le")) // 2,
                              len(raw_value.encode("utf-8"))))
            self.assertNotIn(b"COPY_SENTINEL_731", raw)
            initial = copy.deepcopy(data)
            initial["stores"]["app_store"]["release_type"] = "initial"
            first, _ = self.actual(base, initial, 0)
            optional = next(r for r in first["fields"] if r["store"] == "app_store" and r["field"] == "whats_new")
            self.assertEqual((optional["required"], optional["present"], optional["blank"],
                              optional["code_points"]), (False, False, None, None))


if __name__ == "__main__":
    unittest.main()
