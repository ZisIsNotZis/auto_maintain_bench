"""Actual process/HTTP repair probe, not an LLM or Docker-isolation test.

Run on Linux inside a container for Linux evidence. Local execution is restricted
 to a temporary directory and loopback; no host service or configuration changes.
"""
from __future__ import annotations

import argparse
from http.server import BaseHTTPRequestHandler, HTTPServer
import json
from pathlib import Path
import shutil
import queue
import threading
import subprocess
import sys
import tempfile
import time
from urllib.error import HTTPError
from urllib.request import build_opener, ProxyHandler


def serve(config: Path) -> None:
    print("startup: entered service", file=sys.stderr, flush=True)
    mode = json.loads(config.read_text(encoding="utf-8"))["health_mode"]

    class Handler(BaseHTTPRequestHandler):
        def do_GET(self):
            self.send_response(200 if self.path == "/health" and mode == "ready" else 503)
            self.end_headers()
            self.wfile.write(b"ready\n" if mode == "ready" else b"degraded\n")

        def log_message(self, *args):
            pass

    print("startup: configuration loaded", file=sys.stderr, flush=True)
    with HTTPServer(("127.0.0.1", 0), Handler) as server:
        print("startup: loopback socket bound", file=sys.stderr, flush=True)
        # Send readiness over an inherited pipe, not a shared Windows temp file.
        print(json.dumps({"port": server.server_port}), flush=True)
        server.serve_forever()


def stop(process: subprocess.Popen) -> None:
    if process.poll() is None:
        process.terminate()
        try:
            process.wait(timeout=5)
        except subprocess.TimeoutExpired:
            process.kill()
            process.wait(timeout=5)


def observe(config: Path) -> dict:
    started_at = time.monotonic()
    process = subprocess.Popen(
        [sys.executable, str(Path(__file__).resolve()), "--serve", str(config)],
        stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True,
    )
    readiness = queue.Queue(maxsize=1)
    reader = threading.Thread(target=lambda: readiness.put(process.stdout.readline()), daemon=True)
    reader.start()
    try:
        try:
            line = readiness.get(timeout=10)
        except queue.Empty:
            stop(process)
            diagnostics = process.stderr.read()
            raise TimeoutError(
                f"service readiness timed out after {time.monotonic() - started_at:.2f}s; "
                f"pid={process.pid}, returncode={process.returncode}, "
                f"executable={sys.executable!r}, stderr={diagnostics!r}"
            ) from None
        if not line:
            stop(process)
            raise RuntimeError(f"service exited before readiness: {process.stderr.read()}")
        port = int(json.loads(line)["port"])
        # Ignore workstation HTTP proxies: this probe must stay on loopback.
        opener = build_opener(ProxyHandler({}))
        try:
            response = opener.open(f"http://127.0.0.1:{port}/health", timeout=3)
        except HTTPError as error:
            response = error
        with response:
            observation = {"status": response.code, "body": response.read().decode("ascii")}
        observation["process_alive_during_request"] = process.poll() is None
        observation["startup_seconds"] = round(time.monotonic() - started_at, 3)
        return observation
    finally:
        stop(process)
        reader.join(timeout=1)
        process.stdout.close()
        process.stderr.close()


def probe() -> dict:
    with tempfile.TemporaryDirectory(prefix="maintenance-live-service-") as directory:
        root = Path(directory)
        config = root / "service.json"
        config.write_text('{"health_mode": "degraded"}\n', encoding="utf-8")
        broken = observe(config)
        backup = root / "service.json.maint-backup"
        shutil.copy2(config, backup)
        config.write_text('{"health_mode": "ready"}\n', encoding="utf-8")
        repaired = observe(config)
        restarted = observe(config)
        preserved = json.loads(backup.read_text(encoding="utf-8"))["health_mode"] == "degraded"
        ok = (broken["status"] == 503 and repaired["status"] == restarted["status"] == 200
              and repaired["body"] == restarted["body"] == "ready\n" and preserved
              and all(x["process_alive_during_request"] for x in (broken, repaired, restarted)))
        return {
            "probe": "live-http-config-v1", "platform": sys.platform,
            "python": sys.version.split()[0], "scripted_not_model": True,
            "docker_isolation_tested": False, "broken": broken, "repaired": repaired,
            "restart_durability": restarted, "backup_preserved": preserved, "passed": ok,
        }


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--serve", metavar="CONFIG")
    args = parser.parse_args()
    if args.serve:
        serve(Path(args.serve))
    else:
        result = probe()
        print(json.dumps(result, indent=2))
        sys.exit(0 if result["passed"] else 1)
