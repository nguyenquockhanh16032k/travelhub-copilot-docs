"""Read-only Docker log and manually started Quick Tunnel regression tests."""
import importlib.util
import pathlib
import subprocess
import sys
import unittest
from unittest import mock

SRC = pathlib.Path(__file__).parent / "server.py"
spec = importlib.util.spec_from_file_location("travelhub_log_controller", SRC)
app = importlib.util.module_from_spec(spec)
sys.modules[spec.name] = app
spec.loader.exec_module(app)


class DockerLogTests(unittest.TestCase):
    def test_manual_wsl_tunnel_is_detected_with_its_actual_url(self):
        url = "https://joy-ownership-pope-pressed.trycloudflare.com"

        def fake_run(args, **kwargs):
            if list(args[:2]) == ["docker", "ps"]:
                return subprocess.CompletedProcess(args, 0, "travelhub-quick-user\n", "")
            if list(args[:2]) == ["docker", "logs"]:
                self.assertEqual(args[-1], "travelhub-quick-user")
                return subprocess.CompletedProcess(args, 0, "",
                    "Your quick Tunnel has been created!\n" + url + "\n")
            raise AssertionError("Unexpected process: " + str(args))

        with mock.patch.object(app, "QUICK_CACHE", {"at": 0.0, "data": None}), \
             mock.patch.object(app.subprocess, "run", side_effect=fake_run):
            result = app.quick_tunnel_status()
        self.assertTrue(result["user"]["running"])
        self.assertEqual(result["user"]["url"], url)
        self.assertFalse(result["admin"]["running"])
        self.assertEqual(result["admin"]["url"], "")

    def test_manual_tunnel_stopped_does_not_reuse_old_url(self):
        with mock.patch.object(app, "QUICK_CACHE", {"at": 0.0, "data": None}), \
             mock.patch.object(app.subprocess, "run", return_value=subprocess.CompletedProcess(
                 ["docker", "ps"], 0, "", "")):
            result = app.quick_tunnel_status()
        self.assertFalse(result["user"]["running"])
        self.assertFalse(result["admin"]["running"])
        self.assertFalse(result["user"]["url"])

    def test_logs_can_only_be_read_from_whitelisted_targets(self):
        with self.assertRaises(ValueError):
            app.docker_logs("../../etc/shadow")
        with self.assertRaises(ValueError):
            app.docker_logs("--since=24h")
        with mock.patch.object(app.subprocess, "run", return_value=subprocess.CompletedProcess(
                ["docker", "logs"], 0, "Docker log text", "")) as p:
            result = app.docker_logs("tunnel-user")
        self.assertEqual(result["logs"], "Docker log text")
        self.assertEqual(p.call_args.args[0][-1], "travelhub-quick-user")

    def test_secrets_are_masked_in_display(self):
        text = ("JWT_SECRET_KEY=testsecret123\nTUNNEL_TOKEN: raw-token\n"
                "Authorization: Bearer example-token\nDATABASE_URL=postgres://secret")
        masked = app.safe_log_text(text)
        for secret in ("testsecret123", "raw-token", "example-token", "postgres://secret"):
            self.assertNotIn(secret, masked)
        self.assertIn("[REDACTED]", masked)


if __name__ == "__main__":
    unittest.main()
