"""Write the paired evaluation summary and its standalone HTML bar chart."""

from html import escape
from pathlib import Path

from .experiment import COUNTEREXAMPLE_ONLY, GENERATED_ARM, json_file, summarize


def performance_chart(summary: dict) -> str:
    sections = []
    for group, title in (("all", "All defects"), ("code", "Code defects"), ("proof", "Proof defects")):
        result = summary["groups"][group]
        pairs = result["trials"] if "trials" in result else result["pairs"]
        rows = []
        labels = {"source_only": "Source only (one attempt)", "diagnostic": "Diagnostics",
                  "counterexample": "Diagnostics + counterexample",
                  COUNTEREXAMPLE_ONLY: "Dafny counterexample only",
                  GENERATED_ARM: "LLM counterexample first (one repair attempt)"}
        for arm, scores in result["arms"].items():
            label = labels[arm]
            if pairs:
                percent = 100 * scores["success_rate"]
                value = f'{scores["successes"]} / {pairs} ({percent:.1f}%)'
                bar = f'<span class="bar {arm}" style="width:{percent:.6f}%"></span>'
                if arm not in ("source_only", GENERATED_ARM) and "first_attempt_successes" in scores:
                    value += f' &middot; first attempt: {scores["first_attempt_successes"]} / {pairs}'
            else:
                value = "No completed trials" if "trials" in result else "No completed comparisons"
                bar = ""
            rows.append(f'<div class="row"><span>{label}</span><strong>{value}</strong>'
                        f'<div class="track" aria-hidden="true">{bar}</div></div>')
        comparison = result.get("generated_vs_source_only")
        note = ""
        if comparison and pairs:
            note = (f'<p>Generating a counterexample first changed acceptance by {comparison["lift_pp"]:+.1f} '
                    f'percentage points versus source only. Only the generated-counterexample condition fixed '
                    f'{comparison["generated_success_alone"]} cases. Only source-only repair fixed '
                    f'{comparison["source_only_success_alone"]} cases.</p>')
        sections.append(f'<section><h2>{title}</h2>{"".join(rows)}{note}</section>')
    return "\n".join(sections)


def write_report(folder: Path, records: list[dict], protocol: dict) -> dict:
    summary = summarize(records, protocol)
    json_file(folder / "summary.json", {"protocol": protocol, **summary})
    model = protocol.get("model") or "Reference replay demo"
    unit = "sets" if "complete_sets" in summary else "pairs"
    scope = (f'Each set contains all {len(protocol["arms"])} conditions for one case and repetition. '
             f'The feedback conditions allow up to {protocol["attempts"]} attempts.'
             if unit == "sets" else "")
    if "complete_trials" in summary:
        unit = "trials"
        scope = (f'Each case receives up to {protocol["attempts"]} repair attempts with Dafny counterexample feedback.'
                 if protocol["arms"] == [COUNTEREXAMPLE_ONLY] else "")
    if GENERATED_ARM in protocol.get("arms", ()):
        scope += " The LLM counterexample condition uses one proposal call followed by one repair call."
    document = f"""<!doctype html>
<html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>Dafny repair results | {escape(model)}</title>
<style>
* {{ box-sizing: border-box }}
body {{ margin: 0; background: #f7f8fa; color: #172c39; font: 1rem/1.5 Inter, "Segoe UI", sans-serif }}
main {{ max-width: 48rem; margin: auto; padding: 2rem clamp(1rem, 5vw, 3rem) }}
h1 {{ font-size: clamp(1.8rem, 5vw, 2.6rem); margin: .75rem 0 .25rem; line-height: 1.15 }}
header p {{ margin: .3rem 0; overflow-wrap: anywhere }}
section {{ margin: 1.25rem 0; padding: 1rem 1.25rem; background: white; border: 1px solid #d4dde2; border-radius: .5rem }}
h2 {{ margin: 0; font-size: 1.2rem }}
.row {{ display: flex; flex-wrap: wrap; justify-content: space-between; gap: .25rem .75rem; margin: .85rem 0 .45rem }}
strong {{ font-variant-numeric: tabular-nums }}
.track {{ width: 100%; height: .8rem; background: #e8eef1 }}
.bar {{ display: block; height: 100% }}
.source_only {{ background: #795780 }}
.diagnostic {{ background: #476994 }}
.counterexample {{ background: #00786d }}
.counterexample_only {{ background: #805d15 }}
.generated_counterexample {{ background: #ac581b }}
</style></head><body><main><header>
<h1>Dafny repair acceptance rate</h1>
<p>{escape(model)} &middot; {escape(folder.name)}</p>
<p>{summary[f"complete_{unit}"]} of {summary[f"expected_{unit}"]} {unit} complete
&middot; {summary[f"incomplete_{unit}"]} partial &middot; {summary[f"unstarted_{unit}"]} unstarted</p>
<p>Bars show the percentage of completed {unit} with an accepted repair in each condition. {scope}</p>
</header>
{performance_chart(summary)}
</main></body></html>
"""
    temp = folder / "report.html.tmp"
    temp.write_text(document, encoding="utf-8")
    temp.replace(folder / "report.html")
    return summary
