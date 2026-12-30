# Toris StoreCopy Doctor

Offline, read-only checks for app and game store-listing copy on Google Play and the App Store. Catch missing expected store listings or draft fields, local text-budget overflows, accidental line breaks and mismatched app names before copying a draft into a console.

[한국어 안내](docs/README.ko.md) · [Profile and official sources](docs/PROFILE.md) · [Contributing](CONTRIBUTING.md)

**This is a local draft preflight, not a store validator.** It does not reach either marketplace, judge policy compliance, evaluate the app, upload metadata or guarantee acceptance. Reports identify fields and counts without echoing the copy.

## Quick start

Already have Fastlane metadata? [Run a complete first check and regression demo](docs/FIRST_FASTLANE_CHECK.md) from a fresh clone, then use the portable archive in your own project without Fastlane or store credentials. Keep separate before/after text trees; a file map is not a content snapshot. For Android updates, [check a selected version’s release notes](#check-the-selected-android-release-notes-before-a-release) separately.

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

## Spreadsheet triage (CSV)

For review across many stores and locales in a spreadsheet, select the **metadata-only** CSV report on a single draft:

```sh
python -B -m storecopy_doctor check examples/findings.json --output csv > review.csv
python -B -m storecopy_doctor check-files examples/files/config.json --output csv > file-review.csv
```

The existing local exit codes still apply (the first example intentionally exits 1). The CLI writes only to stdout; shell redirection creates its file even for an error, so use the atomic CI wrapper below if you need a retained artifact only on 0/1. CSV is a review/export format, not an input manifest or a store upload format.

The fixed CSV schema version 1 is ASCII (a UTF-8 subset), LF-terminated with no BOM. It has one header, one `summary` row with existing counts, every original JSON `field` measurement row, then every original sorted `finding` identity row. The `record_type` column lets you filter those row classes independently. All rows identify the report profile/version/status and that store acceptance has not been checked. Field rows include required/present/blank, derived `field_state` (present/blank/absent), raw code points, UTF-16 units, UTF-8 bytes, local budget unit and minimum/maximum. Finding rows include code, store, locale, field and any peer store/locale, and repeat the corresponding field measurements when available for triage. A missing locale has `field_state=listing_missing` with empty field-measurement cells. Use summary counts or filter by row type before aggregating; repeated measurement cells on finding rows must not be counted as additional fields.

CSV cells contain only fixed or validated ASCII identifier tokens beginning with a letter, nonnegative integers, `true`/`false`, or empty cells for inapplicable/unknown values. No original copy, input paths, free-text diagnostic details or formula-like cells are emitted. Unexpected metadata that cannot be represented safely is refused atomically rather than replaced or escaped into a different identity. Use an explicit UTF-8 comma-delimited import with identifier columns as text if your spreadsheet applies automatic type conversion. The tool does not execute spreadsheet formulas or check spreadsheet software behavior; JSON remains the preferred format for full diagnostic details and typed values.

CSV is only supported by `check` and `check-files`; comparisons and their gates still use text or JSON. Existing default, JSON, text and HTML reports remain unchanged.

## Review line breaks without opening every draft field

A `SINGLE_LINE_BREAK` finding in a title or short description can come from
an editor's final newline, an internal break, or multiple breaks. Different
consumers of Fastlane-style metadata handle this differently: F-Droid's
[metadata reader](https://github.com/f-droid/fdroidserver/blob/master/fdroidserver/update.py)
strips end newlines from name/summary, while Fastlane Supply's
[listing uploader](https://github.com/fastlane/fastlane/blob/master/supply/lib/supply/uploader.rb)
reads raw UTF-8 listing text. That is why a shared source file must be
reviewed for its intended consumer, not automatically trimmed or treated
as a store rejection. The raw local check remains unchanged.

```sh
python -B -m storecopy_doctor check examples/line-review/inline.json --output line-review-json
python -B -m storecopy_doctor check-files examples/files/before.json --output line-review-json
```

The first [fictional example](examples/line-review/inline.json) exits 1 with
**8 original findings, 7 affected fields and 4 hypothetical projections**.
The second exits 1 with four other original findings and zero affected fields.
No original finding disappears and no file is edited. `check-files` uses its
already selected file map; the report does not reread or discover files.

- The separate JSON `schema_version: 1`, `report_type: "single_line_break_review"`
  retains the original profile, status and original finding-code counts.
  `rows` contains only fields with a raw `SINGLE_LINE_BREAK` finding, sorted
  by store/locale/field. Each row has required/blank and raw budget metrics,
  CR/LF/CRLF counts and sequence count (CRLF counts as one sequence). Existing
  size and locale limits apply; at most 320 affected fields in this profile.
- `classification` is `single_terminal_lf`, `single_terminal_crlf`,
  `single_terminal_cr`, `nonterminal_single` or `multiple_or_mixed`.
  A lone terminal CR, nonterminal break or multiple sequences get no
  projection. Multiline fields are outside this report.
- Only one LF or CRLF at the end, with no other CR or LF, gets `projection`
  (otherwise null). Under the explicitly stated what-if assumption of removing
  exactly that one ending, it reports removed code points, blank, local code
  points/UTF-16 units/UTF-8 bytes, and `budget_state`: `blank_not_measured`,
  `over_local_budget`, `under_local_budget` or `within_local_budget`.
  It does not strip other characters, predict other finding identities,
  compare names, re-evaluate the gate, or certify a store's treatment.
- This is a metadata-only review aid, not a fix or recommendation to trim
  every file. Original raw status and exit 0/1/2 stay authoritative even
  if there are no affected fields, or a projected budget looks acceptable.
  No raw copy, paths or free-form finding details are output. `check` and
  `check-files` alone support this opt-in format; their default text, JSON,
  CSV and HTML schemas, comparisons and gates remain unchanged.

## Build a portable offline Python archive

If your team wants a single file to use without keeping the source checkout beside every draft, build a portable `.pyz` locally from the trusted StoreCopy Doctor source:

```sh
mkdir -p dist
python -B scripts/build_zipapp.py --output dist/storecopy-doctor.pyz
python -B dist/storecopy-doctor.pyz --version
python -B dist/storecopy-doctor.pyz check examples/clean.json --output json
```

The archive itself still requires Python 3.9 or newer. It is source-only, not a native executable, installer, signed distribution, or hosted release. The same `check`, `check-files`, `compare`, `compare-files`, `plan-fastlane`, `check-android-release-notes`, `check-batch`, `compare-batch`, `plan-handoff`, local comparison gate, report formats and exit behavior work from any calling directory. Provide your own local manifest/file-map paths; the sample drafts and CI wrapper are **not inside the archive**. For example:

```sh
python -B /path/to/storecopy-doctor.pyz compare before.json after.json --fail-on new-or-worsened --output json
```

- The build reads only the explicitly allowlisted runtime modules in `storecopy_doctor/` and the MIT license, plus a fixed root entry point. It does not import package code, scan directories for files, install packages or fetch anything. No configuration files, examples, reports, caches, local credentials or checkout metadata are copied into the archive. Use a trusted, unchanging checkout; the allowlisted source bytes are included exactly, not content-inspected or authenticated.
- The archive uses sorted ASCII member names, fixed ZIP timestamps and regular-file metadata, and stored (uncompressed) entries. Repeated builds from the same exact source bytes are byte-identical across the tested Python runtimes; line-ending conversion or source edits change input bytes and therefore the archive. No generated archive is committed (`*.pyz` is ignored).
- Choose one explicit new, portable `.pyz` filename (lowercase extension, ASCII letters/digits/underscore/hyphen/dot, first character alphanumeric, at most 100 characters total, no reserved Windows device name). Its parent must already be an ordinary trusted directory. Relative output paths use the caller's directory. Existing files, directories or links are never overwritten. Source files must be unlinked ordinary files and are bounded at 1 MiB each/4 MiB total.
- The complete archive is built in memory, then written to a temporary file in the destination directory and published with an exclusive hardlink. The destination filesystem must support ordinary hardlinks (e.g. the usual local Linux/macOS/NTFS filesystems); unsupported filesystems return exit 2 rather than use an overwriting fallback. Trusted, quiescent paths are required; this is not a sandbox for hostile concurrent changes. The builder attempts to clean up its own temp file on I/O failures; a final name is only published after the complete archive is written. No partial archive is intentionally published, and another concurrent builder cannot overwrite an already-created destination.
- The builder exits 0 on creation and 2 on a refused or failed build. The archive itself retains the regular CLI's 0/1/2 contract. Check the trusted source and independently verify the archive bytes before distributing or executing them. Building a local file does not upload, release, submit or approve anything.

## Check existing text files

If your project already keeps draft listing copy in separate plain-text files, there is no need to duplicate their contents into an inline manifest. Explicitly map the files instead:

```sh
python -B -m storecopy_doctor check-files examples/files/config.json
python -B -m storecopy_doctor check-files examples/files/config.json --output json
python -B -m storecopy_doctor check-files examples/files/config.json --output html
```

The checked-in [bilingual fictional example](examples/files/config.json) uses eight distinct text files for four Google Play/App Store listings, 14 measured fields, two explicit name pairs and no local findings (exit **0**). Common copy may be reused by multiple fields. This is a custom explicit file map, not an importer for any vendor's directory or deployment configuration.

The file map has `file_schema_version: 1` **instead of** `schema_version`. All stores, locale labels, fields, `release_type` and `name_pairs` follow the inline input schema, but the listing values are relative `.txt` paths, not text. For example, if the config and the three text files below are organized together:

```json
{
  "file_schema_version": 1,
  "stores": {
    "google_play": {
      "required_locales": ["ko-KR"],
      "listings": {
        "ko-KR": {
          "app_name": "ko/name.txt",
          "short_description": "ko/brief.txt",
          "full_description": "ko/description.txt"
        }
      }
    }
  }
}
```

- Each explicitly referenced file is read relative to the configuration's physical parent directory, not the terminal's working directory. Paths use ASCII letters/digits/underscore at the beginning of each component, then letters/digits/underscore/hyphen/dot; separate components with `/`. Limit 512 characters, 16 components, 128 characters each, final `.txt` extension (case-insensitive). No absolute paths, dot segments, reserved Windows device names, colon, backslash, trailing dots, spaces or wildcards.
- Use trusted, quiescent local directories. Descendant directory links or reparse points, linked/nonregular/hard-linked text leaves, and references outside the configuration's physical directory are refused. This is not a sandbox for hostile concurrent filesystem changes.
- Configuration: same strict UTF-8 JSON limits as `check` (4 MiB, no BOM). Every referenced text file: strict UTF-8 without BOM, at most 256,000 bytes and 64,000 code points; 4 MiB total referenced text bytes, counting a reused file once per reference. Only explicitly listed files are read. No directory discovery, remote reads or writes.
- Bytes are decoded without stripping whitespace, normalizing Unicode, or translating line endings. A final newline in a single-line field is a finding; save single-line files without unintended trailing newlines. An empty text file is a present blank field; omit a mapping for an absent field. Missing mapped files and invalid encoding/paths/limits are input errors, not missing-field findings.
- All config structure and reference syntax is checked before text reads. Any late failure still produces exit **2**, no partial report; diagnostics use the validated store/locale/field identifiers rather than source file paths or draft copy.

The same local `check` policy and report formats are used: text (default), JSON, HTML or metadata-only CSV; exit codes 0/1/2 are unchanged. Equivalent inline and file-backed content gives identical reports. Use `compare` for two inline manifests or `compare-files` for two explicit file maps, as described below. No auto-imported store layouts, build, upload or approval checks are performed.

## Plan a file map from existing Fastlane metadata

If your app or game already keeps localized plain-text metadata in the usual Fastlane folder layout, generate an explicit StoreCopy file map without duplicating paths by hand. This is a **local, metadata-only planner**, not a Fastlane invocation or an importer of its effective configuration.

```sh
# Choose a new map filename beside the plan configuration; do not overwrite a draft.
python -B -m storecopy_doctor plan-fastlane examples/fastlane/config.json > examples/fastlane/local-map.json
python -B -m storecopy_doctor check-files examples/fastlane/local-map.json --output json
```

The [fictional Korean game example](examples/fastlane/config.json) plans nine existing text references for two listings. Its two-step check has nine measured fields and no local findings (exit 0). Substitute `--output csv` in the check command for spreadsheet triage; the generated file map itself remains JSON. The [missing-locale variant](examples/fastlane/missing-locale.json) also plans successfully, but its subsequent check exits 1 with one missing required Google Play `en-US` listing. Planning success is not copy-check success.

A plan is one UTF-8 JSON object with these exact keys (optional `name_pairs` follows the existing schema). Select one or both stores and declare 1–64 required locale labels per store. The labels are the literal folder names; no mapping or store eligibility is inferred. App Store `release_type` must explicitly be `initial` or `update`.

```json
{
  "fastlane_schema_version": 1,
  "stores": {
    "google_play": {
      "metadata_path": "metadata/android",
      "required_locales": ["ko-KR"]
    },
    "app_store": {
      "metadata_path": "metadata",
      "required_locales": ["ko"],
      "release_type": "update"
    }
  },
  "name_pairs": [{"google_play": "ko-KR", "app_store": "ko"}]
}
```

The exact supported ordinary filenames directly under each declared locale directory are:

| Local field | Google Play filename | App Store filename |
| --- | --- | --- |
| app_name | title.txt | name.txt |
| short_description | short_description.txt | — |
| full_description | full_description.txt | — |
| description | — | description.txt |
| subtitle | — | subtitle.txt |
| keywords | — | keywords.txt |
| promotional_text | — | promotional_text.txt |
| whats_new | — | release_notes.txt |

File names are based on the upstream [Fastlane supply documentation](https://docs.fastlane.tools/actions/supply/), [Supply field definitions](https://github.com/fastlane/fastlane/blob/master/supply/lib/supply.rb) and [Deliver localized metadata documentation](https://docs.fastlane.tools/actions/deliver/#localized-metadata). This narrow subset does not read Fastfiles, Deliverfiles, credentials, review information, default language fallback, metadata overrides, changelogs, images, video, URLs or undeclared locale folders. It does not reproduce Fastlane's effective merged metadata or assert that a store accepts the chosen labels. For nonstandard layouts, continue using an explicit hand-written file map. If you intentionally share App Store text in `metadata/default`, see the [reviewed shared-file mapping example](docs/FIRST_FASTLANE_CHECK.md#shared-app-store-text).

- Both metadata roots are **explicit relative existing ordinary directories** below the plan configuration's physical parent. Whole generated paths must satisfy the existing portable file-reference rules (512 characters, 16 components, 128 characters per component). No globbing, directory enumeration, discovery, linked/reparse descendants, nonregular files or hardlinked text leaves. Missing roots are errors, not locale findings. Native filesystem lookup rules apply; use the documented filename case. The plan JSON uses the existing 4 MiB, strict UTF-8/no-BOM input limit.
- A missing declared locale directory is omitted from the map but remains in `required_locales`. An existing ordinary locale directory is a supplied listing, even if empty. A missing supported text leaf is omitted; a present empty regular file is still mapped and will be measured as blank by the check. A present but unsafe entry is a refusal, not an omission. Other files are ignored, not inspected.
- This command uses file metadata only for at most 128 declared locale directories and 576 supported file references; it does not open or decode the text leaves. Observed file sizes must fit the existing 256,000-byte per-file and 4 MiB aggregate limits. It cannot establish valid encoding, code-point counts, copy findings or unchanged content. `check-files` performs the actual bounded reads and validates the generated map again.
- Output is deterministic `file_schema_version: 1` JSON sorted by identifiers. It intentionally contains selected relative file references, unlike privacy-oriented check reports, but no original text or absolute paths. Keep the generated map beside the plan config (same physical parent). Use a new destination if redirecting stdout to avoid truncating an input; the planner itself never writes files. Use trusted, quiescent local directories, not a hostile concurrent filesystem.
- Exit 0 means map prepared; invalid configuration, unsafe entries, limits or output failures give exit 2 and no map on input failure. The command has no output-format or regression-gate options. Run `check-files` or compare two explicitly prepared maps to obtain copy findings; no store approval, account access, build or submission is performed.

## Check the selected Android release notes before a release

The listing planner above deliberately ignores changelog folders. To catch a missed
current-version note, a blank file, an unexpectedly used default, or a long
translation, run the **separate** offline Android release-note gate with an
explicit version code and expected locales. It only checks the note that the
chosen local selection policy would select, not the whole historical archive.

```sh
# Fictional game, version 42; en-US has default.txt but no 42.txt.
python -B -m storecopy_doctor check-android-release-notes examples/android-release-notes/exact.json --output json
python -B -m storecopy_doctor check-android-release-notes examples/android-release-notes/allow-default.json --output json
```

The first command exits **1** (one `MISSING_VERSION_NOTE` for `en-US`).
The second opts into default fallback, exits **0**, and reports one
version-selected and one default-selected nonblank note. Use the first check
when the release team expects a specific new note for every declared locale.
Use either command directly in your trusted local CI; for a built portable
archive replace `python -B -m storecopy_doctor` with
`python -B storecopy-doctor.pyz`. Do not confuse an allowed fallback with a
verified up-to-date translation or an approved store release.

Save your own configuration next to the metadata tree:

```json
{
  "release_notes_schema_version": 1,
  "metadata_path": "metadata/android",
  "version_code": 42,
  "required_locales": ["ko-KR", "en-US"]
}
```

- `version_code` is a JSON integer, 1–2,100,000,000
  ([Android versionCode reference](https://developer.android.com/studio/publish/versioning)).
  Specify it yourself; the command does not read app build configuration,
  derive current track/version, inspect Fastfiles or guess locale eligibility.
  Use 1–64 distinct explicit locale directory labels in the existing local
  locale syntax. The optional `fallback_policy` is exactly `"exact-only"`
  (default) or `"allow-default"`.
- Look for `<metadata_path>/<locale>/changelogs/<version_code>.txt`.
  Only in allow-default mode, when the version leaf genuinely does not
  exist, look for the same locale's `default.txt`. A present blank, linked,
  malformed, unreadable or otherwise unsafe version leaf never triggers
  fallback. This matches the absent-exact path selection described by
  [Fastlane supply](https://docs.fastlane.tools/actions/supply/#changelogs-whats-new)
  and its [pinned uploader](https://github.com/fastlane/fastlane/blob/318b3346fce14503c20e040c93b1824cc534bc3b/supply/lib/supply/uploader.rb)
  when allow-default is chosen; it does not reproduce Fastlane's actual
  launch, skip options, remote track, version resolution or release state.
  Exact-only mode is stricter, a local team choice.
- Missing declared locale directory, missing changelogs directory, and missing
  eligible selected leaf are distinct local findings (`MISSING_LOCALE`,
  `MISSING_CHANGELOG_DIRECTORY`, `MISSING_VERSION_NOTE`). A selected
  empty/whitespace-only note (`BLANK_NOTE`, Python `str.strip()` locally,
  not an exact promise about another runtime's whitespace interpretation)
  and a selected note over the local 500 raw Unicode code-point budget
  (`OVER_LIMIT`) are also findings. Both findings can apply to a long blank
  note; exactly 500 passes the length budget. Multiple lines, CRLF, terminal
  whitespace, combining sequences and emoji are counted raw, not normalized
  or trimmed for measurement. Google Play documents 500 Unicode characters
  per language in its [release instructions](https://support.google.com/googleplay/android-developer/answer/9859348?hl=en);
  the local code-point convention is an estimate, not its verified remote
  counting algorithm. This check does not judge content or promotional text.
- The explicit configuration uses the existing strict UTF-8/no-BOM,
  duplicate-key and 4 MiB JSON limits. The root must be an existing ordinary
  relative directory below the configuration's physical parent; the complete
  candidate references use the existing portable 512-character, 16-component
  and 128-character-per-component limits. No directory listing, historical
  changelog scan, unselected fallback read, links/reparse descendants or
  hardlinked text leaves. At most 64 selected text files are read, each
  256,000 bytes/64,000 code points, aggregate 4 MiB. Text is strictly
  UTF-8 without BOM. Missing declared locations are review findings only
  under a valid root; unsafe locations and selected file failures are
  invalid input, not missing or ignored. Use trusted, quiescent local
  directories, not a hostile concurrently changing filesystem.
- Text (default) or JSON only. JSON has `schema_version: 1`,
  `report_type: "android_release_notes"`, version code, chosen fallback
  policy, local budget and `store_acceptance_checked: false`. Sorted
  locale rows identify version/default/no selection, present/blank/missing
  state, raw code points, UTF-16 units and UTF-8 bytes (null when not measured).
  Summary counts and finding codes contain no copy or input paths. At most
  64 rows and 128 findings. Exit **0** no local findings, **1** local
  findings, **2** invalid input/output failure; invalid input produces no
  partial report. This command does not change listing reports, run Fastlane,
  write source files, generate/trim translations, access an account or make
  a network request. The coverage policy is yours, not a universal
  Play-required-locale rule.

For full-history validation including images and other metadata,
[validate-fastlane-supply-metadata](https://github.com/ashutoshgngwr/validate-fastlane-supply-metadata)
already provides an offline option. Its changelog validation at
[pinned c8857fd](https://github.com/ashutoshgngwr/validate-fastlane-supply-metadata/blob/c8857fdbbd3e00f9a5cbe8604bcecfa95ce8fef8/main.go)
scans the archive's files and checks their trimmed rune counts. Here the
distinct workflow is an explicitly selected version and local expected-locale
coverage with an observable fallback decision; unrelated historical files
are ignored.

## Prepare a required-field handoff checklist

When a translator or teammate needs to know exactly which required draft fields remain unfilled, use a separate local task checklist. A missing locale is one original check finding, but may require several pieces of copy. This report expands that missing listing into individual local required-field tasks.

```sh
python -B -m storecopy_doctor plan-handoff examples/handoff/inline.json --mode inline
python -B -m storecopy_doctor plan-handoff examples/handoff/files.json --mode files --output json
```

The [fictional inline draft](examples/handoff/inline.json) and [equivalent file map](examples/handoff/files.json) intentionally have missing English listings, an additional Japanese Google Play listing, missing update copy, a blank field, an over-limit keyword field and a mismatched explicitly paired app name. They produce the same checklist: five locale rows, 17 local required field slots, five present nonblank slots and 12 tasks (seven slots in missing listings, four absent fields and one blank field). The original check still has **nine findings** and exit **1**. Task counts are not extra findings.

- Explicitly choose `--mode inline` or `--mode files`; input follows the existing manifest or file-map schema and its existing UTF-8, size and path limits. The union of declared required locale labels and actual supplied locale labels is checked. StoreCopy does not infer additional supported languages, translation equivalence or store eligibility. A separately generated Fastlane map can be used in files mode; this command does not run Fastlane or generate files.
- Each locale row shows whether it was declared required, whether a listing exists and counts of locally required field slots, present nonblank slots and tasks. The local required-field rule is the same as `check` (Google Play name/short/full description; App Store name/description/keywords plus `whats_new` for an explicit update). Omitted App Store release type has the existing initial behavior. Additional supplied locales still use the same local required-field rule; optional fields are not handoff tasks.
- Every task is exactly one required slot with a validated store, locale, field, state and local budget unit/minimum/maximum. States are `listing_missing` (expand absent declared locale into its local required fields), `field_absent` (listing present, required field omitted) or `blank` (present but blank according to the existing raw check). These are assignment items, not generated translations or judgments of content quality. Nonblank text can still be too long, contain unsuitable controls/line breaks, or disagree with a paired name. Such original findings still appear in the original code counts even when there are zero tasks.
- JSON (opt-in) is a separate `schema_version: 1`, `report_type: "required_field_handoff"` report containing the original profile/status, `store_acceptance_checked: false`, `summary`, `locale_coverage`, `tasks` and `original_finding_codes`. Locale rows and tasks are sorted by explicit store/locale/field labels, code counts by code. It includes those chosen scope labels and local budget metadata, not original copy, paths, free-text finding details or translations. The existing 64 declared and 64 supplied-locale limits per store bound the union to 256 locale rows and up to 896 local required slots for two configured stores (App Store update). Missing required listings can contribute several task rows while remaining one original finding per listing.
- Original local exit codes remain authoritative: 0 = no original findings, 1 = original findings (even if no handoff tasks), 2 = invalid input/output error with no partial checklist on input failure. The text/JSON checklist is only about required-slot presence and original finding counts, not completeness outside the declared scope, content quality, actual store readiness or approval. Run the original check for detailed field measurements and diagnostics. No CSV/HTML handoff format, automatic project discovery, file writing, translation service, account action or store upload is added.

## Check several app or game drafts together

For a small monorepo or indie portfolio, run one local **summary** check across up to eight explicitly chosen drafts. It does not discover projects or merge store metadata.

```sh
python -B -m storecopy_doctor check-batch examples/batch/portfolio.json
python -B -m storecopy_doctor check-batch examples/batch/portfolio.json --output json
python -B -m storecopy_doctor check-batch examples/batch/clean-only.json
```

The [fictional planner and puzzle portfolio](examples/batch/portfolio.json) checks one inline app draft and one file-backed game draft. It reports two drafts (one clean, one with findings), two configured store entries, three required locale labels, two supplied listings, six present measured fields and three local findings (one missing locale, one blank field, one missing field). Exit **1** reflects the findings in the game draft. The [clean-only example](examples/batch/clean-only.json) exits **0**.

Create a batch JSON with exactly `batch_schema_version: 1` and `drafts`:

```json
{
  "batch_schema_version": 1,
  "drafts": [
    {"id": "planner", "mode": "inline", "path": "apps/planner/draft.json"},
    {"id": "puzzle", "mode": "files", "path": "apps/puzzle/config.json"}
  ]
}
```

- Declare 1–8 entries, each with exactly `id`, `mode`, and `path`. IDs are unique, 1–48 lowercase ASCII letters/digits/hyphens, starting with a letter. Choose non-sensitive IDs because they appear in the report and diagnostic messages. Mode is explicitly `inline` (existing schema-version-1 manifest) or `files` (existing file-schema-version-1 map), not autodetected. A generated Fastlane map can be used in files mode after planning it separately; this command does not run Fastlane or plan a map.
- Each path is a portable relative `.json` reference below the batch config's physical parent (extension case-insensitive; native name lookup). Existing file-map component rules apply: at most 512 characters, 16 slash-separated components, 128 characters per component, ASCII, no absolute paths, dot segments, reserved device names, backslashes, colons, trailing dots/spaces or wildcards. Distinct draft input files are required; even case-only path aliases and physical aliases to another draft or the batch config are refused. All referenced directories and draft JSON leaves must be ordinary and unlinked; hardlinked draft leaves are refused.
- The batch configuration itself has the existing 4 MiB strict UTF-8/no-BOM JSON limit. All entries' schema/path syntax and physical draft locations are validated before any child draft is opened. The existing single-draft limits then apply independently: each draft JSON at most 4 MiB, plus up to 4 MiB referenced text for each files draft (256,000 bytes and 64,000 code points per text file). Eight files drafts allow at most 64 MiB of logical input bytes, plus the separate bounded batch JSON. Each reference is counted per occurrence, including shared text references within/across maps. A file map's text references remain relative to that map's own physical parent; the batch does not expand its scope.
- Use trusted, quiescent local directories, not an adversarial concurrent filesystem. No discovery, nested batches, remote access, config rewriting or report-file creation. Any invalid or missing child input, wrong mode, unsafe location or input limit refuses the entire batch with exit **2** and empty stdout, even after other drafts were valid. A child read error identifies the validated draft ID/mode; run the matching `check` or `check-files` for detailed diagnostics.
- Text (default) or JSON summarizes each draft's status, its existing six counts (configured stores, required locale labels, supplied listings, present measured fields, explicit name pairs and findings), and counts by finding code. The aggregate sums those counts across drafts, not unique store/locale/app identities. It includes how many drafts are clean or have findings. Draft rows are sorted by ID and finding codes by code. No original copy, file paths, locale/field-level rows or free-text finding details are included. JSON uses `schema_version: 1`, `report_type: "batch"`, explicit profile/status, `store_acceptance_checked: false`, `summary`, `drafts`, and `finding_codes`; this is a separate report type, not an input manifest or comparison snapshot.
- Exit **0** means all selected drafts have no local findings, **1** means at least one selected draft has local findings, and **2** means input/output error. Neither clean status nor the declared IDs authenticate the apps, prove coverage outside the configured scope or guarantee store acceptance. Use single-draft checks for detailed field reports or CSV/HTML export, and compare two explicit drafts for revision gates. `check-batch` accepts text/JSON only and has no comparison gate or CI wrapper mode; invoke the command directly in trusted local/CI environments if needed. Use the separate `compare-batch` below for portfolio revision gates.

## Compare revisions

Keep two local draft manifests and compare their measured changes before submitting a revision:

```sh
python -B -m storecopy_doctor compare examples/findings.json examples/clean.json
python -B -m storecopy_doctor compare examples/findings.json examples/clean.json --output json
```

This example reports 10 before findings, 0 after findings, 10 removed, 0 new and 0 retained, with one restored required listing and 12 changed field measurement/state rows out of 18. It exits **0** because the later draft has no local findings. Reversing the two arguments exits **1**. By default comparison exit codes are about the **after** draft: 0 = no local findings, 1 = local findings, 2 = invalid input, incompatible comparison scope or output error. Exit 0 does not mean equal text, improved content or store approval.

The two inputs must be explicit schema-version-1 manifests, each within the same input limits as `check`. Do not pass generated JSON reports or directories. They must configure the same stores, required locale label sets, additional supplied locale label sets, effective App Store release type and explicit name-pair sets. List and object order do not matter. Omitted App Store release type is equivalent to `initial` for this local profile; omitted and empty name-pair sets are equivalent. A scope mismatch refuses the comparison atomically (exit 2, no report) and describes the category of mismatch. Use separate checks if the scope itself changed. Missing required listings may appear or disappear within that scope.

The default text report and opt-in JSON report identify:

- Listing presence before and after, including required listings missing in both drafts.
- Every field row from either supplied listing, with local budget, state (`listing_missing`, `field_absent`, `blank`, `present`) and raw code point, UTF-16 and UTF-8 byte counts. Both absent listings have no field rows. Deltas are after minus before only where both values were measured; an absent value is **not** zero. Empty, present-but-blank strings are still measured.
- New, removed and retained findings by stable code/store/locale/field/peer identity. A finding with the same identity but an increased numeric overage remains retained; before and after diagnostics expose the change.

Comparison JSON has `schema_version: 1`, `report_type: "comparison"`, the current local profile, after status, scope, counts, listing and field rows, and `findings.new`, `findings.removed` and `findings.retained`. Absent measurement counts/deltas and absent before/after finding details are null. Existing single-draft report formats are unchanged. This comparison supports text and JSON only.

**Not a content diff.** Equal counts/states or no new findings cannot establish equal copy. No cross-draft string equality, semantic comparison, original content, hashes or input paths are included; the existing within-draft explicit app-name pairing checks still run. You choose the two drafts of the same app; app identity is not verified. Both inputs are read-only and no output file is created by the tool itself.

### Compare existing file-backed revisions

If each revision already uses a file map, compare the two configurations directly, without generating or saving intermediate inline manifests:

```sh
python -B -m storecopy_doctor compare-files examples/files/before.json examples/files/config.json
python -B -m storecopy_doctor compare-files examples/files/before.json examples/files/config.json --output json
```

The fictional before map has four local findings: an over-limit Google Play name, an explicitly paired name mismatch, a missing required Korean Google Play listing and blank Korean App Store keywords. The after map restores the listing and resolves all four local findings. It reports 4 before, 0 after, 4 removed, 0 new, 0 retained; one listing presence change and five changed measurement/state rows out of 18. Exit **0** reflects the after draft's local findings; reversing the example exits **1**.

Both inputs must be `file_schema_version: 1` maps, with the same limits and path rules as `check-files`. An inline manifest or a generated report is not a file map. Each map resolves its text files below its **own** physical configuration directory (the two directories may differ). The 4 MiB configuration and 4 MiB aggregate referenced-text limits apply independently to each map. The existing local comparison scope rules above still apply to the loaded drafts; file names and mapping order do not define scope. Use trusted, quiescent local snapshots and keep unchanged files accessible until comparison finishes.

Each input is independently validated and loaded in memory. Both must succeed before any comparison report is produced, so even a late invalid file results in exit 2 and empty stdout; safe diagnostics identify the before/after configuration and, where applicable, the validated field location. Scope mismatches use the existing comparison diagnostic. No intermediate manifest, original copy, input file paths or cross-draft content equality are emitted. Default text or opt-in JSON has the same bytes as an equivalent inline `compare`; HTML and CSV are not comparison outputs. This does not verify app identity, store eligibility or acceptance.

### Optional local regression gate for gradual cleanup

When a team already has known local findings, an explicit `--fail-on new-or-worsened` option on `compare` or `compare-files` can check for new findings or a strictly worsening measured limit without requiring the entire draft to be clean in that commit. It does not replace checking the final draft or the real store console.

```sh
python -B -m storecopy_doctor compare examples/gate/before.json examples/gate/improved.json --fail-on new-or-worsened
python -B -m storecopy_doctor compare examples/gate/before.json examples/gate/worsened.json --fail-on new-or-worsened --output json
python -B -m storecopy_doctor compare-files examples/files/before.json examples/files/before.json --fail-on new-or-worsened
```

The fictional before/improved/worsened drafts each have two local findings: an over-limit name and a missing full description. The improved name moves from 33 to 31 code points (distance above the local limit of 30 decreases from 3 to 1), so the **gate exit is 0** even though after status remains findings and both findings are still reported. The worsened name moves to 34 (distance increases from 3 to 4), so the **gate exit is 1** despite having no new finding identity. Comparing the file map to itself gives gate exit 0 with its four after findings still visible. Without the option, or with explicit `--fail-on after`, all three comparisons exit 1 and emit the unchanged original comparison report.

The opt-in exit gate triggers on:

- A new finding identity (the existing code/store/locale/field/peer identity).
- A retained `OVER_LIMIT` or `UNDER_LIMIT` whose distance beyond the local maximum or below the local minimum increases strictly. It uses the field's actual local budget unit (code points, or UTF-8 bytes for App Store keywords), not contextual counts, and does not parse diagnostic prose. Equality or improvement does not trigger this numeric condition.
- A retained unscored finding whose diagnostic detail changes. This conservative fallback requests review; it does not claim worsening severity. Current nonnumeric findings have fixed details, and the gate does not measure their severity, frequency, meaning or content changes. Unchanged unscored details are counted and fully reported, not treated as cleared issues.

The explicit gate returns 1 for any trigger, 0 for no trigger, and 2 for invalid input, incompatible scope or output errors (no partial report on invalid input). It never changes the underlying after status, field measurements, or new/removed/retained finding lists. Opt-in JSON adds a separate `gate` object with `basis`, `exit_code`, all after/new counts, retained-limit and unscored counts, `triggering_findings`, measured `worsened_limits` distances, and any `changed_unscored_details` identities; text gives the same gate basis and counts. Ordinary comparison output remains byte-for-byte unchanged, and the single-draft commands and single-draft CI wrapper modes do not accept this option.

**Gate exit 0 is not a clean report or approval.** It only says that this bounded local comparison did not trigger the opt-in gate. Other retained local findings still need attention, and unchanged counts/details do not establish unchanged wording, quality or harm. Use the regular after-draft check before submission and review actual store requirements separately.

## Compare a portfolio across revisions

If several apps share a release cycle, a portfolio sum alone can hide regressions: one app may improve while another gets worse. Compare two explicitly declared batches instead, pairing drafts by caller-supplied ID and applying the existing local comparison gate independently to each pair.

```sh
python -B -m storecopy_doctor compare-batch examples/batch_compare/before/portfolio.json examples/batch_compare/after/portfolio.json
python -B -m storecopy_doctor compare-batch examples/batch_compare/before/portfolio.json examples/batch_compare/after/portfolio.json --fail-on new-or-worsened --output json
python -B -m storecopy_doctor compare-batch examples/batch_compare/after/portfolio.json examples/batch_compare/after/portfolio.json --fail-on new-or-worsened
```

The fictional planner/puzzle example removes two local findings from the planner but introduces two in the puzzle. Total findings are 2 before and 2 after, yet the actual regression gate triggers on the puzzle (one triggering draft, two new finding identities, exit **1**). The puzzle also changes from an inline manifest to a file map. Comparing that after batch with itself gives gate exit **0** while its two after findings are explicitly still present. With the default after gate, the same comparison exits 1.

- Both inputs are existing `batch_schema_version: 1` configurations (each 1–8 distinct explicit draft entries). They must declare the **same unique ID set**; order does not matter. An ID is a caller-provided label, not a verified app identity. The paired input modes may differ: for example, explicit inline before and explicit files after. Paths resolve under each batch configuration's physical parent, and a file map's text references still resolve below its own physical parent. Within each batch all paths obey the existing distinct/ordinary/portable rules. The same file can be explicitly chosen on both sides for an unchanged snapshot; do not substitute a generated report or a nested batch.
- All schema/path syntax for both batches and the matching ID sets are checked before any child input location probes. All explicitly referenced JSON locations on both sides are preflighted before opening any child draft. Existing per-batch and per-draft limits apply independently: at most 64 MiB of logical draft bytes plus the separate 4 MiB batch config on each side (128 MiB logical draft bytes plus two bounded batch configs total). Shared file-map text references are counted per occurrence in their own maps. Use trusted, quiescent local snapshots. Any invalid child or incompatible comparison scope refuses the entire comparison atomically with exit 2 and empty stdout, even if earlier pairs were valid.
- Each pair uses the existing strict local comparison scope: same configured stores, required locale label sets, additional supplied locale sets, effective App Store release type, and explicit name-pair sets. Missing required listings may be restored or removed within that scope. A change in declared scope is not comparable by this command; investigate with separate checks. A mode change is only a local input-format change, not an app transfer, store compatibility or content-equality judgment.
- The separate metadata-only `batch_comparison` JSON report (schema version 1) has profile, **after** status, `store_acceptance_checked: false`, `cross_draft_content_compared: false`, aggregate `summary`, ID-sorted `drafts`, `finding_codes` and `gate`. Each draft includes before/after modes, after status, existing comparison counts (before/after/new/removed/retained findings, listing-row count and changed presence, field-row count and changed measurements), finding-code counts and a gate summary. Finding code rows report before, after, new, removed and retained counts; they are not individual identities. Aggregate counts are sums of the per-draft models (not unique stores, apps or finding identities). No original copy, input paths, locale/field identity rows or diagnostic details are emitted. Use the existing single-draft checks for detail; use the existing detailed comparison command when the two drafts use its supported input format.
- The default or explicit `--fail-on after` gate uses the existing after-finding exit condition per pair (a pair triggers when it has any after findings). `--fail-on new-or-worsened` uses the existing actual identity/numeric-limit gate per pair: new identities, worsened retained limits in the true local budget unit, and conservatively changed unscored retained details. The report includes numeric gate counts for all these classes and unchanged/unworsened retained counts, not their detailed identities. The portfolio gate triggers if **any** pair triggers. Improvements in another app cannot offset a triggering regression, even if aggregate counts or codes match. A non-triggering gate does not clear after findings.
- Exit 0 = selected local gate did not trigger; exit 1 = at least one paired draft triggered; exit 2 = invalid input/scope or output error. Text (default) and JSON only. This comparison cannot authenticate apps, establish equal copy, judge store acceptance, or approve content. No file writing, directory discovery, remote access, Fastlane execution, store action or CI wrapper mode is added. Run the command directly in trusted local/CI workflows.

## CI preflight with a retained report

Use the small [source wrapper](examples/ci/preflight.py) if a CI job should retain a draft report even when local findings fail the job. In single-draft mode it runs the existing `check` or `check-files` entry point with literal arguments, and preserves its exit status. From a trusted source checkout, with an existing temporary directory outside both the source and the current working directory:

```sh
temp_root="$(mktemp -d)"
python -B examples/ci/preflight.py --mode inline --input examples/clean.json --runner-temp "$temp_root" --name clean --output json
python -B examples/ci/preflight.py --mode files --input examples/files/config.json --runner-temp "$temp_root" --name files --output html
```

The successful calls create exactly `<temp_root>/clean/report.json` and `<temp_root>/files/report.html`. An intentional findings example is `--mode inline --input examples/findings.json --name findings` with the same temp root. It exits 1 and retains its report. Keep distinct fresh IDs for separate calls.

- The input path is relative to the caller's working directory, or explicit absolute. The original CLI still validates it. The wrapper only reads the configured source or file map; no discovery, deployment, rewriting or network request is added.
- Supply an existing absolute, ordinary, trusted runner temp directory separate from your checkout/caller. The directory ID is 1–48 lowercase ASCII letters/digits/hyphens, starts with a letter, and cannot be a Windows reserved device name. The child must not exist (even as a link). The wrapper creates it exclusively; simultaneous uses of the same ID cannot both succeed. Do not reuse a stale ID or allow untrusted concurrent modifications of the temp root. This is not a hostile-filesystem sandbox.
- For a single check, choose `--output json` (default), `text`, `html` or `csv`; the only published file is `report.json`, `report.txt`, `report.html` or `report.csv`. The bytes are exactly the existing CLI report. It is written to a temporary file and atomically published only after a complete exit 0/1 report. Invalid input (exit 2) creates no report. Wrapper argument, runner-path, timeout or write failures also exit 2. A stale prior report is never overwritten or treated as the new report.
- The wrapper uses the current Python executable and this checked-out source, without installing dependencies, evaluating input as commands or checking out another revision. Use a trusted, quiescent runner environment. Exit 0/1 is the same local draft check, not store acceptance.

A copyable [GitHub Actions workflow](examples/ci/storecopy-preflight.yml) uses the existing pinned checkout/setup-python actions and pinned [upload-artifact v4.6.2](https://github.com/actions/upload-artifact/tree/ea165f8d65b6e75b540449e92b4886f43607fa02). It runs on trusted `main` pushes or a manual dispatch on `main`, with read-only repository permissions and no retained checkout credentials, and does not check out a ref from a user input. Copy it to `.github/workflows/storecopy-preflight.yml` in a trusted source checkout; change the explicit mode/input to your own authorized draft. If the source is vendored, adjust the script path to that trusted source. Do not run an untrusted replacement of the source with privileged credentials.

The workflow's preflight step records the numeric exit status and exits with that same status (no continue-on-error). Its retention step runs when not cancelled and the status is 0 or 1, even if findings made the job fail. Status 2 skips report upload. The example uploads only the fixed report file from the runner temp directory for seven days, not the input or project. Reports omit draft copy, but include locale/field identifiers and measurements; only retain them where the repository/artifact audience is authorized. The scanner remains offline; artifact storage is a separate, explicit GitHub Actions operation. It does not submit copy or grant approval.

To retain a single-draft CSV artifact, select `--output csv` on the wrapper; if adapting the sample workflow, also change its artifact path explicitly to `report.csv`. The checked-in sample continues to retain JSON.

The normal native contract tests exercise the wrapper and, on POSIX with Bash, replay the actual workflow's shell block with synthetic runner paths and a local artifact-presence gate. This does not claim an actual hosted upload was performed by a local test.

### Retain a before/after CI comparison report

The same wrapper can run a comparison with two explicit source inputs. Use `--mode compare` for inline manifests or `--mode compare-files` for file maps, and specify **both** `--before` and `--after` instead of `--input`. The paths are relative to the calling directory or absolute; each file map resolves its own text files under its own physical parent. The existing local scope checks apply.

```sh
temp_root="$(mktemp -d)"
python -B examples/ci/preflight.py --mode compare --before examples/gate/before.json --after examples/gate/improved.json --fail-on new-or-worsened --runner-temp "$temp_root" --name comparison --output json
python -B examples/ci/preflight.py --mode compare-files --before examples/files/before.json --after examples/files/before.json --fail-on new-or-worsened --runner-temp "$temp_root" --name file-comparison --output text
```

These examples retain `comparison/report.json` and `file-comparison/report.txt`, respectively. Both use the explicit local gate and exit 0 with after findings still present (two and four, respectively). Changing the first after path to `examples/gate/worsened.json` triggers exit 1 even though the finding identities are unchanged. The full existing report, including the after findings and explicit gate basis/counts, is retained on either exit. A comparison gate exit 0 does **not** mean those findings are cleared, copy is unchanged, or stores have approved anything.

The default comparison gate is `after`: omit `--fail-on` or specify `--fail-on after` for the ordinary comparison output and after-status exit code. `--fail-on new-or-worsened` is optional and supported only in comparison modes. Comparison output is JSON (default) or text, not HTML or CSV. Mixed single/check or comparison arguments are refused. The wrapper passes literal paths and options to the existing CLI without evaluating file contents or constructing remote refs; both inputs must validate or exit 2 produces no new report. The same exclusive runner-temp ID, atomic report publication, and no-overwrite rules apply.

A separate copyable [comparison workflow](examples/ci/storecopy-compare-preflight.yml) uses the same immutable action pins and trusted-main/read-only constraints as the single-check example. Copy it to `.github/workflows/storecopy-compare-preflight.yml` in a trusted source checkout. Set the explicit mode, two paths and fail-on choice in its step environment to your authorized snapshots. It defaults to the fictional improved inline draft with `new-or-worsened`, records the precise numeric gate exit in `GITHUB_OUTPUT`, and exits with that same code. Its separate artifact step retains the fixed JSON report on exit 0/1 only, including gate exit 0 when the after draft contains findings. It skips exit 2/cancellation; existing stale output is never treated as a new report. The single-draft workflow remains unchanged.

The native tests replay the actual comparison workflow shell block and local gate states for both source modes. This does not perform a hosted upload or store action; only an authorized active GitHub Actions workflow can upload the report. Use an ordinary final-draft check and the actual store console before submitting anything.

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
