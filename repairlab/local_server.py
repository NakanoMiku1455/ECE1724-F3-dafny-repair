"""Start a local llama.cpp server and release it when the run finishes."""

from contextlib import contextmanager
import json
import socket
import subprocess
import time
from urllib.error import URLError
from urllib.request import urlopen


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


@contextmanager
def local_server(command, port, alias, log=None):
    with socket.socket() as probe:
        probe.bind(("127.0.0.1", port))
    server = subprocess.Popen(command, stdout=log, stderr=log)
    try:
        wait_until_ready(server, f"http://127.0.0.1:{port}", alias)
        yield server
    finally:
        if server.poll() is None:
            server.terminate()
            try:
                server.wait(timeout=10)
            except subprocess.TimeoutExpired:
                server.kill()
                server.wait()
