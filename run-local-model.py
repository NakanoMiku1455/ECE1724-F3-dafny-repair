"""Serve a pinned GGUF with llama.cpp, optionally running RepairLab against it."""

import argparse
import json
import os
from pathlib import Path
import shutil
import signal
import subprocess
import sys

from repairlab.local_server import local_server
from download_models import MODELS, download_model
from repairlab.experiment import ARMS, COUNTEREXAMPLE_ONLY, PROTOCOL_VERSION, json_file


ROOT = Path(__file__).resolve().parent


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("model", choices=MODELS)
    study = parser.add_mutually_exclusive_group()
    study.add_argument("--suites", nargs="+", choices=("pilot", "formal"),
                        help="Run these suites in order, then stop the server. Omit to serve only.")
    study.add_argument("--ablation", action="store_true",
                       help="Run the 20-case individual diagnostic cue study with Gemma.")
    parser.add_argument("--counterexample-only", action="store_true",
                        help="Run only the Dafny counterexample-only condition in the selected suites.")
    parser.add_argument("--greedy", action="store_true",
                        help="Use temperature 0 and the server defaults for top-p and top-k.")
    parser.add_argument("--server", default=os.getenv("LLAMA_SERVER"),
                        help="llama-server executable (default: LLAMA_SERVER, PATH, or the local b12849 build).")
    parser.add_argument("--port", type=int, default=18124)
    parser.add_argument("--output-root", type=Path, default=ROOT / "runs")
    args = parser.parse_args()
    if args.counterexample_only and not args.suites:
        parser.error("--counterexample-only requires --suites.")
    if args.ablation and args.model != "gemma":
        parser.error("--ablation requires the pinned gemma model.")
    executable = shutil.which(args.server or "llama-server")
    if not executable and not args.server and os.name == "nt":
        executable = shutil.which(str(ROOT / ".tools/local-model/llama-b12849/llama-server.exe"))
    if not executable:
        parser.error(f"Cannot find {args.server or 'llama-server'!r}. Install llama.cpp or set LLAMA_SERVER.")
    if not 1 <= args.port <= 65535:
        parser.error("--port must be between 1 and 65535.")

    weights = download_model(args.model)
    is_qwen = args.model.startswith("qwen")
    alias = weights.stem.lower() if is_qwen else weights.stem
    outputs = {}
    arms = [COUNTEREXAMPLE_ONLY] if args.counterexample_only else list(ARMS)
    suffix = "-counterexample-only" if args.counterexample_only else ""
    for suite in args.suites or ():
        out = args.output_root.resolve() / f"{suite}-{alias}{suffix}-v{PROTOCOL_VERSION}"
        protocol = out / "protocol.json"
        if protocol.exists() and json.loads(protocol.read_text(encoding="utf-8")).get("arms") != arms:
            parser.error(f"{out} has a different set of conditions. Choose a fresh --output-root.")
        outputs[suite] = out

    base = f"http://127.0.0.1:{args.port}"
    sampling = ["--temp", "0"]
    if args.model == "gemma" and not args.greedy:
        sampling = ["--temp", "1.0", "--top-p", "0.95", "--top-k", "64"]
    reasoning = ["--reasoning-effort", "minimal", "--reasoning", "off", "--reasoning-budget", "0"]
    if args.ablation:
        from ablations.study import THINKING_BUDGET, run
        from repairlab.experiment import ChatClient, MAX_OUTPUT_TOKENS

        reasoning = ["--reasoning", "on", "--reasoning-budget", str(THINKING_BUDGET)]
    command = [executable, "--model", weights, "--alias", alias,
               "--host", "127.0.0.1", "--port", str(args.port),
               "--ctx-size", "4096" if is_qwen else "8192", "--parallel", "1", *sampling,
               "--seed", "1724", "--no-cache-prompt", "--cache-ram", "0", *reasoning]
    if is_qwen:
        command.extend(["--gpu-layers", "all"])
    settings = {"model_repo": MODELS[args.model][0], "model_revision": MODELS[args.model][1],
                "server_arguments": command[3:], "server_build": Path(executable).parent.name}
    for out in outputs.values():
        path = out / "local-model.json"
        if path.exists():
            if json.loads(path.read_text(encoding="utf-8")) != settings:
                parser.error(f"{out} already contains different server settings.")
        elif (out / "runs.jsonl").exists():
            parser.error(f"{out} contains trials with unknown server settings.")
        else:
            json_file(path, settings)
    with local_server(command, args.port, alias) as server:
        print(f"{alias} ready at {base}/v1", flush=True)
        if args.ablation:
            out = args.output_root.resolve() / f"ablation-{alias}-ltc-v1"
            run(out, ChatClient(alias, MAX_OUTPUT_TOKENS, local_port=args.port), settings)
            return 0
        if not outputs:
            return server.wait()
        env = dict(os.environ, REPAIR_API_BASE=base + "/v1")
        env.pop("REPAIR_API_KEY", None)
        for suite, out in outputs.items():
            print(f"Running {suite} with {alias} in {out}", flush=True)
            subprocess.run([sys.executable, "-m", "repairlab", "run", "--suite", suite,
                            "--audit", f"results/{suite}-audit.json", "--out", str(out),
                            "--model", alias, *(["--counterexample-only"] if args.counterexample_only else [])],
                           cwd=ROOT, env=env, check=True)
        return 0


if __name__ == "__main__":
    def stop(signum, frame):
        raise SystemExit(128 + signum)

    signal.signal(signal.SIGTERM, stop)
    try:
        sys.exit(main())
    except KeyboardInterrupt:
        sys.exit(130)
    except subprocess.CalledProcessError as exc:
        sys.exit(exc.returncode)
    except (OSError, RuntimeError, ValueError) as exc:
        sys.exit(f"Error: {exc}")
