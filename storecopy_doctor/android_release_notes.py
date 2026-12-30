"""Bounded, read-only check of one explicit Android release-note scope."""

from pathlib import Path

from .fastlane_plan import _directory
from .file_adapter import MAX_TOTAL_BYTES, _components, _read_text
from .parser import ManifestError, read_json_file, validate_manifest


_PROFILE = "storecopy-android-release-notes-local-2026-12-30"
_MAX_VERSION_CODE = 2_100_000_000
_MAX_NOTE_CODE_POINTS = 500


def _prepare(data):
    required = {"release_notes_schema_version", "metadata_path", "version_code", "required_locales"}
    if (type(data) is not dict or not required <= data.keys()
            or not data.keys() <= required | {"fallback_policy"}):
        raise ManifestError("release-note config requires schema version, metadata_path, version_code and required_locales")
    if type(data["release_notes_schema_version"]) is not int or data["release_notes_schema_version"] != 1:
        raise ManifestError("release_notes_schema_version must be the integer 1")
    version = data["version_code"]
    if type(version) is not int or not 1 <= version <= _MAX_VERSION_CODE:
        raise ManifestError("version_code must be an integer in 1..2100000000")
    policy = data.get("fallback_policy", "exact-only")
    if type(policy) is not str or policy not in ("exact-only", "allow-default"):
        raise ManifestError("fallback_policy must be exact-only or allow-default")
    directory = data["metadata_path"]
    if type(directory) is not str:
        raise ManifestError("metadata_path must be a portable relative directory path")

    # Same explicit scope/locale grammar as existing listing checks, but no
    # listing check is performed. Validate ALL candidate path syntax first.
    validate_manifest({"schema_version": 1, "stores": {"google_play": {
        "required_locales": data["required_locales"], "listings": {}}}})
    plans = {}
    for locale in sorted(data["required_locales"]):
        prefix = f"{directory}/{locale}/changelogs"
        try:
            exact = _components(f"{prefix}/{version}.txt")
            fallback = (_components(f"{prefix}/default.txt")
                        if policy == "allow-default" else None)
        except ManifestError:
            raise ManifestError(f"{locale}: paths must satisfy portable relative text-reference limits") from None
        plans[locale] = (exact, fallback)
    return version, policy, tuple(directory.split("/")), plans


def _exists(path):
    # FileNotFoundError alone means absence. A dangling link has lstat info
    # and must be refused by the shared reader, never treated as missing.
    try:
        path.lstat()
    except FileNotFoundError:
        return False
    return True


def check_release_notes(path: Path) -> dict:
    """Check only the declared locales for the selected version and policy.

    Trusted, quiescent local directories only, like the existing file adapter.
    This is not a full Supply configuration resolver or store acceptance test.
    """
    version, policy, root_parts, plans = _prepare(read_json_file(path))
    rows = []
    findings = []
    remaining = MAX_TOTAL_BYTES

    def missing(row, state, code):
        row["state"] = state
        findings.append({"locale": row["locale"], "code": code})

    try:
        root = Path(path).parent.resolve(strict=True)
        directory = root
        for part in root_parts:
            directory /= part
            _directory(directory, root)

        for locale, (exact, fallback) in plans.items():
            row = {"locale": locale, "selection": None, "state": None,
                   "code_points": None, "utf16_units": None, "utf8_bytes": None}
            rows.append(row)
            parent = directory / locale
            if not _directory(parent, root, missing_ok=True):
                missing(row, "locale_missing", "MISSING_LOCALE")
                continue
            notes = parent / "changelogs"
            if not _directory(notes, root, missing_ok=True):
                missing(row, "changelog_directory_missing", "MISSING_CHANGELOG_DIRECTORY")
                continue

            if _exists(root.joinpath(*exact)):
                row["selection"], selected = "version", exact
            elif fallback is not None and _exists(root.joinpath(*fallback)):
                row["selection"], selected = "default", fallback
            else:
                missing(row, "version_missing", "MISSING_VERSION_NOTE")
                continue

            # Once selected, an unusable leaf is invalid, not absent. Never
            # consult the fallback after a blank, unreadable or unsafe exact.
            try:
                value, size = _read_text(root, selected, remaining)
            except ManifestError as exc:
                raise ManifestError(f"{locale}: {exc}") from None
            remaining -= size
            row["state"] = "blank" if value.strip() == "" else "present"
            row["code_points"] = len(value)
            row["utf16_units"] = len(value.encode("utf-16-le")) // 2
            row["utf8_bytes"] = size
            if row["state"] == "blank":
                findings.append({"locale": locale, "code": "BLANK_NOTE"})
            if len(value) > _MAX_NOTE_CODE_POINTS:
                findings.append({"locale": locale, "code": "OVER_LIMIT"})
    except ManifestError:
        raise
    except (OSError, ValueError, TypeError, RuntimeError):
        raise ManifestError("could not inspect explicit release-note location") from None

    # Initially empty report rows only retain fixed metadata; no user text,
    # input paths, unvalidated labels, or inaccessible files are echoed.
    summary = {
        "expected_locales": len(rows),
        "version_selected": sum(r["selection"] == "version" for r in rows),
        "default_selected": sum(r["selection"] == "default" for r in rows),
        "missing_locales": sum(r["state"] == "locale_missing" for r in rows),
        "missing_changelog_directories": sum(r["state"] == "changelog_directory_missing" for r in rows),
        "missing_version_notes": sum(r["state"] == "version_missing" for r in rows),
        "blank_notes": sum(r["state"] == "blank" for r in rows),
        "over_limit_notes": sum(r["code"] == "OVER_LIMIT" for r in findings),
        "findings": len(findings),
    }
    return {
        "schema_version": 1,
        "report_type": "android_release_notes",
        "profile": _PROFILE,
        "status": "findings" if findings else "clean",
        "store_acceptance_checked": False,
        "version_code": version,
        "fallback_policy": policy,
        "budget_unit": "code_points",
        "max": _MAX_NOTE_CODE_POINTS,
        "summary": summary,
        "locales": rows,
        "findings": findings,
    }


def render_release_notes_text(report):
    lines = [
        "StoreCopy Doctor | local Android release-note check",
        f"Profile: {report['profile']}",
        f"Version code: {report['version_code']}; fallback policy: {report['fallback_policy']}",
        "Status: " + ("findings (review local draft)." if report["findings"]
                      else "clean (no local findings)."),
        "Store acceptance checked: no. This is not a Fastlane run or a store approval check.",
        f"Local budget: up to {report['max']} raw Unicode code points; multiline allowed.",
        "Expected locale coverage is a local team policy. No text normalization.",
        "",
        "Summary:",
    ]
    for key, count in report["summary"].items():
        lines.append(f"  {key.replace('_', ' ').capitalize()}: {count}")
    lines.extend(("", "Selected release-note measurements (copy and paths omitted):"))
    for row in report["locales"]:
        selection = row["selection"] or "none"
        state = row["state"].replace("_", " ")
        measurement = (
            f"{row['code_points']} code points; {row['utf16_units']} UTF-16 units; "
            f"{row['utf8_bytes']} UTF-8 bytes" if row["selection"] is not None
            else "not measured"
        )
        lines.append(f"  {row['locale']}: {selection}, {state}; {measurement}.")
    lines.extend(("", "Local findings:"))
    for finding in report["findings"]:
        lines.append(f"  [{finding['code']}] {finding['locale']}")
    if not report["findings"]:
        lines.append("  None in these local checks.")
    lines.extend(("", "Read-only local check; verify the actual release separately."))
    return "\n".join(lines) + "\n"
