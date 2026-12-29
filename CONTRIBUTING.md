# Contributing

Toris StoreCopy Doctor is a small, offline app/game listing draft checker. Contributions should make the explicit local contract easier to use or more reliable, without presenting local results as store validation.

## Verify locally

Use Python 3.9 or later and run from the repository root:

```sh
python -B -m unittest discover -s tests -v
python -B -m storecopy_doctor check examples/clean.json
python -B -m storecopy_doctor check examples/findings.json --output json
```

The clean example exits 0; the findings example intentionally exits 1. Test through the actual command, not just its internal functions. Native Windows, macOS and Linux behavior matters, including the actual JSON wire format, exit status and error handling.

## Portable archive

The local builder in `scripts/build_zipapp.py` has an explicit runtime source allowlist. When a runtime module is added or removed, update that list and the archive contract tests deliberately. Do not add draft data, credentials, examples, generated archives or checkout metadata to the package. Keep the MIT license in the archive and the checked-out source trusted; no release or upload is part of this builder.

## Maintain the profile

- Check changes to documented store limits or requirements against current official Google Play or Apple references. Record the source and date in [docs/PROFILE.md](docs/PROFILE.md), distinguish documented facts from local Unicode conventions, and update the tests and both user guides.
- Keep schema version 1 deterministic. A deliberate incompatible change needs explicit documentation and versioning; do not silently change a measure, field, sort order, error handling or default.
- Preserve original text. Do not normalize or truncate, guess locales, resolve brand/semantic claims, or silently translate storefront copy.
- Maintain the local-only boundary. No credentials, account or release automation, marketplace uploads, network dependencies, directory discovery or input-file rewriting. A successful local result must not claim approval.

## Add focused tests

Use invented, rights-cleared fixtures. Never put actual users' private app copy, credentials or Console exports in this repository. Include valid and malformed input, limit equality and one over, omitted/blank optional and required fields, Unicode composed/decomposed forms and non-BMP sequences, explicit locale/pair behavior, stable output after object reordering, no raw input leakage, no writes and output failure where the platform permits.

Each change should have a clear user benefit and pass the existing contract tests as well as new regressions. Explain anything that could not be verified rather than weakening tests. Keep source links direct and use paraphrases instead of copying publisher documentation.

Thanks for helping keep the tool narrow, useful and trustworthy.
