"""Run selected formal repair conditions against the paper's six configurations."""

import argparse
from contextlib import ExitStack, contextmanager
import json
import os
from pathlib import Path
import platform
import re
import shutil
import subprocess
import sys
from tempfile import TemporaryDirectory
from zipfile import ZipFile

from download_models import MODEL_DIR, MODELS, download_model, download_pinned
from evaluation import BATCHES, CONFIGS
from repairlab.cases import ROOT, make_cases
from repairlab.dafny import Dafny
from repairlab.experiment import (
    COUNTEREXAMPLE_ONLY, COUNTEREXAMPLE_ONLY_CONTEXT,
    PROTOCOL_VERSION, SYSTEM_PROMPT, TASK_REPAIR_PROMPT, ChatClient, load_audited_suite,
    run_case, run_trials,
)
from repairlab.local_server import local_server
from repairlab.report import write_report


QWEN_ZIP = "llama-b12359-bin-win-vulkan-x64.zip"
QWEN_ZIP_HASH = "e8d18c6e4210cca87e7307c2ea78363ac8d158e4e1397358ec96ab70b53a0d5e"


@contextmanager
def lock_output(out):
    """Only one process may append to this set of trials. Closing releases the OS lock."""
    out.mkdir(parents=True, exist_ok=True)
    with (out / ".runner.lock").open("a+b") as lock:
        try:
            if os.name == "nt":
                import msvcrt
                lock.seek(0)
                msvcrt.locking(lock.fileno(), msvcrt.LK_NBLCK, 1)
            else:
                import fcntl
                fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError as exc:
            raise RuntimeError(f"Cannot acquire the run lock for {out}: {exc}") from exc
        yield


def find_server(build):
    name = "llama-server.exe" if os.name == "nt" else "llama-server"
    folder = MODEL_DIR / f"llama-b{build}"
    override = os.getenv(f"LLAMA_SERVER_B{build}")
    executable = shutil.which(override) if override else shutil.which(str(folder / name))
    if not executable and not override and build == 12359 and os.name == "nt":
        url = f"https://github.com/ggml-org/llama.cpp/releases/download/b12359/{QWEN_ZIP}"
        MODEL_DIR.mkdir(parents=True, exist_ok=True)
        with TemporaryDirectory(dir=MODEL_DIR) as tmp:
            archive = download_pinned(url, Path(tmp) / QWEN_ZIP, QWEN_ZIP_HASH)
            extracted = Path(tmp) / "build"
            with ZipFile(archive) as zipped:
                zipped.extractall(extracted)
            binary, = extracted.rglob(name)
            shutil.copytree(binary.parent, folder, dirs_exist_ok=True)
        executable = str(folder / name)
    if not executable and not override:
        executable = shutil.which(name)
    if not executable:
        raise ValueError(f"Set LLAMA_SERVER_B{build} to the llama.cpp b{build} server executable.")
    version = subprocess.check_output([executable, "--version"], stderr=subprocess.STDOUT, text=True)
    if not re.search(rf"(?:build\s+|version:\s*|b){build}\b", version, re.I):
        raise ValueError(f"Expected llama.cpp b{build} at {executable}; got {version.strip()}")
    return executable


def local_settings(key, folder, model, port):
    archived = json.loads((folder / "local-model.json").read_text(encoding="utf-8"))
    weights = "granite" if key.startswith("granite-") else key
    if "server_arguments" in archived:
        args = list(archived["server_arguments"])
        args[args.index("--port") + 1] = str(port)
        build = int(archived["server_build"].removeprefix("llama-b"))
    else:  # Earlier Qwen archives store individual settings.
        build = int(re.search(r"\bb(\d+)", archived["server"])[1])
        args = ["--alias", model, "--host", "127.0.0.1", "--port", str(port),
                "--ctx-size", str(archived["context_tokens"]), "--parallel", "1",
                "--temp", str(archived["temperature"]), "--seed", str(archived["generation_seed"]),
                "--device", archived["device"], "--gpu-layers", archived["gpu_layers"],
                "--no-cache-prompt", "--cache-ram", "0", "--reasoning", archived["reasoning"]]
    repo, revision, _, digest = MODELS[weights]
    return weights, {"server_build": build, "server_arguments": args, "model_repo": repo,
                     "model_revision": revision, "weights_sha256": digest}


def run_config(key, batch, output_root, port, cases, dafny, suite_hash):
    folder = ROOT / "runs" / CONFIGS[key].run
    archived = json.loads((folder / "protocol.json").read_text(encoding="utf-8"))
    if archived["suite_sha256"] != suite_hash or archived["system_prompt"] != SYSTEM_PROMPT:
        raise ValueError(f"{key}: archived benchmark or diagnostic system prompt differs")
    arms = BATCHES[batch]
    limit = archived["max_completion_tokens"]
    model = archived["model"]
    client = ChatClient(model, limit, local_port=None if key == "deepseek" else port)
    if key == "deepseek" and (client.base_url.removesuffix("/v1") != archived["api_base"].removesuffix("/v1")
                              or client.generation_options != archived["generation_options"]):
        raise ValueError("Configure REPAIR_API_BASE=https://api.deepseek.com and REPAIR_API_KEY for DeepSeek.")
    meta = dict(archived, protocol_version=PROTOCOL_VERSION, arms=arms, python=platform.python_version(),
                dafny=dafny.version, api_base=client.base_url, task_description_in_all_arms=True,
                source_only_system_prompt=TASK_REPAIR_PROMPT, counterexample_only_system_prompt=TASK_REPAIR_PROMPT,
                counterexample_only_context=COUNTEREXAMPLE_ONLY_CONTEXT,
                max_concurrent_trials=1, diagnostic_reference=CONFIGS[key].run)
    if key != "deepseek":
        weights, settings = local_settings(key, folder, model, port)
        meta["local_server"] = settings
    out = output_root / batch / key
    instructions = {arm: archived.get("output_instruction", "") for arm in arms}
    if COUNTEREXAMPLE_ONLY in arms and CONFIGS[key].supplement:
        supplement = ROOT / "runs" / CONFIGS[key].supplement / "protocol.json"
        instructions[COUNTEREXAMPLE_ONLY] = json.loads(supplement.read_text(encoding="utf-8")).get("output_instruction", "")
    meta.pop("output_instruction", None)
    meta["output_instruction_by_arm"] = instructions
    with lock_output(out), ExitStack() as stack:
        # Acquire the model only when the first unfinished trial needs it.
        serving = False

        def trial(case, rep, arm):
            nonlocal serving
            if key != "deepseek" and not serving:
                binary = find_server(settings["server_build"])
                command = [binary, "--model", download_model(weights), *settings["server_arguments"]]
                log = stack.enter_context((out / "server.log").open("ab"))
                stack.enter_context(local_server(command, port, model, log))
                serving = True
            return run_case(dafny, case, arm, client, meta["attempts"], rep, instructions[arm])

        def progress(done, total):
            filled = 30 * done // total
            print(f"\r{key:12} [{'#' * filled}{'-' * (30-filled)}] {done}/{total}",
                  end="\n" if done == total or not sys.stdout.isatty() else "", flush=True)

        records = run_trials(out, cases, meta, trial, progress=progress)
        write_report(out, records, meta)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("batch", choices=BATCHES)
    parser.add_argument("--models", nargs="+", choices=CONFIGS, default=list(CONFIGS))
    parser.add_argument("--output-root", type=Path, default=ROOT / "runs/formal-shared-task-v9")
    parser.add_argument("--port", type=int, default=18124)
    parser.add_argument("--dry-run", action="store_true", help="show the formal trial plan and exit")
    args = parser.parse_args()
    cases = make_cases("formal")
    models = list(dict.fromkeys(args.models))
    arms = BATCHES[args.batch]
    print(f"Formal: {len(cases)} cases x {len(arms)} conditions x {len(models)} configurations "
          f"= {len(cases)*len(arms)*len(models)} trials\nConditions: {', '.join(arms)}\n"
          f"Configurations: {', '.join(models)}\nOutput: {args.output_root / args.batch}", flush=True)
    if args.dry_run:
        return
    dafny = Dafny()
    audit = load_audited_suite(ROOT / "results/formal-audit.json", cases, dafny)
    for i, key in enumerate(models, 1):
        print(f"\n[{i}/{len(models)}] {CONFIGS[key].label}", flush=True)
        run_config(key, args.batch, args.output_root, args.port, cases, dafny, audit["suite_sha256"])


if __name__ == "__main__":
    try:
        main()
    except (OSError, ValueError, RuntimeError, subprocess.CalledProcessError) as exc:
        sys.exit(f"\nFormal rerun stopped: {exc}")
