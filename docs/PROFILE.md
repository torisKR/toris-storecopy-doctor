# Local copy check profile

Profile ID: `storecopy-local-2026-12-29` · Input/report schema: 1 · Tool version: 0.1.0

The profile covers ordinary **Google Play store-listing copy** and **App Store product-page copy**. It is not a reproduction of either marketplace's validator. Numeric reference facts were checked on 2026-12-29 KST; local enforcement and store requirements are distinguished below.

## Field budgets

| Store | Field | Documented limit | Local measurement | Required in this local complete-copy profile | Single line |
| --- | --- | ---: | --- | --- | --- |
| Google Play | `app_name` | 30 characters | code points | yes | yes |
| Google Play | `short_description` | 80 characters | code points | yes | yes |
| Google Play | `full_description` | 4,000 characters | code points | yes | no |
| App Store | `app_name` | 2–30 characters | code points | yes | yes |
| App Store | `subtitle` | 30 characters | code points | no | yes |
| App Store | `description` | 4,000 characters | code points | yes | no |
| App Store | `keywords` | 100 bytes (field reference); 100 characters (marketing guides) | UTF-8 bytes | yes | yes |
| App Store | `promotional_text` | 170 characters | code points | no | no |
| App Store | `whats_new` | 4,000 characters | code points | only if explicitly `release_type: "update"` | no |

Official sources specify the Google Play numerical character limits equally for full-width and half-width writing. They do not establish whether supplementary Unicode, combining sequences or all other Unicode representations are counted as scalar values, UTF-16 units or grapheme clusters by the real console. We use code points as a clearly labeled local convention, not an asserted platform algorithm.

For App Store keywords, the [platform version field reference](https://developer.apple.com/help/app-store-connect/reference/app-information/platform-version-information/) says **100 bytes**; the [product page guide](https://developer.apple.com/app-store/product-page/) and [search guide](https://developer.apple.com/app-store/search/) describe **100 characters**. This profile deliberately uses the more conservative local **UTF-8 byte** budget and displays both other counts. The source's byte wording does not itself specify encoding; verify your actual console and don't infer acceptance from a report.

Fields marked required above form this tool's local draft completeness checklist. Google's [setup guide](https://support.google.com/googleplay/android-developer/answer/9859152?hl=en) lists three ordinary listing fields; its [short-description guidance](https://support.google.com/googleplay/android-developer/answer/9866151?hl=en) explicitly requires the short description for publication. Apple's [App and compliance information](https://developer.apple.com/help/app-store-connect/reference/app-information/app-and-compliance-information/) establishes the app-name minimum and name/subtitle caps, and its platform reference identifies description and keywords as required. The tool treats subtitle and promotional text as optional; absence is not a local issue. Apple's first release does not expose What's New, while subsequent versions require it. The tool only imposes that requirement for a declared update; it still measures the supplied string if present otherwise.

Apple's official reference specifies plain text (with line breaks if needed) for description, not HTML. This local tool does not parse markup or check copy semantics; keep the actual description in the supported format. The single-line column is a local copy-hygiene convention rather than a general claim about store validation.

## Separate opt-in Android release-note profile

The listing-copy profile and its existing budgets are unchanged.
`check-android-release-notes` uses report profile
`storecopy-android-release-notes-local-2026-12-30` (schema version 1).
Google's [release instructions](https://support.google.com/googleplay/android-developer/answer/9859348?hl=en)
allow multiline notes and specify 500 Unicode characters per language.
The local estimate is 500 raw Unicode code points, without changing text;
nonblank and blank notes over the cap are both over-limit findings. Blank
uses Python `str.strip()`, a local convention, not Fastlane whitespace
semantics. Expected locale coverage is explicitly user-defined, not a Play
submission mandate.
[Selection, schema, limits and first use](../README.md#check-the-selected-android-release-notes-before-a-release)
are separate from listing maps and comparisons. No effective remote
release, app content, eligibility, policy or store acceptance is verified.

## Exact length measures

The input string is not altered. No normalization, trimming for measurement, translation, escaping-to-fit or grapheme segmentation is applied.

- `code_points`: Python string length after valid Unicode scalar JSON decoding.
- `utf16_units`: number of UTF-16 code units, without a BOM.
- `utf8_bytes`: length in UTF-8 bytes.

| String | Code points | UTF-16 units | UTF-8 bytes |
| --- | ---: | ---: | ---: |
| `A` | 1 | 1 | 1 |
| `가` (precomposed) | 1 | 1 | 3 |
| `가` (decomposed) | 2 | 2 | 6 |
| `😀` | 1 | 2 | 4 |
| `👩‍💻` | 3 | 5 | 11 |

A glyph can use multiple code points. The measured counts can disagree, and none of these metrics is universally a “visible character” count. Equality with a local cap passes; a nonblank value above the selected budget is a local finding. Whitespace is inspected only to decide whether a field is blank (Python `str.strip()`); present blank strings still have their original counts. A required blank skips min/max checks but can have input-hygiene findings.

## Manifest schema

Use one explicit, trusted, stationary UTF-8 JSON regular file, up to 4 MiB before decoding. No byte-order mark (BOM). A nonregular, symbolic-link or reparse-point leaf is refused. Trusted local parent directories and system path aliases are permitted; this is not an ancestry guard or sandbox. The reader does not discover manifests or traverse source trees.

- Top level: exactly integer `schema_version: 1` and object `stores`, plus optional `name_pairs`.
- `stores`: a nonempty object limited to `google_play` and `app_store`. Each store requires precisely `required_locales` and `listings`; only App Store accepts optional `release_type` (`initial` or `update`).
- `required_locales`: 1–64 distinct locale labels per store. This is your expected coverage, not a store allowlist. Additional supplied listings are checked.
- `listings`: object of 0–64 locale labels. Each listing is an object of known fields from the table, all string values up to 64,000 code points. Missing fields are draft findings when required, not malformed input.
- `name_pairs`: optional array of up to 64 distinct objects, each exactly `google_play` and `app_store` locale string keys. Both stores must be configured and each label must be in the corresponding required list. One-to-many pairs are allowed. Names compare only when both are present and nonblank, by raw exact equality.
- Unknown keys/fields, repeated JSON keys, duplicate entries in a required-locale list or duplicate identical name pairs, malformed JSON, nonfinite JSON numbers, invalid Unicode scalar strings and shape/type errors are invalid input.

Locale labels match the narrow ASCII pattern `^[a-z]{2,3}(-[A-Z][a-z]{3})?(-([A-Z]{2}|[0-9]{3}))?$`. This handles common labels without promising they are all supported by each marketplace. The tool neither verifies language eligibility nor maps aliases automatically.

Examples checked in the official locale references:

| Intended language | Google Play listing | App Store Connect metadata |
| --- | --- | --- |
| Korean | `ko-KR` | `ko` |
| Japanese | `ja-JP` | `ja` |
| US English | `en-US` | `en-US` |
| Simplified Chinese | `zh-CN` | `zh-Hans` |
| Traditional Chinese | `zh-TW` | `zh-Hant` |
| Spanish market example (not equivalent aliases) | `es-419` (Latin America) | `es-MX` (Mexico) |

See [Google translations and localization](https://support.google.com/googleplay/android-developer/answer/9844778?hl=en-en) and [Apple locale shortcodes](https://developer.apple.com/documentation/appstoreconnectapi/managing-metadata-in-your-app-by-using-locale-shortcodes). Storefront display can depend on locale, location, device settings, primary language and fallback. Listing localization is distinct from translations bundled in your actual app.

## Findings and result contract

| Code | Local meaning |
| --- | --- |
| `MISSING_LOCALE` | Expected locale has no listing; the missing locale alone is reported. |
| `MISSING_FIELD` | Required field is absent in a supplied listing. |
| `BLANK_FIELD` | Required field is present but whitespace-only. |
| `OVER_LIMIT` | Present nonblank field exceeds its budget in the specified local unit. |
| `UNDER_LIMIT` | Nonblank App Store name has fewer than two local code points. |
| `SINGLE_LINE_BREAK` | A single-line field contains CR or LF. |
| `CONTROL_CHARACTER` | A C0 or C1 control other than permitted multiline tab/CR/LF; CR/LF in single-line fields are handled by the line-break check. |
| `NAME_MISMATCH` | Explicit name pair's two raw nonblank app names differ. |

Optional blank values are allowed; hygiene checks may still apply to any supplied value. Unicode format characters such as ZWJ, combining marks and non-ASCII text are not automatically findings. More than one applicable finding per present field is possible.

JSON report keys, in order, are `schema_version`, `profile`, `status`, `counting`, `summary`, `fields`, `findings`. The counting object identifies code-point and UTF-8-byte budgets, no normalization and `store_acceptance_checked: false`.

Fields include the store, locale and field identifiers, required/present/blank flags, three counts, local budget unit, maximum and optional minimum. Absent known fields have null counts and null blank flag. Supplied listings produce rows for all known fields, but missing locales do not produce field rows. Field rows sort by store, locale and field. Findings include code, store, locale, field, fixed detail and peer store/locale (only populated for a name mismatch). They sort by `(store, locale, field or '', code, peer_store or '', peer_locale or '')`. JSON is deterministic, uses ASCII escapes and a final LF.

An exit of 0 is local clean, 1 is local findings, 2 is invalid/setup/output error. Invalid input produces no report; an OS output failure can interrupt output. The tool does not expose raw copy or raw input path in reports or diagnostics. It does not mutate files. Locale and field identifiers in output may still be sensitive in some projects.

## Official references and human review

Official documentation opened and checked on 2026-12-29 KST. These pages are the authoritative references for their own scope; they may change independently of this pinned local profile.

### Google Play

- [Create and set up your app](https://support.google.com/googleplay/android-developer/answer/9859152?hl=en), store listing field limits and localization.
- [Add preview assets](https://support.google.com/googleplay/android-developer/answer/9866151?hl=en), short-description requirement, character cap and recommendation section.
- [Metadata policy](https://support.google.com/googleplay/android-developer/answer/9898842?hl=en), actual requirements for accurate, appropriate listing copy. Title restrictions are specific to relevant metadata fields; do not treat a simple token match as policy enforcement.
- [Translate and localize your app](https://support.google.com/googleplay/android-developer/answer/9844778?hl=en-en), official supported label examples and translation behavior.
- [Listing resource reference](https://developers.google.com/android-publisher/api-ref/rest/v3/edits.listings), localized API metadata shape. This tool does not call that API.

### App Store

- [App and compliance information](https://developer.apple.com/help/app-store-connect/reference/app-information/app-and-compliance-information/), localized name and subtitle.
- [Platform version information](https://developer.apple.com/help/app-store-connect/reference/app-information/platform-version-information/), description, promotional text, keywords and What's New limits and requirements.
- [Required, localizable, and editable properties](https://developer.apple.com/help/app-store-connect/reference/app-information/required-localizable-and-editable-properties/), separate submission/edit requirements.
- [Creating your product page](https://developer.apple.com/app-store/product-page/) and [App Store search](https://developer.apple.com/app-store/search/), marketing recommendations and conflicting keyword count phrasing.
- [App Review Guidelines, 2.3 Accurate Metadata](https://developer.apple.com/app-store/review/guidelines/), accurate functionality, in-app purchase disclosure, appropriate and relevant metadata.
- [Localize app information](https://developer.apple.com/help/app-store-connect/manage-app-information/localize-app-information/), [App Store localizations](https://developer.apple.com/help/app-store-connect/reference/app-information/app-store-localizations/) and [locale shortcodes](https://developer.apple.com/documentation/appstoreconnectapi/managing-metadata-in-your-app-by-using-locale-shortcodes).

### Before real submission

Review the actual app and applicable current rules separately:

- Does copy accurately reflect the shipped app and distinguish paid features or subscriptions from free ones? Are rights to names, marks and content verified?
- Does the metadata suit the audience, avoid misleading ranking or unrelated keywords, and accurately represent the advertised functionality? Google title restrictions and short-description recommendations have different scope. Apple's promotional text can share legitimate news or offers; that does not permit false claims or irrelevant content.
- Are required support/privacy URLs, screenshots, age ratings, category, localization and other product-specific requirements complete? Are the chosen store labels supported in the live console?
- Verify real character/byte counters, version and account eligibility, current required tests and review steps. Never use this tool to bypass them.

No SEO, keyword semantics, copyright, regulatory, privacy or policy compliance judgment is attempted. No live account or remote publish operations, credentials, external calls, automatic metadata rewriting or approval guarantee. A clean result is only evidence about the explicitly local checks described here.
