"""End-to-end HTTP smoke test; uses a temporary DB and no paid AI provider."""
import json
import io
import zipfile
import os
import socket
import subprocess
import sys
import tempfile
import time
import unittest
import urllib.error
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


class AppSmokeTest(unittest.TestCase):
    def test_auth_agent_upload_queue_audio_and_reports(self):
        with tempfile.TemporaryDirectory(prefix="ys_speech_smoke_") as tmp:
            with socket.socket() as sock:
                sock.bind(("127.0.0.1", 0))
                port = sock.getsockname()[1]
            env = os.environ.copy()
            env.update({
                "YS_DATA_DIR": tmp,
                "YS_ADMIN_USERNAME": "smoke-admin",
                "YS_ADMIN_PASSWORD": "smoke-test-password",
                "YS_SESSION_SECRET": "smoke-test-secret-that-is-long-enough-123456",
                "YS_INGEST_API_KEY": "smoke-ingest-key",
            })
            env.pop("YS_ASSEMBLYAI_API_KEY", None)
            proc = subprocess.Popen(
                [sys.executable, "-m", "uvicorn", "app.main:app", "--host", "127.0.0.1", "--port", str(port)],
                cwd=ROOT, env=env, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
            )
            base = f"http://127.0.0.1:{port}"
            try:
                for _ in range(80):
                    try:
                        urllib.request.urlopen(base + "/api/health", timeout=1).close()
                        break
                    except Exception:
                        if proc.poll() is not None:
                            self.fail("Uvicorn stopped during startup")
                        time.sleep(.25)
                else:
                    self.fail("Uvicorn did not become ready")

                def request(path, method="GET", data=None, headers=None):
                    req = urllib.request.Request(base + path, data=data, headers=headers or {}, method=method)
                    with urllib.request.urlopen(req, timeout=8) as response:
                        return response.status, response.read()

                _, raw = request("/api/auth/login", "POST", json.dumps({
                    "username": "smoke-admin", "password": "smoke-test-password"
                }).encode(), {"Content-Type": "application/json"})
                token = json.loads(raw)["token"]
                auth = {"Authorization": "Bearer " + token}
                _, raw = request("/api/users", "POST", json.dumps({
                    "username": "smoke-reviewer", "password": "reviewer-password-123", "role": "reviewer"
                }).encode(), {**auth, "Content-Type": "application/json"})
                reviewer_id = json.loads(raw)["id"]
                _, raw = request("/api/auth/login", "POST", json.dumps({
                    "username": "smoke-reviewer", "password": "reviewer-password-123"
                }).encode(), {"Content-Type": "application/json"})
                reviewer_auth = {"Authorization": "Bearer " + json.loads(raw)["token"]}
                with self.assertRaises(urllib.error.HTTPError) as denied:
                    request("/api/agents", "POST", json.dumps({"agent_code": "NO", "name": "Not Allowed"}).encode(),
                            {**reviewer_auth, "Content-Type": "application/json"})
                self.assertEqual(denied.exception.code, 403)
                denied.exception.close()
                _, raw = request("/api/forbidden-phrases", "POST", json.dumps({"phrase":"garantiert gratis", "category":"misleading", "severity":"high"}).encode(),
                                 {**auth, "Content-Type":"application/json"})
                phrase_id = json.loads(raw)["id"]
                request(f"/api/forbidden-phrases/{phrase_id}", "PATCH", json.dumps({"active":False}).encode(),
                        {**auth, "Content-Type":"application/json"})
                _, raw = request("/api/settings/data", headers=auth)
                self.assertFalse(json.loads(raw)["auto_delete"])
                request("/api/settings/data", "POST", json.dumps({"retention_days":30}).encode(),
                        {**auth, "Content-Type":"application/json"})
                _, raw = request("/api/forbidden-phrases", headers=auth)
                self.assertIn("Anwalt", [x["phrase"] for x in json.loads(raw)])
                request("/api/settings/qc-guideline", "POST", json.dumps({"text":"Bitte genau den Vertragstext bestätigen."}).encode(),
                        {**auth, "Content-Type":"application/json"})
                _, raw = request("/api/settings/qc-guideline", headers=auth)
                self.assertEqual(json.loads(raw)["text"], "Bitte genau den Vertragstext bestätigen.")
                _, raw = request("/api/agents", "POST", json.dumps({"agent_code": "AG-01", "name": "Test Agent"}).encode(),
                                 {**auth, "Content-Type": "application/json"})
                agent_id = json.loads(raw)["id"]
                boundary = "ys-smoke-boundary"
                parts = [
                    f"--{boundary}\r\nContent-Disposition: form-data; name=\"agent_id\"\r\n\r\n{agent_id}\r\n".encode(),
                    f"--{boundary}\r\nContent-Disposition: form-data; name=\"consent_confirmed\"\r\n\r\ntrue\r\n".encode(),
                    f"--{boundary}\r\nContent-Disposition: form-data; name=\"call_id\"\r\n\r\nSMOKE-001\r\n".encode(),
                    f"--{boundary}\r\nContent-Disposition: form-data; name=\"file\"; filename=\"sample.mp3\"\r\nContent-Type: audio/mpeg\r\n\r\n".encode(),
                    b"fake audio bytes for storage smoke test",
                    f"\r\n--{boundary}--\r\n".encode(),
                ]
                _, raw = request("/api/calls/upload", "POST", b"".join(parts),
                                 {**auth, "Content-Type": f"multipart/form-data; boundary={boundary}"})
                self.assertEqual(json.loads(raw)["status"], "queued")
                _, raw = request("/api/calls", headers=auth)
                calls = json.loads(raw)
                self.assertEqual(calls[0]["call_id"], "SMOKE-001")
                self.assertEqual(calls[0]["agent_name"], "Test Agent")
                _, audio = request("/api/calls/SMOKE-001/audio", headers=auth)
                self.assertEqual(audio, b"fake audio bytes for storage smoke test")
                status, _ = request("/api/reports/calls.csv", headers=auth)
                self.assertEqual(status, 200)
                _, workbook = request("/api/reports/calls.xlsx", headers=auth)
                self.assertTrue(workbook.startswith(b"PK"))
                _, raw = request(f"/api/agents/{agent_id}", headers=auth)
                self.assertEqual(json.loads(raw)["calls_count"], 1)
                _, raw = request("/api/dashboard", headers=auth)
                self.assertEqual(json.loads(raw)["calls_queued"], 1)
                rest_boundary = "ys-rest-smoke"
                rest_body = b"".join([
                    f"--{rest_boundary}\r\nContent-Disposition: form-data; name=\"call_id\"\r\n\r\nREST-001\r\n".encode(),
                    f"--{rest_boundary}\r\nContent-Disposition: form-data; name=\"consent_confirmed\"\r\n\r\ntrue\r\n".encode(),
                    f"--{rest_boundary}\r\nContent-Disposition: form-data; name=\"file\"; filename=\"rest.mp3\"\r\nContent-Type: audio/mpeg\r\n\r\n".encode(),
                    b"rest upload smoke audio", f"\r\n--{rest_boundary}--\r\n".encode(),
                ])
                _, raw = request("/api/integrations/records", "POST", rest_body,
                                 {"X-YS-Ingest-Key":"smoke-ingest-key", "Content-Type":f"multipart/form-data; boundary={rest_boundary}"})
                self.assertEqual(json.loads(raw)["call_id"], "REST-001")
                _, raw = request("/api/integrations/sales", "POST", json.dumps({"call_id":"REST-001", "outcome":"successful", "external_reference":"SALE-REST"}).encode(),
                                 {"X-YS-Ingest-Key":"smoke-ingest-key", "Content-Type":"application/json"})
                self.assertEqual(json.loads(raw)["outcome"], "successful")
                _, raw = request("/api/calls/REST-001", headers=auth)
                self.assertEqual(json.loads(raw)["analysis"]["external_sales"]["external_reference"], "SALE-REST")
                _, raw = request("/api/calls/SMOKE-001", headers=auth)
                self.assertEqual(json.loads(raw)["status"], "queued")
                self.assertNotIn("manual_review", json.loads(raw)["analysis"])
                _, raw = request("/api/calls/SMOKE-001/external-sale", "POST", json.dumps({"outcome":"failed", "external_reference":"ORDER-77"}).encode(),
                                 {**auth, "Content-Type":"application/json"})
                self.assertTrue(json.loads(raw)["saved"])
                _, raw = request("/api/calls/SMOKE-001", headers=auth)
                analysis = json.loads(raw)["analysis"]
                self.assertEqual(analysis["external_sales"]["outcome"], "failed")
                self.assertEqual(analysis["external_sales"]["external_reference"], "ORDER-77")
                self.assertEqual(analysis["sales_verification"], "ai_uncertain")
                _, raw = request("/api/reports/calls.csv", headers=auth)
                self.assertIn(b"sales_outcome_external", raw)
                self.assertIn(b"ORDER-77", raw)
                _, raw = request("/api/backups/download", headers=auth)
                with zipfile.ZipFile(io.BytesIO(raw)) as backup:
                    self.assertIn("ys_speech_ai.sqlite3", backup.namelist())
                    self.assertTrue(any(name.startswith("audio/") for name in backup.namelist()))
                with self.assertRaises(urllib.error.HTTPError) as no_backup_access:
                    request("/api/backups/download", headers=reviewer_auth)
                self.assertEqual(no_backup_access.exception.code, 403)
                no_backup_access.exception.close()
                _, raw = request("/api/dashboard", headers=auth)
                self.assertEqual(json.loads(raw)["qc_decisions"]["approved"], 0)
                request(f"/api/users/{reviewer_id}", "DELETE", headers=auth)
                with self.assertRaises(urllib.error.HTTPError) as disabled:
                    request("/api/dashboard", headers=reviewer_auth)
                self.assertEqual(disabled.exception.code, 401)
                disabled.exception.close()
            finally:
                proc.terminate()
                try:
                    proc.wait(timeout=5)
                except subprocess.TimeoutExpired:
                    proc.kill()
                    proc.wait(timeout=5)


if __name__ == "__main__":
    unittest.main()





