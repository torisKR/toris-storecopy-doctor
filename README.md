# Toris StoreCopy Doctor

Offline, read-only checks for app and game store-listing copy on Google Play and the App Store. Catch missing expected store listings or draft fields, local text-budget overflows, accidental line breaks and mismatched app names before copying a draft into a console.

[한국어 안내](docs/README.ko.md) · [Profile and official sources](docs/PROFILE.md) · [Contributing](CONTRIBUTING.md)

**This is a local draft preflight, not a store validator.** It does not reach either marketplace, judge policy compliance, evaluate the app, upload metadata or guarantee acceptance. Reports identify fields and counts without echoing the copy.

## Quick start

Python 3.9 or newer. From this repository's root, no packages or account credentials are required.

```sh
python -B -m storecopy_doctor check examples/clean.json
python -B -m storecopy_doctor check examples/findings.json --output json
```

The first example exits **0** (4 listings, 16 measured fields, no findings); the second intentionally exits **1** with 10 findings, including a 31-code-point app name, 102-byte keywords and a missing Google Play `ko-KR` listing. Both use fictional app metadata. For a real local draft:

```sh
python -B -m storecopy_doctor check my-store-copy.json --output json
```

The default output is readable text. Choose JSON for CI or your own report processing. For a visual local review, explicitly choose a self-contained HTML report and open the redirected file in a browser:

```sh
python -B -m storecopy_doctor check examples/findings.json --output html > ../storecopy-report.html
```

The HTML report retains the same findings, exact field counts and local budget rules, including absent and blank fields. It provides responsive tables, keyboard-accessible section navigation, light/dark appearance and a print view. It contains no scripts, external resources, original copy or input path. This is a report for your own review, not HTML to paste into a store description. Exit codes are unchanged. The tool emits to stdout and never edits the source file; redirect stdout yourself only if you want to keep a report outside the input.

## Compare revisions

Keep two local draft manifests and compare their measured changes before submitting a revision:

```sh
python -B -m storecopy_doctor compare examples/findings.json examples/clean.json
python -B -m storecopy_doctor compare examples/findings.json examples/clean.json --output json
```

This example reports 10 before findings, 0 after findings, 10 removed, 0 new and 0 retained, with one restored required listing and 12 changed field measurement/state rows out of 18. It exits **0** because the later draft has no local findings. Reversing the two arguments exits **1**. Comparison exit codes are about the **after** draft: 0 = no local findings, 1 = local findings, 2 = invalid input, incompatible comparison scope or output error. Exit 0 does not mean equal text, improved content or store approval.

The two inputs must be explicit schema-version-1 manifests, each within the same input limits as `check`. Do not pass generated JSON reports or directories. They must configure the same stores, required locale label sets, additional supplied locale label sets, effective App Store release type and explicit name-pair sets. List and object order do not matter. Omitted App Store release type is equivalent to `initial` for this local profile; omitted and empty name-pair sets are equivalent. A scope mismatch refuses the comparison atomically (exit 2, no report) and describes the category of mismatch. Use separate checks if the scope itself changed. Missing required listings may appear or disappear within that scope.

The default text report and opt-in JSON report identify:

- Listing presence before and after, including required listings missing in both drafts.
- Every field row from either supplied listing, with local budget, state (`listing_missing`, `field_absent`, `blank`, `present`) and raw code point, UTF-16 and UTF-8 byte counts. Both absent listings have no field rows. Deltas are after minus before only where both values were measured; an absent value is **not** zero. Empty, present-but-blank strings are still measured.
- New, removed and retained findings by stable code/store/locale/field/peer identity. A finding with the same identity but an increased numeric overage remains retained; before and after diagnostics expose the change.

Comparison JSON has `schema_version: 1`, `report_type: "comparison"`, the current local profile, after status, scope, counts, listing and field rows, and `findings.new`, `findings.removed` and `findings.retained`. Absent measurement counts/deltas and absent before/after finding details are null. Existing single-draft report formats are unchanged. This comparison supports text and JSON only.

**Not a content diff.** Equal counts/states or no new findings cannot establish equal copy. No cross-draft string equality, semantic comparison, original content, hashes or input paths are included; the existing within-draft explicit app-name pairing checks still run. You choose the two drafts of the same app; app identity is not verified. Both inputs are read-only and no output file is created by the tool itself.

## Your local input

One explicit UTF-8 JSON file can include one or both stores. The following synthetic example uses different, real store locale spellings intentionally:

```json
{
  "schema_version": 1,
  "stores": {
    "google_play": {
      "required_locales": ["ko-KR"],
      "listings": {
        "ko-KR": {
          "app_name": "달빛 기록",
          "short_description": "하루의 메모를 차분하게 정리합니다",
          "full_description": "하루마다 생각과 할 일을 기록하는 메모 앱입니다."
        }
      }
    },
    "app_store": {
      "release_type": "initial",
      "required_locales": ["ko"],
      "listings": {
        "ko": {
          "app_name": "달빛 기록",
          "subtitle": "간편한 하루 메모",
          "description": "하루마다 생각과 할 일을 기록하는 메모 앱입니다.",
          "keywords": "메모,기록,달력"
        }
      }
    }
  },
  "name_pairs": [
    {"google_play": "ko-KR", "app_store": "ko"}
  ]
}
```

- `required_locales` lists the locales **your project expects**, not locales required by the stores. A missing listing is a finding; additional supplied listings are checked too.
- Store names, field names and locale labels are exact. For example, Google Play uses `ko-KR` and `ja-JP`; App Store Connect uses `ko` and `ja`. The tool checks a narrow label syntax, not marketplace eligibility or fallback behavior.
- `name_pairs` is optional. Declare pairs only for locales whose names you intend to match exactly, including spelling, case and Unicode representation. Both stores and both required locales must exist in the manifest. The tool does not infer pairs or normalize names. Market-specific names may intentionally differ.
- `release_type` is optional and App Store-only: `initial` or `update`. `whats_new` is required by the local profile for an explicit update, not when the release type is omitted or initial.

See [PROFILE.md](docs/PROFILE.md) for the exact schema, budget table and finding codes.

## Local text budgets

The official numeric limits below were checked on **2026-12-29 (KST)**. The tool uses an explicitly defined local measurement; the documents do not specify one exact Unicode counting algorithm for all character-limited fields.

| Store | Field | Local budget |
| --- | --- | ---: |
| Google Play | `app_name` | 30 code points |
| Google Play | `short_description` | 80 code points |
| Google Play | `full_description` | 4,000 code points |
| App Store | `app_name` | 2–30 code points |
| App Store | `subtitle` (optional) | 30 code points |
| App Store | `description` | 4,000 code points |
| App Store | `keywords` | 100 UTF-8 bytes |
| App Store | `promotional_text` (optional) | 170 code points |
| App Store | `whats_new` (required for explicit update) | 4,000 code points |

Apple's [App Store Connect field reference](https://developer.apple.com/help/app-store-connect/reference/app-information/platform-version-information/) describes the keyword budget in **bytes**; its [product-page guide](https://developer.apple.com/app-store/product-page/) calls it 100 characters. This profile conservatively measures UTF-8 bytes for that field. For the other fields, code-point limits are a local convention. The real console may count differently. Always verify actual drafts in the appropriate console.

Counts preserve the exact original string: code points, UTF-16 units and UTF-8 bytes are all distinct. The tool does not compute grapheme clusters or normalize/truncate your text. A required field containing only whitespace is a completeness finding; an optional absent field remains optional.

## Reading the result

| Exit | Meaning |
| ---: | --- |
| 0 | No findings under this local profile. |
| 1 | One or more local draft findings. Check the location, field and measured budget. |
| 2 | Invalid input, setup or output error. Invalid input produces diagnostics rather than a report. |

JSON contains schema/profile identifiers, local counting rules, summary, measured field rows and sorted findings. Missing locales do not produce a cascade of missing-field rows; absent fields have null counts. The original text and input pathname are not included in the output. A report still includes locale and field identifiers, so handle reports with care if those identifiers are sensitive.

Use trusted, quiescent local input files. The reader accepts one explicit regular file (up to 4 MiB, UTF-8 without BOM), rejects a nonregular, symlink or reparse-point leaf and does not discover directories. Parent directories are not a security sandbox. Malformed JSON, repeated keys, invalid Unicode scalar data, non-string copy fields and unknown manifest fields are errors rather than partial results.

## What this does not check

Store policy, accuracy of marketing claims, purchases/subscriptions disclosure, rights, app review status, support/privacy URLs, screenshots, age ratings, metadata language eligibility, actual app translations, release eligibility and developer-account testing requirements all need separate review. It does not optimize rankings, generate reviews or work around store rules. Use the [official sources and human checklist](docs/PROFILE.md) and the current console before submitting anything.

MIT license; see [LICENSE](LICENSE). To verify locally:

```sh
python -B -m unittest discover -s tests -v
```
