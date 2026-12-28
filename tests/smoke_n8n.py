"""Optional isolated n8n HTTP smoke test. Requires a global n8n installation."""

import json
import os
import secrets
import shutil
import socket
import subprocess
import tempfile
import time
import urllib.error
import urllib.request
from pathlib import Path

from core.build_intake import build_workflow
from core.config import load_config

ROOT = Path(__file__).resolve().parents[1]


def request(url, payload, key=None, content_type="application/json"):
    headers = {"Content-Type": content_type}
    if key:
        headers["X-Intake-Key"] = key
    data = payload if isinstance(payload, bytes) else json.dumps(payload).encode()
    req = urllib.request.Request(url, data=data, headers=headers)
    try:
        with urllib.request.urlopen(req, timeout=10) as response:
            return response.status, json.load(response)
    except urllib.error.HTTPError as error:
        raw = error.read().decode("utf-8", errors="replace")
        try:
            body = json.loads(raw)
        except json.JSONDecodeError:
            body = raw[:500]
        return error.code, body


def main():
    npm = shutil.which("npm")
    if not npm:
        raise SystemExit("Install Node.js and n8n first.")
    global_root = subprocess.check_output([npm, "root", "-g"], text=True).strip()
    cli = Path(global_root) / "n8n" / "bin" / "n8n"
    if not cli.is_file():
        raise SystemExit("Global n8n installation not found.")
    with tempfile.TemporaryDirectory(prefix="lead-intake-smoke-") as temp:
        folder = Path(temp)
        with socket.socket() as sock:
            sock.bind(("127.0.0.1", 0))
            port = sock.getsockname()[1]
        # Do not inherit database or credential settings from a real n8n instance.
        system_keys = ("PATH", "SystemRoot", "WINDIR", "TEMP", "TMP", "HOME",
                       "USERPROFILE", "APPDATA", "LOCALAPPDATA", "COMSPEC", "PATHEXT")
        env = {
            **{key: os.environ[key] for key in system_keys if key in os.environ},
            "DB_TYPE": "sqlite", "N8N_USER_FOLDER": str(folder), "N8N_PORT": str(port),
            "N8N_LISTEN_ADDRESS": "127.0.0.1", "N8N_HOST": "127.0.0.1",
            "N8N_DIAGNOSTICS_ENABLED": "false", "N8N_VERSION_NOTIFICATIONS_ENABLED": "false",
            "N8N_TEMPLATES_ENABLED": "false", "N8N_SECURE_COOKIE": "false",
        }
        key = secrets.token_urlsafe(32)
        credentials = [{"id": "intakeSmokeKey", "name": "Smoke key", "type": "httpHeaderAuth",
                        "data": {"name": "X-Intake-Key", "value": key}}]
        workflow = build_workflow(load_config(ROOT / "config.yaml", folder / ".env"), "smoke-intake")
        workflow["id"] = "intakeSmokeFlow"
        workflow["nodes"][0]["credentials"] = {
            "httpHeaderAuth": {"id": "intakeSmokeKey", "name": "Smoke key"}
        }
        for name, data in (("credentials.json", credentials), ("workflow.json", workflow)):
            (folder / name).write_text(json.dumps(data), encoding="utf-8")
        for args in (
            ["import:credentials", f"--input={folder / 'credentials.json'}"],
            ["import:workflow", f"--input={folder / 'workflow.json'}"],
            ["publish:workflow", "--id=intakeSmokeFlow"],
        ):
            result = subprocess.run(["node", str(cli), *args], env=env, check=True, capture_output=True, text=True)
            print(result.stdout.strip().splitlines()[-1:] or args[:1])
        log = (folder / "server.log").open("w+", encoding="utf-8")
        server = subprocess.Popen(["node", str(cli), "start"], env=env, stdout=log, stderr=subprocess.STDOUT)
        try:
            for _ in range(120):
                if server.poll() is not None:
                    raise RuntimeError("n8n exited before becoming ready")
                try:
                    with urllib.request.urlopen(f"http://127.0.0.1:{port}/healthz", timeout=1):
                        break
                except OSError:
                    time.sleep(1)
            else:
                raise RuntimeError("n8n startup timed out")
            url = f"http://127.0.0.1:{port}/webhook/smoke-intake"
            valid = {"full_name": " Test Person ", "email": "TEST@example.com", "message": "Hello"}
            # /healthz can be ready before published webhooks are registered.
            for _ in range(60):
                status, body = request(url, valid)
                if status != 404:
                    break
                time.sleep(1)
            status, body = request(url, valid)
            assert status in (401, 403), ("Unauthenticated request should be rejected", status, body)
            assert request(url, valid, "incorrect-key")[0] in (401, 403)
            status, body = request(url, valid, key)
            assert status == 200 and body["status"] == "validated", (status, body)
            status, body = request(url, {"email": "invalid"}, key)
            assert status == 422 and body["code"] == "validation_failed", (status, body)
            status, body = request(url, b"full_name=Test&email=test%40example.com&message=Hello",
                                   key, "application/x-www-form-urlencoded")
            assert status == 200, (status, body)
            boundary = "smokeBoundary123"
            parts = [
                f'--{boundary}\r\nContent-Disposition: form-data; name="{name}"\r\n\r\n{value}\r\n'
                for name, value in valid.items()
            ]
            data = ("".join(parts) + f"--{boundary}--\r\n").encode()
            status, body = request(url, data, key, f"multipart/form-data; boundary={boundary}")
            assert status == 200, (status, body)
            print("n8n HTTP smoke test passed (authentication, validation and three content types).")
        except Exception:
            log.flush()
            log.seek(0)
            print(log.read()[-5000:])
            raise
        finally:
            server.terminate()
            try:
                server.wait(timeout=15)
            except subprocess.TimeoutExpired:
                server.kill()
                server.wait()
            log.close()


if __name__ == "__main__":
    main()
