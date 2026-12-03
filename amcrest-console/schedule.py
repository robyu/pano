#!/usr/bin/env python3
"""Storage-schedule codec for Dahua Record/Snap RPC2 tables.

The console exposes four synthetic toggles but the camera stores a weekly
``TimeSection`` table per table type. This module converts between the two and
is free of camera/network side effects.
"""

from __future__ import annotations

from typing import Any, Dict, List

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


def time_section_mask(value: Any) -> int:
    """Return the leading bitmask from a Dahua ``TimeSection`` value."""
    text = str(value if value is not None else "").strip()
    if not text:
        return 0
    try:
        return int(text.split()[0], 10)
    except (ValueError, IndexError):
        return 0


def _storage_time_sections(table: Any, name: str) -> List[List[Any]]:
    from camera import CameraError

    if not isinstance(table, list) or not table or not isinstance(table[0], dict):
        raise CameraError("camera returned no {} channel".format(name))
    sections = table[0].get("TimeSection")
    if (
        not isinstance(sections, list)
        or len(sections) < STORAGE_SCHEDULE_DAYS
    ):
        raise CameraError(
            "camera returned an unexpected {} TimeSection table".format(name)
        )
    for day in sections[:STORAGE_SCHEDULE_DAYS]:
        if not isinstance(day, list) or not day:
            raise CameraError(
                "camera returned an unexpected {} TimeSection row".format(name)
            )
    return sections


def _storage_schedule_masks(
    table: Any, name: str
) -> Dict[str, bool]:
    """Derive the two console toggles from period 0 of every day."""
    sections = _storage_time_sections(table, name)
    masks = [
        time_section_mask(day[0])
        for day in sections[:STORAGE_SCHEDULE_DAYS]
    ]
    return {
        "General": all(
            mask & STORAGE_SCHEDULE_BIT_GENERAL for mask in masks
        ),
        "Motion": all(
            mask & STORAGE_SCHEDULE_BIT_MOTION for mask in masks
        ),
    }


def storage_schedule_values(
    record_table: Any, snap_table: Any
) -> Dict[str, str]:
    """Return the flat synthetic StorageSchedule values for both tables."""
    record = _storage_schedule_masks(record_table, STORAGE_SCHEDULE_RECORD)
    snap = _storage_schedule_masks(snap_table, STORAGE_SCHEDULE_SNAP)

    def flag(value: bool) -> str:
        return "true" if value else "false"

    return {
        "StorageSchedule.Recording.General": flag(record["General"]),
        "StorageSchedule.Recording.Motion": flag(record["Motion"]),
        "StorageSchedule.Snapshot.General": flag(snap["General"]),
        "StorageSchedule.Snapshot.Motion": flag(snap["Motion"]),
    }


def _flatten_config_node(prefix: str, value: Any, result: Dict[str, Any]) -> None:
    if isinstance(value, dict):
        for key, item in value.items():
            _flatten_config_node("{}.{}".format(prefix, key), item, result)
    elif isinstance(value, list):
        for index, item in enumerate(value):
            _flatten_config_node(
                "{}[{}]".format(prefix, index), item, result
            )
    else:
        result[prefix] = value


def flatten_storage_table(name: str, table: Any) -> Dict[str, Any]:
    """Flatten an RPC2 Record/Snap table into Dahua CGI-style keys."""
    result: Dict[str, Any] = {}
    _flatten_config_node(name, table, result)
    return result


def storage_schedule_raw_values(
    record_table: Any, snap_table: Any
) -> Dict[str, Any]:
    """Return the actual flat Record/Snap configuration items for display."""
    result = flatten_storage_table(STORAGE_SCHEDULE_RECORD, record_table)
    result.update(flatten_storage_table(STORAGE_SCHEDULE_SNAP, snap_table))
    return result


def build_storage_time_section(mask: int) -> List[List[str]]:
    """Build a canonical 7x6 full-day schedule for ``mask``.

    Only period 0 carries the mask; periods 1-5 are cleared. This matches the
    console's 24x7 model and the camera UI's full-week action.
    """
    active = "{} {}-{}".format(
        mask, STORAGE_SCHEDULE_START, STORAGE_SCHEDULE_END
    )
    inactive = "0 {}-{}".format(
        STORAGE_SCHEDULE_START, STORAGE_SCHEDULE_END
    )
    row = [active] + [inactive] * (STORAGE_SCHEDULE_PERIODS - 1)
    return [list(row) for _ in range(STORAGE_SCHEDULE_DAYS)]


def set_storage_schedule_mask(table: Any, name: str, mask: int) -> Any:
    """Replace the weekly TimeSection rows of an RPC2 Record/Snap table."""
    sections = _storage_time_sections(table, name)
    canonical = build_storage_time_section(mask)
    for index, row in enumerate(canonical):
        sections[index][:] = row
    return table


def _truthy(value: Any) -> bool:
    return str(value if value is not None else "").strip().lower() in (
        "true",
        "1",
        "yes",
        "on",
    )


def _storage_schedule_mask(
    values: Dict[str, str], prefix: str
) -> int:
    mask = 0
    if _truthy(values.get("StorageSchedule.{}.General".format(prefix))):
        mask |= STORAGE_SCHEDULE_BIT_GENERAL
    if _truthy(values.get("StorageSchedule.{}.Motion".format(prefix))):
        mask |= STORAGE_SCHEDULE_BIT_MOTION
    return mask
