from __future__ import annotations

import difflib
import hashlib
import os
import re
import shutil
import subprocess
import time
from pathlib import Path
from typing import Any


class SoftwareAgentError(RuntimeError):
    pass


class SoftwareAgent:
    """Local-first software discovery and approval-gated WinGet installation.

    The agent never installs by raw shell text and never accepts an arbitrary
    executable path from an LLM. Packages must resolve to an exact WinGet ID.
    Search/show/download are read/download stages; installation is a separate
    approval-gated stage orchestrated by TaskEngine.
    """

    def __init__(self, settings=None):
        self.settings = settings
        self.winget = shutil.which("winget") or shutil.which("winget.exe")

    def _get(self, key: str, default=None):
        try:
            return self.settings.get(key, default)
        except Exception:
            return default

    @staticmethod
    def _norm(text: str) -> str:
        text = str(text or "").lower()
        table = str.maketrans("çğıöşü", "cgiosu")
        text = text.translate(table)
        text = re.sub(r"[^a-z0-9.+# -]+", " ", text)
        return re.sub(r"\s+", " ", text).strip()

    @staticmethod
    def _run(args: list[str], timeout: int = 120) -> subprocess.CompletedProcess:
        return subprocess.run(
            args,
            text=True,
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            timeout=timeout,
            shell=False,
            errors="replace",
        )

    @staticmethod
    def _table_rows(text: str) -> list[list[str]]:
        lines = [x.rstrip() for x in str(text or "").splitlines()]
        start = -1
        for i, line in enumerate(lines):
            if re.fullmatch(r"[-\s]+", line) and line.count("-") >= 6:
                start = i + 1
                break
        if start < 0:
            return []
        out: list[list[str]] = []
        for line in lines[start:]:
            if not line.strip():
                continue
            cols = [c.strip() for c in re.split(r"\s{2,}", line.strip()) if c.strip()]
            if len(cols) >= 2:
                out.append(cols)
        return out

    @staticmethod
    def _candidate_from_cols(cols: list[str]) -> dict[str, Any] | None:
        # WinGet usually renders: Name | Id | Version | Match | Source.
        # Rather than depend on locale-specific headers, locate a package-id
        # looking token. Package IDs contain a dot in nearly all winget rows.
        pkg_idx = None
        for i, c in enumerate(cols[1:], 1):
            if re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9._+-]{2,}", c) and "." in c:
                pkg_idx = i
                break
        if pkg_idx is None:
            return None
        return {
            "name": cols[0],
            "id": cols[pkg_idx],
            "version": cols[pkg_idx + 1] if pkg_idx + 1 < len(cols) else "",
            "raw": cols,
        }

    def parse_search_output(self, text: str, requested: str) -> list[dict[str, Any]]:
        q = self._norm(requested)
        rows: list[dict[str, Any]] = []
        for cols in self._table_rows(text):
            item = self._candidate_from_cols(cols)
            if not item:
                continue
            label = self._norm(item["name"])
            pkg = self._norm(item["id"].replace(".", " "))
            seq = max(difflib.SequenceMatcher(None, q, label).ratio(), difflib.SequenceMatcher(None, q, pkg).ratio())
            q_tokens = set(q.split())
            tokens = set((label + " " + pkg).split())
            overlap = len(q_tokens & tokens) / max(1, len(q_tokens))
            prefix = 0.18 if label.startswith(q) or q.startswith(label) else 0.0
            exact = 0.28 if q == label else 0.0
            tail = self._norm(str(item["id"]).split(".")[-1])
            exact_id_tail = 0.24 if tail == q else 0.0
            variant_words = {"uwp", "store", "preview", "nightly", "beta", "alpha", "portable"}
            variant_penalty = 0.12 if any(v in set(label.split()) | set(pkg.split()) for v in variant_words) and not any(v in q.split() for v in variant_words) else 0.0
            item["score"] = round(max(0.0, min(1.0, seq * 0.65 + overlap * 0.35 + prefix + exact + exact_id_tail - variant_penalty)), 4)
            rows.append(item)
        return sorted(rows, key=lambda r: r["score"], reverse=True)

    def search_winget(self, name: str) -> dict[str, Any]:
        if not self.winget:
            return {"ok": False, "error": "winget bulunamadı", "candidates": []}
        cp = self._run([
            self.winget, "search", "--query", str(name), "--source", "winget",
            "--accept-source-agreements", "--disable-interactivity",
        ], timeout=90)
        rows = self.parse_search_output(cp.stdout or "", name)
        if cp.returncode != 0 and not rows:
            return {"ok": False, "error": (cp.stdout or "")[-3000:], "candidates": []}
        return {"ok": bool(rows), "candidates": rows[:8], "raw": (cp.stdout or "")[-10000:]}

    def show_winget(self, package_id: str) -> dict[str, Any]:
        if not self.winget:
            return {"ok": False, "error": "winget bulunamadı"}
        cp = self._run([
            self.winget, "show", "--id", package_id, "--exact", "--source", "winget",
            "--accept-source-agreements", "--disable-interactivity",
        ], timeout=90)
        text = cp.stdout or ""
        meta: dict[str, str] = {}
        for line in text.splitlines():
            if ":" not in line:
                continue
            k, v = line.split(":", 1)
            nk = self._norm(k)
            if nk in {"publisher", "yayimci", "publisher url", "yayimci url", "homepage", "ana sayfa", "author", "yazar", "description", "aciklama"}:
                meta[nk] = v.strip()[:1000]
        return {"ok": cp.returncode == 0, "id": package_id, "meta": meta, "raw": text[-12000:]}

    @staticmethod
    def sha256(path: Path) -> str:
        h = hashlib.sha256()
        with path.open("rb") as f:
            while True:
                chunk = f.read(1024 * 1024)
                if not chunk:
                    break
                h.update(chunk)
        return h.hexdigest()

    def _download(self, package_id: str, download_dir: Path) -> dict[str, Any]:
        if not self.winget:
            return {"ok": False, "error": "winget bulunamadı"}
        download_dir.mkdir(parents=True, exist_ok=True)
        before = {p.resolve() for p in download_dir.rglob("*") if p.is_file()}
        cp = self._run([
            self.winget, "download", "--id", package_id, "--exact", "--source", "winget",
            "--download-directory", str(download_dir), "--accept-source-agreements",
            "--disable-interactivity",
        ], timeout=1200)
        after = [p.resolve() for p in download_dir.rglob("*") if p.is_file()]
        new_files = [p for p in after if p not in before]
        # Some winget versions reuse an already downloaded file. If command
        # succeeded, include the newest likely installer/manifests.
        if not new_files and cp.returncode == 0:
            after.sort(key=lambda p: p.stat().st_mtime if p.exists() else 0, reverse=True)
            new_files = after[:5]
        files = []
        for p in new_files[:8]:
            try:
                size = p.stat().st_size
                digest = self.sha256(p) if size <= 2_500_000_000 else "skipped-large-file"
                files.append({"path": str(p), "size": size, "sha256": digest})
            except Exception as exc:
                files.append({"path": str(p), "error": str(exc)})
        return {
            "ok": cp.returncode == 0,
            "code": cp.returncode,
            "files": files,
            "output": (cp.stdout or "")[-8000:],
        }

    def prepare(self, name: str, download_dir: Path) -> dict[str, Any]:
        requested = re.sub(r"\s+", " ", str(name or "")).strip()[:120]
        if not requested:
            raise SoftwareAgentError("Program adı boş.")
        search = self.search_winget(requested)
        rows = list(search.get("candidates") or [])
        if not rows:
            return {
                "ok": False,
                "name": requested,
                "research_required": True,
                "error": search.get("error") or "WinGet kataloğunda doğrulanmış paket bulunamadı.",
            }
        best = rows[0]
        second = rows[1] if len(rows) > 1 else None
        if float(best.get("score", 0)) < 0.56:
            return {"ok": False, "name": requested, "research_required": True, "candidates": rows[:5], "error": "WinGet eşleşmesi yeterince güçlü değil."}
        if second and float(best.get("score", 0)) - float(second.get("score", 0)) < 0.035 and best.get("id") != second.get("id"):
            return {"ok": False, "name": requested, "research_required": True, "candidates": rows[:5], "error": "Birden fazla benzer WinGet paketi var; otomatik seçim yapılmadı."}

        show = self.show_winget(str(best["id"]))
        candidate = {
            "source": "winget",
            "requested": requested,
            "name": best.get("name") or requested,
            "package_id": best["id"],
            "version": best.get("version", ""),
            "score": best.get("score", 0),
            "metadata": show.get("meta", {}),
        }
        download = {"ok": False, "skipped": True, "reason": "download_before_install kapalı"}
        if bool(self._get("features.software_operator.download_before_install", True)):
            try:
                download = self._download(str(best["id"]), download_dir)
            except Exception as exc:
                download = {"ok": False, "error": str(exc)}
        candidate["download"] = download
        pub = (show.get("meta") or {}).get("publisher") or (show.get("meta") or {}).get("yayimci") or "WinGet manifest publisher"
        version = best.get("version") or "bilinmiyor"
        file_note = ""
        if download.get("ok") and download.get("files"):
            file_note = f" İndirme hazır: {len(download.get('files') or [])} dosya doğrulandı."
        elif not download.get("ok"):
            file_note = " Paket WinGet kataloğunda doğrulandı; ön indirme başarısız/atlanmış olabilir."
        reason = (
            f"{candidate['name']} kuruluma hazır. Paket: {candidate['package_id']} | Sürüm: {version} | "
            f"Yayıncı: {pub}.{file_note} Kurulumu başlatayım mı?"
        )
        return {"ok": True, "name": requested, "candidate": candidate, "approval_required": True, "approval_reason": reason}

    def install(self, candidate: dict[str, Any]) -> dict[str, Any]:
        """Start an interactive WinGet install visibly and return immediately.

        TaskEngine drives the visible installer UI afterwards and verifies the
        exact package ID with winget list. This avoids a hidden/silent install.
        """
        if not bool(self._get("features.software_operator.enabled", True)):
            raise SoftwareAgentError("Software Operator devre dışı.")
        if not self.winget:
            raise SoftwareAgentError("winget bulunamadı.")
        if not isinstance(candidate, dict) or candidate.get("source") != "winget":
            raise SoftwareAgentError("Yalnız doğrulanmış WinGet adayı kurulabilir.")
        package_id = str(candidate.get("package_id") or "").strip()
        if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9._+-]{2,}", package_id) or "." not in package_id:
            raise SoftwareAgentError("Geçersiz WinGet paket kimliği.")
        args = [
            self.winget, "install", "--id", package_id, "--exact", "--source", "winget",
            "--interactive", "--accept-package-agreements", "--accept-source-agreements",
        ]
        proc = subprocess.Popen(
            args,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            shell=False,
        )
        return {
            "ok": True,
            "started": True,
            "package_id": package_id,
            "pid": int(proc.pid),
            "note": "Kurulum görünür/interactive başlatıldı. UAC güvenli masaüstü çıkarsa kullanıcı Windows onayını vermelidir.",
        }

    def verify_installed(self, candidate: dict[str, Any]) -> dict[str, Any]:
        if not self.winget:
            return {"ok": False, "error": "winget bulunamadı"}
        package_id = str((candidate or {}).get("package_id") or "").strip()
        if not package_id:
            return {"ok": False, "error": "paket kimliği yok"}
        deadline = time.monotonic() + float(self._get("features.software_operator.verify_timeout", 120))
        last = ""
        while time.monotonic() < deadline:
            cp = self._run([
                self.winget, "list", "--id", package_id, "--exact", "--source", "winget",
                "--accept-source-agreements", "--disable-interactivity",
            ], timeout=30)
            last = cp.stdout or ""
            if cp.returncode == 0 and package_id.lower() in last.lower():
                return {"ok": True, "installed": True, "package_id": package_id, "output": last[-6000:]}
            time.sleep(2.0)
        return {"ok": False, "installed": False, "package_id": package_id, "output": last[-6000:], "error": "Kurulum doğrulanamadı veya zaman aşımına uğradı."}

