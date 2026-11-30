"""Regression tests: User is public, Admin requires OTP; no live Cloudflare needed."""
import importlib.util
import pathlib
import sys
import tempfile
import unittest
from unittest import mock

SRC = pathlib.Path(__file__).parent / "server.py"
spec = importlib.util.spec_from_file_location("travelhub_controller", SRC)
controller = importlib.util.module_from_spec(spec)
sys.modules[spec.name] = controller
spec.loader.exec_module(controller)


class CloudflarePolicies(unittest.TestCase):
    def setUp(self):
        self.tempdir = tempfile.TemporaryDirectory()
        self.addCleanup(self.tempdir.cleanup)
        self.logpath = pathlib.Path(self.tempdir.name)
        self.patchers = [
            mock.patch.object(controller, "LOGS", self.logpath),
            mock.patch.object(controller, "prereqs"),
            mock.patch.object(controller, "run", return_value="public-web\nadmin-web"),
            mock.patch.object(controller.subprocess, "run", return_value=mock.Mock(returncode=1)),
            mock.patch.object(controller.subprocess, "Popen", return_value=mock.Mock(pid=1234, poll=lambda: None)),
        ]
        for p in self.patchers:
            p.start()
            self.addCleanup(p.stop)
        with controller.STATE_LOCK:
            controller.STATE["tunnels"].clear()

    def test_user_tunnel_is_public_no_otp_flag(self):
        controller.start_tunnel("user")
        argv = controller.subprocess.Popen.call_args.args[0]
        self.assertIn("http://public-web:8080", argv)
        self.assertNotIn("--allowed-mail", argv)

    def test_admin_requires_email_otp(self):
        controller.start_tunnel("admin")
        argv = controller.subprocess.Popen.call_args.args[0]
        self.assertIn("http://admin-web:8081", argv)
        self.assertEqual(argv[-2:], ["--allowed-mail", controller.EMAIL])

    def test_admin_cannot_start_without_email(self):
        with mock.patch.object(controller, "EMAIL", ""):
            with self.assertRaisesRegex(RuntimeError, "OTP"):
                controller.start_tunnel("admin")
        controller.subprocess.Popen.assert_not_called()

    def test_nginx_public_gateway_blocks_management(self):
        config = (SRC.parent.parent / "deploy/nginx/pc-tunnel.conf").read_text()
        self.assertIn("location /api/v1/ { return 404; }", config)
        self.assertIn("location = /api/v1/bookings", config)
        self.assertIn("location = /api/v1/auth/me", config)
        self.assertIn("customers/me/bookings", config)
        self.assertNotIn("location /api/v1/ {\n        proxy_pass", config)


if __name__ == "__main__":
    unittest.main()
