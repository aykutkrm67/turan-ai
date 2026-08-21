from __future__ import annotations

import shutil
import subprocess
from pathlib import Path


class VirtualBoxAgent:
    """Fixed-command VirtualBox controller. No arbitrary VBoxManage passthrough."""
    def __init__(self, enabled: bool = False):
        self.enabled = enabled
        self.exe = self._find()

    @staticmethod
    def _find():
        direct = shutil.which('VBoxManage') or shutil.which('VBoxManage.exe')
        if direct: return Path(direct)
        candidates = [Path(r'C:\Program Files\Oracle\VirtualBox\VBoxManage.exe'), Path(r'C:\Program Files (x86)\Oracle\VirtualBox\VBoxManage.exe')]
        return next((p for p in candidates if p.exists()), None)

    def _run(self,args:list[str],timeout=30):
        if not self.enabled: raise RuntimeError('VirtualBox Agent devre dışı.')
        if not self.exe: raise RuntimeError('VBoxManage bulunamadı.')
        cp=subprocess.run([str(self.exe),*args],capture_output=True,text=True,timeout=timeout,shell=False)
        text=((cp.stdout or '')+'\n'+(cp.stderr or '')).strip()
        if cp.returncode!=0: raise RuntimeError(text[-2000:] or f'VBoxManage exit={cp.returncode}')
        return text

    def list_vms(self): return self._run(['list','vms'])
    def list_running(self): return self._run(['list','runningvms'])
    def start(self,name:str): return self._run(['startvm',name,'--type','gui'],timeout=60)
    def acpi_power(self,name:str): return self._run(['controlvm',name,'acpipowerbutton'])
    def snapshot(self,name:str,label:str): return self._run(['snapshot',name,'take',label,'--description','Turan AI controlled snapshot'],timeout=60)
    def restore(self,name:str,label:str): return self._run(['snapshot',name,'restore',label],timeout=60)
