"""A metadata-only delta between two explicitly scoped, validated drafts."""

from .policy import build_report


class ScopeError(ValueError):
    """The selected manifests do not describe the same local check scope."""


_METRICS = ("code_points", "utf16_units", "utf8_bytes")


def _scope(manifest):
    stores = {}
    for store, section in sorted(manifest["stores"].items()):
        required = set(section["required_locales"])
        stores[store] = {
            "required_locales": sorted(required),
            "additional_locales": sorted(set(section["listings"]) - required),
        }
        if store == "app_store":
            # The local profile requires whats_new only for an explicit update.
            stores[store]["release_type"] = section.get("release_type", "initial")
    pairs = sorted((p["google_play"], p["app_store"])
                   for p in manifest.get("name_pairs", []))
    return {
        "stores": stores,
        "name_pairs": [{"google_play": g, "app_store": a} for g, a in pairs],
    }


def _require_same_scope(before, after):
    # Report only the category of a mismatch, never values from either draft.
    reason = None
    if before["stores"].keys() != after["stores"].keys():
        reason = "configured stores differ"
    else:
        for store, old in before["stores"].items():
            new = after["stores"][store]
            if old["required_locales"] != new["required_locales"]:
                reason = "required locale sets differ"
            elif old["additional_locales"] != new["additional_locales"]:
                reason = "additional locale sets differ"
            elif old.get("release_type") != new.get("release_type"):
                reason = "effective App Store release types differ"
            if reason is not None:
                break
        if reason is None and before["name_pairs"] != after["name_pairs"]:
            reason = "explicit name-pair sets differ"
    if reason is not None:
        raise ScopeError(f"manifests must use the same local comparison scope ({reason})")


def _field_key(row):
    return row["store"], row["locale"], row["field"]


def _finding_key(finding):
    return (
        finding["store"], finding["locale"], finding["field"] or "",
        finding["code"], finding["peer_store"] or "", finding["peer_locale"] or "",
    )


def _measurement(row):
    if row is None:
        state = "listing_missing"
    elif not row["present"]:
        state = "field_absent"
    elif row["blank"]:
        state = "blank"
    else:
        state = "present"
    return {"state": state, **{metric: row[metric] if row else None for metric in _METRICS}}


def _field_delta(before, after):
    row = after if after is not None else before
    old, new = _measurement(before), _measurement(after)
    delta = {
        metric: new[metric] - old[metric]
        if old[metric] is not None and new[metric] is not None else None
        for metric in _METRICS
    }
    return {
        "store": row["store"],
        "locale": row["locale"],
        "field": row["field"],
        "required": row["required"],
        "budget_unit": row["budget_unit"],
        "min": row["min"],
        "max": row["max"],
        "before": old,
        "after": new,
        "delta": delta,
        "measurement_changed": old != new,
    }


def _finding_delta(before, after):
    finding = after if after is not None else before
    return {
        "code": finding["code"],
        "store": finding["store"],
        "locale": finding["locale"],
        "field": finding["field"],
        "peer_store": finding["peer_store"],
        "peer_locale": finding["peer_locale"],
        "before_detail": before["detail"] if before is not None else None,
        "after_detail": after["detail"] if after is not None else None,
    }


def compare_manifests(before, after):
    """Compare two validated manifests through the current local check profile.

    Scope, counts and stable finding identities only. No content comparison,
    app identity inference, input paths, or trust in existing report files.
    Missing required listings remain part of the declared scope.
    """
    scope = _scope(before)
    _require_same_scope(scope, _scope(after))

    old, new = build_report(before), build_report(after)
    listings = []
    for store, section in scope["stores"].items():
        required = set(section["required_locales"])
        for locale in sorted(required | set(section["additional_locales"])):
            listings.append({
                "store": store,
                "locale": locale,
                "required": locale in required,
                "before_present": locale in before["stores"][store]["listings"],
                "after_present": locale in after["stores"][store]["listings"],
            })

    old_fields = {_field_key(row): row for row in old["fields"]}
    new_fields = {_field_key(row): row for row in new["fields"]}
    fields = [
        _field_delta(old_fields.get(key), new_fields.get(key))
        for key in sorted(old_fields.keys() | new_fields.keys())
    ]
    old_findings = {_finding_key(row): row for row in old["findings"]}
    new_findings = {_finding_key(row): row for row in new["findings"]}
    findings = {"new": [], "removed": [], "retained": []}
    for key in sorted(old_findings.keys() | new_findings.keys()):
        previous, current = old_findings.get(key), new_findings.get(key)
        group = "new" if previous is None else "removed" if current is None else "retained"
        findings[group].append(_finding_delta(previous, current))

    return {
        "schema_version": 1,
        "report_type": "comparison",
        "profile": new["profile"],
        "status": new["status"],
        "counting": new["counting"],
        "cross_draft_content_compared": False,
        "scope": scope,
        "summary": {
            "before_findings": len(old["findings"]),
            "after_findings": len(new["findings"]),
            "new_findings": len(findings["new"]),
            "removed_findings": len(findings["removed"]),
            "retained_findings": len(findings["retained"]),
            "listing_rows": len(listings),
            "listing_presence_changed": sum(
                row["before_present"] != row["after_present"] for row in listings
            ),
            "field_rows": len(fields),
            "field_measurement_changed": sum(row["measurement_changed"] for row in fields),
        },
        "listings": listings,
        "fields": fields,
        "findings": findings,
    }


def _signed(number):
    if number is None:
        return "n/a"
    return f"{number:+d}" if number else "0"


def _metrics(measurement):
    state = measurement["state"].replace("_", " ")
    if measurement["code_points"] is None:
        return f"{state} (not measured)"
    return (
        f"{state}, {measurement['code_points']} code points; "
        f"{measurement['utf16_units']} UTF-16 units; "
        f"{measurement['utf8_bytes']} UTF-8 bytes"
    )


def render_comparison_text(report):
    s = report["summary"]
    lines = [
        "StoreCopy Doctor | before/after local copy check",
        f"Profile: {report['profile']}",
        "Store acceptance checked: no.",
        "Measurements and local findings only; unchanged measurements do not mean unchanged copy.",
        "Both drafts use the same local check scope; app identity is not verified.",
        "Counting: raw Unicode code points; App Store keywords use a local UTF-8 byte budget. No normalization.",
        "Delta = after minus before; n/a when either value is not measured.",
        "",
        f"After status: {report['status']} ({s['after_findings']} local findings).",
        f"Before findings: {s['before_findings']}; new: {s['new_findings']}; "
        f"removed: {s['removed_findings']}; retained: {s['retained_findings']}.",
        f"Listing presence changed: {s['listing_presence_changed']} of {s['listing_rows']}.",
        f"Field measurements/state changed: {s['field_measurement_changed']} of {s['field_rows']}.",
        "",
        "Comparison scope:",
    ]
    for store, section in report["scope"]["stores"].items():
        release = (f"; effective release type: {section['release_type']}"
                   if "release_type" in section else "")
        lines.append(f"  {store}: {len(section['required_locales'])} required locale labels; "
                     f"{len(section['additional_locales'])} additional locale labels{release}.")
    lines.append(f"  Explicit name pairs: {len(report['scope']['name_pairs'])}.")
    for pair in report["scope"]["name_pairs"]:
        lines.append(f"    google_play / {pair['google_play']} <-> app_store / {pair['app_store']}")
    lines.extend(("", "Listing presence:"))
    for row in report["listings"]:
        required = "required locale" if row["required"] else "additional locale"
        old = "present" if row["before_present"] else "missing"
        new = "present" if row["after_present"] else "missing"
        lines.append(f"  {row['store']} / {row['locale']} ({required}): {old} -> {new}")
    lines.extend(("", "Field measurements (copy text omitted):"))
    for row in report["fields"]:
        location = f"{row['store']} / {row['locale']} / {row['field']}"
        requirement = "required" if row["required"] else "optional"
        unit = "code points" if row["budget_unit"] == "code_points" else "UTF-8 bytes"
        budget = (f"{row['min']}..{row['max']} {unit}" if row["min"] is not None
                  else f"up to {row['max']} {unit}")
        d = row["delta"]
        lines.extend((
            f"  {location}: {requirement}, local budget {budget}.",
            f"    Before: {_metrics(row['before'])}",
            f"    After: {_metrics(row['after'])}",
            f"    Delta: {_signed(d['code_points'])} code points; "
            f"{_signed(d['utf16_units'])} UTF-16 units; {_signed(d['utf8_bytes'])} UTF-8 bytes.",
        ))
    if not report["fields"]:
        lines.append("  Neither draft supplies a listing to measure.")

    for group in ("new", "removed", "retained"):
        rows = report["findings"][group]
        lines.extend(("", f"{group.capitalize()} local findings ({len(rows)}):"))
        for row in rows:
            location = f"{row['store']} / {row['locale']}"
            if row["field"] is not None:
                location += f" / {row['field']}"
            if row["peer_store"] is not None:
                location += f" (peer: {row['peer_store']} / {row['peer_locale']})"
            lines.append(f"  [{row['code']}] {location}")
            if row["before_detail"] is not None:
                lines.append(f"    Before: {row['before_detail']}")
            if row["after_detail"] is not None:
                lines.append(f"    After: {row['after_detail']}")
        if not rows:
            lines.append("  None.")
    lines.extend(("", "Read-only local comparison; verify the actual store console separately."))
    return "\n".join(lines) + "\n"
