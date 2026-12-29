"""Read-only local required-field assignment checklist for explicit drafts."""

from collections import Counter

from .policy import _FIELDS, _required_for_listing, build_report


_STATES = {
    "listing_missing": "listing_missing_slots",
    "field_absent": "field_absent_slots",
    "blank": "blank_slots",
}
_COUNTS = (
    "required_field_slots", "present_nonblank_slots", "listing_missing_slots",
    "field_absent_slots", "blank_slots", "tasks",
)


def plan_handoff(manifest):
    """Expand missing required slots using the existing local check rules.

    A task is a required local field in a missing declared listing, an
    absent required field, or a present blank required field. It is not a
    new finding; the original check status and code counts stay authoritative.
    """
    report = build_report(manifest)
    field_rows = {(row["store"], row["locale"], row["field"]): row for row in report["fields"]}
    totals = {key: 0 for key in _COUNTS}
    locales = []
    tasks = []
    for store, config in sorted(manifest["stores"].items()):
        required_locales = set(config["required_locales"])
        supplied = config["listings"]
        for locale in sorted(required_locales | set(supplied)):
            listing_present = locale in supplied
            counts = {key: 0 for key in _COUNTS}
            for field, rule in sorted(_FIELDS[store].items()):
                if not _required_for_listing(store, field, rule, config):
                    continue
                counts["required_field_slots"] += 1
                if not listing_present:
                    state = "listing_missing"
                else:
                    row = field_rows[(store, locale, field)]
                    # Use the same raw presence/blank state as the check
                    # (no new trimming, Unicode handling or policy inference).
                    if not row["present"]:
                        state = "field_absent"
                    elif row["blank"]:
                        state = "blank"
                    else:
                        counts["present_nonblank_slots"] += 1
                        continue
                counts[_STATES[state]] += 1
                counts["tasks"] += 1
                tasks.append({
                    "store": store, "locale": locale, "field": field, "state": state,
                    "budget_unit": rule.budget_unit, "min": rule.minimum, "max": rule.maximum,
                })
            locales.append({
                "store": store, "locale": locale,
                "required_locale": locale in required_locales,
                "listing_present": listing_present, **counts,
            })
            for key in _COUNTS:
                totals[key] += counts[key]

    original_codes = Counter(finding["code"] for finding in report["findings"])
    return {
        "schema_version": 1,
        "report_type": "required_field_handoff",
        "profile": report["profile"],
        "status": report["status"],
        "store_acceptance_checked": False,
        "summary": {
            "stores": report["summary"]["stores"],
            "required_locales": report["summary"]["required_locales"],
            "supplied_listings": report["summary"]["listings"],
            "locale_rows": len(locales),
            "missing_required_listings": sum(not row["listing_present"] for row in locales),
            **totals,
            "original_findings": report["summary"]["findings"],
        },
        "locale_coverage": locales,
        "tasks": tasks,
        "original_finding_codes": [
            {"code": code, "count": original_codes[code]} for code in sorted(original_codes)
        ],
    }


def render_handoff_text(report):
    summary = report["summary"]
    lines = [
        "StoreCopy Doctor | local required-field handoff",
        f"Profile: {report['profile']}",
        f"Original check status: {report['status']} ({summary['original_findings']} findings).",
        "Store acceptance checked: no. Required-slot presence is not store readiness.",
        "",
        "Coverage summary (local required fields only):",
        f"  Configured stores: {summary['stores']}",
        f"  Declared required locales: {summary['required_locales']}",
        f"  Supplied listings: {summary['supplied_listings']}",
        f"  Locale rows: {summary['locale_rows']}",
        f"  Missing required listings: {summary['missing_required_listings']}",
        f"  Required field slots: {summary['required_field_slots']}",
        f"  Present nonblank required slots: {summary['present_nonblank_slots']}",
        f"  Tasks for missing listings: {summary['listing_missing_slots']}",
        f"  Tasks for absent fields: {summary['field_absent_slots']}",
        f"  Tasks for blank fields: {summary['blank_slots']}",
        f"  Total required-field tasks: {summary['tasks']}",
        "",
        "Locale coverage:",
    ]
    for row in report["locale_coverage"]:
        requirement = "declared required locale" if row["required_locale"] else "additional supplied locale"
        listing = "listing present" if row["listing_present"] else "listing missing"
        lines.append(f"  {row['store']} / {row['locale']} ({requirement}, {listing}): "
                     f"{row['present_nonblank_slots']}/{row['required_field_slots']} "
                     f"nonblank required slots; {row['tasks']} tasks.")
    lines.extend(("", "Required-field tasks (copy omitted):"))
    if not report["tasks"]:
        lines.append("  None for these local presence checks.")
    for task in report["tasks"]:
        unit = "code points" if task["budget_unit"] == "code_points" else "UTF-8 bytes"
        budget = (f"{task['min']}..{task['max']} {unit}" if task["min"] is not None
                  else f"up to {task['max']} {unit}")
        lines.append(f"  {task['store']} / {task['locale']} / {task['field']}: "
                     f"{task['state']}; local budget {budget}.")
    lines.extend(("", "Original finding codes (not task counts):"))
    for item in report["original_finding_codes"]:
        lines.append(f"  {item['code']}: {item['count']}")
    if not report["original_finding_codes"]:
        lines.append("  None.")
    lines.extend(("", "A missing listing can produce several tasks but one original finding.",
                  "Present nonblank fields may have original findings; run check or check-files for details.",
                  "Read-only local checklist; no copy generation or store approval."))
    return "\n".join(lines) + "\n"
