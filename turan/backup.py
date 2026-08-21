from __future__ import annotations

import time
import zipfile
from pathlib import Path


class BackupManager:
    def __init__(self, home: Path):
        self.home = Path(home).resolve()
        self.backups = self.home / "backups"
        self.backups.mkdir(parents=True, exist_ok=True)

    def snapshot(self, label: str = "manual") -> Path:
        stamp = time.strftime("%Y%m%d_%H%M%S")
        out = self.backups / f"turan_{label}_{stamp}.zip"
        include = ["turan", "config", "memory"]
        with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as z:
            for name in include:
                root = self.home / name
                if not root.exists(): continue
                for p in root.rglob("*"):
                    if p.is_file() and "__pycache__" not in p.parts:
                        z.write(p, p.relative_to(self.home))
        return out

    def list(self) -> list[str]:
        return [str(p) for p in sorted(self.backups.glob("*.zip"), key=lambda p:p.stat().st_mtime, reverse=True)]
