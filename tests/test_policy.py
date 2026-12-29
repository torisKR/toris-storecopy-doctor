"""Independent model assertions for the pure local StoreCopy policy."""

import copy
import json
import unittest

from storecopy_doctor.policy import build_report


GOOGLE = {
    "app_name": "Game",
    "short_description": "Short copy",
    "full_description": "Full copy",
}
APPLE = {
    "app_name": "Game",
    "description": "Full copy",
    "keywords": "game",
}
REPORT_KEYS = (
    "schema_version", "profile", "status", "counting", "summary", "fields", "findings"
)
FIELD_KEYS = (
    "store", "locale", "field", "required", "present", "blank", "code_points",
    "utf16_units", "utf8_bytes", "budget_unit", "max", "min",
)
FINDING_KEYS = ("code", "store", "locale", "field", "detail", "peer_store", "peer_locale")


def one(store, listing, release_type=None):
    config = {"required_locales": ["en-US"], "listings": {"en-US": listing}}
    if release_type is not None:
        config["release_type"] = release_type
    return {"schema_version": 1, "stores": {store: config}}


def find_row(report, store, field, locale="en-US"):
    return next(row for row in report["fields"]
                if (row["store"], row["locale"], row["field"]) == (store, locale, field))


def codes(report, field=None):
    return [issue["code"] for issue in report["findings"]
            if field is None or issue["field"] == field]


def reversed_objects(obj):
    if isinstance(obj, dict):
        return {key: reversed_objects(value) for key, value in reversed(list(obj.items()))}
    if isinstance(obj, list):
        return [reversed_objects(value) for value in reversed(obj)]
    return obj


class StoreCopyPolicyTests(unittest.TestCase):
    def test_clean_two_store_report_exact_shape_and_input_immutability(self):
        manifest = {
            "schema_version": 1,
            "stores": {
                "google_play": {"required_locales": ["ko-KR"], "listings": {
                    "ko-KR": dict(GOOGLE, app_name="Toris 게임")}},
                "app_store": {"required_locales": ["en-US"], "listings": {
                    "en-US": dict(APPLE, app_name="Toris 게임")}},
            },
            "name_pairs": [{"google_play": "ko-KR", "app_store": "en-US"}],
        }
        before = copy.deepcopy(manifest)
        report = build_report(manifest)
        self.assertEqual(manifest, before)
        self.assertEqual(tuple(report), REPORT_KEYS)
        self.assertEqual(report["schema_version"], 1)
        self.assertEqual(report["profile"], "storecopy-local-2026-12-29")
        self.assertEqual(report["status"], "clean")
        self.assertEqual(report["counting"], {
            "character_budget": "code_points", "keyword_budget": "utf8_bytes",
            "normalization": "none", "store_acceptance_checked": False,
        })
        self.assertEqual(report["summary"], {
            "stores": 2, "required_locales": 2, "listings": 2,
            "fields_measured": 6, "name_pairs": 1, "findings": 0,
        })
        self.assertEqual(report["findings"], [])
        self.assertEqual(len(report["fields"]), 9)
        locations = [(r["store"], r["locale"], r["field"]) for r in report["fields"]]
        self.assertEqual(locations, sorted(locations))
        self.assertEqual({tuple(r) for r in report["fields"]}, {FIELD_KEYS})
        self.assertEqual(find_row(report, "app_store", "subtitle"), {
            "store": "app_store", "locale": "en-US", "field": "subtitle",
            "required": False, "present": False, "blank": None,
            "code_points": None, "utf16_units": None, "utf8_bytes": None,
            "budget_unit": "code_points", "max": 30, "min": None,
        })
        self.assertNotIn("Toris", json.dumps(report))

    def test_missing_locale_has_one_finding_and_no_cascading_rows(self):
        manifest = {"schema_version": 1, "stores": {
            "app_store": {
                "release_type": "update",
                "required_locales": ["ko-KR", "en-US"],
                "listings": {"en-US": dict(APPLE, whats_new="News")},
            },
        }}
        report = build_report(manifest)
        self.assertEqual(report["status"], "findings")
        self.assertEqual(report["summary"], {
            "stores": 1, "required_locales": 2, "listings": 1,
            "fields_measured": 4, "name_pairs": 0, "findings": 1,
        })
        issue = report["findings"][0]
        self.assertEqual(tuple(issue), FINDING_KEYS)
        self.assertEqual(issue, {
            "code": "MISSING_LOCALE", "store": "app_store", "locale": "ko-KR",
            "field": None, "detail": "Required locale listing is missing.",
            "peer_store": None, "peer_locale": None,
        })
        self.assertEqual(len(report["fields"]), 6)
        self.assertTrue(all(row["locale"] == "en-US" for row in report["fields"]))

    def test_missing_blank_optional_and_raw_counts_are_distinct(self):
        report = build_report(one("app_store", {
            "app_name": " " * 31,
            "keywords": "",
            "subtitle": "\u00a0",
        }))
        self.assertEqual(codes(report), ["BLANK_FIELD", "MISSING_FIELD", "BLANK_FIELD"])
        row = find_row(report, "app_store", "app_name")
        self.assertTrue(row["required"])
        self.assertTrue(row["present"])
        self.assertTrue(row["blank"])
        self.assertEqual((row["code_points"], row["utf16_units"], row["utf8_bytes"]), (31, 31, 31))
        self.assertEqual(codes(report, "app_name"), ["BLANK_FIELD"])
        row = find_row(report, "app_store", "description")
        self.assertTrue(row["required"])
        self.assertFalse(row["present"])
        self.assertIsNone(row["blank"])
        self.assertIsNone(row["code_points"])
        row = find_row(report, "app_store", "subtitle")
        self.assertFalse(row["required"])
        self.assertTrue(row["blank"])
        self.assertEqual((row["code_points"], row["utf16_units"], row["utf8_bytes"]), (1, 1, 2))
        self.assertEqual(codes(report, "subtitle"), [])
        self.assertEqual(report["summary"]["fields_measured"], 3)

    def test_every_profile_maximum_exact_boundary_and_one_over(self):
        limits = {
            "google_play": {"app_name": 30, "short_description": 80, "full_description": 4000},
            "app_store": {"app_name": 30, "subtitle": 30, "description": 4000,
                          "keywords": 100, "promotional_text": 170, "whats_new": 4000},
        }
        for store in limits:
            for field, maximum in limits[store].items():
                for amount, expected in ((maximum, []), (maximum + 1, ["OVER_LIMIT"])):
                    with self.subTest(store=store, field=field, amount=amount):
                        value = "x" * amount
                        listing = dict(GOOGLE if store == "google_play" else APPLE)
                        listing[field] = value
                        result = build_report(one(store, listing))
                        self.assertEqual(codes(result), expected)
                        row = find_row(result, store, field)
                        self.assertEqual(row["max"], maximum)
                        self.assertEqual(row["budget_unit"],
                                         "utf8_bytes" if field == "keywords" else "code_points")
                        self.assertEqual(
                            (row["code_points"], row["utf16_units"], row["utf8_bytes"]),
                            (amount, amount, amount),
                        )

    def test_app_store_name_minimum_is_local_code_points(self):
        for value, expected, measured in [
            ("x", ["UNDER_LIMIT"], (1, 1, 1)),
            ("🙂", ["UNDER_LIMIT"], (1, 2, 4)),
            ("é", ["UNDER_LIMIT"], (1, 1, 2)),
            ("e\u0301", [], (2, 2, 3)),
            ("가나", [], (2, 2, 6)),
            (" x", [], (2, 2, 2)),
        ]:
            with self.subTest(value=value):
                report = build_report(one("app_store", dict(APPLE, app_name=value)))
                self.assertEqual(codes(report), expected)
                row = find_row(report, "app_store", "app_name")
                self.assertEqual(row["min"], 2)
                self.assertEqual(
                    (row["code_points"], row["utf16_units"], row["utf8_bytes"]), measured
                )

    def test_unicode_units_count_raw_not_graphemes_or_normalized(self):
        samples = [
            ("한글", (2, 2, 6)),
            ("日本語", (3, 3, 9)),
            ("é", (1, 1, 2)),
            ("e\u0301", (2, 2, 3)),
            ("👩\u200d💻", (3, 5, 11)),
            ("  x\n ", (5, 5, 5)),
        ]
        for value, expected in samples:
            with self.subTest(value=value):
                report = build_report(one("google_play", dict(GOOGLE, full_description=value)))
                row = find_row(report, "google_play", "full_description")
                self.assertEqual(
                    (row["code_points"], row["utf16_units"], row["utf8_bytes"]), expected
                )
                self.assertEqual(codes(report), [])
        fullwidth = build_report(one("google_play", dict(GOOGLE, app_name="Ａ" * 30)))
        self.assertEqual(fullwidth["findings"], [])
        row = find_row(fullwidth, "google_play", "app_name")
        self.assertEqual((row["code_points"], row["utf16_units"], row["utf8_bytes"]), (30, 30, 90))

    def test_conservative_keyword_bytes_boundary_not_character_budget(self):
        for value, expected, cp, utf16, utf8 in [
            ("가" * 33 + "x", [], 34, 34, 100),
            ("가" * 33 + "xy", ["OVER_LIMIT"], 35, 35, 101),
            ("🙂" * 25, [], 25, 50, 100),
            ("🙂" * 25 + "x", ["OVER_LIMIT"], 26, 51, 101),
            ("e\u0301" * 33 + "x", [], 67, 67, 100),
            ("e\u0301" * 34, ["OVER_LIMIT"], 68, 68, 102),
        ]:
            with self.subTest(cp=cp, utf8=utf8, value=value[:4]):
                report = build_report(one("app_store", dict(APPLE, keywords=value)))
                self.assertEqual(codes(report), expected)
                row = find_row(report, "app_store", "keywords")
                self.assertEqual(row["budget_unit"], "utf8_bytes")
                self.assertEqual(
                    (row["code_points"], row["utf16_units"], row["utf8_bytes"]),
                    (cp, utf16, utf8),
                )

    def test_whats_new_required_only_for_explicit_update(self):
        for release_type in (None, "initial", "update"):
            with self.subTest(release_type=release_type):
                report = build_report(one("app_store", APPLE, release_type))
                row = find_row(report, "app_store", "whats_new")
                self.assertIs(row["required"], release_type == "update")
                self.assertFalse(row["present"])
                self.assertEqual(codes(report), ["MISSING_FIELD"] if release_type == "update" else [])
                blank = build_report(one("app_store", dict(APPLE, whats_new=" "), release_type))
                self.assertEqual(codes(blank), ["BLANK_FIELD"] if release_type == "update" else [])
                over = build_report(one("app_store", dict(APPLE, whats_new="a" * 4001), release_type))
                self.assertEqual(codes(over), ["OVER_LIMIT"])

    def test_line_breaks_and_control_hygiene_are_narrow_and_independent(self):
        # CR and LF in single-line fields have one line-break finding;
        # CR/LF are not also counted as generic control characters.
        for value, expected in [
            ("a\r\nb", ["SINGLE_LINE_BREAK"]),
            ("a\nb\rc", ["SINGLE_LINE_BREAK"]),
            ("a\tb", ["CONTROL_CHARACTER"]),
            ("a\r\n\tb", ["CONTROL_CHARACTER", "SINGLE_LINE_BREAK"]),
            (" \r\n\t", ["BLANK_FIELD", "CONTROL_CHARACTER", "SINGLE_LINE_BREAK"]),
            ("a\x01b\x7f\x85\x9f", ["CONTROL_CHARACTER"]),
            ("a\u200db\u2069", []),  # Unicode format chars are outside C0/C1.
            ("a\u2028b\u2029c", []),  # Explicitly CR/LF only.
        ]:
            with self.subTest(value=value):
                report = build_report(one("google_play", dict(GOOGLE, app_name=value)))
                self.assertEqual(codes(report), expected)
        multiline = build_report(one("google_play", dict(GOOGLE, full_description="a\r\n\tb")))
        self.assertEqual(codes(multiline), [])
        multiline_bad = build_report(one("google_play", dict(GOOGLE, full_description="a\x00\x0bb")))
        self.assertEqual(codes(multiline_bad), ["CONTROL_CHARACTER"])
        # An optional field still gets local hygiene findings when present.
        optional = build_report(one("app_store", dict(APPLE, subtitle="\n")))
        self.assertEqual(codes(optional), ["SINGLE_LINE_BREAK"])
        self.assertTrue(find_row(optional, "app_store", "subtitle")["blank"])

    def test_explicit_name_pairs_exact_raw_comparison_and_missing_skip(self):
        manifest = {
            "schema_version": 1,
            "stores": {
                "google_play": {
                    "required_locales": ["ko-KR", "en-US", "ja-JP", "es-419"],
                    "listings": {
                        "ko-KR": dict(GOOGLE, app_name="Café"),
                        "en-US": dict(GOOGLE, app_name="Draft"),
                        "ja-JP": dict(GOOGLE, app_name="  "),
                    },
                },
                "app_store": {
                    "required_locales": ["en-US", "ko-KR", "ja-JP"],
                    "listings": {
                        "en-US": dict(APPLE, app_name="Café"),
                        "ko-KR": dict(APPLE, app_name="Cafe\u0301"),
                        "ja-JP": dict(APPLE, app_name="Draft "),
                    },
                },
            },
            "name_pairs": [
                {"google_play": "ko-KR", "app_store": "en-US"},  # exact
                {"google_play": "ko-KR", "app_store": "ko-KR"},  # Unicode difference
                {"google_play": "en-US", "app_store": "ja-JP"},  # trailing space
                {"google_play": "ja-JP", "app_store": "ja-JP"},  # blank
                {"google_play": "es-419", "app_store": "en-US"},  # absent
                {"google_play": "ko-KR", "app_store": "ja-JP"},  # one-to-many
            ],
        }
        report = build_report(manifest)
        mismatches = [f for f in report["findings"] if f["code"] == "NAME_MISMATCH"]
        self.assertEqual([(f["locale"], f["peer_locale"]) for f in mismatches],
                         [("en-US", "ja-JP"), ("ko-KR", "ja-JP"), ("ko-KR", "ko-KR")])
        for issue in mismatches:
            self.assertEqual(tuple(issue), FINDING_KEYS)
            self.assertEqual((issue["store"], issue["field"], issue["peer_store"]),
                             ("google_play", "app_name", "app_store"))
        other = [f for f in report["findings"] if f["code"] != "NAME_MISMATCH"]
        self.assertEqual([(f["locale"], f["code"]) for f in other],
                         [("es-419", "MISSING_LOCALE"), ("ja-JP", "BLANK_FIELD")])
        self.assertEqual(report["summary"]["name_pairs"], 6)
        self.assertEqual(report["summary"]["findings"], 5)
        # Reordered store/listing/field/name-pair inputs produce byte-for-byte
        # identical report key insertion order and array ordering.
        expected = json.dumps(report, ensure_ascii=True, indent=2)
        self.assertEqual(json.dumps(build_report(reversed_objects(manifest)),
                                    ensure_ascii=True, indent=2), expected)
        no_pairs = copy.deepcopy(manifest)
        del no_pairs["name_pairs"]
        self.assertNotIn("NAME_MISMATCH", codes(build_report(no_pairs)))

    def test_additional_supplied_locales_are_checked_and_summary_is_exact(self):
        manifest = {"schema_version": 1, "stores": {"google_play": {
            "required_locales": ["ko", "en-US"],
            "listings": {"en-US": GOOGLE, "zh-Hans": {"app_name": "x" * 31}},
        }}}
        report = build_report(manifest)
        self.assertEqual(report["summary"], {
            "stores": 1, "required_locales": 2, "listings": 2,
            "fields_measured": 4, "name_pairs": 0, "findings": 4,
        })
        self.assertEqual([(f["locale"], f["field"], f["code"]) for f in report["findings"]],
                         [("ko", None, "MISSING_LOCALE"),
                          ("zh-Hans", "app_name", "OVER_LIMIT"),
                          ("zh-Hans", "full_description", "MISSING_FIELD"),
                          ("zh-Hans", "short_description", "MISSING_FIELD")])
        self.assertEqual(len(report["fields"]), 6)

    def test_huge_bounded_raw_value_does_not_leak_any_copy(self):
        secret = "do-not-repeat-이름-🙂"
        value = (secret * 4000)[:64000]
        manifest = one("google_play", dict(GOOGLE, full_description=value))
        report = build_report(manifest)
        self.assertEqual(codes(report), ["OVER_LIMIT"])
        row = find_row(report, "google_play", "full_description")
        self.assertEqual(
            (row["code_points"], row["utf16_units"], row["utf8_bytes"]),
            (len(value), len(value.encode("utf-16-le")) // 2, len(value.encode("utf-8"))),
        )
        output = json.dumps(report, ensure_ascii=False)
        self.assertNotIn(secret, output)
        self.assertNotIn(secret[:12], output)
        self.assertLess(len(output), 3000)


if __name__ == "__main__":
    unittest.main()
