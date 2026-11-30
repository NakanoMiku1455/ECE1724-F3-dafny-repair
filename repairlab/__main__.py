from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from .cases import make_cases, save_cases, suite_digest
from .dafny import Dafny
from .experiment import MAX_OUTPUT_TOKENS, ChatClient, audit_suite, evaluate, json_file, read_runs
from .report import write_report


def bounded_int(low: int, high: int):
    def parse(value: str) -> int:
        number = int(value)
        if not low <= number <= high:
            raise argparse.ArgumentTypeError(f"expected an integer between {low} and {high}")
        return number
    return parse


def main() -> int:
    cli = argparse.ArgumentParser(description="Dafny counterexample feedback experiment.")
    cli.add_argument("--dafny", help="Path to the Dafny 4.11.0 executable.")
    commands = cli.add_subparsers(dest="command", required=True)
    commands.add_parser("build", help="Export the pilot and formal benchmark as JSONL.")
    audit = commands.add_parser("audit", help="Verify each source and behavior on the declared finite domain.")
    audit.add_argument("--suite", choices=["pilot", "formal"], required=True)
    audit.add_argument("--out", type=Path, required=True)
    audit.add_argument("--jobs", type=bounded_int(1, 8), default=3)
    run = commands.add_parser("run", help="Run the paired experiment or a clearly marked reference replay demo.")
    run.add_argument("--suite", choices=["pilot", "formal"], required=True)
    run.add_argument("--audit", type=Path, required=True, help="Matching successful audit JSON.")
    run.add_argument("--out", type=Path, required=True)
    mode = run.add_mutually_exclusive_group(required=True)
    mode.add_argument("--model", help="Exact model ID at the configured chat-completions endpoint.")
    mode.add_argument("--demo", action="store_true", help="Restore known correct expressions; validates plumbing only.")
    run.add_argument("--attempts", type=bounded_int(1, 3), default=3)
    run.add_argument("--repetitions", type=bounded_int(1, 10), default=1)
    run.add_argument("--max-tokens", type=bounded_int(64, MAX_OUTPUT_TOKENS), default=MAX_OUTPUT_TOKENS)
    run.add_argument("--seed", type=int, default=1724)
    run.add_argument("--minimal-thinking", action="store_true", help="Use DeepSeek's lowest enabled reasoning effort.")
    report = commands.add_parser("summarize", help="Compare conditions on completed cases and report progress.")
    report.add_argument("run_folder", type=Path)
    show = commands.add_parser("show", help="Print one buggy case without its grading data.")
    show.add_argument("case_id")
    args = cli.parse_args()

    if args.command == "build":
        for suite in ("pilot", "formal"):
            public, grading = save_cases(suite)
            print(f"{suite}: {len(make_cases(suite))} cases; {public.name} and {grading.name}")
        return 0
    if args.command == "show":
        suite = args.case_id.split("-", 1)[0]
        case = next((c for c in make_cases(suite) if c.id == args.case_id), None)
        if case is None:
            raise ValueError(f"Unknown case {args.case_id}.")
        print(case.source, end="")
        return 0
    if args.command == "summarize":
        protocol = json.loads((args.run_folder / "protocol.json").read_text(encoding="utf-8"))
        summary = write_report(args.run_folder, read_runs(args.run_folder / "runs.jsonl"), protocol)
        print(json.dumps({"mode": protocol["mode"], **summary}, indent=2))
        return 0

    cases = make_cases(args.suite)
    dafny = Dafny(args.dafny)
    if args.command == "audit":
        result = audit_suite(dafny, cases, args.jobs)
        json_file(args.out, result)
        print(json.dumps(result["summary"], indent=2))
        return 0 if all(row["eligible"] for row in result["cases"]) else 1
    audit_report = json.loads(args.audit.read_text(encoding="utf-8"))
    if (audit_report["suite_sha256"] != suite_digest(cases) or audit_report["dafny"] != dafny.version
            or sorted(row["id"] for row in audit_report["cases"] if row["eligible"]) != sorted(c.id for c in cases)):
        raise ValueError("A successful audit for every case in this exact suite and Dafny version is required.")
    client = None if args.demo else ChatClient(args.model, args.max_tokens, args.minimal_thinking)
    records = evaluate(dafny, cases, args.out, client, args.attempts, args.repetitions, args.seed)
    protocol = json.loads((args.out / "protocol.json").read_text(encoding="utf-8"))
    summary = write_report(args.out, records, protocol)
    unit = "sets" if "complete_sets" in summary else "pairs"
    print(f"Complete {unit}: {summary[f'complete_{unit}']}. Summary: {args.out / 'summary.json'}. "
          f"Chart: {args.out / 'report.html'}")
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except (ValueError, OSError, RuntimeError) as exc:
        print(f"Error: {exc}", file=sys.stderr)
        sys.exit(1)
