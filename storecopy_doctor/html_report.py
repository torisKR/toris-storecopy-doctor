"""Self-contained HTML view of the existing content-free local report.

The renderer receives the policy result, not the manifest or an input path.
It performs presentation only; it does not read files, run policy checks,
generate scripts or make network requests.
"""

from html import escape


SUMMARY_LABELS = (
    ("stores", "Configured stores"),
    ("required_locales", "Required locale labels"),
    ("listings", "Supplied listings"),
    ("fields_measured", "Present fields measured"),
    ("name_pairs", "Explicit name pairs"),
    ("findings", "Local findings"),
)

STORES = {"google_play": "Google Play", "app_store": "App Store"}

HEADER = """<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<meta http-equiv="Content-Security-Policy" content="default-src 'none'; style-src 'unsafe-inline'; base-uri 'none'; form-action 'none'">
<meta name="referrer" content="no-referrer">
<title>StoreCopy Doctor | Local draft report</title>
<style>
:root{color-scheme:light;--page:#edf3f4;--surface:#fff;--ink:#142b37;--muted:#405963;--line:#cbd9df;--accent:#09645f;--accent-bg:#edf8f6;--review:#8c391a;--review-bg:#fff3e9;--focus:#1f5bbb}
*{box-sizing:border-box}body{margin:0;background:var(--page);color:var(--ink);font:15px/1.55 system-ui,-apple-system,BlinkMacSystemFont,"Segoe UI",sans-serif}
main{width:min(1100px,100%);margin:auto;padding:clamp(12px,4vw,40px)}
.hero,.panel,.notes{background:var(--surface);border:1px solid var(--line);border-radius:12px;padding:clamp(14px,3vw,26px);min-width:0}
.hero{border-top:4px solid var(--accent)}.panel,.notes{margin-top:14px}
h1,h2,h3,p,dl,dd{margin:0}h1{font-size:clamp(1.6rem,4vw,2.4rem);line-height:1.2;letter-spacing:-.025em}
h2{font-size:1.28rem;line-height:1.35}.eyebrow{font-size:.76rem;font-weight:700;letter-spacing:.065em;color:var(--accent);margin-bottom:6px}
.profile,.hint,.disclaimer,.notes,.locale-id,.peer,.metrics dt{color:var(--muted)}.profile,.disclaimer,.hint{margin-top:7px}
.profile,.hint,.disclaimer,.notes,.card,.field-state,.budget-result{overflow-wrap:anywhere}
.status{display:inline-block;margin-top:12px;border:1px solid var(--accent);background:var(--accent-bg);color:var(--accent);font-weight:720;border-radius:6px;padding:6px 10px}
.status.review{color:var(--review);background:var(--review-bg);border-color:var(--review)}
.section-intro{margin-top:19px;padding-top:14px;border-top:1px solid var(--line)}
.summary-grid{display:grid;grid-template-columns:repeat(3,minmax(0,1fr));gap:8px;margin-top:9px}
.card{min-width:0;border:1px solid var(--line);border-radius:8px;padding:10px}
.card dt{font-size:.85rem;font-weight:650;color:var(--muted)}.card dd{font-size:1.35rem;font-weight:720;color:var(--accent)}
.number,code{font-family:ui-monospace,SFMono-Regular,Consolas,monospace;font-variant-numeric:tabular-nums}
code,.number{overflow-wrap:anywhere}
.jump,.section-return{display:flex;gap:8px;flex-wrap:wrap;margin-top:12px}
.jump a,.section-return a{min-height:44px;padding:9px 12px;color:var(--accent);border:1px solid var(--line);border-radius:6px;display:inline-flex;align-items:center;text-decoration:none;font-weight:700}
.jump a:hover,.section-return a:hover{background:var(--accent-bg);text-decoration:underline}
a:focus-visible,[tabindex="-1"]:focus{outline:3px solid var(--focus);outline-offset:3px}[tabindex="-1"]{scroll-margin-top:12px}
table{table-layout:fixed;border-collapse:collapse;width:100%;margin-top:12px}
col.location{width:36%}th,td{padding:12px 9px;text-align:left;vertical-align:top;border-bottom:1px solid var(--line);overflow-wrap:anywhere}
thead th{font-size:.85rem;color:var(--muted)}tbody tr:last-child th,tbody tr:last-child td{border-bottom:0}
tbody th{font-weight:650}.location-block{display:grid;gap:3px}.store-name{font-weight:720;color:var(--ink)}.field-id{font-weight:650}.locale-id,.peer{font-size:.86rem}.whole-listing{font-weight:500}
.finding-code{display:block;font-weight:720;color:var(--review)}.finding-detail,.peer{margin-top:5px}
.field-state{font-weight:700}.metrics{display:grid;grid-template-columns:repeat(3,minmax(0,1fr));gap:6px;margin:9px 0}
.metrics>div{min-width:0;border:1px solid var(--line);padding:7px;border-radius:6px}
.metrics dt{font-size:.8rem;overflow-wrap:anywhere}.metrics dd{font-weight:700;font-size:1.03rem;color:var(--ink)}
.metrics .primary{border-color:var(--accent)}.measurement-none{margin:7px 0;color:var(--muted)}
.budget{font-size:.9rem;margin-top:7px}.budget-result{font-weight:650;margin-top:3px;color:var(--muted)}
.budget-result.review{color:var(--review)}.budget-result.within{color:var(--accent)}
.empty-note{padding:14px 0 2px;color:var(--muted)}
.notes{font-size:.88rem}.notes p+p{margin-top:7px}
@media(max-width:700px){.metrics{grid-template-columns:minmax(0,1fr)}.metrics>div{display:flex;justify-content:space-between;align-items:baseline;gap:5px}}
@media(max-width:470px){.summary-grid{grid-template-columns:repeat(2,minmax(0,1fr))}.hero,.panel,.notes{border-radius:8px}
th,td{padding:9px 4px;font-size:.88rem}.metrics>div{padding:5px}.jump a{flex:1 1 95px;justify-content:center}}
@media screen and (prefers-color-scheme:dark){
:root{color-scheme:dark;--page:#101b22;--surface:#182a34;--ink:#e8f2f4;--muted:#b2c8d0;--line:#697f8d;--accent:#75dbcf;--accent-bg:#203c3c;--review:#ffc394;--review-bg:#4b2c20;--focus:#8fbeff}
}
@media print{body{background:#fff}main{width:100%;padding:0}.hero,.panel,.notes{border-color:#b9c2c6}
.jump,.section-return{display:none}a:focus-visible,[tabindex="-1"]:focus{outline:none}
thead{display:table-header-group}tr{break-inside:avoid}}
</style>
</head>
<body><main>
"""


def escaped(value):
    return escape(str(value))


def location(row):
    field = row["field"]
    key = (
        f'<code class="field-id">{escaped(field)}</code>' if field is not None
        else '<span class="whole-listing">Entire listing</span>'
    )
    return (
        '<div class="location-block">'
        f'<span class="store-name">{escaped(STORES[row["store"]])}</span>'
        f'<code class="locale-id">{escaped(row["locale"])}</code>{key}</div>'
    )


def budget_presentation(row):
    unit = "code points" if row["budget_unit"] == "code_points" else "UTF-8 bytes"
    maximum, minimum = row["max"], row["min"]
    budget = (
        f"{minimum} to {maximum} {unit}" if minimum is not None
        else f"up to {maximum} {unit}"
    )
    requirement = "Required" if row["required"] else "Optional"
    if not row["present"]:
        state = "missing" if row["required"] else "absent"
        measurement = '<p class="measurement-none">Not measured (absent).</p>'
        tone, result = "neutral", "No value to count."
    else:
        state = "blank" if row["blank"] else "present"
        parts = ['<dl class="metrics">']
        for key, label in (
            ("code_points", "Code points"), ("utf16_units", "UTF-16 units"),
            ("utf8_bytes", "UTF-8 bytes"),
        ):
            primary = key == row["budget_unit"]
            css = ' class="primary"' if primary else ""
            hint = " (budget unit)" if primary else ""
            parts.append(
                f'<div{css}><dt>{label}{hint}</dt>'
                f'<dd class="number metric-{key}">{escaped(row[key])}</dd></div>'
            )
        parts.append("</dl>")
        measurement = "".join(parts)
        if row["blank"]:
            tone, result = "neutral", "Count-budget check skipped (blank)."
        else:
            count = row[row["budget_unit"]]
            if count > maximum:
                tone, result = "review", "Above local count maximum."
            elif minimum is not None and count < minimum:
                tone, result = "review", "Below local count minimum."
            else:
                tone, result = "within", "Within local count budget."
    return (
        f'<p class="field-state">{requirement} / {state}</p>{measurement}'
        f'<p class="budget"><strong>Local count budget:</strong> '
        f'<span class="budget-range">{escaped(budget)}</span></p>'
        f'<p class="budget-result {tone}">{result}</p>'
    )


def render_html(report):
    """Render already-validated report metadata; preserve all rows and order."""
    findings = report["findings"]
    fields = report["fields"]
    summary = report["summary"]
    clean = report["status"] == "clean"
    status = "No local findings" if clean else "Local findings to review"
    status_class = "status" if clean else "status review"
    parts = [
        HEADER,
        '<header class="hero" aria-labelledby="summary-title">',
        '<p class="eyebrow">STORECOPY / LOCAL DRAFT CHECK</p>',
        '<h1 id="summary-title" tabindex="-1">Store copy draft report</h1>',
        f'<p class="profile">Profile: <code>{escaped(report["profile"])}</code></p>',
        f'<p class="{status_class}">{status}</p>',
        '<p class="disclaimer"><strong>Store acceptance checked: no.</strong> '
        'This is a local draft aid, not a store approval or eligibility check.</p>',
        '<nav class="jump" aria-label="Report sections">'
        f'<a href="#findings-title">Local findings ({len(findings)})</a>'
        f'<a href="#fields-title">Field rows ({len(fields)})</a></nav>',
        '<p class="hint">Original copy and input paths are omitted. Raw code points are the '
        'local character budget; App Store keywords use a conservative UTF-8 byte budget. '
        'UTF-16 units and UTF-8 bytes are shown for context. No normalization.</p>',
        '<section class="section-intro" aria-labelledby="counts-title">'
        '<h2 id="counts-title">Summary counts</h2><dl class="summary-grid">',
    ]
    for key, label in SUMMARY_LABELS:
        parts.append(
            f'<div class="card"><dt>{label}</dt>'
            f'<dd class="number summary-{key}">{escaped(summary[key])}</dd></div>'
        )
    parts.extend((
        '</dl></section></header>',
        '<section class="panel" aria-labelledby="findings-title">'
        f'<h2 id="findings-title" tabindex="-1">Local findings ({len(findings)})</h2>'
        '<p class="hint" id="findings-hint">Review each location and reason. '
        'A local result is not a marketplace verdict.</p>',
    ))
    if findings:
        parts.append(
            '<table aria-labelledby="findings-title" aria-describedby="findings-hint">'
            '<colgroup><col class="location"><col></colgroup><thead><tr>'
            '<th scope="col">Location</th><th scope="col">Finding</th>'
            '</tr></thead><tbody>'
        )
        for finding in findings:
            parts.append(
                f'<tr><th scope="row">{location(finding)}</th><td>'
                f'<code class="finding-code">{escaped(finding["code"])}</code>'
                f'<p class="finding-detail">{escaped(finding["detail"])}</p>'
            )
            if finding["peer_store"] is not None:
                parts.append(
                    '<p class="peer">Paired with '
                    f'<span class="peer-store">{escaped(STORES[finding["peer_store"]])}</span> / '
                    f'<code class="peer-locale">{escaped(finding["peer_locale"])}</code></p>'
                )
            parts.append("</td></tr>")
        parts.append("</tbody></table>")
    else:
        parts.append('<p class="empty-note">No findings in these local checks.</p>')
    parts.extend((
        '<p class="section-return"><a href="#summary-title">Back to report summary</a></p></section>',
        '<section class="panel" aria-labelledby="fields-title">'
        f'<h2 id="fields-title" tabindex="-1">Field measurements ({len(fields)})</h2>'
        '<p class="hint" id="fields-hint">All known field rows of supplied listings are shown. '
        'Absent fields have no counts; blank fields retain raw counts but skip the count-budget check. '
        'Other local findings may still apply to a field within its count budget.</p>',
    ))
    if fields:
        parts.append(
            '<table aria-labelledby="fields-title" aria-describedby="fields-hint">'
            '<colgroup><col class="location"><col></colgroup><thead><tr>'
            '<th scope="col">Store / locale / field</th><th scope="col">Measurements and local budget</th>'
            '</tr></thead><tbody>'
        )
        for row in fields:
            parts.append(
                f'<tr><th scope="row">{location(row)}</th><td>'
                f'{budget_presentation(row)}</td></tr>'
            )
        parts.append("</tbody></table>")
    else:
        parts.append('<p class="empty-note">No supplied listing fields.</p>')
    parts.extend((
        '<p class="section-return"><a href="#summary-title">Back to report summary</a></p></section>',
        '<footer class="notes" aria-label="Report scope">'
        '<p>This is a read-only local draft check. Verify actual copy and counters '
        'in the current store console before submission. It does not check store policy, '
        'content claims, rights or eligibility.</p><p>Reports include field and locale '
        'identifiers and measurements; share them only with appropriate recipients.</p></footer>',
        '</main></body></html>\n',
    ))
    return "\n".join(parts)
