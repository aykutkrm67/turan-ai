from __future__ import annotations

import ipaddress
import socket
from pathlib import Path
from urllib.parse import urlparse


class SecurityError(RuntimeError):
    pass


class Policy:
    SAFE_EXTENSIONS = {".py", ".txt", ".md", ".json", ".html", ".css", ".js", ".ts", ".tsx", ".jsx", ".csv", ".yaml", ".yml"}

    def __init__(self, workspace: Path):
        self.workspace = Path(workspace).resolve()
        self.workspace.mkdir(parents=True, exist_ok=True)

    def path(self, relative: str, *, allow_dir: bool = True) -> Path:
        raw = str(relative or "").replace("\\", "/").strip().lstrip("/")
        if not raw:
            return self.workspace
        target = (self.workspace / raw).resolve()
        try:
            target.relative_to(self.workspace)
        except Exception as exc:
            raise SecurityError("Workspace dışına çıkış engellendi.") from exc
        if target.suffix and target.suffix.lower() not in self.SAFE_EXTENSIONS:
            raise SecurityError(f"Dosya uzantısına izin yok: {target.suffix}")
        return target

    @staticmethod
    def public_http_url(url: str) -> str:
        p = urlparse((url or "").strip())
        if p.scheme not in {"http", "https"} or not p.hostname:
            raise SecurityError("Yalnızca http/https URL kabul edilir.")
        host = p.hostname.lower()
        if host in {"localhost", "127.0.0.1", "::1"}:
            raise SecurityError("Local/private hedef internet ajanında engellendi.")
        try:
            infos = socket.getaddrinfo(host, p.port or (443 if p.scheme == "https" else 80), proto=socket.IPPROTO_TCP)
            for info in infos[:4]:
                ip = ipaddress.ip_address(info[4][0])
                if ip.is_private or ip.is_loopback or ip.is_link_local or ip.is_reserved:
                    raise SecurityError("Private/yerel IP hedefi engellendi.")
        except SecurityError:
            raise
        except Exception:
            # DNS failure is handled by the network call itself.
            pass
        return p.geturl()
