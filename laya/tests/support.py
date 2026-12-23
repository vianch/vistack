"""Stand-in backends, a loopback model server that counts requests, and an isolated project,
home, and cache for the CLI."""

from __future__ import annotations

from contextlib import contextmanager
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import os
from pathlib import Path
import signal
import subprocess
import sys
import tempfile
import threading
import unittest

from laya.engine import DecisionEngine


SCRIPT = Path(__file__).resolve().parents[2] / "scripts" / "vistack-decision.py"
SPLIT_FORK = {"task": {"request": "Update the order summary panel"}}
MECHANICAL = {"answers": {"tier": {"type": "choice", "choice": "mechanical", "confidence": 0.95}}}
SWITCH = ".claude/vistack/decisions.json"
HISTORY = ".claude/vistack/decision-history.jsonl"
GENEROUS_SECONDS = 5


@contextmanager
def finishes():
    def stop(_signum, _frame):
        raise AssertionError(f"it ran over {GENEROUS_SECONDS} s")

    previous = signal.signal(signal.SIGALRM, stop)
    signal.setitimer(signal.ITIMER_REAL, GENEROUS_SECONDS)
    try:
        yield
    finally:
        signal.setitimer(signal.ITIMER_REAL, 0)
        signal.signal(signal.SIGALRM, previous)


class Answering:
    def __init__(self, answers, max_state_chars=None):
        self.answers = answers
        self.calls = 0
        self.states = []
        self.questions = None
        if max_state_chars:
            self.max_state_chars = max_state_chars

    def predict(self, state, questions):
        self.calls += 1
        self.states.append(state)
        self.questions = questions
        return {"answers": self.answers}


def engine_with(*tiers, **options):
    """An engine whose ladder is ``tiers``: the first is ``ollama:clef-flash``, the rest ``tier-1``, …"""

    engine = DecisionEngine(backend="ollama", ollama_model="clef-flash", **options)
    engine._backend, engine._fallbacks = tiers[0], [(f"tier-{index}", tier) for index, tier in enumerate(tiers[1:], 1)]
    return engine


class StubServer:
    """Answers every System One call with ``reply`` after ``delay_s``, on loopback only."""

    def __init__(self, reply=MECHANICAL, *, delay_s=0.0, status=200):
        self.requests: list[str] = []
        self.bodies: list[str] = []
        self.stopping = threading.Event()
        stub = self

        class Handler(BaseHTTPRequestHandler):
            def _send(self, value, code=200):
                body = value if isinstance(value, bytes) else json.dumps(value).encode()
                try:
                    self.send_response(code)
                    self.send_header("content-length", str(len(body)))
                    self.end_headers()
                    self.wfile.write(body)
                except OSError:
                    pass

            def do_GET(self):
                stub.requests.append(f"GET {self.path}")
                self._send({"version": "0.35.1", "models": [{"name": "clef-flash:latest"}]})

            def do_POST(self):
                stub.requests.append(f"POST {self.path}")
                stub.bodies.append(self.rfile.read(int(self.headers["content-length"])).decode())
                stub.stopping.wait(delay_s)
                self._send(reply, status)

            def log_message(self, *_):
                pass

        self.server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.server.daemon_threads = True
        self.url = f"http://127.0.0.1:{self.server.server_port}"
        self.thread = threading.Thread(target=self.server.serve_forever, kwargs={"poll_interval": 0.02}, daemon=True)
        self.thread.start()

    def close(self):
        self.stopping.set()
        self.server.shutdown()
        self.server.server_close()
        self.thread.join()


class ProjectCase(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.root = Path(directory.name)
        self.project = self.root / "project"
        self.cache = self.root / "cache"
        self.outside = self.root / "outside"
        for path in (self.project, self.cache, self.outside, self.root / "home"):
            path.mkdir()
        self.env = {
            "PATH": os.environ.get("PATH", ""),
            "HOME": str(self.root / "home"),
            "VISTACK_HOST": "claude",
            "VISTACK_LAYA_CACHE_DIR": str(self.cache),
            "OLLAMA_HOST": "http://127.0.0.1:1",
            "TYPESAFE_BASE_URL": "http://127.0.0.1:1",
        }

    def stub(self, *args, **options):
        server = StubServer(*args, **options)
        self.addCleanup(server.close)
        return server

    def switch(self, value, path=SWITCH):
        target = self.project / path
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(value if isinstance(value, str) else json.dumps(value))
        return target

    def run_cli(self, *argv, stdin="", env=None, cwd=None):
        return subprocess.run(
            [sys.executable, str(SCRIPT), *argv],
            input=stdin,
            capture_output=True,
            text=True,
            timeout=60,
            cwd=cwd or self.project,
            env={**self.env, **(env or {})},
        )

    def cli_json(self, *argv, **options):
        result = self.run_cli(*argv, **options)
        self.assertEqual(result.returncode, 0, result.stderr[-2000:])
        return json.loads(result.stdout)

    def fork(self, *argv, decision_type="tier-selection", context=SPLIT_FORK, **options):
        return self.cli_json("decision", decision_type, *argv, stdin=json.dumps(context), **options)

    def status(self, *argv, **options):
        return self.cli_json("decisions", "status", *argv, **options)
