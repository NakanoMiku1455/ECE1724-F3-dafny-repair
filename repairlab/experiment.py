"""Audit benchmark cases, run repair trials, and summarize matched outcomes."""

from __future__ import annotations

import json
import os
import platform
import random
import re
import time
import urllib.error
import urllib.parse
import urllib.request
from collections import Counter, defaultdict
from concurrent.futures import ThreadPoolExecutor
from dataclasses import asdict, dataclass
from pathlib import Path

from .cases import ROOT, Case, suite_digest
from .dafny import Dafny, Verification, model_arguments


FEEDBACK_ARMS = ("diagnostic", "counterexample")
V3_ARMS = ("source_only", *FEEDBACK_ARMS)
GENERATED_ARM = "generated_counterexample"
V4_ARMS = (*V3_ARMS, GENERATED_ARM)
COUNTEREXAMPLE_ONLY = "counterexample_only"
ARMS = (*V4_ARMS, COUNTEREXAMPLE_ONLY)
PROTOCOL_VERSION = 9
MAX_OUTPUT_TOKENS = 1200
RESOURCE_LIMIT_PROMPT = "You must output an answer in less than 1200 tokens"
EDIT_INSTRUCTIONS = """You may edit only the executable or proof expressions at the listed lines. Preserve the public specification and all other text. Reply with a JSON object of the form {"edits":{"7":"x + 1"}}. Keys are displayed source line numbers. For example, if line 7 contains `r := x;` and it should assign `x + 1`, use the JSON above. You may edit multiple listed lines. Use existing variables and ordinary Dafny integer, Boolean and conditional expressions."""
SYSTEM_PROMPT = "Repair a small Dafny method. Use the verifier feedback. " + EDIT_INSTRUCTIONS
SOURCE_ONLY_PROMPT = "Modify the Dafny method so its proof verifies. " + EDIT_INSTRUCTIONS
TASK_REPAIR_PROMPT = "Repair the given Dafny method. " + EDIT_INSTRUCTIONS
GENERATE_PROMPT = (
    "Examine the numbered Dafny method and its specification. Propose a counterexample: "
    "give input values satisfying the preconditions, trace the code, and identify the first violated "
    "assertion, invariant, or postcondition. If the problem is a missing proof fact, give a state "
    "permitted by the proof assumptions and identify the obligation it fails. Distinguish an abstract "
    "proof state from a reachable execution. If you cannot find a witness, say so. Do not propose edits."
)
GENERATED_CONTEXT = "Your proposed counterexample is unverified. Consider it when repairing the method:"
COUNTEREXAMPLE_ONLY_CONTEXT = "Here's a counter example an expert found to the proof and this code: {counterexample}, fix the function with that."


def json_file(destination: Path, value) -> None:
    destination.parent.mkdir(parents=True, exist_ok=True)
    temp = destination.with_suffix(destination.suffix + ".tmp")
    temp.write_text(json.dumps(value, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    temp.replace(destination)


def audit_suite(dafny: Dafny, cases: list[Case], jobs: int) -> dict:
    bases = {case.base_id: case for case in cases}

    def check_reference(case: Case) -> tuple[str, dict]:
        v = dafny.verify(case.reference_source)
        expected = [value for _, value in case.oracle]
        oracle_agrees = v.status == "verified" and dafny.replay(case, case.reference_source) == expected
        return case.base_id, {"verification": asdict(v), "oracle_agrees": oracle_agrees}

    def check_defect(case: Case) -> dict:
        vote = dafny.verify(case.source, True)
        seen = dafny.replay(case, case.source)
        mismatches = [
            {"inputs": args, "actual": actual, "expected": expected}
            for (args, expected), actual in zip(case.oracle, seen)
            if actual != expected
        ]
        input_values = model_arguments(vote.counterexample, case)
        witness = None
        if input_values is not None:
            expected = dict(case.oracle)[input_values]
            actual = seen[list(dict(case.oracle)).index(input_values)]
            witness = {"inputs": input_values, "actual": actual, "expected": expected,
                       "reproduces_output_mismatch": actual != expected}
        difference_lines = [
            i for i, (a, b) in enumerate(zip(case.reference_source.splitlines(), case.source.splitlines()), 1)
            if a != b
        ]
        one_typed_change = difference_lines == [case.changed_line] and any(
            slot.line == case.changed_line and slot.kind == case.kind for slot in case.slots
        )
        correct_behavior = bool(mismatches) if case.kind == "code" else not mismatches
        return {
            "id": case.id, "base_id": case.base_id, "family": case.family, "kind": case.kind,
            "verification": asdict(vote), "oracle_inputs": len(case.oracle),
            "mismatch_count": len(mismatches), "example_mismatch": mismatches[0] if mismatches else None,
            "model_replay": witness, "one_typed_change": one_typed_change,
            "valid_defect": vote.status == "verification_failure" and correct_behavior and one_typed_change,
        }

    with ThreadPoolExecutor(max_workers=jobs) as pool:
        ref_futures = pool.map(check_reference, bases.values())
        case_futures = pool.map(check_defect, cases)
        references = dict(ref_futures)
        defects = list(case_futures)
    for row in defects:
        row["eligible"] = row["valid_defect"] and references[row["base_id"]]["oracle_agrees"]
    by_kind = {}
    for kind in ("code", "proof"):
        rows = [row for row in defects if row["kind"] == kind]
        by_kind[kind] = {
            "cases": len(rows),
            "eligible": sum(row["eligible"] for row in rows),
            "reported_models": sum(bool(row["verification"]["counterexample"]) for row in rows),
            "models_with_legal_integer_inputs": sum(row["model_replay"] is not None for row in rows),
            "models_reproducing_output_mismatch": sum(
                bool(row["model_replay"] and row["model_replay"]["reproduces_output_mismatch"]) for row in rows),
        }
    return {"dafny": dafny.version, "suite_sha256": suite_digest(cases), "summary": by_kind,
            "references": references, "cases": defects}


@dataclass(frozen=True)
class Reply:
    text: str
    input_tokens: int | None = None
    output_tokens: int | None = None


def load_audited_suite(path: Path, cases: list[Case], dafny: Dafny) -> dict:
    audit = json.loads(path.read_text(encoding="utf-8"))
    if (audit["suite_sha256"] != suite_digest(cases) or audit["dafny"] != dafny.version
            or sorted(r["id"] for r in audit["cases"] if r["eligible"]) != sorted(c.id for c in cases)):
        raise ValueError("A successful audit for every case in this exact suite and Dafny version is required.")
    return audit


def api_settings() -> tuple[str, str | None]:
    default_base = "https://api.openai.com/v1"
    env_file = ROOT / ".env"
    if "REPAIR_API_BASE" in os.environ or not env_file.is_file():
        return os.getenv("REPAIR_API_BASE", default_base), os.getenv("REPAIR_API_KEY")

    settings = {}
    for line in env_file.read_text(encoding="utf-8-sig").splitlines():
        name, separator, value = line.partition("=")
        name = name.strip()
        if separator and name in {"REPAIR_API_BASE", "REPAIR_API_KEY"}:
            value = value.strip()
            if len(value) >= 2 and value[0] == value[-1] and value[0] in {"'", '"'}:
                value = value[1:-1]
            settings[name] = value
    return settings.get("REPAIR_API_BASE", default_base), settings.get("REPAIR_API_KEY")


class ChatClient:
    """Small adapter for an explicitly configured OpenAI-compatible endpoint."""

    def __init__(self, model: str, max_tokens: int, minimal_thinking: bool = False,
                 *, local_port: int | None = None):
        if not 1 <= max_tokens <= MAX_OUTPUT_TOKENS:
            raise ValueError(f"Output token limit must be between 1 and {MAX_OUTPUT_TOKENS}.")
        self.model = model
        self.max_tokens = max_tokens
        base_url, self.api_key = (api_settings() if local_port is None
                                  else (f"http://127.0.0.1:{local_port}/v1", None))
        self.base_url = base_url.rstrip("/")
        parsed = urllib.parse.urlsplit(self.base_url)
        local = parsed.hostname in {"localhost", "127.0.0.1", "::1"}
        if (not parsed.hostname or parsed.username or parsed.password or parsed.query or parsed.fragment
                or (parsed.scheme != "https" and not (parsed.scheme == "http" and local))):
            raise ValueError("Use an HTTPS endpoint, or HTTP on localhost, without credentials in the URL.")
        if not self.api_key and self.base_url == "https://api.openai.com/v1":
            self.api_key = os.getenv("OPENAI_API_KEY")
        if not self.api_key and not local:
            raise ValueError("Set REPAIR_API_KEY in the repo .env, or set REPAIR_API_BASE and REPAIR_API_KEY in the shell.")
        deepseek = parsed.hostname == "api.deepseek.com"
        self.token_limit_field = "max_tokens" if local or deepseek else "max_completion_tokens"
        self.generation_options = {"thinking": {"type": "disabled"}, "temperature": 0} if deepseek else {}
        if minimal_thinking:
            if not deepseek:
                raise ValueError("Minimal thinking requires the official DeepSeek endpoint.")
            self.generation_options = {"reasoning_effort": "low"}

    def edit(self, messages: list[dict[str, str]]) -> Reply:
        body = {"model": self.model, "messages": messages, self.token_limit_field: self.max_tokens,
                **self.generation_options}
        headers = {"Content-Type": "application/json"}
        if self.api_key:
            headers["Authorization"] = "Bearer " + self.api_key
        req = urllib.request.Request(self.base_url + "/chat/completions", json.dumps(body).encode(), headers)
        try:
            with urllib.request.urlopen(req, timeout=90) as response:
                payload = json.load(response)
            usage = payload.get("usage") or {}
            content = payload["choices"][0]["message"]["content"]
        except urllib.error.HTTPError as exc:
            raise RuntimeError(f"Model request failed (HTTP {exc.code}). Check endpoint, model and API access.") from None
        except (urllib.error.URLError, TimeoutError, KeyError, IndexError, TypeError, ValueError):
            raise RuntimeError("Model request failed or returned an unexpected response.") from None
        return Reply(content if isinstance(content, str) else "", usage.get("prompt_tokens"), usage.get("completion_tokens"))


def parse_edits(answer: str) -> dict[str, str]:
    answer = answer.strip()
    fenced = re.fullmatch(r"```(?:json)?\s*([\s\S]*?)\s*```", answer, re.IGNORECASE)
    if fenced:
        answer = fenced.group(1)
    try:
        parsed = json.loads(answer)
    except json.JSONDecodeError:
        raise ValueError("Invalid JSON. Return only an object with an edits object.") from None
    if not isinstance(parsed, dict) or set(parsed) != {"edits"} or not isinstance(parsed["edits"], dict):
        raise ValueError("Return an object containing only the edits object.")
    return parsed["edits"]


def model_prompt(case: Case, source: str, feedback: str | None, *, shared_task: bool = True) -> str:
    numbered = "\n".join(f"{i}: {line}" for i, line in enumerate(source.splitlines(), 1))
    editable = ", ".join(str(slot.line) for slot in case.slots)
    method = f"Editable lines: {editable}\n\n{numbered}"
    if shared_task or feedback is not None:
        method = f"Task: {case.description}\n{method}"
    if feedback is not None:
        method += f"\n\nVerifier feedback:\n{feedback}"
    return method


def run_case(dafny: Dafny, case: Case, arm: str, client: ChatClient | None,
             attempt_limit: int, repetition: int, output_instruction: str = RESOURCE_LIMIT_PROMPT,
             *, single_attempt_prompt: str | None = None, shared_task: bool = True) -> dict:
    started = time.monotonic()
    exposed = arm in ("counterexample", COUNTEREXAMPLE_ONLY)
    source = case.source
    initial = dafny.verify(source, exposed)
    if initial.status != "verification_failure":
        raise RuntimeError(f"{case.id} did not reproduce the expected initial verifier failure: {initial.status}.")
    attempts = []
    success = False
    generation = None
    if arm in ("source_only", GENERATED_ARM) or single_attempt_prompt is not None:
        attempt_limit = 1
    system_prompt = SYSTEM_PROMPT if arm in FEEDBACK_ARMS else SOURCE_ONLY_PROMPT
    if shared_task and single_attempt_prompt is None and arm in ("source_only", COUNTEREXAMPLE_ONLY, GENERATED_ARM):
        system_prompt = TASK_REPAIR_PROMPT
    verification = initial
    edit_feedback = None
    messages = [{"role": "system", "content": system_prompt}]
    suffix = f"\n\n{output_instruction}" if output_instruction else ""
    if arm == GENERATED_ARM:
        prompt = model_prompt(case, source, None, shared_task=shared_task) + suffix
        model_started = time.monotonic()
        if client is None:
            proposal = Reply("Reference replay demo: no model-generated witness.")
        else:
            proposal = client.edit([{"role": "system", "content": GENERATE_PROMPT},
                                    {"role": "user", "content": prompt}])
        generation = {"prompt": prompt, "reply": proposal.text, "model_seconds": time.monotonic() - model_started,
                      "input_tokens": proposal.input_tokens, "output_tokens": proposal.output_tokens}
    for i in range(1, attempt_limit + 1):
        feedback = (edit_feedback or verification.feedback()) if arm in FEEDBACK_ARMS else None
        prompt = single_attempt_prompt if single_attempt_prompt is not None else model_prompt(
            case, source, feedback, shared_task=shared_task)
        if arm == COUNTEREXAMPLE_ONLY and verification.counterexample:
            prompt += "\n\n" + COUNTEREXAMPLE_ONLY_CONTEXT.format(counterexample=verification.counterexample)
        if generation is not None:
            prompt += f"\n\n{GENERATED_CONTEXT}\n{generation['reply']}"
        prompt += suffix
        messages.append({"role": "user", "content": prompt})
        model_started = time.monotonic()
        if client is None:
            original = next(slot.expression for slot in case.slots if slot.line == case.changed_line)
            reply = Reply(json.dumps({"edits": {str(case.changed_line): original}}))
        else:
            reply = client.edit(messages)
        attempt = {"number": i, "prompt": prompt, "reply": reply.text,
                   "input_tokens": reply.input_tokens, "output_tokens": reply.output_tokens,
                   "model_seconds": time.monotonic() - model_started}
        attempts.append(attempt)
        messages.append({"role": "assistant", "content": reply.text})
        try:
            source = case.edited_source(source, parse_edits(reply.text))
        except ValueError as exc:
            edit_feedback = f"Edit rejected: {exc}"
            attempt["status"] = "invalid_edit"
            continue
        verification = dafny.verify(source, exposed)
        attempt["verification"] = asdict(verification)
        attempt["status"] = verification.status
        edit_feedback = None
        if verification.status != "verified":
            continue
        replay_started = time.monotonic()
        values = dafny.replay(case, source)
        attempt["replay_seconds"] = time.monotonic() - replay_started
        if values == [expected for _, expected in case.oracle]:
            attempt["status"] = "accepted"
            success = True
            break
        attempt["status"] = "failed_behavior_check"
        edit_feedback = "Verification passed, but grading found a behavioral mismatch."
    record = {"id": case.id, "kind": case.kind, "base_id": case.base_id, "family": case.family,
              "arm": arm, "rep": repetition, "success": success, "initial": asdict(initial),
              "attempts": attempts, "seconds": time.monotonic() - started, "final_source": source,
              "code_changed": case.code_changed(source)}
    if generation is not None:
        record["generation"] = generation
    return record


def read_runs(log: Path) -> list[dict]:
    if not log.exists():
        return []
    return [json.loads(line) for line in log.read_text(encoding="utf-8").splitlines() if line.strip()]


def evaluate(dafny: Dafny, cases: list[Case], out: Path, client: ChatClient | None,
             attempt_limit: int, repetitions: int, seed: int, *, counterexample_only: bool = False) -> list[dict]:
    meta = {"suite_sha256": suite_digest(cases),
            "case_count": len(cases), "dafny": dafny.version, "python": platform.python_version(),
            "mode": "model" if client else "reference_replay_demo",
            "model": client.model if client else None, "api_base": client.base_url if client else None,
            "max_completion_tokens": client.max_tokens if client else None,
            "attempts": attempt_limit, "repetitions": repetitions, "random_order_seed": seed,
            "tool_seconds": dafny.timeout, "system_prompt": SYSTEM_PROMPT}
    if client:
        meta["token_limit_field"] = client.token_limit_field
        if client.generation_options:
            meta["generation_options"] = client.generation_options
    meta_path = out / "protocol.json"
    saved = json.loads(meta_path.read_text(encoding="utf-8")) if meta_path.exists() else None
    # Archived runs retain their original arms and shuffle order.
    version = saved["protocol_version"] if saved else PROTOCOL_VERSION
    meta["protocol_version"] = version
    arms_by_version = {2: FEEDBACK_ARMS, 3: V3_ARMS, 4: V4_ARMS, 5: ARMS, 7: ARMS, 8: ARMS, 9: ARMS}
    if version not in arms_by_version:
        raise ValueError(f"Unsupported protocol version {version}.")
    if counterexample_only and version < 5:
        raise ValueError("This archived protocol predates the Dafny counterexample-only condition.")
    if version >= 3:
        meta.update(arms=[COUNTEREXAMPLE_ONLY] if counterexample_only else list(arms_by_version[version]),
                    source_only_system_prompt=SOURCE_ONLY_PROMPT, source_only_attempts=1)
    if version >= 4:
        meta.update(generation_system_prompt=GENERATE_PROMPT, generated_repair_context=GENERATED_CONTEXT,
                    generated_counterexample_attempts=1)
    if version >= 5:
        meta.update(counterexample_only_system_prompt=SOURCE_ONLY_PROMPT,
                    counterexample_only_context=COUNTEREXAMPLE_ONLY_CONTEXT)
    if version == 7:
        meta["output_instruction"] = "due to resource limit, you must output in less than 1200 tokens"
    elif version >= 8:
        meta["output_instruction"] = RESOURCE_LIMIT_PROMPT
    if version >= 9:
        meta.update(task_description_in_all_arms=True, source_only_system_prompt=TASK_REPAIR_PROMPT,
                    counterexample_only_system_prompt=TASK_REPAIR_PROMPT)

    def trial(case, rep, arm):
        return run_case(dafny, case, arm, client, attempt_limit, rep, meta.get("output_instruction", ""),
                        shared_task=version >= 9)

    return run_trials(out, cases, meta, trial)


def run_trials(out: Path, cases: list[Case], meta: dict, trial, *, progress=None) -> list[dict]:
    """Resume the same protocol and append completed trials in its seeded order."""
    meta_path, log = out / "protocol.json", out / "runs.jsonl"
    if meta_path.exists() and json.loads(meta_path.read_text(encoding="utf-8")) != meta:
        raise ValueError("This output folder already contains a different protocol. Use a fresh folder.")
    if not meta_path.exists():
        if log.exists():
            raise ValueError("Existing run log has no protocol. Use a fresh folder.")
        json_file(meta_path, meta)
    previous = read_runs(log)
    done = {(r["id"], r["rep"], r["arm"]) for r in previous}
    if len(done) != len(previous):
        raise ValueError("Run log contains duplicate case/repetition/arm records.")
    arms = meta.get("arms", FEEDBACK_ARMS)
    queue = [(case, rep, arm) for case in cases for rep in range(1, meta["repetitions"] + 1) for arm in arms]
    if done - {(case.id, rep, arm) for case, rep, arm in queue}:
        raise ValueError("Run log contains records outside this protocol.")
    random.Random(meta["random_order_seed"]).shuffle(queue)
    completed = len(done)
    if progress:
        progress(completed, len(queue))
    for case, rep, arm in queue:
        if (case.id, rep, arm) in done:
            continue
        record = trial(case, rep, arm)
        # Only completed arms are appended. If infrastructure fails, rerun with the same protocol.
        with log.open("a", encoding="utf-8") as file:
            file.write(json.dumps(record) + "\n")
        completed += 1
        if progress:
            progress(completed, len(queue))
        else:
            print(f"{case.id} {arm}: {'accepted' if record['success'] else 'budget exhausted'}", flush=True)
    return read_runs(log)


def summarize(records: list[dict], protocol: dict) -> dict:
    arms = protocol.get("arms", FEEDBACK_ARMS)
    paired = defaultdict(dict)
    for row in records:
        paired[(row["id"], row["rep"])][row["arm"]] = row
    complete = [pair for pair in paired.values() if pair.keys() == set(arms)]
    expected_pairs = protocol["case_count"] * protocol["repetitions"]
    single = len(arms) == 1
    unit = "trials" if single else "sets" if "source_only" in arms else "pairs"
    feedback_arm = "counterexample" if "counterexample" in arms else COUNTEREXAMPLE_ONLY
    group_arm = arms[0]
    result = {f"expected_{unit}": expected_pairs, f"complete_{unit}": len(complete),
              f"incomplete_{unit}": len(paired) - len(complete), f"unstarted_{unit}": expected_pairs - len(paired),
              "groups": {}}
    for group in ("all", "code", "proof", "initial_counterexample_available"):
        if group == "all":
            pairs = complete
        elif group == "initial_counterexample_available":
            pairs = [p for p in complete if feedback_arm in p and p[feedback_arm]["initial"]["counterexample"]]
        else:
            pairs = [p for p in complete if p[group_arm]["kind"] == group]
        n = len(pairs)
        scores = {}
        for arm in arms:
            rows = [pair[arm] for pair in pairs]
            attempts = [a for row in rows for a in row["attempts"]]
            calls = attempts + [row["generation"] for row in rows if arm == GENERATED_ARM]
            available = [a for a in calls if a["input_tokens"] is not None and a["output_tokens"] is not None]
            successes = sum(row["success"] for row in rows)
            scores[arm] = {
                "successes": successes,
                "success_rate": successes / n if n else None,
                "mean_attempts": len(attempts) / n if n else None,
                "mean_runtime_seconds": sum(r["seconds"] for r in rows) / n if n else None,
                "input_tokens_reported": sum(a["input_tokens"] for a in available) if available else None,
                "output_tokens_reported": sum(a["output_tokens"] for a in available) if available else None,
                "calls_with_usage": len(available),
                "mean_extraction_seconds": (
                    sum(r["initial"]["extract_seconds"] + sum(
                        a.get("verification", {}).get("extract_seconds", 0) for a in r["attempts"]
                    ) for r in rows) / n if n else None),
                "accepted_with_code_change": sum(r["success"] and r["code_changed"] for r in rows),
            }
            if single or "source_only" in arms:
                scores[arm]["first_attempt_successes"] = sum(row["attempts"][0]["status"] == "accepted" for row in rows)
        initial_models = sum(bool(p[feedback_arm]["initial"]["counterexample"]) for p in pairs if feedback_arm in p)
        if not set(FEEDBACK_ARMS).issubset(arms):
            result["groups"][group] = {"trials" if single else "pairs": n, "initial_models": initial_models, "arms": scores}
            continue
        counts = Counter((p["diagnostic"]["success"], p["counterexample"]["success"]) for p in pairs)
        result["groups"][group] = {
            "pairs": n, "both_success": counts[True, True], "diagnostics_only_success": counts[True, False],
            "counterexample_only_success": counts[False, True], "neither_success": counts[False, False],
            "counterexample_lift_pp": 100 * (counts[False, True] - counts[True, False]) / n if n else None,
            "initial_models": initial_models,
            "arms": scores,
        }
        if GENERATED_ARM in arms:
            outcomes = Counter((p["source_only"]["success"], p[GENERATED_ARM]["success"]) for p in pairs)
            result["groups"][group]["generated_vs_source_only"] = {
                "both_success": outcomes[True, True], "source_only_success_alone": outcomes[True, False],
                "generated_success_alone": outcomes[False, True], "neither_success": outcomes[False, False],
                "lift_pp": 100 * (outcomes[False, True] - outcomes[True, False]) / n if n else None,
            }
    if not set(FEEDBACK_ARMS).issubset(arms):
        return result
    base_scores = defaultdict(list)
    for pair in complete:
        base = pair["diagnostic"]["base_id"]
        base_scores[base].append(int(pair["counterexample"]["success"]) - int(pair["diagnostic"]["success"]))
    result["by_base"] = {name: {"pairs": len(values), "lift_pp": 100 * sum(values) / len(values)}
                         for name, values in sorted(base_scores.items())}
    return result
