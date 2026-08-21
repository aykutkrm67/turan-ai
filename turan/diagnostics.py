from __future__ import annotations

import importlib.util
import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

from .config import Settings
from .regression import run_regression_suite


def line(label, status, detail=''):
    mark={'PASS':'[PASS]','WARN':'[WARN]','FAIL':'[FAIL]'}.get(status,'[....]')
    return f"{mark} {label}" + (f" - {detail}" if detail else '')


def run(home=None, hardware=False) -> tuple[bool,str]:
    s=Settings(home); rows=[]; ok=True
    package_home=Path(__file__).resolve().parents[1]
    source_home=s.home if (s.home/'turan').exists() and (s.home/'tests').exists() else package_home

    cp=subprocess.run([sys.executable,'-m','compileall','-q',str(source_home/'turan')],capture_output=True,text=True,shell=False)
    if cp.returncode==0: rows.append(line('Python syntax','PASS'))
    else: ok=False; rows.append(line('Python syntax','FAIL',(cp.stderr or cp.stdout)[-500:]))

    with tempfile.TemporaryDirectory(prefix='turan_diag_runtime_') as td:
        reg=run_regression_suite(source_home, runtime_home=Path(td), timeout_per_file=180, workers=1)
    if reg.get('pass'):
        rows.append(line('Regression suite','PASS',f"{reg.get('tests',0)} tests / {reg.get('files',0)} files passed in {reg.get('seconds',0)}s"))
    else:
        ok=False
        fail_log=s.paths.logs/'regression_failure.txt'
        fail_log.parent.mkdir(parents=True,exist_ok=True)
        fail_log.write_text(str(reg.get('output') or reg),encoding='utf-8',errors='replace')
        names=[str(x.get('file')) for x in (reg.get('failures') or [])[:5]]
        rows.append(line('Regression suite','FAIL',', '.join(names) or 'unknown regression failure'))
        rows.append(line('Regression full log','WARN',str(fail_log)))

    ollama_exe=shutil.which('ollama')
    if not ollama_exe: rows.append(line('Ollama CLI','WARN','PATH içinde bulunamadı; uygulama kuruluysa yeniden oturum aç.'))
    else:
        try:
            p=subprocess.run([ollama_exe,'list'],capture_output=True,text=True,timeout=10,shell=False)
            if p.returncode==0:
                missing=[m for m in s.get('models',{}).values() if m and m not in (p.stdout or '')]
                rows.append(line('Ollama CLI','PASS'))
                rows.append(line('Configured models','PASS' if not missing else 'WARN','eksik: '+', '.join(missing) if missing else 'UI/SMART/CODE/VISION/REVIEWER bulundu'))
            else: rows.append(line('Ollama CLI','WARN',(p.stderr or '')[-300:]))
        except Exception as exc: rows.append(line('Ollama CLI','WARN',str(exc)))

    optional={'playwright':'Browser validator','PIL':'Screen capture','cv2':'Camera','pyautogui':'Desktop/Game input','pywinauto':'Windows UI Automation','sounddevice':'Microphone','vosk':'Offline speech','pyttsx3':'TTS','psutil':'System metrics'}
    for mod,label in optional.items():
        present=bool(importlib.util.find_spec(mod))
        rows.append(line(label,'PASS' if present else 'WARN','kurulu' if present else 'opsiyonel paket yok'))
    vbox=shutil.which('VBoxManage') or shutil.which('VBoxManage.exe')
    if not vbox and os.name=='nt':
        for cand in (r'C:\Program Files\Oracle\VirtualBox\VBoxManage.exe', r'C:\Program Files (x86)\Oracle\VirtualBox\VBoxManage.exe'):
            if Path(cand).exists(): vbox=cand; break
    rows.append(line('VirtualBox/VBoxManage','PASS' if vbox else 'WARN',str(vbox) if vbox else 'kurulu degil veya PATH disinda'))

    if hardware:
        if importlib.util.find_spec('cv2'):
            try:
                import cv2
                cap=cv2.VideoCapture(int(s.get('features.vision.camera_index',0))); good,frame=cap.read(); cap.release()
                rows.append(line('Camera frame','PASS' if good else 'WARN','kare alındı' if good else 'kamera kapalı/izin yok'))
            except Exception as exc: rows.append(line('Camera frame','WARN',str(exc)))
        if importlib.util.find_spec('sounddevice'):
            try:
                import sounddevice as sd
                devices=[d for d in sd.query_devices() if int(d.get('max_input_channels',0))>0]
                rows.append(line('Microphone devices','PASS' if devices else 'WARN',f'{len(devices)} input device'))
            except Exception as exc: rows.append(line('Microphone devices','WARN',str(exc)))

    rows.append('')
    rows.append('CORE RESULT: '+('PASS' if ok else 'FAIL'))
    rows.append('Not: Kamera/mikrofon/game gerçek donanım davranışı Windows makinesinde ayrıca doğrulanır.')
    return ok,'\n'.join(rows)


if __name__=='__main__':
    hardware='--hardware' in sys.argv
    ok,text=run(hardware=hardware)
    print(text, flush=True)
    # Regression/browser helpers are isolated and cleaned by turan.regression.
    # A defensive hard exit keeps the diagnostics CLI deterministic even if an
    # optional third-party library leaves a non-daemon shutdown thread behind.
    os._exit(0 if ok else 1)
