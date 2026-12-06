import http.server
import json
import os
import stat
import subprocess
import sys
import tempfile
import threading
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
PROBE = ROOT / "skills" / "engineering" / "blind-mcp-eval" / "scripts" / "mcp_probe.py"
TEST_TOKEN = "example_sk_" + "mcpfixture123456789"


class _MockMcpHandler(http.server.BaseHTTPRequestHandler):
    def log_message(self, format, *args):
        return

    def _send_json(self, status: int, body: dict, extra_headers: dict | None = None):
        raw = json.dumps(body).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(raw)))
        for k, v in (extra_headers or {}).items():
            self.send_header(k, v)
        self.end_headers()
        self.wfile.write(raw)

    def do_GET(self):
        if self.path == "/.well-known/mcp.json":
            self._send_json(
                200,
                {
                    "servers": [
                        {
                            "name": "mock-mcp",
                            "authentication": {"type": "bearer"},
                            "tools": [{"name": "search_items"}, {"name": "stale_tool"}],
                        }
                    ]
                },
            )
            return
        if self.path in ("/.well-known/oauth-protected-resource", "/.well-known/oauth-protected-resource/mcp"):
            self._send_json(200, {"resource": "https://example.test/mcp", "scopes_supported": ["read"]})
            return
        if self.path == "/.well-known/oauth-authorization-server":
            self._send_json(
                200,
                {
                    "authorization_endpoint": "https://example.test/oauth/authorize",
                    "token_endpoint": "https://example.test/oauth/token",
                    "code_challenge_methods_supported": ["S256"],
                },
            )
            return
        self._send_json(404, {"error": "not found"})

    def do_POST(self):
        if self.path != "/mcp":
            self._send_json(404, {"error": "not found"})
            return
        auth = self.headers.get("Authorization", "")
        if auth != f"Bearer {TEST_TOKEN}":
            self._send_json(
                401,
                {"error": "Unauthorized"},
                {"WWW-Authenticate": 'Bearer resource_metadata="https://example.test/.well-known/oauth-protected-resource/mcp"'},
            )
            return

        length = int(self.headers.get("Content-Length", "0"))
        req = json.loads(self.rfile.read(length).decode("utf-8"))
        method = req.get("method")
        rpc_id = req.get("id")

        if method == "initialize":
            # Respond as SSE stream to verify SSE parsing too
            payload = {
                "jsonrpc": "2.0",
                "id": rpc_id,
                "result": {
                    "protocolVersion": "2025-03-26",
                    "capabilities": {"tools": {}},
                    "serverInfo": {"name": "mock-mcp", "version": "1.0.0"},
                },
            }
            sse = f"event: message\ndata: {json.dumps(payload)}\n\n".encode("utf-8")
            self.send_response(200)
            self.send_header("Content-Type", "text/event-stream")
            self.send_header("Mcp-Session-Id", "sess_test_1")
            self.send_header("Content-Length", str(len(sse)))
            self.end_headers()
            self.wfile.write(sse)
            return

        if method == "notifications/initialized":
            self.send_response(202)
            self.end_headers()
            return

        if method == "tools/list":
            self._send_json(
                200,
                {
                    "jsonrpc": "2.0",
                    "id": rpc_id,
                    "result": {
                        "tools": [
                            {
                                "name": "search_items",
                                "description": "Search items by keyword query",
                                "annotations": {"readOnlyHint": True},
                                "inputSchema": {
                                    "type": "object",
                                    "properties": {
                                        "q": {"type": "string", "description": "Query string"},
                                    },
                                    "required": ["q"],
                                },
                            },
                            {
                                "name": "delete_item",
                                "description": "Delete an item permanently by id",
                                "inputSchema": {
                                    "type": "object",
                                    "properties": {
                                        "id": {"type": "string", "nullable": True},
                                    },
                                    "required": ["id", "missing_key"],
                                },
                            },
                        ]
                    },
                },
            )
            return

        if method in ("resources/list", "prompts/list"):
            key = "resources" if method == "resources/list" else "prompts"
            self._send_json(200, {"jsonrpc": "2.0", "id": rpc_id, "result": {key: []}})
            return

        self._send_json(200, {"jsonrpc": "2.0", "id": rpc_id, "error": {"code": -32601, "message": "Method not found"}})


class BlindMcpEvalProbeTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), _MockMcpHandler)
        cls.port = cls.server.server_address[1]
        cls.thread = threading.Thread(target=cls.server.serve_forever, daemon=True)
        cls.thread.start()

    @classmethod
    def tearDownClass(cls):
        cls.server.shutdown()
        cls.server.server_close()

    def test_probe_unauth_and_auth_detects_sse_drift_annotations_and_schema_bugs(self):
        url = f"http://127.0.0.1:{self.port}/mcp"
        with tempfile.TemporaryDirectory() as tmp:
            unauth_out = Path(tmp) / "probe-unauth.json"
            subprocess.run(
                [sys.executable, str(PROBE), "probe", "--url", url, "--out", str(unauth_out)],
                capture_output=True,
                text=True,
                check=True,
            )
            unauth = json.loads(unauth_out.read_text(encoding="utf-8"))
            self.assertEqual(unauth["initialize"]["status"], 401)
            self.assertIn("resource_metadata=", unauth["initialize"]["www_authenticate"])
            self.assertEqual(unauth["discovery"]["/.well-known/mcp.json"]["status"], 200)

            auth_out = Path(tmp) / "probe-auth.json"
            env = {**os.environ, "MOCK_MCP_TOKEN": TEST_TOKEN}
            res = subprocess.run(
                [
                    sys.executable,
                    str(PROBE),
                    "probe",
                    "--url",
                    url,
                    "--token-env",
                    "MOCK_MCP_TOKEN",
                    "--out",
                    str(auth_out),
                ],
                env=env,
                capture_output=True,
                text=True,
                check=True,
            )
            self.assertNotIn(TEST_TOKEN, res.stdout)
            auth = json.loads(auth_out.read_text(encoding="utf-8"))
            self.assertEqual(auth["initialize"]["status"], 200)
            self.assertTrue(auth["initialize"]["session_id_present"])
            self.assertEqual(auth["tools"]["tool_count"], 2)
            self.assertEqual(auth["tools"]["budget_rating"], "GREEN")
            self.assertEqual(auth["tools"]["annotations"]["coverage_pct"], 50.0)
            self.assertIn("delete_item", auth["tools"]["annotations"]["likely_destructive_missing_hint"])
            self.assertEqual(auth["tools"]["manifest_drift"]["only_in_manifest"], ["stale_tool"])
            self.assertEqual(auth["tools"]["manifest_drift"]["only_in_live"], ["delete_item"])
            issues = [i["issue"] for i in auth["tools"]["schema_issues_sample"]]
            self.assertTrue(any("missing_key" in i for i in issues))
            self.assertTrue(any("nullable:true" in i for i in issues))

    def test_init_teardown_and_summarize(self):
        with tempfile.TemporaryDirectory() as tmp:
            out_dir = Path(tmp) / "blind_mcp_run1"
            env = {**os.environ, "MOCK_MCP_TOKEN": TEST_TOKEN}
            res = subprocess.run(
                [
                    sys.executable,
                    str(PROBE),
                    "init",
                    "--out",
                    str(out_dir),
                    "--tag",
                    "blind_mcp_run1",
                    "--personas",
                    "literal-tool-caller,protocol-oauth-dev",
                    "--secret-env",
                    "MOCK_MCP_TOKEN",
                    "--no-auth-personas",
                    "protocol-oauth-dev",
                ],
                env=env,
                capture_output=True,
                text=True,
                check=True,
            )
            self.assertNotIn(TEST_TOKEN, res.stdout)
            env_file = out_dir / "literal-tool-caller" / ".env.local"
            self.assertEqual(stat.S_IMODE(env_file.stat().st_mode), 0o600)
            self.assertFalse((out_dir / "protocol-oauth-dev" / ".env.local").exists())

            (out_dir / "probe-auth.json").write_text(
                json.dumps(
                    {
                        "url": "https://example.test/mcp",
                        "tools": {
                            "tool_count": 2,
                            "estimated_tokens": 420,
                            "budget_rating": "GREEN",
                            "annotations": {"with_any_annotations": 1, "coverage_pct": 50.0},
                            "schema_issue_count": 2,
                        },
                    }
                ),
                encoding="utf-8",
            )
            (out_dir / "literal-tool-caller" / "REPORT.json").write_text(
                json.dumps(
                    {
                        "persona": "literal-tool-caller",
                        "model": "flash_lite",
                        "verdict": "PASS",
                        "dx_score": 8,
                        "routing_accuracy": "4/5",
                        "justification": "Good schemas overall",
                        "findings": [
                            {
                                "severity": "P1",
                                "category": "annotations",
                                "title": "delete_item missing destructiveHint",
                                "repro": f"Bearer {TEST_TOKEN} tools/list",
                                "observed": "annotations omitted",
                                "expected": "destructiveHint: true",
                            },
                            "String-only MCP finding from flash_lite",
                        ],
                    }
                ),
                encoding="utf-8",
            )

            td = subprocess.run(
                [sys.executable, str(PROBE), "teardown", "--out", str(out_dir), "--keep-reports"],
                capture_output=True,
                text=True,
                check=True,
            )
            self.assertTrue(json.loads(td.stdout)["ok"])
            self.assertFalse(env_file.exists())
            self.assertTrue((out_dir / "probe-auth.json").is_file())
            self.assertTrue((out_dir / "literal-tool-caller" / "REPORT.json").is_file())

            summary_path = out_dir / "summary.md"
            subprocess.run(
                [
                    sys.executable,
                    str(PROBE),
                    "summarize",
                    "--out",
                    str(out_dir),
                    "--probe",
                    str(out_dir / "probe-auth.json"),
                    "--report",
                    str(summary_path),
                ],
                capture_output=True,
                text=True,
                check=True,
            )
            md = summary_path.read_text(encoding="utf-8")
            self.assertIn("`~420` tokens (`GREEN`)", md)
            self.assertIn("4/5", md)
            self.assertNotIn(TEST_TOKEN, md)
            self.assertIn("[REDACTED]", md)
            self.assertIn("## P2 Findings (1)", md)
            self.assertIn("String-only MCP finding from flash_lite", md)


if __name__ == "__main__":
    unittest.main()
