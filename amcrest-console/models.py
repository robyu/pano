#!/usr/bin/env python3
"""Shared camera connection settings.

``CameraConfig`` is the single source of defaults for host/port/auth/timeout/
request delay. Both the CLI and the web server build clients from it so their
defaults cannot drift.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Dict, Mapping, Optional, Union

from camera import CameraClient


@dataclass(frozen=True)
class CameraConfig:
    host: str
    port: int = 80
    auth: str = "auto"
    model: Optional[str] = None
    timeout: float = 20.0
    request_delay: float = 0.0

    @classmethod
    def from_mapping(
        cls, value: Union["CameraConfig", Mapping[str, Any]]
    ) -> "CameraConfig":
        if isinstance(value, cls):
            return value
        return cls(
            host=value.get("host"),
            port=int(value.get("port", 80)),
            auth=str(value.get("auth", "auto")),
            model=value.get("model") or None,
            timeout=float(value.get("timeout", 20.0)),
            request_delay=float(value.get("request_delay", 0.0)),
        )

    @classmethod
    def from_args(
        cls, args: Any, host: Optional[str] = None
    ) -> "CameraConfig":
        model = args.model or None
        request_delay = args.request_delay
        if request_delay is None:
            request_delay = (
                0.0 if model and "ip2m" not in model.lower() else 1.0
            )
        return cls(
            host=str(host or getattr(args, "ip", "")),
            port=int(args.camera_port),
            auth=str(args.auth),
            model=model,
            timeout=float(args.timeout),
            request_delay=float(request_delay),
        )

    def to_mapping(self) -> Dict[str, Any]:
        return {
            "host": self.host,
            "port": self.port,
            "auth": self.auth,
            "model": self.model,
            "timeout": self.timeout,
            "request_delay": self.request_delay,
        }

    def to_client(
        self,
        user: str,
        password: str,
        logger: Any = None,
        client_factory: Any = None,
    ) -> CameraClient:
        factory = client_factory or CameraClient
        return factory(
            self.host,
            int(self.port),
            user,
            password,
            timeout=float(self.timeout),
            auth=str(self.auth),
            model=self.model or None,
            request_delay=float(self.request_delay),
            logger=logger,
        )
