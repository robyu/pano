#!/usr/bin/env python3
"""Assemble and persist per-camera configuration mirrors and backups.

Both the CLI (``console.py``) and the web server (``server.py``) need the same
document shapes. ``MirrorStore`` owns that assembly so the two entry points
cannot drift.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

import config_document
import mask
import models
import state
from camera import CameraError


class MirrorStore:
    def __init__(
        self,
        state_path: Optional[Path],
        camera_config: Dict[str, Any],
        backup_dir: Optional[Path] = None,
        ui: bool = False,
    ) -> None:
        self.state_path = Path(state_path) if state_path else None
        self.camera_config = camera_config or {}
        self.backup_dir = Path(backup_dir) if backup_dir else None
        self.ui = bool(ui)
        self.name = str(
            models.CameraConfig.from_mapping(self.camera_config).host or "camera"
        )

    def _config(self) -> models.CameraConfig:
        return models.CameraConfig.from_mapping(self.camera_config)

    def camera_meta(
        self, client: Optional[Any] = None
    ) -> Dict[str, Any]:
        """Mirror/backup metadata, reusing the model and firmware already known."""
        mirror = self.load_mirror()
        previous = (mirror or {}).get("camera") or {}
        config = self._config()
        model = config.model or previous.get("model")
        firmware = previous.get("firmware")
        if isinstance(self.camera_config, dict):
            firmware = self.camera_config.get("firmware") or firmware
        if client is not None and (not model or not firmware):
            try:
                identity = client.identity()
                magic = identity.get("magic") or {}
                device = magic.get("getDeviceType") or {}
                software = magic.get("getSoftwareVersion") or {}
                model = model or (
                    device.get("type")
                    or device.get("deviceType")
                    or device.get("DeviceType")
                )
                firmware = firmware or software.get("version")
            except CameraError:
                pass
        return {
            "name": config.host,
            "host": config.host,
            "port": config.port,
            "model": model,
            "firmware": firmware,
        }

    def load_mirror(self) -> Optional[Dict[str, Any]]:
        if self.state_path is None:
            return None
        return state.load(self.state_path)

    def mirror_configuration(self) -> Dict[str, Any]:
        mirror = self.load_mirror()
        return (mirror or {}).get("configuration") or {}

    def _save(
        self,
        configuration: Dict[str, Any],
        verified: bool = True,
        stale: bool = False,
        last_apply: Optional[str] = None,
    ) -> Dict[str, Any]:
        doc = state.new_mirror(
            self.camera_meta(),
            configuration,
            stale=stale,
            verified=verified,
            last_apply=last_apply,
        )
        if self.state_path is not None:
            state.save(self.state_path, doc)
        return doc

    def save_section(
        self,
        name: str,
        values: Dict[str, str],
        duplicates: Optional[List[str]] = None,
        verified: bool = True,
        last_apply: Optional[str] = None,
        stale: bool = False,
        raw_tables: Optional[Dict[str, Any]] = None,
        raw_values: Optional[Dict[str, Any]] = None,
    ) -> Dict[str, Any]:
        configuration = dict(self.mirror_configuration())
        configuration[config_document.configuration_key(name)] = (
            config_document.section_payload(
                name,
                values,
                duplicates=duplicates,
                stale=stale,
                model=self._config().model if self.ui else None,
                ui=self.ui,
                raw_tables=raw_tables,
                raw_values=raw_values,
            )
        )
        return self._save(
            configuration,
            verified=verified,
            stale=stale,
            last_apply=last_apply,
        )

    def save_configuration(
        self,
        configuration: Dict[str, Any],
        verified: bool = True,
        stale: bool = False,
        last_apply: Optional[str] = None,
    ) -> Dict[str, Any]:
        return self._save(
            dict(configuration or {}),
            verified=verified,
            stale=stale,
            last_apply=last_apply,
        )

    def build_motion(self, motion: Dict[str, Any]) -> Dict[str, Any]:
        result: Dict[str, Any] = {
            "enable": motion.get("enable"),
            "level": motion.get("level"),
            "legacy": None,
            "windows": [],
        }
        legacy = motion.get("legacy")
        if legacy and len(legacy) == mask.ROWS:
            try:
                values = [int(value) for value in legacy]
                rows = mask.decode(values)
            except (TypeError, ValueError) as error:
                raise CameraError(
                    "camera returned a malformed legacy motion mask: {}".format(
                        error
                    )
                )
            result["legacy"] = {
                "region_values": values,
                "rows": rows,
                "revision": mask.revision_from_regions(values),
                "ascii": mask.ascii(rows),
            }
        for window in motion.get("windows") or []:
            item = {
                "id": window.get("id"),
                "name": window.get("name"),
                "sensitive": window.get("sensitive"),
                "threshold": window.get("threshold"),
                "readonly": True,
            }
            regions = window.get("regions")
            if regions:
                try:
                    item["rows"] = mask.decode(
                        [int(value) for value in regions]
                    )
                except (mask.MaskError, TypeError, ValueError):
                    item["rows"] = None
            result["windows"].append(item)
        return result

    def save_motion(
        self,
        motion: Dict[str, Any],
        verified: bool = True,
        last_apply: Optional[str] = None,
        stale: bool = False,
    ) -> Dict[str, Any]:
        configuration = dict(self.mirror_configuration())
        configuration["MotionDetect"] = self.build_motion(motion)
        return self._save(
            configuration,
            verified=verified,
            stale=stale,
            last_apply=last_apply,
        )

    def backup_document(
        self,
        client: Any,
        use_mirror: bool = True,
        include_secrets: bool = False,
    ) -> Tuple[Dict[str, Any], List[Dict[str, str]]]:
        mirror = self.load_mirror() if use_mirror else None
        return config_document.read_document(
            client,
            self.camera_meta(),
            mirror=mirror,
            include_secrets=include_secrets,
        )

    def write_backup(
        self, client: Any
    ) -> Tuple[Path, Dict[str, Any]]:
        return config_document.write_backup(
            client,
            self.camera_meta(),
            self.backup_dir,
            str(self._config().host or ""),
        )

    def mirror_meta(
        self, doc: Optional[Dict[str, Any]] = None, stale: bool = False
    ) -> Dict[str, Any]:
        mirror = (doc or {}).get("mirror") or {}
        return {
            "path": str(self.state_path) if self.state_path else None,
            "updated": mirror.get("updated"),
            "last_apply": mirror.get("last_apply"),
            "stale": bool(stale or mirror.get("stale")),
        }
