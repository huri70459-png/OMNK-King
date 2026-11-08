import json
import os
import sys
import tempfile
from pathlib import Path

from .crypto import RunnerKeyStore
from .hashutil import canonical_json, sha256_bytes, worktree_digest
from .model import Assertion, Contract, Observation, Receipt, Target
from .runner import run_probe
from .verifier import verify_receipt


def signed_browser_receipt(browser_result, key_store: RunnerKeyStore, root: Path, pid: int) -> tuple[Receipt, Contract]:
    from urllib.parse import urlsplit

    origin = f"{urlsplit(browser_result.url).scheme}://{urlsplit(browser_result.url).netloc}"
    port = int(urlsplit(origin).port or 80)
    contract = Contract(("browser", origin), str(root.resolve()), ("tier1/runtime_evidence/browser.py",),
                        ({"id": "notebook-heading", "op": "equals", "expected": "Notebook"},
                         {"id": "live-health", "op": "equals", "expected": "ok"}),
                        sha256_bytes(key_store.public_key_bytes()))
    target = Target(("browser", origin), str(root.resolve()), pid, port, origin)
    assertions = (Assertion("notebook-heading", "equals", "Notebook", browser_result.title, browser_result.title == "Notebook"),
                  Assertion("live-health", "equals", "ok", browser_result.health_status, browser_result.health_status == "ok"))
    unsigned = Receipt("omnk-local", "browser-start", "browser-finish", sha256_bytes(canonical_json(contract.to_dict())),
                      worktree_digest(root, contract.files), target,
                      (Observation("browser", browser_result.url, {"title": browser_result.title, "health_status": browser_result.health_status}),), assertions, "")
    return Receipt(**{**unsigned.__dict__, "signature": key_store.sign(canonical_json(unsigned.unsigned_dict()))}), contract


def _fixture(root: Path) -> Path:
    path = root / "phase2_fixture.py"
    path.write_text("""import http.server, socketserver\nclass H(http.server.SimpleHTTPRequestHandler):\n    def log_message(self, *args): pass\nwith socketserver.TCPServer(('127.0.0.1', 0), H) as s:\n    print(f'PORT={s.server_address[1]}', flush=True)\n    s.serve_forever()\n""", encoding="utf-8")
    return path


def run_acceptance() -> bool:
    with tempfile.TemporaryDirectory(prefix="omnk-phase2-") as raw:
        root = Path(raw)
        fixture = _fixture(root)
        keys = RunnerKeyStore(root / "runner-key")
        contract = Contract((sys.executable, str(fixture)), str(root), (fixture.name,), ({"id": "page-up", "op": "status", "expected": 200},), sha256_bytes(keys.public_key_bytes()))
        receipt_path = root / "receipt.json"
        receipt = run_probe(contract, keys, receipt_path)
        current = verify_receipt(receipt, contract, receipt.target, worktree_digest(root, contract.files), keys.public_key_bytes())
        if current.status != "VERIFIED":
            return False
        if verify_receipt(None, contract, None, "anything", keys.public_key_bytes()).status != "NOT_OBSERVED":
            return False
        forged = Receipt(**{**receipt.__dict__, "assertions": (Assertion("page-up", "status", 200, 200, False),)})
        if verify_receipt(forged, contract, receipt.target, worktree_digest(root, contract.files), keys.public_key_bytes()).status != "REJECTED":
            return False
        wrong = Target(receipt.target.argv, receipt.target.cwd, receipt.target.pid, receipt.target.port + 1, receipt.target.origin)
        if verify_receipt(receipt, contract, wrong, worktree_digest(root, contract.files), keys.public_key_bytes()).status != "REJECTED":
            return False
        fixture.write_text(fixture.read_text(encoding="utf-8") + "# changed\n", encoding="utf-8")
        if verify_receipt(receipt, contract, receipt.target, worktree_digest(root, contract.files), keys.public_key_bytes()).status != "REJECTED":
            return False
    return True


def main() -> int:
    origin = os.environ.get("PHASE2_BROWSER_ORIGIN")
    pid_text = os.environ.get("PHASE2_BROWSER_PID")
    if origin and pid_text:
        from .browser import observe_notebook
        root = Path.cwd().resolve()
        keys = RunnerKeyStore(root / ".phase2-runner-key")
        observed = observe_notebook(origin, os.environ.get("PHASE2_BROWSER_EXECUTABLE"))
        if observed.observed:
            receipt, contract = signed_browser_receipt(observed, keys, root, int(pid_text))
            result = verify_receipt(receipt, contract, receipt.target, receipt.worktree_sha256, keys.public_key_bytes())
            if result.status == "VERIFIED":
                output = Path(os.environ.get("PHASE2_RECEIPT", root / "phase2-receipt.json"))
                output.write_text(json.dumps(receipt.to_dict(), sort_keys=True), encoding="utf-8")
                print("phase2 proof: VERIFIED (signed notebook browser observation)")
                return 0
    print("phase2 proof: NOT_OBSERVED (real app/browser target unavailable)")
    return 2


if __name__ == "__main__":
    raise SystemExit(main())
