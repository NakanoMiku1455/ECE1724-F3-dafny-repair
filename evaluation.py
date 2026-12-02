r"""Regenerate Tables 1-5 of the ECE1724 final report from the archived trials.

    python evaluation.py
    python evaluation.py --format latex --output tables.tex
    python evaluation.py --batch source-and-dafny

The LaTeX fragment requires \usepackage{tabularx} in the parent document.
"""

import argparse
import json
from collections import Counter
from dataclasses import dataclass, field
from pathlib import Path

from repairlab.cases import ROOT, Case, Slot, suite_digest
from repairlab.experiment import COUNTEREXAMPLE_ONLY, GENERATED_ARM, parse_edits


@dataclass(frozen=True)
class Configuration:
    model: str
    inference: str
    reasoning: str
    run: str
    supplement: str = ""

    @property
    def label(self):
        if self.model == "Granite 4.2 8B":
            mode = "low" if self.reasoning == "Low effort" else "no"
            return f"{self.model} ({mode} thinking)"
        return self.model


# Table 2 order. The Qwen3.5 supplement also contains copies of the main trials.
DEEPSEEK = Configuration("DeepSeek Flash", "Hosted API, V4.1-1017", "Disabled",
                         "formal-deepseek-flash-four-conditions-no-thinking-1200t-2a-v8",
                         "formal-deepseek-flash-counterexample-only-no-thinking-1200t-2a-v8")
QWEN35 = Configuration("Qwen3.5-9B", "Local, UD-Q3_K_XL", "Disabled",
                       "formal-qwen35-9b-q3-1200t-3a-four-arms",
                       "formal-qwen35-9b-q3-1200t-3a-five-arms")
QWEN38 = Configuration("Qwen3.8-27B", "Local, UD-Q3_K_XL", "Disabled",
                       "formal-qwen38-27b-q3-1200t-3a-four-arms",
                       "formal-qwen3.8-27b-ud-q3-k-xl-counterexample-only-v8")
GRANITE_LOW = Configuration("Granite 4.2 8B", "Local, Q3_K_XL", "Low effort",
                            "formal-granite-4.2-8b-Q3_K_XL-v5")
GRANITE_OFF = Configuration("Granite 4.2 8B", "Local, Q3_K_XL", "Disabled",
                            "formal-granite-4.2-8b-Q3_K_XL-v8")
GEMMA = Configuration("Gemma 4 12B IT", "Local, UD-Q3_K_XL", "Disabled",
                      "gemma-temp0-default-sampling/formal-gemma-4-12b-it-UD-Q3_K_XL-v8")

CONFIGS = {"gemma": GEMMA, "granite-low": GRANITE_LOW, "granite-off": GRANITE_OFF,
           "qwen35": QWEN35, "qwen38": QWEN38, "deepseek": DEEPSEEK}
BATCHES = {"source-and-dafny": ["source_only", COUNTEREXAMPLE_ONLY], "self-generated": [GENERATED_ARM]}

CONDITIONS = {
    "source_only": "Source only",
    COUNTEREXAMPLE_ONLY: "Dafny example",
    "diagnostic": "Diagnostics only",
    "counterexample": "Diagnostics + example",
    GENERATED_ARM: "Self-gen. example",
}
BY_KIND = ("diagnostic", COUNTEREXAMPLE_ONLY, "counterexample")


def json_rows(path):
    with path.open(encoding="utf-8") as stream:
        for line in stream:
            if line.strip():
                yield json.loads(line)


def load_cases():
    folder = ROOT / "benchmark" / "formal"
    sources = {row["id"]: row["source"] for row in json_rows(folder / "tasks.jsonl")}
    cases = {}
    for row in json_rows(folder / "grading.jsonl"):
        row["slots"] = tuple(Slot(**slot) for slot in row["slots"])
        case = Case(**row, source=sources[row["id"]])
        cases[case.id] = case
    return cases


@dataclass
class Score:
    case_ids: set[str] = field(default_factory=set)
    accepted: Counter = field(default_factory=Counter)
    changed_lines: int = 0
    fault_hits: int = 0

    def add(self, case, first):
        if case.id in self.case_ids:
            raise ValueError(f"Duplicate first submission for {case.id}")
        self.case_ids.add(case.id)
        if first["status"] == "accepted":
            self.accepted[case.kind] += 1
        if first["status"] != "invalid_edit":
            candidate = case.edited_source(case.source, parse_edits(first["reply"]))
            for line, (before, after) in enumerate(zip(case.source.splitlines(), candidate.splitlines()), 1):
                if before != after:
                    self.changed_lines += 1
                    self.fault_hits += line == case.changed_line

    def precision_recall(self):
        precision = f"{100 * self.fault_hits / self.changed_lines:.1f}" if self.changed_lines else "n/a"
        return f"{precision} / {100 * self.fault_hits / len(self.case_ids):g}"


def evaluate(config, cases, digest, batch=None):
    conditions = BATCHES[batch] if batch else CONDITIONS
    scores = {arm: Score() for arm in conditions}
    if batch:
        key = next(key for key, value in CONFIGS.items() if value == config)
        main = ROOT / "runs" / "formal-shared-task-v9" / batch / key
    else:
        main = ROOT / "runs" / config.run
    protocol = json.loads((main / "protocol.json").read_text(encoding="utf-8"))
    if batch and set(protocol["arms"]) != set(conditions):
        raise ValueError(f"{main}: unexpected conditions for {batch}")
    inputs = [(main, set(protocol["arms"]))]
    if not batch and config.supplement:
        inputs.append((ROOT / "runs" / config.supplement, {COUNTEREXAMPLE_ONLY}))
    for folder, arms in inputs:
        metadata = json.loads((folder / "protocol.json").read_text(encoding="utf-8"))
        if metadata["suite_sha256"] != digest:
            raise ValueError(f"{folder.name}: benchmark differs from the archived suite")
        for row in json_rows(folder / "runs.jsonl"):
            if row["arm"] in arms:
                scores[row["arm"]].add(cases[row["id"]], row["attempts"][0])
    for arm, score in scores.items():
        if score.case_ids != cases.keys():
            raise ValueError(f"{config.label}, {arm}: expected one trial for each of the {len(cases)} cases")
    return scores, protocol


@dataclass
class Table:
    title: str
    headers: list[str]
    rows: list
    columns: str  # tabularx column layout


def paper_tables(batch=None):
    cases = load_cases()
    digest = suite_digest(list(cases.values()))
    arms = BATCHES[batch] if batch else list(CONDITIONS)
    by_kind = arms if batch else BY_KIND
    setup = []
    results = {}
    for config in (DEEPSEEK, QWEN35, QWEN38, GRANITE_LOW, GRANITE_OFF, GEMMA):
        results[config], protocol = evaluate(config, cases, digest, batch)
        # Table 2 counts the separate DeepSeek arm, but excludes the two Qwen supplements.
        conditions = len(protocol["arms"]) + int(not batch and config == DEEPSEEK)
        limit = protocol["generated_counterexample_attempts"] if batch == "self-generated" else protocol["attempts"]
        setup.append([config.model, config.inference, config.reasoning, conditions, limit])

    budgets = "2 or 3 attempts maximum"
    table1 = Table("Feedback conditions and per-case repair budgets",
                   ["Condition", "Information supplied", "Repair budget"], [
        ["Source only", "Numbered source, contract, editable lines, and repair instructions", "1 attempt"],
        ["Diagnostics", "Source and task description with standard Dafny error messages", budgets],
        ["Diagnostics + Dafny example", "Same diagnostics with Dafny's potential counterexample, when available", budgets],
        ["Self-generated example", "Source-only context with a counterexample proposed by the same model in a separate call",
         "1 proposal call and 1 repair attempt"],
        ["Dafny example only", "Numbered source, editable lines, and Dafny's potential counterexample, when available", budgets],
    ], "p{0.22\\linewidth}Xp{0.22\\linewidth}")
    if batch:
        descriptions = {
            "source_only": ["Source only", "Task description, numbered source, contract, and editable lines",
                            "1 attempt"],
            COUNTEREXAMPLE_ONLY: ["Dafny example only", "Source-only context with Dafny's potential counterexample",
                                  budgets],
            GENERATED_ARM: ["Self-generated example", "Source-only context with a counterexample proposed by the same model",
                            "1 proposal call and 1 repair attempt"],
        }
        table1.rows = [descriptions[arm] for arm in arms]
    table2 = Table("Main configurations and maximum verifier-feedback attempts",
                   ["Model", "Inference configuration", "Reasoning", "Conditions", "Limit"], setup, "lXlrr")
    if batch:
        table2.title = f"Configurations and maximum repair attempts ({batch} batch)"

    first_repairs, localization, defects = [], [], []
    for config in (GEMMA, GRANITE_LOW, GRANITE_OFF, DEEPSEEK, QWEN35, QWEN38):
        scores = results[config]
        first_repairs.append([config.label, *(scores[a].accepted.total() for a in arms)])
        if batch or config != GRANITE_OFF:  # The paper omits this configuration from Tables 4 and 5.
            localization.append([config.label, *(scores[a].precision_recall() for a in arms)])
            defects.append([config.label, *(scores[a].accepted[k] for a in by_kind for k in ("code", "proof"))])
    headers = ["Configuration", *(CONDITIONS[a] for a in arms)]
    columns = "X" + "r" * len(arms)
    table3 = Table(f"Accepted first repairs out of {len(cases)} cases", headers, first_repairs, columns)
    table4 = Table("First-attempt fault-line precision / recall (%)", headers, localization, columns)
    kinds = Counter(c.kind for c in cases.values())
    table5 = Table(f"Accepted first repairs by defect type ({kinds['code']} code, {kinds['proof']} proof)",
                   ["Configuration", *(f"{CONDITIONS[a]} / {k}" for a in by_kind for k in ("Code", "Proof"))],
                   defects, "X" + "rr" * len(by_kind))
    return [table1, table2, table3, table4, table5]


def markdown(number, table):
    rows = [table.headers, ["---"] * len(table.headers), *table.rows]
    return f"### Table {number}. {table.title}\n\n" + "\n".join(
        "| " + " | ".join(map(str, row)) + " |" for row in rows)


def latex(number, table):
    def escape(value):
        return str(value).replace("_", r"\_").replace("%", r"\%")

    def row(cells):
        return " & ".join(cells) + r" \\"

    # Stack long headings so that numeric columns stay narrow.
    def stacked(heading):
        return r"\shortstack{" + r"\\".join(heading.split()) + "}"

    if number == 5:
        groups = [r"\multicolumn{2}{c}{" + stacked(header.removesuffix(" / Code")) + "}"
                  for header in table.headers[1::2]]
        heading = [row(["", *groups]), row(["Configuration", *(["Code", "Proof"] * len(groups))])]
    else:
        heading = [row(map(stacked, table.headers))]
    return "\n".join([
        r"\begin{table}[htbp]", r"\centering\small", r"\caption{" + escape(table.title) + "}",
        rf"\label{{tab:evaluation-{number}}}", r"\begin{tabularx}{\linewidth}{@{}" + table.columns + "@{}}",
        r"\hline", *heading, r"\hline", *(row(map(escape, values)) for values in table.rows),
        r"\hline", r"\end{tabularx}", r"\end{table}",
    ])


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--format", choices=("markdown", "latex"), default="markdown")
    parser.add_argument("--batch", choices=BATCHES, help="use the completed v9 batch instead of the paper archives")
    parser.add_argument("--output", type=Path, help="write UTF-8 output to this file (default: stdout)")
    args = parser.parse_args()
    render = latex if args.format == "latex" else markdown
    document = "\n\n".join(render(i, table) for i, table in enumerate(paper_tables(args.batch), 1))
    if args.output:
        args.output.write_text(document + "\n", encoding="utf-8")
    else:
        print(document)


if __name__ == "__main__":
    main()
