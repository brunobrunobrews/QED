"""The server refuses foreign pages and payloads that would change the launched program."""
import asyncio
import unittest

import server


def call(scope):
    sent = []

    async def inner(scope, receive, send):
        sent.append("app")

    async def receive():
        return {"type": "http.request", "body": b""}

    async def send(message):
        sent.append(message)

    asyncio.run(server.LocalOriginOnly(inner)(scope, receive, send))
    return sent


def http(method, origin=None):
    headers = [(b"origin", origin.encode())] if origin else []
    return {"type": "http", "method": method, "headers": headers, "path": "/api/project/start"}


class GuardTest(unittest.TestCase):
    def test_foreign_origin_cannot_write(self):
        sent = call(http("POST", "https://evil.example"))
        self.assertNotIn("app", sent)
        self.assertEqual(sent[0]["status"], 403)

    def test_local_pages_and_plain_clients_pass(self):
        for origin in ("http://127.0.0.1:8501", "http://localhost:5173", None):
            self.assertEqual(call(http("POST", origin)), ["app"])
        self.assertEqual(call(http("GET", "https://evil.example")), ["app"])

    def test_foreign_origin_cannot_open_the_socket(self):
        sent = call({"type": "websocket", "headers": [(b"origin", b"https://evil.example")]})
        self.assertEqual(sent, [{"type": "websocket.close", "code": 1008}])

    def test_payload_cannot_add_or_change_cli_path(self):
        existing = {"claude": {"cli_path": "claude"}, "decomposition": {"models": {"key_prover": {"tier": "worker"}}}}
        incoming = {"claude": {"cli_path": "evil.exe"},
                    "decomposition": {"models": {"key_prover": {"provider": "claude", "cli_path": "evil.exe"}}}}
        merged = server._merge_preserved_secrets(existing, incoming)
        self.assertEqual(merged["claude"]["cli_path"], "claude")
        self.assertNotIn("cli_path", merged["decomposition"]["models"]["key_prover"])


class ScriptLaunch(unittest.TestCase):
    def test_server_starts_as_a_script(self):
        import subprocess
        import sys
        from pathlib import Path
        done = subprocess.run([sys.executable, str(Path(__file__).with_name("server.py")), "--help"],
                              capture_output=True, text=True, timeout=60)
        self.assertEqual(done.returncode, 0, done.stderr[-500:])


if __name__ == "__main__":
    unittest.main()
