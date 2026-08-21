from __future__ import annotations

import shutil
import subprocess


DEFAULT_PACKAGE_ALLOWLIST = {
    "virtualbox": "Oracle.VirtualBox",
    "vscode": "Microsoft.VisualStudioCode",
    "git": "Git.Git",
    "python311": "Python.Python.3.11",
}


class PackageAgent:
    """Explicitly approved, allowlisted winget package installer."""
    def __init__(self, enabled: bool = False, allowlist: dict | None = None):
        self.enabled = enabled
        self.allowlist = dict(DEFAULT_PACKAGE_ALLOWLIST)
        self.allowlist.update(allowlist or {})
        self.winget = shutil.which('winget') or shutil.which('winget.exe')

    def install(self, alias: str) -> str:
        if not self.enabled:
            raise RuntimeError('Package Agent devre dışı.')
        package_id = self.allowlist.get((alias or '').lower())
        if not package_id:
            raise RuntimeError('Paket allowlist içinde değil.')
        if not self.winget:
            raise RuntimeError('winget bulunamadı.')
        cp = subprocess.run([
            self.winget,'install','--id',package_id,'--exact','--accept-package-agreements','--accept-source-agreements','--disable-interactivity'
        ],capture_output=True,text=True,timeout=1200,shell=False)
        text=((cp.stdout or '')+'\n'+(cp.stderr or '')).strip()
        if cp.returncode not in {0,-1978335189}: # package may already be installed depending on winget version
            raise RuntimeError(text[-4000:] or f'winget exit={cp.returncode}')
        return text[-12000:]
