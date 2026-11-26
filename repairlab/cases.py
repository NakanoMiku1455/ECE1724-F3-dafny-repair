"""Build reproducible, single-edit defects in small Dafny teaching programs."""

from __future__ import annotations

import hashlib
import itertools
import json
import re
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Callable


ROOT = Path(__file__).resolve().parent.parent
UPSTREAM_REVISION = "0cd28feed9cd0179b07fdb9d002f8c39063658e4"
UPSTREAM = f"https://github.com/sun-wendy/DafnyBench/blob/{UPSTREAM_REVISION}/DafnyBench/dataset/ground_truth/"
TOKEN = re.compile(r"\s+|[a-zA-Z_][a-zA-Z_0-9]*|[0-9]+|==>|==|!=|<=|>=|&&|\|\||[+*/%()!<>-]")
KEYWORDS = frozenset({"if", "then", "else", "true", "false"})


@dataclass(frozen=True)
class Slot:
    line: int
    prefix: str
    suffix: str
    expression: str
    kind: str


@dataclass(frozen=True)
class Mutation:
    slot: str
    expression: str
    kind: str
    description: str


@dataclass(frozen=True)
class Case:
    id: str
    base_id: str
    family: str
    kind: str
    description: str
    origin: str
    method: str
    parameters: tuple[str, ...]
    identifiers: tuple[str, ...]
    source: str
    reference_source: str
    slots: tuple[Slot, ...]
    oracle: tuple[tuple[tuple[int, ...], int], ...]
    changed_line: int
    mutation: str

    def edited_source(self, source: str, edits: dict[str, str]) -> str:
        by_line = {str(slot.line): slot for slot in self.slots}
        lines = source.splitlines()
        if not 1 <= len(edits) <= len(by_line):
            raise ValueError("Submit at least one and at most one edit per editable line.")
        for number, expression in edits.items():
            if number not in by_line:
                raise ValueError(f"Line {number} is outside the editable method expressions.")
            slot = by_line[number]
            try:
                validate_expression(expression, self.identifiers)
            except ValueError:
                prefix, suffix = slot.prefix.lstrip(), slot.suffix.strip()
                if not isinstance(expression, str) or not expression.strip().startswith(prefix):
                    raise
                # A full-line reply may repeat the fixed statement text. Reuse only its expression.
                expression = expression.strip()[len(prefix):].removesuffix(suffix).strip()
                validate_expression(expression, self.identifiers)
            lines[slot.line - 1] = slot.prefix + expression.strip() + slot.suffix
        return "\n".join(lines) + "\n"

    def code_changed(self, candidate: str) -> bool:
        before, after = self.source.splitlines(), candidate.splitlines()
        return any(
            "".join(before[slot.line - 1].split()) != "".join(after[slot.line - 1].split())
            for slot in self.slots
            if slot.kind == "code"
        )


def validate_expression(expression: str, identifiers: tuple[str, ...]) -> None:
    if not isinstance(expression, str) or not expression.strip() or len(expression) > 220:
        raise ValueError("Use a non-empty expression of at most 220 characters.")
    if not expression.isascii() or any(ch.isspace() and ch != " " for ch in expression):
        raise ValueError("Use one ASCII line with spaces.")
    if any(fragment in expression for fragment in ("//", "/*", "*/")):
        raise ValueError("Comments are outside the expression grammar.")
    names = set(identifiers) | KEYWORDS
    pos = 0
    while pos < len(expression):
        match = TOKEN.match(expression, pos)
        if not match:
            raise ValueError("Use only arithmetic, comparisons, Booleans, and if/then/else expressions.")
        value = match.group()
        if (value[0].isalpha() or value[0] == "_") and value not in names:
            raise ValueError(f"Unknown identifier {value}.")
        pos = match.end()
    if re.search(r"[a-zA-Z_][a-zA-Z_0-9]*\s*\(", expression):
        # The three conditional keywords may be followed by a parenthesized expression.
        for name in re.findall(r"\b([a-zA-Z_][a-zA-Z_0-9]*)\s*\(", expression):
            if name not in {"if", "then", "else"}:
                raise ValueError("Function calls are outside the expression grammar.")


@dataclass(frozen=True)
class Seed:
    id: str
    family: str
    description: str
    method: str
    parameters: tuple[str, ...]
    identifiers: tuple[str, ...]
    template: str
    expressions: dict[str, tuple[str, str]]
    mutations: tuple[Mutation, ...]
    oracle: tuple[tuple[tuple[int, ...], int], ...]
    origin: str = "Original teaching example"

    def render(self) -> tuple[str, dict[str, Slot]]:
        rendered, slots = [], {}
        for i, line in enumerate(self.template.strip().splitlines(), 1):
            match = re.fullmatch(r"(.*?)@([a-z_]+)@(.*)", line)
            if match:
                prefix, key, suffix = match.groups()
                expression, kind = self.expressions[key]
                slots[key] = Slot(i, prefix, suffix, expression, kind)
                line = prefix + expression + suffix
            rendered.append(line)
        return "\n".join(rendered) + "\n", slots


def oracle_for(domain: tuple[range, ...], expected: Callable[..., int]) -> tuple:
    return tuple((args, expected(*args)) for args in itertools.product(*domain))


def branch_seed(
    name: str, family: str, description: str, params: tuple[str, ...],
    domain: tuple[range, ...], requires: str, guard: str, yes: str, no: str,
    expected: Callable[..., int], origin: str = "Original teaching example",
) -> Seed:
    spec = f"(if {guard} then {yes} else {no})"
    declaration = ", ".join(f"{name}: int" for name in params)
    template = f"""
method {name}({declaration}) returns (r: int)
  requires {requires}
  ensures r == {spec}
{{
  if @guard@ {{
    r := @yes@;
  }} else {{
    r := @no@;
  }}
  assert @bound@;
  assert @result@;
}}
"""
    return Seed(
        name, family, description, name, params, (*params, "r"), template,
        {"guard": (guard, "code"), "yes": (yes, "code"), "no": (no, "code"),
         "bound": (f"r <= {spec}", "proof"), "result": (f"r == {spec}", "proof")},
        (
            Mutation("yes", f"({yes}) + 1", "code", "Incorrect true-branch result"),
            Mutation("no", f"({no}) - 1", "code", "Incorrect false-branch result"),
            Mutation("bound", f"r < {spec}", "proof", "Strict comparison in proof assertion"),
            Mutation("result", f"r == {spec} + 1", "proof", "Off-by-one proof assertion"),
        ),
        oracle_for(domain, expected), origin,
    )


def loop_seed(
    name: str, family: str, description: str, closed_form: str, update: str,
    expected: Callable[[int], int], initial: str = "0",
    origin: str = "Original teaching example",
) -> Seed:
    step_spec = re.sub(r"\bn\b", "i", closed_form)
    template = f"""
method {name}(n: int) returns (r: int)
  requires 0 <= n <= 12
  ensures r == {closed_form}
{{
  var i := @start@;
  r := @initial@;
  while i < n
    invariant @bound@
    invariant @relation@
    decreases n - i
  {{
    r := @step@;
    i := @increment@;
  }}
  r := @result@;
}}
"""
    return Seed(
        name, family, description, name, ("n",), ("n", "i", "r"), template,
        {"start": ("0", "code"), "initial": (initial, "code"),
         "bound": ("0 <= i <= n", "proof"), "relation": (f"r == {step_spec}", "proof"),
         "step": (update, "code"), "increment": ("i + 1", "code"), "result": ("r", "code")},
        (
            Mutation("step", f"({update}) + 1", "code", "Incorrect loop update"),
            Mutation("result", "r + 1", "code", "Incorrect final result"),
            Mutation("bound", "0 <= i < n", "proof", "Strict loop invariant bound"),
            Mutation("relation", f"r >= {step_spec}", "proof", "Invariant too weak for the postcondition"),
        ),
        oracle_for((range(13),), expected), origin,
    )


def pilot_seeds() -> list[Seed]:
    return [
        branch_seed("Abs", "absolute", "Return the absolute value of x.", ("x",), (range(-8, 9),),
                    "-8 <= x <= 8", "x < 0", "-x", "x", abs, UPSTREAM + "Clover_abs.dfy"),
        branch_seed("Minimum", "selection", "Return the smaller of two integers.", ("x", "y"),
                    (range(-5, 6), range(-5, 6)), "-5 <= x <= 5 && -5 <= y <= 5",
                    "x < y", "x", "y", min, UPSTREAM + "Clover_min_of_two.dfy"),
        loop_seed("Triangular", "triangular", "Sum the integers from 1 through n.",
                  "n * (n + 1) / 2", "r + i + 1", lambda n: n * (n + 1) // 2,
                  origin=UPSTREAM + "Clover_cal_sum.dfy"),
        loop_seed("CountEvenSteps", "linear", "Add 2 exactly n times.", "2 * n", "r + 2", lambda n: 2*n),
    ]


def formal_seeds() -> list[Seed]:
    seeds = []
    one = (range(-10, 11),)
    two = (range(-5, 6), range(-5, 6))
    for i, cap in enumerate((2, 4, 7), 1):
        seeds.append(branch_seed(
            f"CapUpper{i}", "cap", f"Cap x above at {cap}.", ("x",), one, "-10 <= x <= 10",
            f"x > {cap}", str(cap), "x", lambda x, cap=cap: min(x, cap)))
        seeds.append(branch_seed(
            f"CapLower{i}", "cap", f"Cap x below at {-cap}.", ("x",), one, "-10 <= x <= 10",
            f"x < -{cap}", f"-{cap}", "x", lambda x, cap=cap: max(x, -cap)))
    for i, offset in enumerate((-2, 1, 3), 1):
        seeds.append(branch_seed(
            f"ShiftedDistance{i}", "distance", f"Return the distance between x and {offset}.", ("x",),
            one, "-10 <= x <= 10", f"x < ({offset})", f"({offset}) - x", f"x - ({offset})",
            lambda x, offset=offset: abs(x-offset)))
    for i, threshold in enumerate((-3, 0, 4), 1):
        seeds.append(branch_seed(
            f"TieredCharge{i}", "pricing", f"Charge a fixed {i} below {threshold}, else add the excess.",
            ("x",), one, "-10 <= x <= 10", f"x < ({threshold})", str(i), f"{i} + x - ({threshold})",
            lambda x, t=threshold, i=i: i + max(0, x-t)))
    for i, factor in enumerate((1, 2, 3), 1):
        seeds.append(branch_seed(
            f"ScaledMaximum{i}", "selection", f"Return {factor} times the larger input.", ("x", "y"),
            two, "-5 <= x <= 5 && -5 <= y <= 5", "x >= y", f"{factor} * x", f"{factor} * y",
            lambda x, y, factor=factor: factor * max(x, y)))
    for i, step in enumerate((3, 5, -2), 1):
        seeds.append(loop_seed(
            f"Advance{i}", "linear", f"Start at {i} and add {step} exactly n times.",
            f"{i} + ({step}) * n", f"r + ({step})",
            lambda n, i=i, step=step: i + step*n, str(i)))
    for i, offset in enumerate((0, 2, 4), 1):
        seeds.append(loop_seed(
            f"OddSum{i}", "square", f"Sum n consecutive odd terms, starting at {2*offset+1}.",
            f"n * n + {2*offset} * n", f"r + 2 * i + {2*offset+1}",
            lambda n, offset=offset: n*n + 2*offset*n))
    for i, offset in enumerate((1, 2, 5, 7), 1):
        seeds.append(loop_seed(
            f"ShiftedSum{i}", "triangular", f"Sum n consecutive integers starting at {offset+1}.",
            f"n * (n + 1) / 2 + {offset} * n", f"r + i + {offset+1}",
            lambda n, offset=offset: n*(n+1)//2 + offset*n,
            origin=UPSTREAM + "Clover_cal_sum.dfy"))
    return seeds


def make_cases(suite: str) -> list[Case]:
    pilot = suite == "pilot"
    if suite not in {"pilot", "formal"}:
        raise ValueError(f"Unknown suite {suite}.")
    records = []
    for seed in pilot_seeds() if pilot else formal_seeds():
        reference, slots = seed.render()
        mutations = seed.mutations
        if pilot:
            # Exercise distinct kinds of obligations across the two loop seeds.
            mutations = (mutations[0], mutations[3 if seed.family == "linear" else 2])
        for mutation in mutations:
            slot = slots[mutation.slot]
            lines = reference.splitlines()
            lines[slot.line - 1] = slot.prefix + mutation.expression + slot.suffix
            records.append(Case(
                f"{suite}-{len(records)+1:03}", seed.id, seed.family, mutation.kind,
                seed.description, seed.origin, seed.method, seed.parameters,
                seed.identifiers, "\n".join(lines) + "\n", reference,
                tuple(slots.values()), seed.oracle, slot.line, mutation.description,
            ))
    return records


def save_cases(suite: str) -> tuple[Path, Path]:
    target = ROOT / "benchmark" / suite
    target.mkdir(parents=True, exist_ok=True)
    public, private = target / "tasks.jsonl", target / "grading.jsonl"
    public_rows, private_rows = [], []
    for case in make_cases(suite):
        public_rows.append({"id": case.id, "description": case.description, "source": case.source,
                            "editable_lines": [slot.line for slot in case.slots]})
        grading = asdict(case)
        del grading["source"]
        private_rows.append(grading)
    for file, rows in ((public, public_rows), (private, private_rows)):
        file.write_text("".join(json.dumps(row, sort_keys=True) + "\n" for row in rows), encoding="utf-8")
    return public, private


def suite_digest(cases: list[Case]) -> str:
    encoded = json.dumps([asdict(case) for case in cases], sort_keys=True).encode()
    return hashlib.sha256(encoded).hexdigest()
