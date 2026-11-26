"""Call the pinned verifier and independently replay compiled teaching programs."""

from __future__ import annotations

import os
import re
import shutil
import subprocess
import sys
import tempfile
import time
from dataclasses import dataclass
from pathlib import Path

from .cases import ROOT, Case


VERSION = "4.11.0"
SUMMARY = re.compile(r"Dafny program verifier finished with (\d+) verified, (\d+) errors?")
MODEL = re.compile(r"(?im)^\s*Related counterexample:\s*$")
ROW = re.compile(r"^REPAIRLAB (-?\d+)$", re.MULTILINE)


@dataclass(frozen=True)
class ProcessResult:
    code: int | None
    output: str
    seconds: float


@dataclass(frozen=True)
class Verification:
    status: str
    diagnostic: str
    counterexample: str
    verify_seconds: float
    extract_seconds: float = 0.0
    extraction_status: str = "not_requested"

    def feedback(self) -> str:
        text = self.diagnostic
        if self.counterexample:
            text += "\n\nPotential counterexample reported by Dafny:\n" + self.counterexample
        return text


class Dafny:
    def __init__(self, executable: str | None = None, timeout: int = 25):
        bin_dir = ROOT / ".tools" / f"dafny-{VERSION}" / "dafny"
        fallback = bin_dir / ("Dafny.exe" if os.name == "nt" else "dafny")
        configured = executable or os.getenv("DAFNY_PATH")
        found = shutil.which(configured or "dafny")
        if configured:
            candidate = Path(found or configured)
        else:
            candidate = fallback if fallback.is_file() else Path(found) if found else fallback
        if not candidate.is_file():
            raise ValueError("Dafny executable not found. Set DAFNY_PATH or install the pinned project copy.")
        self.executable = str(candidate.resolve())
        self.timeout = timeout
        self.scratch = ROOT / ".tools" / "tmp"
        self.scratch.mkdir(parents=True, exist_ok=True)
        self.version = self._call([self.executable, "--version"], self.scratch).output.strip()
        if not re.match(rf"^{re.escape(VERSION)}(?:\+[^\s]+)?$", self.version):
            raise ValueError(f"Expected Dafny {VERSION}; received {self.version!r}.")

    def _call(self, args: list[str], cwd: Path) -> ProcessResult:
        start = time.monotonic()
        try:
            result = subprocess.run(
                args, cwd=cwd, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, check=False,
                timeout=self.timeout, encoding="utf-8", errors="replace",
            )
            return ProcessResult(result.returncode, result.stdout, time.monotonic() - start)
        except subprocess.TimeoutExpired as exc:
            output = exc.stdout or b""
            if isinstance(output, bytes):
                output = output.decode("utf-8", errors="replace")
            return ProcessResult(None, output, time.monotonic() - start)

    def verify(self, source: str, include_counterexample: bool = False) -> Verification:
        with tempfile.TemporaryDirectory(dir=self.scratch) as raw:
            work = Path(raw)
            (work / "Candidate.dfy").write_text(source, encoding="utf-8")
            args = [self.executable, "verify", "Candidate.dfy", "--cores", "1",
                    "--verification-time-limit", "10", "--error-limit", "1"]
            ordinary = self._call(args, work)
            output = ordinary.output.strip()
            status = verification_status(ordinary)
            if not include_counterexample or status != "verification_failure":
                return Verification(status, output or status, "", ordinary.seconds)
            extraction = self._call([*args, "--extract-counterexample"], work)
            model = extract_model(extraction.output) if extraction.code is not None else ""
            extraction_status = ("timeout" if extraction.code is None else "available" if model else "unavailable")
            return Verification(status, output, model, ordinary.seconds, extraction.seconds, extraction_status)

    def replay(self, case: Case, source: str, inputs: list[tuple[int, ...]] | None = None) -> list[int]:
        domain = dict(case.oracle)
        inputs = list(domain) if inputs is None else inputs
        if not inputs or any(args not in domain for args in inputs):
            raise ValueError("Replay input is outside the declared finite oracle domain.")
        # Only the immutable harness emits output. Each invocation uses one legal tuple.
        body = []
        for i, args in enumerate(inputs):
            values = ", ".join(str(arg) for arg in args)
            body.append(f'  var observed{i} := {case.method}({values});')
            body.append(f'  print "REPAIRLAB ", observed{i}, "\\n";')
        source = source + "\nmethod Main() {\n" + "\n".join(body) + "\n}\n"
        with tempfile.TemporaryDirectory(dir=self.scratch) as raw:
            work = Path(raw)
            (work / "Replay.dfy").write_text(source, encoding="utf-8")
            compile_result = self._call([self.executable, "build", "--target", "py", "--no-verify", "Replay.dfy"], work)
            if compile_result.code != 0:
                raise RuntimeError(f"Replay compilation failed ({compile_result.code}): {compile_result.output[-2000:]}")
            compiled = work / "Replay-py"
            result = self._call([sys.executable, str(compiled)], compiled)
            values = [int(value) for value in ROW.findall(result.output)]
            if result.code != 0 or len(values) != len(inputs):
                raise RuntimeError(f"Replay execution failed ({result.code}): {result.output[-2000:]}")
            return values


def verification_status(result: ProcessResult) -> str:
    if result.code is None or re.search(r"timed out|verification timeout|out of resource|inconclusive",
                                        result.output, re.IGNORECASE):
        return "timeout"
    summary = SUMMARY.search(result.output)
    if summary:
        verified, errors = map(int, summary.groups())
        if result.code == 0 and verified > 0 and errors == 0:
            return "verified"
        if errors > 0:
            return "verification_failure"
    return "invalid_source"


def extract_model(output: str) -> str:
    marker = MODEL.search(output)
    if not marker:
        return ""
    block = output[marker.end():].lstrip("\r\n")
    lines = []
    for line in block.splitlines():
        if not line.strip() or re.match(r"\s*(?:\d+\s*)?\|", line):
            break
        lines.append(line.rstrip())
    model = "\n".join(lines).strip()
    # A header or warning alone does not provide counterexample evidence.
    return model if re.search(r"(?m)\bassume\s|initial state:|after some loop iterations:", model) else ""


def model_arguments(model: str, case: Case) -> tuple[int, ...] | None:
    """Read only plain integer equalities in the reported initial state."""
    if "initial state:" not in model:
        return None
    tail = model.split("initial state:", 1)[1]
    initial = re.split(r"(?m)^\s*Candidate\.dfy\(", tail, maxsplit=1)[0]
    values = []
    for param in case.parameters:
        param_pattern = rf"\b{re.escape(param)}\b"
        left = re.findall(rf"(?<![\w-])(-?\d+)\s*==\s*{param_pattern}", initial)
        right = re.findall(rf"{param_pattern}\s*==\s*(-?\d+)\b", initial)
        matches = {int(value) for value in (*left, *right)}
        if len(matches) != 1:
            return None
        values.append(matches.pop())
    args = tuple(values)
    return args if args in dict(case.oracle) else None
