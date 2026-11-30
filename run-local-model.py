"""Serve a pinned GGUF with llama.cpp, optionally running RepairLab against it."""

import argparse
import json
import os
from pathlib import Path
import shutil
import signal
import socket
import subprocess
import sys
import time
from urllib.error import URLError
from urllib.request import urlopen

from download_models import MODELS, download_model
from repairlab.experiment import ARMS, PROTOCOL_VERSION, json_file


ROOT = Path(__file__).resolve().parent


def wait_until_ready(server, base, model):
    deadline = time.monotonic() + 300
    while time.monotonic() < deadline:
        if server.poll() is not None:
            raise RuntimeError(f"llama-server exited during startup (status {server.returncode}).")
        try:
            with urlopen(base + "/health", timeout=2) as response:
                ready = json.load(response).get("status") == "ok"
        except (URLError, TimeoutError, ConnectionError):
            ready = False
        if ready:
            with urlopen(base + "/v1/models", timeout=5) as response:
                models = json.load(response)["data"]
            if not any(entry["id"] == model for entry in models):
                raise RuntimeError(f"{base} did not advertise {model}.")
            return
        time.sleep(1)
    raise RuntimeError(f"llama-server did not become ready at {base} within five minutes.")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("model", choices=MODELS)
    parser.add_argument("--suites", nargs="+", choices=("pilot", "formal"),
                        help="Run these suites in order, then stop the server. Omit to serve only.")
    parser.add_argument("--server", default=os.getenv("LLAMA_SERVER", "llama-server"),
                        help="llama-server executable (default: LLAMA_SERVER or PATH).")
    parser.add_argument("--port", type=int, default=18124)
    parser.add_argument("--output-root", type=Path, default=ROOT / "runs")
    args = parser.parse_args()
    executable = shutil.which(args.server)
    if not executable:
        parser.error(f"Cannot find {args.server!r}. Install llama.cpp or set LLAMA_SERVER.")
    if not 1 <= args.port <= 65535:
        parser.error("--port must be between 1 and 65535.")
    with socket.socket() as probe:
        probe.bind(("127.0.0.1", args.port))

    weights = download_model(args.model)
    alias = weights.stem
    outputs = {}
    for suite in args.suites or ():
        out = args.output_root.resolve() / f"{suite}-{alias}-v{PROTOCOL_VERSION}"
        protocol = out / "protocol.json"
        if protocol.exists() and json.loads(protocol.read_text(encoding="utf-8")).get("arms") != list(ARMS):
            parser.error(f"{out} has a different set of conditions. Choose a fresh --output-root.")
        outputs[suite] = out

    base = f"http://127.0.0.1:{args.port}"
    sampling = ["--temp", "1.0", "--top-p", "0.95", "--top-k", "64"] if args.model == "gemma" else ["--temp", "0"]
    command = [executable, "--model", weights, "--alias", alias,
               "--host", "127.0.0.1", "--port", str(args.port),
               "--ctx-size", "8192", "--parallel", "1", *sampling,
               "--seed", "1724", "--no-cache-prompt", "--cache-ram", "0",
               "--reasoning-effort", "minimal", "--reasoning", "off", "--reasoning-budget", "0"]
    for out in outputs.values():
        settings = {"model_repo": MODELS[args.model][0], "model_revision": MODELS[args.model][1],
                    "server_arguments": command[3:], "server_build": Path(executable).parent.name}
        path = out / "local-model.json"
        if path.exists():
            if json.loads(path.read_text(encoding="utf-8")) != settings:
                parser.error(f"{out} already contains different server settings.")
        elif (out / "runs.jsonl").exists():
            parser.error(f"{out} contains trials with unknown server settings.")
        else:
            json_file(path, settings)
    server = subprocess.Popen(command)
    try:
        wait_until_ready(server, base, alias)
        print(f"{alias} ready at {base}/v1", flush=True)
        if not outputs:
            return server.wait()
        env = dict(os.environ, REPAIR_API_BASE=base + "/v1")
        env.pop("REPAIR_API_KEY", None)
        for suite, out in outputs.items():
            print(f"Running {suite} with {alias} in {out}", flush=True)
            subprocess.run([sys.executable, "-m", "repairlab", "run", "--suite", suite,
                            "--audit", f"results/{suite}-audit.json", "--out", str(out),
                            "--model", alias], cwd=ROOT, env=env, check=True)
        return 0
    finally:
        if server.poll() is None:
            server.terminate()
            try:
                server.wait(timeout=10)
            except subprocess.TimeoutExpired:
                server.kill()
                server.wait()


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
