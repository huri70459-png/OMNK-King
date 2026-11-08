import subprocess
import sys
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

from tier1.runtime_evidence.browser import observe_notebook
from tier1.runtime_evidence.crypto import RunnerKeyStore
from tier1.runtime_evidence.proof import signed_browser_receipt
from tier1.runtime_evidence.verifier import verify_receipt


def test_phase2_proof_fails_closed_without_real_app_and_browser_target():
    result = subprocess.run([sys.executable, "-m", "tier1.runtime_evidence.proof"], capture_output=True, text=True, timeout=20)
    assert result.returncode == 2
    assert "NOT_OBSERVED" in result.stdout


def test_browser_observer_requires_visible_notebook_and_live_health(tmp_path: Path):
    class Handler(BaseHTTPRequestHandler):
        def do_GET(self):
            if self.path == "/health":
                body = b'{"status":"ok"}'
                self.send_response(200)
                self.send_header("Content-Type", "application/json")
            else:
                body = b"<h1>Notebook</h1><p>Enforcement is unverified.</p>"
                self.send_response(200)
                self.send_header("Content-Type", "text/html")
            self.end_headers()
            self.wfile.write(body)

        def log_message(self, *args):
            pass

    server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        result = observe_notebook(f"http://127.0.0.1:{server.server_address[1]}", None)
        assert result.observed is True
        assert result.title == "Notebook"
        assert result.health_status == "ok"
    finally:
        server.shutdown()


def test_browser_observation_is_signed_and_verifiable(tmp_path: Path):
    (tmp_path / "tier1/runtime_evidence").mkdir(parents=True)
    (tmp_path / "tier1/runtime_evidence/browser.py").write_text("browser", encoding="utf-8")
    keys = RunnerKeyStore(tmp_path / "runner-key")
    result = type("Result", (), {"observed": True, "title": "Notebook", "health_status": "ok", "url": "http://127.0.0.1:8001/#notebook"})()
    receipt, contract = signed_browser_receipt(result, keys, tmp_path, 1234)
    assert verify_receipt(receipt, contract, receipt.target, receipt.worktree_sha256, keys.public_key_bytes()).status == "VERIFIED"
