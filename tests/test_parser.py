"""Strict draft structure, explicit local input, and Unicode/byte boundaries."""

import copy
import itertools
import json
import os
from pathlib import Path
import stat
import subprocess
import sys
import tempfile
import types
import unittest
from unittest import mock

from storecopy_doctor import parser
from storecopy_doctor.parser import (
    MAX_INPUT_BYTES,
    MAX_TEXT_CODE_POINTS,
    ManifestError,
    load_manifest,
    validate_manifest,
)


def one_store():
    return {
        "schema_version": 1,
        "stores": {
            "google_play": {
                "required_locales": ["ko-KR"],
                "listings": {
                    "ko-KR": {
                        "app_name": "작은 정원",
                        "short_description": "A quiet garden.",
                        "full_description": "",
                    }
                },
            }
        },
    }


def two_stores():
    data = one_store()
    data["stores"]["google_play"]["required_locales"].append("en-US")
    data["stores"]["app_store"] = {
        "required_locales": ["ko-KR", "en-US"],
        "release_type": "update",
        "listings": {
            "ko-KR": {
                "app_name": "작은 정원",
                "subtitle": "",
                "description": "A quiet garden.",
                "keywords": "garden,plants",
                "promotional_text": "",
                "whats_new": "New paths.",
            }
        },
    }
    data["name_pairs"] = [{"google_play": "ko-KR", "app_store": "ko-KR"}]
    return data


def locale_labels(count):
    return ["aa-" + chr(65 + i // 26) + chr(65 + i % 26) for i in range(count)]


class ParserTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(prefix="storecopy-input-")
        self.addCleanup(self.temp.cleanup)
        self.base = Path(self.temp.name).resolve()
        self.path = self.base / "explicit draft.json"

    def raw(self, raw):
        self.path.write_bytes(raw)
        return load_manifest(self.path)

    def read(self, data):
        return self.raw(json.dumps(data, ensure_ascii=True).encode("ascii"))

    def invalid(self, data):
        with self.assertRaises(ManifestError):
            self.read(data)

    def invalid_raw(self, payload):
        with self.assertRaises(ManifestError):
            self.raw(payload)

    def test_one_store_is_accepted_without_default_insertion(self):
        data = one_store()
        self.assertEqual(self.read(data), data)
        self.assertIs(validate_manifest(data), data)
        self.assertNotIn("name_pairs", data)
        self.assertNotIn("release_type", data["stores"]["google_play"])

    def test_two_stores_all_fields_and_pairs_are_accepted(self):
        data = two_stores()
        self.assertEqual(self.read(data), data)
        self.assertEqual(list(self.read(data)["stores"]), ["google_play", "app_store"])

    def test_empty_missing_and_additional_listings_are_draft_inputs(self):
        data = one_store()
        data["stores"]["google_play"]["required_locales"] = ["ko-KR", "en-US"]
        data["stores"]["google_play"]["listings"] = {"zh-Hans": {}, "ko-KR": {"app_name": ""}}
        self.assertEqual(self.read(data), data)
        data["stores"]["google_play"]["listings"] = {}
        self.assertEqual(self.read(data), data)

    def test_optional_app_store_release_type_and_all_copy_fields(self):
        data = two_stores()
        apple = data["stores"]["app_store"]
        del apple["release_type"]
        self.assertEqual(self.read(data), data)
        for value in ("initial", "update"):
            with self.subTest(value=value):
                apple["release_type"] = value
                self.assertEqual(self.read(data), data)

    def test_accepted_locale_syntax_and_exact_spelling(self):
        locales = ["en-US", "es-419", "ko-KR", "ko", "zh-Hans", "zh-Hant-TW", "abc-123"]
        data = one_store()
        section = data["stores"]["google_play"]
        section["required_locales"] = locales
        section["listings"] = {name: {} for name in reversed(locales)}
        parsed = self.read(data)
        self.assertEqual(parsed, data)
        self.assertEqual(list(parsed["stores"]["google_play"]["listings"]), locales[::-1])

    def test_unicode_scalars_hygiene_and_normalization_are_preserved(self):
        # Policy, not syntax, measures these raw characters later.
        value = "한글 e\u0301 é 👩\u200d💻 \u2067\u2069\r\n\t\x00\x85"
        data = one_store()
        data["stores"]["google_play"]["listings"]["ko-KR"]["app_name"] = value
        self.assertEqual(
            self.raw(json.dumps(data, ensure_ascii=False).encode("utf-8")),
            data,
        )
        self.assertEqual(self.read(data), data)

    def test_escaped_surrogate_pair_decodes_as_one_scalar(self):
        data = one_store()
        data["stores"]["google_play"]["listings"]["ko-KR"]["app_name"] = "😀"
        raw = json.dumps(data, ensure_ascii=True).encode("ascii")
        self.assertIn(b"\\ud83d\\ude00", raw)
        self.assertEqual(self.raw(raw), data)

    def test_lone_surrogates_refused(self):
        for value in ("\ud800", "\udfff", "a\ud800b", "\udfff\ud800"):
            with self.subTest(value=repr(value)):
                data = one_store()
                data["stores"]["google_play"]["listings"]["ko-KR"]["app_name"] = value
                self.invalid(data)
        data = one_store()
        data["stores"]["google_play"]["required_locales"] = ["\ud800"]
        self.invalid(data)

    def test_exact_field_length_limit_is_not_store_budget(self):
        data = one_store()
        listing = data["stores"]["google_play"]["listings"]["ko-KR"]
        listing["full_description"] = "😀" * MAX_TEXT_CODE_POINTS
        raw = json.dumps(data, ensure_ascii=False).encode("utf-8")
        self.assertLess(len(raw), MAX_INPUT_BYTES)
        self.assertEqual(self.raw(raw), data)
        listing["full_description"] += "한"
        self.invalid(data)

    def test_complete_file_byte_limit_including_trailing_whitespace(self):
        raw = json.dumps(one_store(), ensure_ascii=True).encode("ascii")
        exact = raw + b" " * (MAX_INPUT_BYTES - len(raw))
        self.assertEqual(len(exact), MAX_INPUT_BYTES)
        self.assertEqual(self.raw(exact), one_store())
        self.invalid_raw(exact + b" ")

    def test_bounded_read_still_rejects_stale_reported_size(self):
        # Simulate a smaller stat size without relying on a filesystem race;
        # the actual reader must still read at most max+1 and reject.
        raw = json.dumps(one_store()).encode("ascii")
        self.path.write_bytes(raw + b" " * (MAX_INPUT_BYTES + 1 - len(raw)))
        stale = types.SimpleNamespace(st_mode=stat.S_IFREG | 0o600, st_size=0)
        with mock.patch.object(Path, "lstat", return_value=stale):
            with mock.patch.object(os, "fstat", return_value=stale):
                with self.assertRaises(ManifestError):
                    load_manifest(self.path)

    def test_required_locale_count_boundary(self):
        data = one_store()
        section = data["stores"]["google_play"]
        section["required_locales"] = locale_labels(64)
        self.assertEqual(self.read(data), data)
        section["required_locales"] = locale_labels(65)
        self.invalid(data)
        section["required_locales"] = []
        self.invalid(data)

    def test_listing_count_boundary(self):
        data = one_store()
        section = data["stores"]["google_play"]
        section["listings"] = {label: {} for label in locale_labels(64)}
        self.assertEqual(self.read(data), data)
        section["listings"][locale_labels(65)[-1]] = {}
        self.invalid(data)

    def test_pairs_count_boundary_and_one_to_many(self):
        data = two_stores()
        google = locale_labels(8)
        apple = locale_labels(9)
        data["stores"]["google_play"]["required_locales"] = google
        data["stores"]["app_store"]["required_locales"] = apple
        data["stores"]["google_play"]["listings"] = {}
        data["stores"]["app_store"]["listings"] = {}
        pairs = [
            {"google_play": g, "app_store": a}
            for g, a in itertools.product(google, apple)
        ]
        data["name_pairs"] = pairs[:64]
        self.assertEqual(self.read(data), data)
        data["name_pairs"] = pairs[:65]
        self.invalid(data)

    def test_empty_pairs_requires_both_stores(self):
        data = two_stores()
        data["name_pairs"] = []
        self.assertEqual(self.read(data), data)
        del data["stores"]["app_store"]
        self.invalid(data)
        del data["name_pairs"]
        self.assertEqual(self.read(data), data)

    def test_pair_can_reference_required_locale_missing_listing(self):
        data = two_stores()
        data["name_pairs"] = [{"google_play": "en-US", "app_store": "en-US"}]
        self.assertNotIn("en-US", data["stores"]["google_play"]["listings"])
        self.assertNotIn("en-US", data["stores"]["app_store"]["listings"])
        self.assertEqual(self.read(data), data)

    def test_pairs_must_reference_required_not_extra_listing_locales(self):
        data = two_stores()
        data["stores"]["google_play"]["listings"]["es-419"] = {"app_name": "Garden"}
        data["name_pairs"] = [{"google_play": "es-419", "app_store": "ko-KR"}]
        self.invalid(data)

    def test_invalid_pair_shape_and_duplicates(self):
        for value in (
            None,
            {},
            "ko-KR",
            [None],
            [{"google_play": "ko-KR"}],
            [{"google_play": "ko-KR", "app_store": "ko-KR", "other": "ko-KR"}],
            [{"google_play": "ko-kr", "app_store": "ko-KR"}],
            [{"google_play": "ko-KR", "app_store": "fr-FR"}],
            [{"google_play": True, "app_store": "ko-KR"}],
            [
                {"google_play": "ko-KR", "app_store": "ko-KR"},
                {"app_store": "ko-KR", "google_play": "ko-KR"},
            ],
        ):
            with self.subTest(value=value):
                data = two_stores()
                data["name_pairs"] = value
                self.invalid(data)

    def test_top_level_and_version_strict(self):
        for value in (None, [], "draft", 1, {}, {"schema_version": 1}, {"stores": {}}):
            with self.subTest(value=value):
                self.invalid(value)
        for version in (True, False, "1", 1.0, 0, 2, -1, None, []):
            with self.subTest(version=version):
                data = one_store()
                data["schema_version"] = version
                self.invalid(data)
        data = one_store()
        data["extra"] = "not accepted"
        self.invalid(data)

    def test_store_shape_and_keys_strict(self):
        for stores in (
            None,
            [],
            {},
            {"unknown_store": {}},
            {"Google_Play": {}},
            {"google_play": []},
            {"google_play": {"required_locales": ["ko-KR"]}},
            {"google_play": {"listings": {}}},
            {"google_play": {"required_locales": ["ko-KR"], "listings": {}, "extra": True}},
            {"google_play": {"required_locales": ["ko-KR"], "listings": {}, "release_type": "update"}},
        ):
            with self.subTest(stores=stores):
                self.invalid({"schema_version": 1, "stores": stores})

    def test_release_type_strict(self):
        for value in ("Update", "release", "", None, 1, True, []):
            with self.subTest(value=value):
                data = two_stores()
                data["stores"]["app_store"]["release_type"] = value
                self.invalid(data)

    def test_locale_shapes_and_duplicates_strict(self):
        bad = ("", "Korean", "ko-kr", "KO-KR", "zh-hans", "en_US", "en-US-extra", "e", "abcd",
               "en-1234", "en-åÅ", "en-US\n", " en-US", True, 1, None, [])
        for label in bad:
            with self.subTest(label=label):
                data = one_store()
                data["stores"]["google_play"]["required_locales"] = [label]
                self.invalid(data)
        for required in (None, {}, "ko-KR", ["ko-KR", "ko-KR"]):
            with self.subTest(required=required):
                data = one_store()
                data["stores"]["google_play"]["required_locales"] = required
                self.invalid(data)
        data = one_store()
        data["stores"]["google_play"]["listings"] = {"ko-kr": {}}
        self.invalid(data)

    def test_listing_shape_and_wrong_platform_fields_strict(self):
        for listings in (None, [], "list", {"ko-KR": []}, {"ko-KR": "copy"}, {"ko-KR": None},
                         {"ko-KR": {"description": "wrong store"}},
                         {"ko-KR": {"title": "not an alias"}}):
            with self.subTest(listings=listings):
                data = one_store()
                data["stores"]["google_play"]["listings"] = listings
                self.invalid(data)
        data = two_stores()
        data["stores"]["app_store"]["listings"]["ko-KR"]["short_description"] = "wrong store"
        self.invalid(data)

    def test_all_copy_values_must_be_strings(self):
        for value in (True, False, 1, 1.0, None, [], {}):
            with self.subTest(value=value):
                data = one_store()
                data["stores"]["google_play"]["listings"]["ko-KR"]["app_name"] = value
                self.invalid(data)

    def test_duplicate_json_keys_at_every_nested_level(self):
        inputs = (
            b'{"schema_version":1,"schema_version":1,"stores":{}}',
            b'{"schema_version":1,"stores":{"google_play":{},"google_play":{}}}',
            b'{"schema_version":1,"stores":{"google_play":{"required_locales":["ko"],'
            b'"required_locales":["ko"],"listings":{}}}}',
            b'{"schema_version":1,"stores":{"google_play":{"required_locales":["ko"],'
            b'"listings":{"ko":{},"ko":{}}}}}',
            b'{"schema_version":1,"stores":{"google_play":{"required_locales":["ko"],'
            b'"listings":{"ko":{"app_name":"a","app\\u005fname":"b"}}}}}',
            b'{"schema_version":1,"stores":{"google_play":{}},'
            b'"name_pairs":[{"google_play":"ko","google_play":"ko","app_store":"ko"}]}',
        )
        for raw in inputs:
            with self.subTest(raw=raw):
                with self.assertRaisesRegex(ManifestError, "duplicate JSON key"):
                    self.raw(raw)

    def test_malformed_json_numbers_and_utf8_are_refused(self):
        for raw in (
            b"",
            b"{",
            b"[] trailing",
            b'{"schema_version":NaN,"stores":{}}',
            b'{"schema_version":Infinity,"stores":{}}',
            b'{"schema_version":-Infinity,"stores":{}}',
            b'{"schema_version":1.0,"stores":{}}',
            b'{"schema_version":1e0,"stores":{}}',
            b'{"schema_version":' + b"9" * 50_000 + b',"stores":{}}',
            b'{"schema_version":1,"stores":"\xff"}',
            b'{"schema_version":1,"stores":"\xed\xa0\x80"}',
            b'{"schema_version":1,"stores":"\x01"}',
            b"[" * 3000 + b"]" * 3000,
        ):
            with self.subTest(size=len(raw)):
                self.invalid_raw(raw)
        raw = json.dumps(one_store()).encode("ascii")
        self.invalid_raw(b"\xef\xbb\xbf" + raw)

    def test_missing_or_nonregular_explicit_leaf(self):
        for path in (self.base / "missing.json", self.base):
            with self.subTest(path=path.name):
                with self.assertRaises(ManifestError):
                    load_manifest(path)

    def test_explicit_regular_path_read_only_and_no_neighbor_discovery(self):
        data = one_store()
        raw = json.dumps(data, ensure_ascii=True).encode("ascii")
        self.path.write_bytes(raw)
        neighbor = self.base / "unrequested secret.json"
        neighbor.write_bytes(b"not JSON")
        before = self.path.stat()
        self.assertEqual(load_manifest(self.path), data)
        after = self.path.stat()
        self.assertEqual(self.path.read_bytes(), raw)
        self.assertEqual((after.st_mode, after.st_mtime_ns, after.st_ino),
                         (before.st_mode, before.st_mtime_ns, before.st_ino))
        self.assertEqual(neighbor.read_bytes(), b"not JSON")
        self.assertEqual(sorted(p.name for p in self.base.iterdir()),
                         sorted([self.path.name, neighbor.name]))

    def test_leaf_symlink_refused_but_trusted_parent_alias_allowed(self):
        self.path.write_text(json.dumps(one_store()), encoding="utf-8")
        link = self.base / "linked leaf.json"
        real_subdir = self.base / "real"
        real_subdir.mkdir()
        copied = real_subdir / "draft.json"
        copied.write_bytes(self.path.read_bytes())
        parent_alias = self.base / "parent alias"
        try:
            link.symlink_to(self.path)
            parent_alias.symlink_to(real_subdir, target_is_directory=True)
        except (OSError, NotImplementedError) as error:
            self.skipTest("symlink creation unavailable on this host: " + type(error).__name__)
        with self.assertRaises(ManifestError):
            load_manifest(link)
        self.assertEqual(load_manifest(parent_alias / "draft.json"), one_store())

    @unittest.skipUnless(hasattr(os, "mkfifo"), "FIFO creation unavailable")
    def test_fifo_refusal_without_waiting_for_producer(self):
        path = self.base / "explicit fifo"
        os.mkfifo(path)
        snippet = (
            "from pathlib import Path\n"
            "import sys\n"
            "from storecopy_doctor.parser import ManifestError, load_manifest\n"
            "try:\n"
            "    load_manifest(Path(sys.argv[1]))\n"
            "except ManifestError:\n"
            "    sys.exit(2)\n"
            "sys.exit(1)\n"
        )
        root = Path(__file__).resolve().parents[1]
        result = subprocess.run(
            [sys.executable, "-B", "-c", snippet, str(path)],
            cwd=root,
            capture_output=True,
            timeout=5,
        )
        self.assertEqual(result.returncode, 2, result)
        self.assertEqual(result.stdout, b"")
        self.assertEqual(result.stderr, b"")

    def test_reparse_leaf_flag_is_refused_before_open(self):
        self.path.write_text(json.dumps(one_store()), encoding="utf-8")
        fake = types.SimpleNamespace(
            st_mode=stat.S_IFREG | 0o600,
            st_size=10,
            st_file_attributes=getattr(stat, "FILE_ATTRIBUTE_REPARSE_POINT", 0x400),
        )
        with mock.patch.object(Path, "lstat", return_value=fake):
            with mock.patch.object(parser.os, "open") as opened:
                with self.assertRaises(ManifestError):
                    load_manifest(self.path)
                opened.assert_not_called()

    def test_errors_do_not_echo_raw_paths_keys_or_copy(self):
        secret = "PRIVATE_LITERAL_DO_NOT_ECHO"
        data = one_store()
        data["stores"]["google_play"]["listings"]["ko-KR"][secret] = secret
        for callback in (
            lambda: self.read(data),
            lambda: load_manifest(self.base / secret),
            lambda: self.raw(('{"secret":"' + secret).encode("utf-8")),
        ):
            with self.subTest(callback=callback):
                with self.assertRaises(ManifestError) as caught:
                    callback()
                self.assertNotIn(secret, str(caught.exception))
                self.assertNotIn(str(self.base), str(caught.exception))


if __name__ == "__main__":
    unittest.main()
