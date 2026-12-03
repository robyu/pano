import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import camera
import schemas


class SectionForKeyTests(unittest.TestCase):
    def test_each_allowlisted_section(self):
        cases = {
            "General.MachineName": "General",
            "Network.eth0.IPAddress": "Network",
            "NAS[0].Address": "NAS",
            "NTP.Address": "NTP",
            "Encode[0].MainFormat[0].Video.FPS": "Encode",
            "AutoMaintain.AutoRebootEnable": "AutoMaintain",
            "MotionDetect[0].Enable": "MotionDetect",
        }
        for key, expected in cases.items():
            self.assertEqual(schemas.section_for_key(key), expected)

    def test_unknown_prefix_is_rejected(self):
        for key in ("Bogus.Key", "NetworkX.Foo", "NASx", ""):
            with self.assertRaises(schemas.SchemaError):
                schemas.section_for_key(key)

    def test_non_string_is_rejected(self):
        with self.assertRaises(schemas.SchemaError):
            schemas.section_for_key(None)


class SectionTests(unittest.TestCase):
    def test_sections_match_camera_allowlist(self):
        self.assertEqual(tuple(schemas.CAMERA_SECTIONS), tuple(camera.SECTIONS))
        self.assertIn("StorageSchedule", schemas.SECTIONS)
        self.assertNotIn("StorageSchedule", camera.SECTIONS)

    def test_unknown_section_is_rejected(self):
        with self.assertRaises(schemas.SchemaError):
            schemas.section_info("FTP")

    def test_general_is_writable_with_localno_readonly(self):
        info = schemas.section_info("General")
        self.assertTrue(info["writable"])
        self.assertTrue(info["dangerous"])
        self.assertEqual(info["confirm_text"], "APPLY GENERAL")
        self.assertEqual(
            schemas.fields_for("General", {"General.LocalNo": "8"}), []
        )
        fields = {
            field["key"]: field
            for field in schemas.fields_for(
                "General",
                {
                    "General.LocalNo": "8",
                    "General.MachineName": "cam-01",
                    "General.LockLoginEnable": "true",
                    "General.LockLoginTimes": "5",
                },
            )
        }
        self.assertNotIn("General.LocalNo", fields)
        self.assertEqual(fields["General.MachineName"]["type"], "text")
        self.assertEqual(fields["General.LockLoginEnable"]["type"], "boolean")
        self.assertEqual(fields["General.LockLoginTimes"]["type"], "number")
        self.assertEqual(fields["General.LockLoginTimes"]["min"], 3)
        self.assertEqual(fields["General.LockLoginTimes"]["max"], 10)
        self.assertTrue(fields["General.LockLoginTimes"]["dangerous"])

    def test_unknown_general_field_is_read_only(self):
        spec = schemas.field_spec("General", "General.NotOnThisFirmware")
        self.assertFalse(spec["writable"])

    def test_dangerous_sections_need_confirmation(self):
        self.assertTrue(schemas.section_info("General")["dangerous"])
        self.assertTrue(schemas.section_info("Network")["dangerous"])
        self.assertTrue(schemas.section_info("NAS")["dangerous"])
        self.assertEqual(
            schemas.section_info("General")["confirm_text"], "APPLY GENERAL"
        )
        self.assertEqual(
            schemas.section_info("Network")["confirm_text"], "APPLY NETWORK"
        )


class FieldMetadataTests(unittest.TestCase):
    def test_network_field_types_and_danger(self):
        ip = schemas.field_spec("Network", "Network.eth0.IPAddress")
        self.assertEqual(ip["type"], "ip")
        self.assertTrue(ip["dangerous"])
        dhcp = schemas.field_spec("Network", "Network.eth0.DhcpEnable")
        self.assertEqual(dhcp["type"], "boolean")
        mac = schemas.field_spec("Network", "Network.eth0.PhysicalAddress")
        self.assertFalse(mac["writable"])
        dns = schemas.field_spec("Network", "Network.eth0.DnsServers[1]")
        self.assertEqual(dns["label"], "DNS server 2")

    def test_bond0_fields_are_read_only(self):
        for key in (
            "Network.bond0.Bonding",
            "Network.bond0.IPAddress",
            "Network.bond0.SubnetMask",
            "Network.bond0.DefaultGateway",
            "Network.bond0.DhcpEnable",
            "Network.bond0.MTU",
            "Network.bond0.DnsServers[0]",
        ):
            spec = schemas.field_spec("Network", key)
            self.assertFalse(spec["writable"], key)
        fields = schemas.fields_for(
            "Network",
            {
                "Network.bond0.IPAddress": "192.168.1.110",
                "Network.bond0.Bonding": "false",
                "Network.eth2.IPAddress": "192.168.2.121",
            },
        )
        self.assertEqual(
            [field["key"] for field in fields], ["Network.eth2.IPAddress"]
        )

    def test_dhcp_dependent_fields_follow_dhcp_state(self):
        values = {
            "Network.eth2.DhcpEnable": "true",
            "Network.eth2.IPAddress": "192.168.2.121",
            "Network.eth2.SubnetMask": "255.255.255.0",
            "Network.eth2.DefaultGateway": "192.168.2.1",
        }
        fields = {
            field["key"]: field
            for field in schemas.fields_for("Network", values)
        }
        for key in (
            "Network.eth2.IPAddress",
            "Network.eth2.SubnetMask",
            "Network.eth2.DefaultGateway",
        ):
            self.assertTrue(fields[key]["disabled"], key)
            self.assertEqual(
                fields[key]["controlled_by"], "Network.eth2.DhcpEnable"
            )
        values["Network.eth2.DhcpEnable"] = "false"
        fields = {
            field["key"]: field
            for field in schemas.fields_for("Network", values)
        }
        for key in (
            "Network.eth2.IPAddress",
            "Network.eth2.SubnetMask",
            "Network.eth2.DefaultGateway",
        ):
            self.assertFalse(fields[key]["disabled"], key)

    def test_dhcp_controller_only_matches_network_address_fields(self):
        self.assertEqual(
            schemas.dhcp_controller(
                "Network", "Network.eth0.IPAddress"
            ),
            "Network.eth0.DhcpEnable",
        )
        self.assertIsNone(
            schemas.dhcp_controller("Network", "Network.eth0.DhcpEnable")
        )
        self.assertIsNone(
            schemas.dhcp_controller("NTP", "Network.eth0.IPAddress")
        )
        self.assertFalse(
            schemas.field_disabled("Network", "Network.eth0.IPAddress", {})
        )

    def test_nas_password_is_secret(self):
        spec = schemas.field_spec("NAS", "NAS[0].Password")
        self.assertEqual(spec["type"], "password")
        self.assertTrue(spec["secret"])
        values = {"NAS[0].Password": "secret", "NAS[0].UserName": "upload"}
        fields = {field["key"]: field for field in schemas.fields_for("NAS", values)}
        self.assertTrue(fields["NAS[0].Password"]["secret"])
        self.assertIsNone(fields["NAS[0].Password"]["value"])
        self.assertTrue(fields["NAS[0].Password"]["has_value"])
        self.assertEqual(schemas.redacted_keys("NAS", values), ["NAS[0].Password"])

    def test_auto_maintain_keys(self):
        spec = schemas.field_spec("AutoMaintain", "AutoMaintain.AutoRebootHour")
        self.assertEqual(spec["type"], "number")
        self.assertEqual(spec["group"], "Auto reboot")
        self.assertEqual(spec["max"], 23)

    def test_encode_curated_fields(self):
        fps = schemas.field_spec(
            "Encode", "Encode[0].MainFormat[0].Video.FPS"
        )
        self.assertEqual(fps["type"], "number")
        self.assertEqual(fps["group"], "Main format 0")
        width = schemas.field_spec(
            "Encode", "Encode[0].MainFormat[0].Video.Width"
        )
        self.assertFalse(width["writable"])
        resolution = schemas.field_spec(
            "Encode", "Encode[0].MainFormat[0].Video.resolution"
        )
        self.assertTrue(resolution["pattern"].match("1920x1080"))

    def test_motion_form_is_enable_and_level_only(self):
        values = {
            "MotionDetect[0].Enable": "true",
            "MotionDetect[0].Level": "3",
            "MotionDetect[0].Region[0]": "4194303",
            "MotionDetect[0].MotionDetectWindow[0].Sensitive": "60",
        }
        fields = schemas.fields_for("MotionDetect", values)
        self.assertEqual(
            [field["key"] for field in fields],
            ["MotionDetect[0].Enable", "MotionDetect[0].Level"],
        )


class EncodeVisibilityTests(unittest.TestCase):
    VALUES = {
        "Encode[0].MainFormat[0].Video.FPS": "20",
        "Encode[0].MainFormat[0].VideoEnable": "true",
        "Encode[0].MainFormat[1].Video.FPS": "30",
        "Encode[0].ExtraFormat[0].Video.FPS": "20",
        "Encode[0].ExtraFormat[1].Video.FPS": "30",
        "Encode[0].SnapFormat[0].Video.resolution": "1920x1080",
        "Encode[0].SnapFormat[0].Video.Quality": "5",
        "Encode[0].SnapFormat[0].Video.FPS": "1",
        "Encode[0].SnapFormat[0].Video.GOP": "60",
        "Encode[0].SnapFormat[0].Video.Compression": "MJPG",
        "Encode[0].SnapFormat[0].VideoEnable": "true",
        "Encode[0].SnapFormat[1].Video.resolution": "1920x1080",
        "Encode[0].SnapFormat[1].Video.FPS": "1",
        "Encode[0].SnapFormat[2].Video.FPS": "1",
        "Encode[0].MainFormat[0].Audio.Bitrate": "64",
        "Encode[0].MainFormat[0].AudioEnable": "false",
    }

    def keys(self, **kwargs):
        return [
            field["key"]
            for field in schemas.fields_for("Encode", self.VALUES, **kwargs)
        ]

    def test_non_ui_keeps_every_field(self):
        self.assertEqual(sorted(self.keys()), sorted(self.VALUES))

    def test_ui_hides_audio_for_every_model(self):
        keys = self.keys(model="IP3M-943B", ui=True)
        self.assertFalse(any("Audio" in key for key in keys))
        self.assertIn("Encode[0].MainFormat[1].Video.FPS", keys)
        self.assertIn("Encode[0].SnapFormat[1].Video.resolution", keys)

    def test_842_ui_hides_alternate_video_profiles_but_not_snapshots(self):
        keys = self.keys(model="amcrest-ip2m-842", ui=True)
        self.assertIn("Encode[0].MainFormat[0].Video.FPS", keys)
        self.assertIn("Encode[0].ExtraFormat[0].Video.FPS", keys)
        self.assertNotIn("Encode[0].MainFormat[1].Video.FPS", keys)
        self.assertNotIn("Encode[0].ExtraFormat[1].Video.FPS", keys)
        self.assertIn("Encode[0].SnapFormat[1].Video.resolution", keys)
        self.assertIn("Encode[0].SnapFormat[1].Video.FPS", keys)
        self.assertIn("Encode[0].SnapFormat[2].Video.FPS", keys)
        self.assertFalse(any("Audio" in key for key in keys))

    def test_ui_without_known_model_still_hides_audio(self):
        keys = self.keys(ui=True)
        self.assertFalse(any("Audio" in key for key in keys))
        self.assertIn("Encode[0].MainFormat[1].Video.FPS", keys)

    def test_snapshot_form_keeps_size_quality_and_interval(self):
        keys = self.keys(model="IP3M-943B", ui=True)
        snapshot = sorted(
            key for key in keys if ".SnapFormat[0]." in key
        )
        self.assertEqual(
            snapshot,
            [
                "Encode[0].SnapFormat[0].Video.FPS",
                "Encode[0].SnapFormat[0].Video.Quality",
                "Encode[0].SnapFormat[0].Video.resolution",
            ],
        )

    def test_snapshot_interval_fields_use_seconds(self):
        fields = {
            field["key"]: field
            for field in schemas.fields_for(
                "Encode",
                {
                    "Encode[0].SnapFormat[0].Video.FPS": "0.2",
                    "Encode[0].SnapFormat[1].Video.FPS": "0.142857",
                    "Encode[0].SnapFormat[2].Video.FPS": "1",
                },
                model="amcrest-ip2m-842",
                ui=True,
            )
        }
        regular = fields["Encode[0].SnapFormat[0].Video.FPS"]
        self.assertEqual(regular["label"], "Interval (seconds)")
        self.assertEqual(regular["group"], "Snapshot (regular)")
        self.assertEqual(regular["value"], "5")
        self.assertEqual(regular["raw_value"], "0.2")
        self.assertEqual(regular["min"], 1)
        self.assertEqual(regular["max"], 3600)
        self.assertEqual(regular["step"], 0.001)
        self.assertEqual(regular["unit"], "seconds")
        self.assertEqual(
            fields["Encode[0].SnapFormat[1].Video.FPS"]["value"], "7"
        )
        self.assertEqual(
            fields["Encode[0].SnapFormat[2].Video.FPS"]["value"], "1"
        )


class EncodeGroupLabelTests(unittest.TestCase):
    def group(self, key):
        return schemas.field_spec("Encode", key)["group"]

    def test_extra_format_zero_is_sub_stream(self):
        self.assertEqual(
            self.group("Encode[0].ExtraFormat[0].Video.FPS"),
            "Sub stream (Extra format 0)",
        )
        self.assertEqual(
            self.group("Encode[0].ExtraFormat[0].VideoEnable"),
            "Sub stream (Extra format 0)",
        )

    def test_other_profile_labels_unchanged(self):
        self.assertEqual(
            self.group("Encode[0].ExtraFormat[1].Video.FPS"),
            "Extra format 1",
        )
        self.assertEqual(
            self.group("Encode[0].MainFormat[0].Video.FPS"),
            "Main format 0",
        )
        self.assertEqual(
            self.group("Encode[0].SnapFormat[0].Video.resolution"),
            "Snapshot (regular)",
        )

    def test_snapshot_resolution_is_labeled_image_size(self):
        snapshot = schemas.field_spec(
            "Encode", "Encode[0].SnapFormat[0].Video.resolution"
        )
        self.assertEqual(snapshot["label"], "Image size")
        main = schemas.field_spec(
            "Encode", "Encode[0].MainFormat[0].Video.resolution"
        )
        self.assertEqual(main["label"], "Resolution")

    def test_snapshot_fields_share_one_group_per_type(self):
        expected = {
            0: "Snapshot (regular)",
            1: "Snapshot (motion detection)",
            2: "Snapshot (alarm)",
        }
        for index, group in expected.items():
            for field in ("Video.FPS", "Video.Quality", "Video.resolution"):
                key = "Encode[0].SnapFormat[{}].{}".format(index, field)
                self.assertEqual(self.group(key), group, key)

    def test_video_profile_groups_are_unchanged(self):
        self.assertEqual(
            self.group("Encode[0].MainFormat[0].Video.FPS"),
            "Main format 0",
        )
        self.assertEqual(
            self.group("Encode[0].ExtraFormat[1].Video.FPS"),
            "Extra format 1",
        )


class NormalizeTests(unittest.TestCase):
    def spec(self, name, key):
        return schemas.field_spec(name, key)

    def test_boolean_values(self):
        spec = self.spec("NTP", "NTP.Enable")
        self.assertEqual(schemas.normalize_value(spec, True), "true")
        self.assertEqual(schemas.normalize_value(spec, "off"), "false")
        with self.assertRaises(schemas.SchemaError):
            schemas.normalize_value(spec, "maybe")

    def test_number_bounds(self):
        spec = self.spec("MotionDetect", "MotionDetect[0].Level")
        self.assertEqual(schemas.normalize_value(spec, "6"), "6")
        with self.assertRaises(schemas.SchemaError):
            schemas.normalize_value(spec, "7")
        with self.assertRaises(schemas.SchemaError):
            schemas.normalize_value(spec, "3.5")

    def test_snapshot_interval_fractional_bounds(self):
        spec = self.spec("Encode", "Encode[0].SnapFormat[0].Video.FPS")
        self.assertEqual(schemas.normalize_value(spec, "0.2"), "0.2")
        self.assertEqual(schemas.normalize_value(spec, "0.142857"), "0.142857")
        self.assertEqual(schemas.normalize_value(spec, "0.000278"), "0.000278")
        self.assertEqual(schemas.normalize_value(spec, "1"), "1")
        for value in ("0", "-0.2", "1.1", "nan", "inf", "abc"):
            with self.assertRaises(schemas.SchemaError):
                schemas.normalize_value(spec, value)
        main = self.spec("Encode", "Encode[0].MainFormat[0].Video.FPS")
        with self.assertRaises(schemas.SchemaError):
            schemas.normalize_value(main, "0.2")

    def test_snapshot_interval_conversions(self):
        self.assertEqual(schemas.interval_to_fps("1"), "1")
        self.assertEqual(schemas.interval_to_fps("5"), "0.2")
        self.assertEqual(schemas.interval_to_fps("7"), "0.142857")
        self.assertEqual(schemas.interval_to_fps("60"), "0.016667")
        self.assertEqual(schemas.interval_to_fps("3600"), "0.000278")
        self.assertEqual(schemas.fps_to_interval("1"), "1")
        self.assertEqual(schemas.fps_to_interval("0.2"), "5")
        self.assertEqual(schemas.fps_to_interval("0.142857"), "7")
        self.assertEqual(schemas.fps_to_interval("0.016667"), "60")
        with self.assertRaises(schemas.SchemaError):
            schemas.interval_to_fps("0")

    def test_snapshot_interval_values_equal_numerically(self):
        key = "Encode[0].SnapFormat[0].Video.FPS"
        self.assertTrue(schemas.values_equal("Encode", key, "0.2", "0.200000"))
        self.assertFalse(schemas.values_equal("Encode", key, "0.2", "0.25"))
        self.assertFalse(schemas.values_equal("Encode", key, "0.2", None))

    def test_ip_and_format(self):
        spec = self.spec("Network", "Network.eth0.IPAddress")
        self.assertEqual(schemas.normalize_value(spec, "192.168.2.10"), "192.168.2.10")
        with self.assertRaises(schemas.SchemaError):
            schemas.normalize_value(spec, "not-an-ip")
        hostname = self.spec("Network", "Network.Hostname")
        with self.assertRaises(schemas.SchemaError):
            schemas.normalize_value(hostname, "bad host")
        resolution = self.spec("Encode", "Encode[0].MainFormat[0].Video.resolution")
        with self.assertRaises(schemas.SchemaError):
            schemas.normalize_value(resolution, "1920-1080")

    def test_secret_blank_means_unchanged(self):
        spec = self.spec("NAS", "NAS[0].Password")
        self.assertIsNone(schemas.normalize_value(spec, ""))
        self.assertIsNone(schemas.normalize_value(spec, "<redacted>"))
        self.assertEqual(schemas.normalize_value(spec, "new secret"), "new secret")

    def test_text_rejects_line_breaks(self):
        spec = self.spec("NTP", "NTP.Address")
        with self.assertRaises(schemas.SchemaError):
            schemas.normalize_value(spec, "a\nb")


class StorageScheduleTests(unittest.TestCase):
    def values(self):
        return {
            "StorageSchedule.Recording.General": "true",
            "StorageSchedule.Recording.Motion": "false",
            "StorageSchedule.Snapshot.General": "false",
            "StorageSchedule.Snapshot.Motion": "true",
        }

    def test_section_metadata(self):
        info = schemas.section_info("StorageSchedule")
        self.assertTrue(info["dangerous"])
        self.assertEqual(info["confirm_text"], "APPLY STORAGE SCHEDULE")
        self.assertIn("24x7", info["warning"])
        self.assertIn("StorageSchedule", schemas.SECTIONS)
        self.assertNotIn("StorageSchedule", schemas.CAMERA_SECTIONS)

    def test_fields_are_four_booleans_in_two_groups(self):
        fields = {
            field["key"]: field
            for field in schemas.fields_for(
                "StorageSchedule", self.values(), ui=True
            )
        }
        self.assertEqual(len(fields), 4)
        self.assertEqual(
            fields["StorageSchedule.Recording.General"]["type"], "boolean"
        )
        self.assertEqual(
            fields["StorageSchedule.Recording.General"]["group"],
            "Recording schedule",
        )
        self.assertEqual(
            fields["StorageSchedule.Snapshot.Motion"]["group"],
            "Snapshot schedule",
        )
        self.assertTrue(
            fields["StorageSchedule.Snapshot.Motion"]["value"] == "true"
        )

    def test_section_for_key_and_unknown_field(self):
        for key in self.values():
            self.assertEqual(
                schemas.section_for_key(key), "StorageSchedule"
            )
        spec = schemas.field_spec(
            "StorageSchedule", "StorageSchedule.Recording.Bogus"
        )
        self.assertFalse(spec["writable"])

    def test_boolean_normalization(self):
        spec = schemas.field_spec(
            "StorageSchedule", "StorageSchedule.Recording.General"
        )
        self.assertEqual(schemas.normalize_value(spec, "on"), "true")
        self.assertEqual(schemas.normalize_value(spec, False), "false")
        with self.assertRaises(schemas.SchemaError):
            schemas.normalize_value(spec, "sometimes")


if __name__ == "__main__":
    unittest.main()
