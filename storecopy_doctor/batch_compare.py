"""Local portfolio comparisons using the existing per-draft scope and gate."""

from collections import Counter
from pathlib import Path

from .batch import _physical_drafts, _prepare
from .compare import ScopeError, compare_manifests, with_regression_gate
from .file_adapter import load_file_manifest
from .parser import ManifestError, load_manifest, read_json_file
from .policy import PROFILE


_COUNTS = (
    "before_findings", "after_findings", "new_findings", "removed_findings",
    "retained_findings", "listing_rows", "listing_presence_changed", "field_rows",
    "field_measurement_changed",
)
_GATE_COUNTS = (
    "after_findings", "new_findings", "worsened_retained_limits",
    "retained_limits_not_worsened", "changed_unscored_retained",
    "unchanged_unscored_retained", "triggering_findings",
)
_GROUPS = ("new", "removed", "retained")


def _plans(path, side):
    try:
        return _prepare(read_json_file(path))
    except ManifestError as exc:
        raise ManifestError(f"{side} batch: {exc}") from None


def _selected(path, plans, side):
    try:
        return _physical_drafts(path, plans)
    except ManifestError as exc:
        raise ManifestError(f"{side} batch: {exc}") from None


def _load(selected, side):
    label, mode, path = selected
    loader = load_manifest if mode == "inline" else load_file_manifest
    try:
        return loader(path)
    except ManifestError:
        raise ManifestError(
            f"draft {label}: invalid {side} {mode} input; run the matching single-draft check"
        ) from None


def _code_rows(groups):
    codes = set().union(*(counts.keys() for counts in groups.values()))
    return [{
        "code": code,
        "before": groups["removed"][code] + groups["retained"][code],
        "after": groups["new"][code] + groups["retained"][code],
        "new": groups["new"][code],
        "removed": groups["removed"][code],
        "retained": groups["retained"][code],
    } for code in sorted(codes)]


def _gate(report, basis):
    if basis == "after":
        count = report["summary"]["after_findings"]
        return {"basis": basis, "exit_code": int(count > 0),
                "after_findings": count, "triggering_findings": count}
    gate = with_regression_gate(report)["gate"]
    return {"basis": gate["basis"], "exit_code": gate["exit_code"],
            **{key: gate[key] for key in _GATE_COUNTS}}


def compare_batch(before: Path, after: Path, basis: str = "after") -> dict:
    """Compare explicit portfolios. Both configurations preflight before reads.

    Per-app existing comparison scope and gate are authoritative. The new
    summary contains counts and explicit IDs, never per-locale/field identities,
    copy, paths, or diagnostic details. The portfolio gate is an OR of the
    individual gate exit codes, not a net change in counts.
    """
    if basis not in ("after", "new-or-worsened"):
        raise ManifestError("unsupported portfolio gate basis")
    old_plans = _plans(before, "before")
    new_plans = _plans(after, "after")
    if {p[0] for p in old_plans} != {p[0] for p in new_plans}:
        raise ManifestError("before and after batches must declare the same draft ID set")
    old = _selected(before, old_plans, "before")
    new = _selected(after, new_plans, "after")

    results = []
    sums = {key: 0 for key in _COUNTS}
    all_groups = {group: Counter() for group in _GROUPS}
    gate_keys = _GATE_COUNTS if basis == "new-or-worsened" else ("after_findings", "triggering_findings")
    gate_sums = {key: 0 for key in gate_keys}
    triggering_drafts = 0
    for left, right in zip(old, new):
        label, old_mode, _ = left
        _, new_mode, _ = right
        # Both sets are sorted by unique ID and verified equal before paths
        # are inspected. Modes are explicit and independent on either side.
        try:
            report = compare_manifests(_load(left, "before"), _load(right, "after"))
        except ScopeError as exc:
            raise ManifestError(f"draft {label}: {exc}") from None
        counts = {key: report["summary"][key] for key in _COUNTS}
        groups = {group: Counter(item["code"] for item in report["findings"][group])
                  for group in _GROUPS}
        gate = _gate(report, basis)
        results.append({
            "id": label, "before_mode": old_mode, "after_mode": new_mode,
            "status": report["status"],
            "summary": counts, "finding_codes": _code_rows(groups), "gate": gate,
        })
        for key, value in counts.items():
            sums[key] += value
        for group in _GROUPS:
            all_groups[group].update(groups[group])
        for key in gate_keys:
            gate_sums[key] += gate[key]
        triggering_drafts += gate["exit_code"]

    clean = sum(row["status"] == "clean" for row in results)
    return {
        "schema_version": 1,
        "report_type": "batch_comparison",
        "profile": PROFILE,
        "status": "findings" if sums["after_findings"] else "clean",
        "store_acceptance_checked": False,
        "cross_draft_content_compared": False,
        "summary": {
            "drafts": len(results), "after_clean_drafts": clean,
            "after_finding_drafts": len(results) - clean, **sums,
        },
        "drafts": results,
        "finding_codes": _code_rows(all_groups),
        "gate": {
            "basis": basis, "exit_code": int(triggering_drafts > 0),
            "triggering_drafts": triggering_drafts, **gate_sums,
        },
    }


def _gate_text(gate):
    if gate["basis"] == "after":
        return f"Gate exit {gate['exit_code']}; after findings triggering: {gate['triggering_findings']}."
    return (
        f"Gate exit {gate['exit_code']}; triggers: {gate['triggering_findings']} "
        f"(new {gate['new_findings']}; worsened retained limits {gate['worsened_retained_limits']}; "
        f"changed unscored retained {gate['changed_unscored_retained']})."
    )


def _counts_text(counts):
    return (f"Before findings: {counts['before_findings']}; after findings: {counts['after_findings']}; "
            f"new: {counts['new_findings']}; removed: {counts['removed_findings']}; "
            f"retained: {counts['retained_findings']}.")


def _changes_text(counts):
    return (f"Listing presence changed: {counts['listing_presence_changed']}/{counts['listing_rows']}; "
            f"field measurements changed: {counts['field_measurement_changed']}/{counts['field_rows']}.")


def _codes_text(codes):
    return ", ".join(
        f"{c['code']} before={c['before']}, after={c['after']}, new={c['new']}, "
        f"removed={c['removed']}, retained={c['retained']}" for c in codes
    ) or "none"


def render_batch_comparison_text(report):
    counts, gate = report["summary"], report["gate"]
    lines = [
        "StoreCopy Doctor | local portfolio comparison",
        f"Profile: {report['profile']}",
        f"After status: {report['status']} (local checks only).",
        "Store acceptance checked: no. App identity and cross-draft copy equality are not checked.",
        f"Gate basis: {gate['basis']}.",
        _gate_text(gate),
        f"Drafts triggering gate: {gate['triggering_drafts']}/{counts['drafts']} (any draft triggers the portfolio gate).",
        "",
        "Summary (counts summed across explicitly paired drafts):",
        f"  Drafts: {counts['drafts']}; after clean: {counts['after_clean_drafts']}; "
        f"after with findings: {counts['after_finding_drafts']}.",
        "  " + _counts_text(counts),
        "  " + _changes_text(counts),
        "  Finding codes: " + _codes_text(report["finding_codes"]) + ".",
    ]
    if gate["basis"] == "new-or-worsened":
        lines.extend((
            f"  Retained limits not worsened: {gate['retained_limits_not_worsened']}; "
            f"unchanged unscored retained: {gate['unchanged_unscored_retained']}.",
            "  A non-triggering gate does not clear after findings.",
        ))
    lines.extend(("", "Draft comparisons (IDs explicitly supplied):"))
    for row in report["drafts"]:
        lines.extend((
            f"  {row['id']} ({row['before_mode']} -> {row['after_mode']}): after {row['status']}.",
            "    " + _counts_text(row["summary"]),
            "    " + _changes_text(row["summary"]),
            "    " + _gate_text(row["gate"]),
            "    Finding codes: " + _codes_text(row["finding_codes"]) + ".",
        ))
        if gate["basis"] == "new-or-worsened":
            lines.append(
                f"    Retained limits not worsened: {row['gate']['retained_limits_not_worsened']}; "
                f"unchanged unscored retained: {row['gate']['unchanged_unscored_retained']}."
            )
    lines.extend(("", "Read-only counts; inspect explicit individual drafts for detailed local findings."))
    return "\n".join(lines) + "\n"
