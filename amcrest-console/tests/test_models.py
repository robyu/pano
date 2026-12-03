import argparse
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import models


class FromMappingTests(unittest.TestCase):
    def test_defaults(self):
        config = models.CameraConfig.from_mapping({"host": "192.168.2.10"})
        self.assertEqual(config.host, "192.168.2.10")
        self.assertEqual(config.port, 80)
        self.assertEqual(config.auth, "auto")
        self.assertIsNone(config.model)
        self.assertEqual(config.timeout, 20.0)
        self.assertEqual(config.request_delay, 0.0)

    def test_explicit_values(self):
        config = models.CameraConfig.from_mapping(
            {
                "host": "192.168.2.10",
                "port": 8080,
                "auth": "digest",
                "model": "IP2M-842",
                "timeout": 5,
                "request_delay": 2,
            }
        )
        self.assertEqual(config.port, 8080)
        self.assertEqual(config.auth, "digest")
        self.assertEqual(config.model, "IP2M-842")
        self.assertEqual(config.timeout, 5.0)
        self.assertEqual(config.request_delay, 2.0)

    def test_accepts_camera_config(self):
        original = models.CameraConfig(host="192.168.2.10")
        self.assertIs(models.CameraConfig.from_mapping(original), original)

    def test_empty_model_becomes_none(self):
        config = models.CameraConfig.from_mapping(
            {"host": "192.168.2.10", "model": ""}
        )
        self.assertIsNone(config.model)


class FromArgsTests(unittest.TestCase):
    def args(self, **overrides):
        values = {
            "ip": "192.168.2.10",
            "camera_port": 80,
            "auth": "auto",
            "model": None,
            "timeout": 20.0,
            "request_delay": None,
        }
        values.update(overrides)
        return argparse.Namespace(**values)

    def test_unknown_model_uses_ip2m_delay(self):
        config = models.CameraConfig.from_args(self.args())
        self.assertEqual(config.request_delay, 1.0)

    def test_non_ip2m_model_uses_zero_delay(self):
        config = models.CameraConfig.from_args(
            self.args(model="amcrest-ip3m-943")
        )
        self.assertEqual(config.request_delay, 0.0)

    def test_explicit_delay_is_kept(self):
        config = models.CameraConfig.from_args(
            self.args(model="IP2M-842", request_delay=0.25)
        )
        self.assertEqual(config.request_delay, 0.25)

    def test_host_override_and_fields(self):
        config = models.CameraConfig.from_args(
            self.args(camera_port=8080, auth="digest", timeout=3), "10.0.0.1"
        )
        self.assertEqual(config.host, "10.0.0.1")
        self.assertEqual(config.port, 8080)
        self.assertEqual(config.auth, "digest")
        self.assertEqual(config.timeout, 3.0)


class ToClientTests(unittest.TestCase):
    def test_passes_all_settings_to_factory(self):
        calls = []

        def factory(*args, **kwargs):
            calls.append((args, kwargs))
            return "client"

        config = models.CameraConfig(
            host="192.168.2.10",
            port=8080,
            auth="digest",
            model="IP2M-842",
            timeout=4,
            request_delay=0.5,
        )
        result = config.to_client(
            "admin", "pw", logger="log", client_factory=factory
        )
        self.assertEqual(result, "client")
        args, kwargs = calls[0]
        self.assertEqual(args, ("192.168.2.10", 8080, "admin", "pw"))
        self.assertEqual(kwargs["timeout"], 4.0)
        self.assertEqual(kwargs["auth"], "digest")
        self.assertEqual(kwargs["model"], "IP2M-842")
        self.assertEqual(kwargs["request_delay"], 0.5)
        self.assertEqual(kwargs["logger"], "log")


if __name__ == "__main__":
    unittest.main()
