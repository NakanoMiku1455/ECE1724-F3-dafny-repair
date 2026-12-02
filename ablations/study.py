"""Gemma 12B repair with source only, reported line, error type, or quoted context."""

import random
import re
from collections import defaultdict
from pathlib import Path
from statistics import median

from repairlab.cases import ROOT, Case, make_cases
from repairlab.dafny import Dafny
from repairlab.experiment import (
    MAX_OUTPUT_TOKENS, RESOURCE_LIMIT_PROMPT, SOURCE_ONLY_PROMPT, ChatClient,
    json_file, load_audited_suite, model_prompt, run_case, run_trials,
)


ARMS = ("source_only", "L", "T", "C")
SEED = 1724
THINKING_BUDGET = 128
PRIMARY = re.compile(r"^Candidate\.dfy\((\d+),\d+\): Error: (.+)$", re.MULTILINE)
QUOTATION = re.compile(r"^\s*(\d+) \| (.*)$", re.MULTILINE)
# The pinned formal audit uses these categories. Reject unfamiliar messages so
# a future diagnostic cannot quietly expose a source expression in the T arm.
ERROR_TYPES = {
    "assertion might not hold",
    "this invariant could not be proved to be maintained by the loop",
    "this loop invariant could not be proved on entry",
    "a postcondition could not be proved on this return path",
}


def select_cases(cases: list[Case]) -> list[Case]:
    by_method = defaultdict(list)
    for case in cases:
        by_method[case.base_id].append(case)
    rng = random.Random(SEED)
    methods = rng.sample(sorted(by_method), 20)
    sample = []
    for i, method in enumerate(methods):
        kind = "code" if i < 10 else "proof"
        variants = sorted((c for c in by_method[method] if c.kind == kind), key=lambda c: c.id)
        sample.append(rng.choice(variants))
    return sample


def diagnostic_cues(case: Case, diagnostic: str) -> dict[str, str]:
    primary = PRIMARY.search(diagnostic)
    if not primary or primary[2] not in ERROR_TYPES:
        raise ValueError(f"{case.id}: unrecognized primary Dafny diagnostic.")
    # Related locations (e.g. the ensures clause for a failed return path)
    # belong to a separate block. All three cues refer to the same primary error.
    block = diagnostic[primary.end():].lstrip("\n").split("\n\n", 1)[0]
    quote = QUOTATION.search(block)
    lines = case.source.splitlines()
    line = int(primary[1])
    if (not quote or quote[1] != primary[1] or not 1 <= line <= len(lines)
            or quote[2].strip() != lines[line - 1].strip()):
        raise ValueError(f"{case.id}: primary diagnostic quotation does not match the numbered source.")
    return {"L": primary[1], "T": primary[2], "C": quote[2].strip()}


def study_prompt(case: Case, arm: str, cues: dict[str, str]) -> str:
    prompt = f"Task: {case.description}\n" + model_prompt(case, case.source, None)
    if arm != "source_only":
        prompt += "\n\nVerifier feedback:\n" + cues[arm]
    return prompt


def summarize(records: list[dict]) -> dict:
    by_case = defaultdict(dict)
    for row in records:
        by_case[row["id"]][row["arm"]] = row
    pairs = [pair for pair in by_case.values() if pair.keys() == set(ARMS)]
    scores = {}
    comparisons = {}
    for arm in ARMS:
        rows = [pair[arm] for pair in pairs]
        tokens = [r["attempts"][0]["output_tokens"] for r in rows]
        reported = [t for t in tokens if t is not None]
        scores[arm] = {
            "accepted": sum(r["success"] for r in rows),
            "calls_with_completion_usage": len(reported),
            "median_completion_tokens": median(reported) if reported else None,
            "cap_hits": sum(t == MAX_OUTPUT_TOKENS for t in reported) if reported else None,
        }
        if arm != "source_only":
            comparisons[arm] = {
                "cue_alone_repaired": sum(p[arm]["success"] and not p["source_only"]["success"] for p in pairs),
                "source_alone_repaired": sum(p["source_only"]["success"] and not p[arm]["success"] for p in pairs),
            }
    return {"complete_four_arm_cases": len(pairs), "arms": scores, "paired_vs_source_only": comparisons}


def run(out: Path, client: ChatClient, server_settings: dict) -> None:
    dafny = Dafny()
    formal = make_cases("formal")
    audit = load_audited_suite(ROOT / "results/formal-audit.json", formal, dafny)
    cases = select_cases(formal)
    diagnostics = {r["id"]: r["verification"]["diagnostic"] for r in audit["cases"]}
    cues = {case.id: diagnostic_cues(case, diagnostics[case.id]) for case in cases}
    protocol = {
        "study": "individual_diagnostic_cues", "protocol_version": 1,
        "suite_sha256": audit["suite_sha256"], "dafny": dafny.version, "model": client.model,
        "server": server_settings, "max_completion_tokens": client.max_tokens,
        "thinking_budget_tokens": THINKING_BUDGET, "sample_seed": SEED, "random_order_seed": SEED,
        "completion_tokens_include_thinking": True,
        "sample": [{"id": c.id, "kind": c.kind, "base_id": c.base_id, "cues": cues[c.id]} for c in cases],
        "case_count": len(cases), "arms": list(ARMS), "attempts": 1, "repetitions": 1,
        "system_prompt": SOURCE_ONLY_PROMPT, "output_instruction": RESOURCE_LIMIT_PROMPT,
    }

    def trial(case, rep, arm):
        return run_case(dafny, case, arm, client, 1, rep,
                        single_attempt_prompt=study_prompt(case, arm, cues[case.id]))

    records = run_trials(out, cases, protocol, trial)
    json_file(out / "summary.json", summarize(records))
    print(f"Completed {len(records)} repair trials. Summary: {out / 'summary.json'}")
