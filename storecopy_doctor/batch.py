"""Read explicitly named local drafts and summarize existing check reports."""

from collections import Counter
from pathlib import Path
import re
import stat

from .file_adapter import _components, _regular_text, _unlinked, load_file_manifest
from .parser import MAX_INPUT_BYTES, ManifestError, load_manifest, read_json_file
from .policy import PROFILE, build_report


MAX_DRAFTS = 8
_ID = re.compile(r"[a-z][a-z0-9-]{0,47}")
_COUNTS = (
    "stores", "required_locales", "listings", "fields_measured", "name_pairs", "findings",
)


def _prepare(data):
    """Validate the complete batch schema and lexical scope before path probes."""
    if type(data) is not dict or data.keys() != {"batch_schema_version", "drafts"}:
        raise ManifestError("batch must contain exactly batch_schema_version and drafts")
    if type(data["batch_schema_version"]) is not int or data["batch_schema_version"] != 1:
        raise ManifestError("batch_schema_version must be the integer 1")
    drafts = data["drafts"]
    if type(drafts) is not list or not 1 <= len(drafts) <= MAX_DRAFTS:
        raise ManifestError("drafts must contain 1 to 8 entries")

    plans = []
    ids = set()
    paths = set()
    for entry in drafts:
        if type(entry) is not dict or entry.keys() != {"id", "mode", "path"}:
            raise ManifestError("each draft must contain exactly id, mode and path")
        label, mode, reference = entry["id"], entry["mode"], entry["path"]
        if type(label) is not str or _ID.fullmatch(label) is None:
            raise ManifestError("draft id must be 1 to 48 lowercase ASCII letters, digits or hyphens, starting with a letter")
        if label in ids:
            raise ManifestError("draft id must be unique")
        if type(mode) is not str or mode not in ("inline", "files"):
            raise ManifestError(f"draft {label}: mode must be inline or files")
        if type(reference) is not str:
            raise ManifestError(f"draft {label}: path must be a portable relative JSON path")
        try:
            parts = _components(reference, extension=".json")
        except ManifestError:
            raise ManifestError(f"draft {label}: path must be a portable relative JSON path") from None
        # Reject even ASCII case-only aliases portably, regardless of the
        # current filesystem's case behavior.
        folded = reference.lower()
        if folded in paths:
            raise ManifestError("draft paths must be distinct (including ASCII case)")
        paths.add(folded)
        ids.add(label)
        plans.append((label, mode, parts))
    return sorted(plans)


def _physical_drafts(config, plans):
    """Preflight every explicitly named JSON leaf before opening any draft."""
    try:
        root = Path(config).parent.resolve(strict=True)
        config_path = Path(config).resolve(strict=True)
        config_info = config_path.stat()
    except (OSError, ValueError, RuntimeError):
        raise ManifestError("could not identify batch directory") from None
    seen_paths = {config_path}
    # Inode identity is meaningful on normal supported local filesystems.
    # Lexical duplicate paths and regular single links are checked separately.
    seen_files = {(config_info.st_dev, config_info.st_ino)} if config_info.st_ino else set()
    selected = []
    for label, mode, parts in plans:
        try:
            path = root
            for component in parts[:-1]:
                path /= component
                info = path.lstat()
                if not _unlinked(info) or not stat.S_ISDIR(info.st_mode):
                    raise ManifestError("draft parent must be an ordinary unlinked directory")
            path /= parts[-1]
            info = path.lstat()
            if not _regular_text(info):
                raise ManifestError("draft input must be an unlinked regular file")
            if info.st_size > MAX_INPUT_BYTES:
                raise ManifestError("draft JSON exceeds the 4 MiB input limit")
            physical = path.resolve(strict=True)
            try:
                physical.relative_to(root)
            except ValueError:
                raise ManifestError("draft must remain below the batch directory") from None
            identity = (info.st_dev, info.st_ino)
            if physical in seen_paths or (info.st_ino and identity in seen_files):
                raise ManifestError("draft inputs must be distinct from each other and the batch config")
            seen_paths.add(physical)
            if info.st_ino:
                seen_files.add(identity)
            selected.append((label, mode, physical))
        except ManifestError as exc:
            raise ManifestError(f"draft {label}: {exc}") from None
        except (OSError, ValueError, TypeError, RuntimeError):
            raise ManifestError(f"draft {label}: could not inspect explicit draft input") from None
    return selected


def _code_rows(counts):
    return [{"code": code, "count": counts[code]} for code in sorted(counts)]


def check_batch(path: Path) -> dict:
    """Summarize at most eight independent, explicitly chosen draft checks.

    Existing input limits apply per draft, so eight file maps allow at most
    64 MiB logical input bytes (plus the separate batch JSON). No input copy
    or paths are retained in the report. Quiescent directories are required.
    """
    plans = _prepare(read_json_file(path))
    selected = _physical_drafts(path, plans)
    rows = []
    totals = {key: 0 for key in _COUNTS}
    all_codes = Counter()
    for label, mode, draft_path in selected:
        loader = load_manifest if mode == "inline" else load_file_manifest
        try:
            report = build_report(loader(draft_path))
        except ManifestError:
            # The single-draft command can diagnose the selected input. The
            # batch diagnostic intentionally contains only the validated ID
            # and mode, never nested path, diagnostic details or draft copy.
            raise ManifestError(f"draft {label}: invalid {mode} input; run the matching single-draft check") from None
        counts = {key: report["summary"][key] for key in _COUNTS}
        codes = Counter(finding["code"] for finding in report["findings"])
        rows.append({
            "id": label, "mode": mode, "status": report["status"],
            "summary": counts, "finding_codes": _code_rows(codes),
        })
        for key, number in counts.items():
            totals[key] += number
        all_codes.update(codes)
    clean = sum(row["status"] == "clean" for row in rows)
    return {
        "schema_version": 1,
        "report_type": "batch",
        "profile": PROFILE,
        "status": "findings" if totals["findings"] else "clean",
        "store_acceptance_checked": False,
        "summary": {
            "drafts": len(rows), "clean_drafts": clean,
            "finding_drafts": len(rows) - clean, **totals,
        },
        "drafts": rows,
        "finding_codes": _code_rows(all_codes),
    }


def render_batch_text(report):
    totals = report["summary"]
    lines = [
        "StoreCopy Doctor | local batch draft check",
        f"Profile: {report['profile']}",
        f"Status: {report['status']} (local checks only).",
        "Store acceptance checked: no. This is not a store approval or app identity check.",
        "",
        "Summary (counts summed across drafts, not unique stores/locales):",
        f"  Drafts: {totals['drafts']}",
        f"  Clean drafts: {totals['clean_drafts']}",
        f"  Drafts with findings: {totals['finding_drafts']}",
        f"  Configured store entries: {totals['stores']}",
        f"  Required locale labels: {totals['required_locales']}",
        f"  Supplied listings: {totals['listings']}",
        f"  Present fields measured: {totals['fields_measured']}",
        f"  Explicit name pairs: {totals['name_pairs']}",
        f"  Local findings: {totals['findings']}",
        "",
        "Draft summaries (IDs from the explicit batch configuration):",
    ]
    for row in report["drafts"]:
        counts = row["summary"]
        lines.extend((
            f"  {row['id']} ({row['mode']}): {row['status']}, {counts['findings']} findings.",
            f"    Stores: {counts['stores']}; required locales: {counts['required_locales']}; "
            f"listings: {counts['listings']}; measured fields: {counts['fields_measured']}; "
            f"name pairs: {counts['name_pairs']}.",
        ))
        codes = ", ".join(f"{item['code']}={item['count']}" for item in row["finding_codes"])
        lines.append(f"    Finding codes: {codes or 'none'}.")
    lines.extend(("", "Total finding codes:"))
    if report["finding_codes"]:
        lines.extend(f"  {item['code']}: {item['count']}" for item in report["finding_codes"])
    else:
        lines.append("  None.")
    lines.extend(("", "Read-only local summary; run check or check-files for per-draft details."))
    return "\n".join(lines) + "\n"
