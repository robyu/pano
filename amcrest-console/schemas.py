#!/usr/bin/env python3
"""Allowlisted configuration sections and field metadata.

The camera exposes flat ``key=value`` configuration with section prefixes such
as ``Network.eth0.IPAddress`` and ``NAS[0].Address``. This module decides which
sections and fields the console may edit. Unknown firmware fields stay visible
in the raw viewer but are never writable.

Everything here is stdlib only and has no camera/network side effects.
"""

from __future__ import annotations

import ipaddress
import math
import re
from typing import Any, Dict, Iterable, List, Optional

CAMERA_SECTIONS = (
    "General",
    "Network",
    "NAS",
    "NTP",
    "Encode",
    "AutoMaintain",
    "MotionDetect",
)
SYNTHETIC_SECTIONS = ("StorageSchedule",)
SECTIONS = CAMERA_SECTIONS + SYNTHETIC_SECTIONS

SECTION_TITLES = {
    "General": "General",
    "Network": "Network",
    "NAS": "NAS / FTP",
    "NTP": "NTP",
    "Encode": "Encode",
    "AutoMaintain": "Auto maintain",
    "MotionDetect": "Motion detect",
    "StorageSchedule": "Storage schedule",
}

DANGEROUS_SECTIONS = {"General", "Network", "NAS", "StorageSchedule"}
CONFIRM_PHRASES = {
    "General": "APPLY GENERAL",
    "Network": "APPLY NETWORK",
    "NAS": "APPLY NAS",
    "StorageSchedule": "APPLY STORAGE SCHEDULE",
}
SECTION_WARNINGS = {
    "General": (
        "These fields control the failed-login lockout and the device name. "
        "Disabling the lockout weakens brute-force protection; lowering the "
        "attempt count or lockout window can lock the console out. LocalNo "
        "remains read-only. A backup is written before the write."
    ),
    "Network": (
        "Changing the interface, DHCP, IP address, subnet, or gateway can make "
        "the camera unreachable. A backup is written before the write. If the "
        "camera disappears, restart the console with the new --ip."
    ),
    "NAS": (
        "The camera may stop uploading clips if the NAS/FTP target is wrong. "
        "A backup is written before the write."
    ),
    "MotionDetect": (
        "The mask grid stays in the Legacy mask tab. This form changes only "
        "the camera-wide motion Enable and Level values."
    ),
    "StorageSchedule": (
        "This control collapses the camera's weekly Storage schedule to one "
        "24x7 block: period 0 is set to 00:00:00-23:59:59 for every day and "
        "periods 1-5 are cleared. Existing per-day or per-hour blocks are "
        "discarded. Recording and snapshot schedules are written separately "
        "through the camera's RPC2 full-table API. A backup is written before "
        "the write; it includes the original Record and Snap tables."
    ),
}

MAX_TEXT = 255
RESOLUTION_RE = re.compile(r"^\d{2,5}x\d{2,5}$")
HOSTNAME_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{0,62}$")
DANGEROUS_NETWORK_FIELDS = {
    "DefaultInterface",
    "DhcpEnable",
    "Enable",
    "EnableDhcpReservedIP",
    "DnsAutoGet",
    "IPAddress",
    "SubnetMask",
    "DefaultGateway",
}
DHCP_DEPENDENT_FIELDS = ("IPAddress", "SubnetMask", "DefaultGateway")
DHCP_DEPENDENT_RE = re.compile(
    r"^Network\.([A-Za-z0-9_]+)\.(IPAddress|SubnetMask|DefaultGateway)$"
)
AUTO_MAINTAIN_GROUPS = {
    "Open": "Auto open",
    "Reboot": "Auto reboot",
    "Shut": "Auto shut",
    "Shutdown": "Auto shutdown",
    "StartUp": "Auto start up",
}
ENCODE_FORMATS = {
    "MainFormat": "Main format",
    "ExtraFormat": "Extra format",
    "SnapFormat": "Snapshot format",
}
SNAPSHOT_TYPE_LABELS = {
    0: "regular",
    1: "motion",
    2: "alarm",
}
SNAPSHOT_GROUP_LABELS = {
    0: "Snapshot (regular)",
    1: "Snapshot (motion detection)",
    2: "Snapshot (alarm)",
}
SNAPSHOT_INTERVAL_UNIT = "snapshot_interval"
SNAPSHOT_INTERVAL_MIN_SECONDS = 1
SNAPSHOT_INTERVAL_MAX_SECONDS = 3600
SNAPSHOT_INTERVAL_FPS_MIN = 1.0 / SNAPSHOT_INTERVAL_MAX_SECONDS
SNAPSHOT_INTERVAL_FPS_MAX = 1.0
AUDIO_FIELD_RE = re.compile(r"\.Audio(?:\.|Enable$)")
ENCODE_PROFILE_RE = re.compile(
    r"^Encode\[\d+\]\.(MainFormat|ExtraFormat|SnapFormat)\[(\d+)\]"
)

STORAGE_SCHEDULE_RECORD = "Record"
STORAGE_SCHEDULE_SNAP = "Snap"
STORAGE_SCHEDULE_DAYS = 7
STORAGE_SCHEDULE_PERIODS = 6
STORAGE_SCHEDULE_BIT_GENERAL = 1
STORAGE_SCHEDULE_BIT_MOTION = 2
STORAGE_SCHEDULE_BIT_ALARM = 4
STORAGE_SCHEDULE_START = "00:00:00"
STORAGE_SCHEDULE_END = "23:59:59"
STORAGE_SCHEDULE_FIELDS = {
    "StorageSchedule.Recording.General": {
        "label": "Recording - general (24x7)",
        "group": "Recording schedule",
        "help": "Regular/timed recording, set to every day, all day.",
    },
    "StorageSchedule.Recording.Motion": {
        "label": "Recording - motion (24x7)",
        "group": "Recording schedule",
        "help": "Motion-triggered recording, set to every day, all day.",
    },
    "StorageSchedule.Snapshot.General": {
        "label": "Snapshot - general (24x7)",
        "group": "Snapshot schedule",
        "help": "Regular/timed snapshots, set to every day, all day.",
    },
    "StorageSchedule.Snapshot.Motion": {
        "label": "Snapshot - motion (24x7)",
        "group": "Snapshot schedule",
        "help": "Motion-triggered snapshots, set to every day, all day.",
    },
}


class SchemaError(ValueError):
    """Raised when a section, field, or value is not allowed."""


def _spec(
    kind: str,
    label: str,
    writable: bool = True,
    secret: bool = False,
    choices: Optional[Iterable[str]] = None,
    minimum: Optional[float] = None,
    maximum: Optional[float] = None,
    pattern: Optional[re.Pattern] = None,
    group: str = "",
    dangerous: bool = False,
    help_text: str = "",
    max_length: int = MAX_TEXT,
    unit: str = "",
    step: Optional[float] = None,
    fractional: bool = False,
) -> Dict[str, Any]:
    return {
        "type": kind,
        "label": label,
        "writable": bool(writable),
        "secret": bool(secret),
        "choices": list(choices or []),
        "min": minimum,
        "max": maximum,
        "pattern": pattern,
        "group": group,
        "dangerous": bool(dangerous),
        "help": help_text,
        "max_length": max_length,
        "unit": unit,
        "step": step,
        "fractional": bool(fractional),
    }


def _readonly(label: str, group: str = "") -> Dict[str, Any]:
    return _spec("text", label, writable=False, group=group)


def dhcp_controller(name: str, key: str) -> Optional[str]:
    """Return the DHCP key controlling ``key`` (IP/mask/gateway), or None."""
    if name != "Network":
        return None
    match = DHCP_DEPENDENT_RE.match(key)
    if not match:
        return None
    return "Network.{}.DhcpEnable".format(match.group(1))


def truthy(value: Any) -> bool:
    return str(value if value is not None else "").strip().lower() in (
        "true",
        "1",
        "yes",
        "on",
    )


def field_disabled(
    name: str, key: str, values: Dict[str, str]
) -> bool:
    """True when ``key`` is controlled by DHCP and DHCP is enabled."""
    controller = dhcp_controller(name, key)
    if not controller:
        return False
    return truthy((values or {}).get(controller))


def _network_spec(key: str) -> Dict[str, Any]:
    if key.startswith("Network.bond0."):
        return _readonly("Bonding interface (inert)", "bond0")
    if key == "Network.DefaultInterface":
        return _spec(
            "text",
            "Default interface",
            group="Network",
            dangerous=True,
            help_text="Changing this may disconnect the camera.",
        )
    if key == "Network.Domain":
        return _spec("text", "Domain", group="Network")
    if key == "Network.Hostname":
        return _spec(
            "text",
            "Hostname",
            group="Network",
            pattern=HOSTNAME_RE,
            dangerous=True,
        )

    match = re.match(r"^Network\.([A-Za-z0-9_]+)\.DnsServers\[(\d+)\]$", key)
    if match:
        interface, index = match.group(1), match.group(2)
        return _spec(
            "ip",
            "DNS server {}".format(int(index) + 1),
            group=interface,
            dangerous=True,
        )

    match = re.match(r"^Network\.([A-Za-z0-9_]+)\.([A-Za-z0-9_]+)$", key)
    if not match:
        return _readonly("Unknown network field")
    interface, field = match.group(1), match.group(2)
    dangerous = field in DANGEROUS_NETWORK_FIELDS
    if field in ("DhcpEnable", "Enable", "EnableDhcpReservedIP", "DnsAutoGet", "Bonding"):
        if field == "Bonding":
            return _spec(
                "boolean", "Bonding", writable=False, group=interface
            )
        return _spec(
            "boolean",
            field.replace("Dhcp", "DHCP ").replace("Dns", "DNS "),
            group=interface,
            dangerous=dangerous,
        )
    if field in ("IPAddress", "SubnetMask", "DefaultGateway"):
        labels = {
            "IPAddress": "IP address",
            "SubnetMask": "Subnet mask",
            "DefaultGateway": "Default gateway",
        }
        return _spec("ip", labels[field], group=interface, dangerous=dangerous)
    if field == "MTU":
        return _spec(
            "number", "MTU", group=interface, minimum=576, maximum=9000
        )
    if field in ("PhysicalAddress", "Type"):
        return _spec(
            "text", field.replace("PhysicalAddress", "MAC address"),
            writable=False,
            group=interface,
        )
    if field == "NetMode":
        return _spec("text", "Network mode", group=interface)
    return _spec("text", field, group=interface)


def _nas_spec(key: str) -> Dict[str, Any]:
    match = re.match(r"^NAS\[(\d+)\]\.([A-Za-z0-9_]+)$", key)
    if not match:
        return _readonly("Unknown NAS field")
    index, field = int(match.group(1)), match.group(2)
    group = "NAS[{}]".format(index)
    if field == "Enable":
        return _spec("boolean", "Enable", group=group, dangerous=True)
    if field == "Protocol":
        return _spec(
            "select",
            "Protocol",
            choices=("FTP", "NFS", "ISCSI", "SMB"),
            group=group,
            dangerous=True,
        )
    if field == "Port":
        return _spec(
            "number", "Port", minimum=1, maximum=65535, group=group
        )
    if field == "Password":
        return _spec(
            "password",
            "Password",
            secret=True,
            group=group,
            dangerous=True,
            help_text="Leave blank to keep the current password.",
        )
    if field == "TimeOut":
        return _spec(
            "number", "Timeout", minimum=0, maximum=3600, group=group
        )
    labels = {
        "Address": "Address",
        "Directory": "Directory",
        "UserName": "Username",
        "CharacterEncoding": "Character encoding",
        "Name": "Name",
    }
    return _spec(
        "text",
        labels.get(field, field),
        group=group,
        dangerous=field in ("Address", "Directory", "UserName"),
    )


def _ntp_spec(key: str) -> Dict[str, Any]:
    if key == "NTP.Enable":
        return _spec("boolean", "Enable", group="NTP")
    if key == "NTP.Address":
        return _spec("text", "Server", group="NTP")
    if key == "NTP.Port":
        return _spec("number", "Port", minimum=1, maximum=65535, group="NTP")
    if key == "NTP.TimeZone":
        return _spec("number", "Time zone", minimum=0, maximum=32, group="NTP")
    if key == "NTP.UpdatePeriod":
        return _spec(
            "number", "Update period", minimum=0, maximum=1440, group="NTP"
        )
    return _readonly("Unknown NTP field", "NTP")


def _auto_maintain_spec(key: str) -> Dict[str, Any]:
    match = re.match(
        r"^AutoMaintain\.Auto(Open|Reboot|Shut|Shutdown|StartUp)"
        r"(Day|Hour|Minute|Enable)$",
        key,
    )
    if not match:
        return _readonly("Unknown auto-maintain field")
    action, field = match.group(1), match.group(2)
    group = AUTO_MAINTAIN_GROUPS[action]
    if field == "Enable":
        return _spec("boolean", "Enable", group=group)
    if field == "Day":
        return _spec("number", "Day", minimum=-1, maximum=7, group=group)
    if field == "Hour":
        return _spec("number", "Hour", minimum=0, maximum=23, group=group)
    return _spec("number", "Minute", minimum=0, maximum=59, group=group)


def _encode_spec(key: str) -> Dict[str, Any]:
    match = re.match(
        r"^Encode\[(\d+)\]\.(MainFormat|ExtraFormat|SnapFormat)"
        r"\[(\d+)\]\.(.+)$",
        key,
    )
    if not match:
        return _readonly("Unknown encode field")
    channel, fmt, index, field = (
        int(match.group(1)),
        match.group(2),
        int(match.group(3)),
        match.group(4),
    )
    if fmt == "SnapFormat":
        group = SNAPSHOT_GROUP_LABELS.get(
            index, "Snapshot ({})".format(index)
        )
    elif fmt == "ExtraFormat" and index == 0:
        group = "Sub stream (Extra format 0)"
    else:
        group = "{} {}".format(ENCODE_FORMATS[fmt], index)
    if channel:
        group = "Channel {} {}".format(channel, group)
    if fmt == "SnapFormat" and field == "Video.FPS":
        snapshot_type = SNAPSHOT_TYPE_LABELS.get(
            index, "snapshot {}".format(index)
        )
        return _spec(
            "number",
            "Interval (seconds)",
            minimum=SNAPSHOT_INTERVAL_FPS_MIN,
            maximum=SNAPSHOT_INTERVAL_FPS_MAX,
            group=group,
            help_text=(
                "Seconds between camera-generated snapshots for the {} "
                "snapshot type; not the video I-frame interval.".format(
                    snapshot_type
                )
            ),
            unit=SNAPSHOT_INTERVAL_UNIT,
            step=0.001,
            fractional=True,
        )
    writable = {
        "VideoEnable",
        "Video.resolution",
        "Video.FPS",
        "Video.BitRate",
        "Video.BitRateControl",
        "Video.Compression",
        "Video.Profile",
        "Video.GOP",
        "Video.Quality",
        "Video.MaxBitrate",
        "Video.Priority",
        "AudioEnable",
        "Audio.Bitrate",
        "Audio.Compression",
        "Audio.Frequency",
        "Audio.Depth",
        "Audio.Pack",
        "Audio.Mode",
    }
    if field not in writable:
        return _readonly(field, group)
    if field in ("VideoEnable", "AudioEnable"):
        return _spec("boolean", field.replace("Enable", " enable"), group=group)
    if field == "Video.resolution":
        return _spec(
            "text",
            "Image size" if fmt == "SnapFormat" else "Resolution",
            group=group,
            pattern=RESOLUTION_RE,
            help_text="Widthxheight, for example 1920x1080.",
        )
    if field in ("Video.FPS", "Video.GOP", "Video.Quality"):
        limits = {
            "Video.FPS": (1, 60),
            "Video.GOP": (1, 600),
            "Video.Quality": (1, 6),
        }
        low, high = limits[field]
        return _spec(
            "number", field.split(".", 1)[1], minimum=low, maximum=high,
            group=group,
        )
    if field in ("Video.BitRate", "Video.MaxBitrate", "Audio.Bitrate"):
        return _spec(
            "number",
            field.split(".", 1)[1],
            minimum=8,
            maximum=65536,
            group=group,
        )
    if field == "Video.BitRateControl":
        return _spec("text", "Bit rate control", group=group)
    if field == "Video.Compression":
        return _spec("text", "Compression", group=group)
    if field == "Video.Profile":
        return _spec("text", "Profile", group=group)
    if field in ("Video.Priority", "Audio.Frequency", "Audio.Depth"):
        return _spec(
            "number", field.split(".", 1)[1], minimum=0, maximum=100000,
            group=group,
        )
    return _spec("text", field.split(".", 1)[1], group=group)


def _general_spec(key: str) -> Dict[str, Any]:
    if key == "General.LocalNo":
        return _readonly(
            "Local device number (fixed)",
            "Device",
        )
    if key == "General.MachineName":
        return _spec(
            "text",
            "Machine name",
            group="Device",
            help_text=(
                "Device name reported by the camera. Pano identifies cameras "
                "by IP, so this is cosmetic."
            ),
            max_length=64,
        )
    if key == "General.LockLoginEnable":
        return _spec(
            "boolean",
            "Failed-login lockout",
            group="Login lockout",
            dangerous=True,
            help_text=(
                "Disabling removes brute-force protection for the camera."
            ),
        )
    if key == "General.LockLoginTimes":
        return _spec(
            "number",
            "Attempts before lockout",
            minimum=3,
            maximum=10,
            group="Login lockout",
            dangerous=True,
            help_text=(
                "Failed logins allowed before the camera locks out. Must be "
                "between 3 and 10; the camera rejects General writes when it "
                "is outside this range."
            ),
        )
    if key == "General.LoginFailLockTime":
        return _spec(
            "number",
            "Lockout duration (seconds)",
            minimum=0,
            maximum=86400,
            group="Login lockout",
            dangerous=True,
            help_text=(
                "How long the camera stays locked out once tripped. "
                "0 may disable the lockout."
            ),
        )
    if key == "General.LoginFailLoginTime":
        return _spec(
            "number",
            "Failure counting window (seconds)",
            minimum=0,
            maximum=86400,
            group="Login lockout",
            dangerous=True,
            help_text=(
                "Window in which failed logins are counted toward the "
                "lockout threshold."
            ),
        )
    if key == "General.MaxOnlineTime":
        return _spec(
            "number",
            "Maximum session length (seconds)",
            minimum=0,
            maximum=86400,
            group="Login lockout",
            dangerous=True,
            help_text=(
                "Maximum web session length. Only newer firmware reports it."
            ),
        )
    return _readonly("Read-only general field", "General")


def _motion_spec(key: str) -> Dict[str, Any]:
    if key == "MotionDetect[0].Enable":
        return _spec("boolean", "Enable", group="Motion")
    if key == "MotionDetect[0].Level":
        return _spec(
            "number", "Level (1-6 sensitivity)", minimum=1, maximum=6,
            group="Motion",
        )
    return _readonly("Read-only motion field", "Motion")


def _storage_schedule_spec(key: str) -> Dict[str, Any]:
    field = STORAGE_SCHEDULE_FIELDS.get(key)
    if field is None:
        return _readonly("Read-only storage schedule field", "Storage schedule")
    return _spec(
        "boolean",
        field["label"],
        group=field["group"],
        help_text=field["help"],
    )


def field_spec(name: str, key: str) -> Optional[Dict[str, Any]]:
    if name not in SECTIONS:
        raise SchemaError("unknown configuration section: {}".format(name))
    if name == "General":
        return _general_spec(key)
    if name == "Network":
        return _network_spec(key)
    if name == "NAS":
        return _nas_spec(key)
    if name == "NTP":
        return _ntp_spec(key)
    if name == "AutoMaintain":
        return _auto_maintain_spec(key)
    if name == "Encode":
        return _encode_spec(key)
    if name == "MotionDetect":
        return _motion_spec(key)
    if name == "StorageSchedule":
        return _storage_schedule_spec(key)
    return None


def _natural_key(value: str) -> List[Any]:
    return [
        int(part) if part.isdigit() else part
        for part in re.split(r"(\d+)", value)
    ]


def is_ip2m_842(model: Optional[str]) -> bool:
    return "ip2m-842" in str(model or "").lower()


def _format_number(value: float) -> str:
    text = "{:.6f}".format(value).rstrip("0").rstrip(".")
    return text or "0"


def fps_to_interval(value: Any) -> str:
    """Return the display interval in seconds for a raw FPS string."""
    try:
        fps = float(str(value).strip())
    except (TypeError, ValueError):
        return str(value)
    if not math.isfinite(fps) or fps <= 0:
        return str(value)
    seconds = 1.0 / fps
    rounded = round(seconds)
    if abs(seconds - rounded) <= 0.01:
        return str(rounded)
    return _format_number(round(seconds, 3))


def interval_to_fps(value: Any) -> str:
    """Convert a display interval in seconds to raw FPS."""
    try:
        seconds = float(str(value).strip())
    except (TypeError, ValueError):
        raise SchemaError("expected a number of seconds, got {!r}".format(value))
    if not math.isfinite(seconds) or seconds <= 0:
        raise SchemaError("snapshot interval must be greater than zero")
    if (
        seconds < SNAPSHOT_INTERVAL_MIN_SECONDS
        or seconds > SNAPSHOT_INTERVAL_MAX_SECONDS
    ):
        raise SchemaError(
            "snapshot interval must be between {} and {} seconds".format(
                SNAPSHOT_INTERVAL_MIN_SECONDS,
                SNAPSHOT_INTERVAL_MAX_SECONDS,
            )
        )
    return _format_number(round(1.0 / seconds, 6))


def display_to_raw(name: str, key: str, value: Any) -> Any:
    spec = field_spec(name, key)
    if spec and spec.get("unit") == SNAPSHOT_INTERVAL_UNIT:
        return interval_to_fps(value)
    return value


def display_value(name: str, key: str, value: Any) -> Any:
    if value is None or value == "":
        return value
    try:
        spec = field_spec(name, key)
    except SchemaError:
        return value
    if spec and spec.get("unit") == SNAPSHOT_INTERVAL_UNIT:
        return fps_to_interval(value)
    return value


def values_equal(name: str, key: str, left: Any, right: Any) -> bool:
    if left == right:
        return True
    if left is None or right is None or left == "" or right == "":
        return False
    try:
        spec = field_spec(name, key)
    except SchemaError:
        return False
    if spec and spec.get("unit") == SNAPSHOT_INTERVAL_UNIT:
        try:
            return math.isclose(
                float(str(left)), float(str(right)), rel_tol=0.0, abs_tol=1e-9
            )
        except (TypeError, ValueError):
            return False
    return False


def ui_field_visible(
    name: str, key: str, model: Optional[str] = None, ui: bool = True
) -> bool:
    """Whether ``key`` belongs in the editable console form.

    The raw viewer, mirror, and backups stay complete; this only trims the
    form. Audio fields are always hidden from the form (audio is inert on this
    fleet). Snapshot types keep Image size, Quality, and the snapshot interval;
    other snapshot encode keys stay raw-only. On the IP2M-842, alternate
    `MainFormat`/`ExtraFormat` profiles (index 1+) are hidden because only
    index 0 is live; all three `SnapFormat` indices are live snapshot types.
    """
    if not ui:
        return True
    if name != "Encode":
        return True
    if AUDIO_FIELD_RE.search(key):
        return False
    match = ENCODE_PROFILE_RE.match(key)
    if not match:
        return True
    fmt, index = match.group(1), int(match.group(2))
    if fmt == "SnapFormat":
        field = key[match.end():].lstrip(".")
        if field not in ("Video.resolution", "Video.Quality", "Video.FPS"):
            return False
    if is_ip2m_842(model) and index >= 1 and fmt != "SnapFormat":
        return False
    return True


def fields_for(
    name: str,
    values: Dict[str, str],
    model: Optional[str] = None,
    ui: bool = False,
) -> List[Dict[str, Any]]:
    if name not in SECTIONS:
        raise SchemaError("unknown configuration section: {}".format(name))
    fields: List[Dict[str, Any]] = []
    for key in sorted(values, key=_natural_key):
        spec = field_spec(name, key)
        if not spec or not spec["writable"]:
            continue
        if not ui_field_visible(name, key, model, ui=ui):
            continue
        value = values.get(key)
        secret = bool(spec["secret"])
        controller = dhcp_controller(name, key)
        display = value
        minimum = spec["min"]
        maximum = spec["max"]
        if spec.get("unit") == SNAPSHOT_INTERVAL_UNIT:
            display = None if value in (None, "") else fps_to_interval(value)
            minimum = SNAPSHOT_INTERVAL_MIN_SECONDS
            maximum = SNAPSHOT_INTERVAL_MAX_SECONDS
        item = {
            "key": key,
            "label": spec["label"],
            "type": spec["type"],
            "group": spec["group"],
            "choices": spec["choices"],
            "min": minimum,
            "max": maximum,
            "step": spec["step"],
            "dangerous": spec["dangerous"],
            "help": spec["help"],
            "secret": secret,
            "has_value": bool(value),
            "value": None if secret else display,
            "controlled_by": controller,
            "disabled": bool(controller)
            and field_disabled(name, key, values),
        }
        if spec.get("unit") == SNAPSHOT_INTERVAL_UNIT:
            item["unit"] = "seconds"
            item["raw_value"] = value
        fields.append(item)
    return fields


def redacted_keys(name: str, values: Dict[str, str]) -> List[str]:
    keys: List[str] = []
    for key in sorted(values, key=_natural_key):
        spec = field_spec(name, key)
        if spec and spec["secret"] and values.get(key):
            keys.append(key)
    return keys


def section_for_key(key: str) -> str:
    """Return the allowlisted section that owns a flat configuration key."""
    if not isinstance(key, str) or not key:
        raise SchemaError("configuration key must be a non-empty string")
    matches = [
        name
        for name in SECTIONS
        if key == name
        or key.startswith(name + ".")
        or key.startswith(name + "[")
    ]
    if not matches:
        raise SchemaError("unknown configuration section for key: {}".format(key))
    return max(matches, key=len)


def section_info(name: str) -> Dict[str, Any]:
    if name not in SECTIONS:
        raise SchemaError("unknown configuration section: {}".format(name))
    return {
        "name": name,
        "title": SECTION_TITLES.get(name, name),
        "writable": True,
        "dangerous": name in DANGEROUS_SECTIONS,
        "confirm_text": CONFIRM_PHRASES.get(name),
        "warning": SECTION_WARNINGS.get(name),
    }


def all_sections() -> List[Dict[str, Any]]:
    return [section_info(name) for name in SECTIONS]


def _normalize_bool(value: Any) -> str:
    if isinstance(value, bool):
        return "true" if value else "false"
    text = str(value).strip().lower()
    if text in ("1", "true", "yes", "on"):
        return "true"
    if text in ("0", "false", "no", "off"):
        return "false"
    raise SchemaError("expected true or false, got {!r}".format(value))


def normalize_value(spec: Dict[str, Any], value: Any) -> Optional[str]:
    kind = spec["type"]
    secret = bool(spec["secret"])
    if secret and (value is None or value == "" or value == "<redacted>"):
        return None
    if value is None:
        raise SchemaError("value is required")
    if kind == "boolean":
        return _normalize_bool(value)
    if kind == "number":
        if spec.get("fractional"):
            try:
                number = float(str(value).strip())
            except (TypeError, ValueError):
                raise SchemaError("expected a number, got {!r}".format(value))
            if not math.isfinite(number):
                raise SchemaError("expected a finite number, got {!r}".format(value))
            if spec["min"] is not None and number < spec["min"]:
                raise SchemaError(
                    "value must be at least {}".format(spec["min"])
                )
            if spec["max"] is not None and number > spec["max"]:
                raise SchemaError(
                    "value must be at most {}".format(spec["max"])
                )
            return _format_number(number)
        try:
            number = int(str(value).strip(), 10)
        except (TypeError, ValueError):
            raise SchemaError("expected an integer, got {!r}".format(value))
        if spec["min"] is not None and number < spec["min"]:
            raise SchemaError(
                "value must be at least {}".format(spec["min"])
            )
        if spec["max"] is not None and number > spec["max"]:
            raise SchemaError(
                "value must be at most {}".format(spec["max"])
            )
        return str(number)
    if kind == "ip":
        try:
            return str(ipaddress.ip_address(str(value).strip()))
        except ValueError:
            raise SchemaError("expected an IP address, got {!r}".format(value))
    text = str(value)
    if not secret:
        text = text.strip()
    if "\r" in text or "\n" in text or "\x00" in text:
        raise SchemaError("value must not contain line breaks")
    if len(text) > int(spec.get("max_length") or MAX_TEXT):
        raise SchemaError("value is too long")
    if not secret and not text:
        raise SchemaError("value must not be empty")
    if kind == "select" and text not in spec["choices"]:
        raise SchemaError(
            "expected one of: {}".format(", ".join(spec["choices"]))
        )
    pattern = spec.get("pattern")
    if pattern is not None and not pattern.match(text):
        raise SchemaError("value has an invalid format")
    return text
