from __future__ import annotations

import base64
import json
import re
import shutil
import subprocess
import tempfile
from pathlib import Path
from typing import Any

from .policy import Policy


def _asked_token(prompt: str, token: str) -> bool:
    # Exact token matching prevents e.g. Turkish "arama" from triggering RAM.
    return bool(re.search(rf"(?<![\w]){re.escape(token.lower())}(?![\w])", (prompt or "").lower()))


def _web_root(project_dir: Path) -> Path:
    root = Path(project_dir)
    candidates = [root, root / "src", root / "web", root / "frontend", root / "public", root / "app"]
    valid = []
    for c in candidates:
        if (c / "index.html").exists() and any((c / n).exists() for n in ("style.css", "styles.css")) and (c / "app.js").exists():
            valid.append(c.resolve())
    if not valid:
        return root.resolve()
    if len(valid) == 1:
        return valid[0]
    # Prefer root if it is valid; otherwise shortest path. Deterministic, no guess between equal siblings.
    if root.resolve() in valid:
        return root.resolve()
    valid.sort(key=lambda p: (len(p.parts), str(p)))
    return valid[0]



def _launch_browser(playwright):
    """Deterministic Chromium/Edge launch order without network navigation."""
    attempts = [{"headless": True}, {"channel": "msedge", "headless": True}]
    for exe in (
        shutil.which("chromium"),
        shutil.which("chromium-browser"),
        shutil.which("google-chrome"),
        shutil.which("chrome"),
        shutil.which("msedge"),
    ):
        if exe:
            attempts.append({"executable_path": exe, "headless": True})

    last_exc = None
    for kwargs in attempts:
        try:
            return playwright.chromium.launch(**kwargs)
        except Exception as exc:
            last_exc = exc
    raise last_exc or RuntimeError("Chromium/Edge başlatılamadı.")


def _storage_prelude(storage: dict[str, str] | None = None) -> str:
    data = json.dumps(storage or {}, ensure_ascii=False).replace("</", "<\\/")
    return f"""
<script>
(() => {{
  const initial = {data};
  const store = new Map(Object.entries(initial));
  const api = {{
    getItem: k => store.has(String(k)) ? store.get(String(k)) : null,
    setItem: (k,v) => store.set(String(k), String(v)),
    removeItem: k => store.delete(String(k)),
    clear: () => store.clear(),
    key: i => Array.from(store.keys())[i] ?? null,
    get length() {{ return store.size; }},
    _dump: () => Object.fromEntries(store)
  }};
  Object.defineProperty(window, 'localStorage', {{
    configurable: true,
    value: api
  }});
}})();
</script>
"""


def _browser_document(root: Path, storage: dict[str, str] | None = None) -> str:
    """
    Build a self-contained document for browser validation.

    This avoids file:// localStorage differences and avoids localhost/network
    policies. CSS/JS still come from the project's real files.
    """
    root = Path(root)
    html = (root / "index.html").read_text(encoding="utf-8", errors="replace")
    css_file = root / ("style.css" if (root / "style.css").exists() else "styles.css")
    css = css_file.read_text(encoding="utf-8", errors="replace")
    js = (root / "app.js").read_text(encoding="utf-8", errors="replace")

    # External references were already checked by WebValidator. Remove them only
    # from the browser test copy and inject their actual contents.
    html = re.sub(
        r"<link\b[^>]*href=[\"'][^\"']*(?:style|styles)\.css[^\"']*[\"'][^>]*>",
        "",
        html,
        flags=re.I,
    )
    html = re.sub(
        r"<script\b[^>]*src=[\"'][^\"']*app\.js[^\"']*[\"'][^>]*>\s*</script>",
        "",
        html,
        flags=re.I | re.S,
    )

    style_tag = "<style id='turan-test-style'>\n" + css.replace("</style>", "<\\/style>") + "\n</style>"
    prelude = _storage_prelude(storage)
    script_tag = "<script id='turan-test-app'>\n" + js.replace("</script>", "<\\/script>") + "\n</script>"

    if re.search(r"</head\s*>", html, flags=re.I):
        html = re.sub(r"</head\s*>", style_tag + "\n</head>", html, count=1, flags=re.I)
    else:
        html = style_tag + html

    injection = prelude + "\n" + script_tag
    if re.search(r"</body\s*>", html, flags=re.I):
        html = re.sub(r"</body\s*>", injection + "\n</body>", html, count=1, flags=re.I)
    else:
        html += injection
    return html


class WebValidator:
    def validate(self, project_dir: Path, prompt: str) -> dict[str, Any]:
        root = _web_root(project_dir)
        issues: list[str] = []
        index = root / "index.html"
        css_candidates = [root / "style.css", root / "styles.css"]
        css_file = next((p for p in css_candidates if p.exists()), css_candidates[0])
        js = root / "app.js"
        for p in (index, css_file, js):
            if not p.exists():
                issues.append(f"Eksik web dosyası: {p.name}")
        if issues:
            return {"pass": False, "score": 0, "issues": issues, "root": str(root)}

        html = index.read_text(encoding="utf-8", errors="replace")
        css = css_file.read_text(encoding="utf-8", errors="replace")
        js_text = js.read_text(encoding="utf-8", errors="replace")
        hlow, clow, jlow, plow = html.lower(), css.lower(), js_text.lower(), (prompt or "").lower()

        # Structural links.
        hrefs = re.findall(r"<link[^>]+href=[\"']([^\"']+)[\"']", html, flags=re.I)
        if css_file.name not in hrefs and not any(Path(x).name == css_file.name for x in hrefs):
            issues.append(f"index.html {css_file.name} stylesheet bağlantısı eksik")
        scripts = re.findall(r"<script[^>]+src=[\"']([^\"']+)[\"']", html, flags=re.I)
        if not any(Path(x).name == "app.js" for x in scripts):
            issues.append("index.html app.js bağlantısı eksik")

        # Balanced braces is simple but catches the recurrent generated JS failure.
        if js_text.count("{") != js_text.count("}"):
            issues.append("app.js süslü parantez dengesi bozuk")
        if js_text.count("(") != js_text.count(")"):
            issues.append("app.js normal parantez dengesi bozuk")

        # Use Node syntax checker when present; it is much more reliable than counting.
        node = shutil.which("node")
        if node:
            try:
                cp = subprocess.run([node, "--check", str(js)], capture_output=True, text=True, timeout=8, shell=False)
                if cp.returncode != 0:
                    msg = (cp.stderr or cp.stdout or "").strip().splitlines()[-1:]
                    issues.append("app.js JavaScript syntax hatası: " + (msg[0] if msg else "node --check başarısız"))
            except Exception:
                pass

        # Prompt-scoped requirements.
        responsive_requested = any(x in plow for x in ("responsive", "mobil", "mobile", "yatay taş", "yatay tas"))
        if responsive_requested and "@media" not in clow:
            issues.append("Responsive CSS (@media) eksik")

        local_storage_requested = "localstorage" in plow
        if local_storage_requested and "localstorage" not in jlow:
            issues.append("localStorage kullanımı eksik")

        search_requested = any(x in plow for x in ("arama", "ara ", "search"))
        if search_requested and not any(x in (hlow + jlow) for x in ("search", "ara", "filter")):
            issues.append("Arama/filtre işlevi işareti eksik")

        # Exact technical tokens only.
        if _asked_token(prompt, "cpu") and "cpu" not in hlow + jlow:
            issues.append("CPU göstergesi eksik")
        if _asked_token(prompt, "ram") and "ram" not in hlow + jlow:
            issues.append("RAM göstergesi eksik")
        for token in ("fast", "smart", "code", "vision"):
            if _asked_token(prompt, token) and token not in hlow:
                issues.append(f"{token.upper()} görünür alanı eksik")

        # Task-tracker semantics.
        if any(x in plow for x in ("görev ekle", "gorev ekle", "görev oluştur", "gorev olustur")):
            if "button" not in hlow or "input" not in hlow:
                issues.append("Görev ekleme formu/button-input yapısı eksik")
        if "istatistik kart" in plow:
            # Marker based check only. Visual validator checks actual visible count.
            if not any(x in hlow for x in ("stat", "card", "kart")):
                issues.append("İstatistik kartı DOM yapısı eksik")

        score = max(0, 100 - 12 * len(issues))
        return {
            "pass": not issues,
            "score": score,
            "issues": issues,
            "root": str(root),
            "files": {"index": str(index), "css": str(css_file), "js": str(js)},
            "sizes": {"index": len(html), "css": len(css), "js": len(js_text)},
        }


class VisualValidator:
    def __init__(self, llm=None, vision_model_enabled: bool = True):
        self.llm = llm
        self.vision_model_enabled = vision_model_enabled

    @staticmethod
    def _fallback_static(root: Path, prompt: str) -> dict:
        html = (root / "index.html").read_text(encoding="utf-8", errors="replace")
        css_file = root / ("style.css" if (root / "style.css").exists() else "styles.css")
        css = css_file.read_text(encoding="utf-8", errors="replace")
        text = re.sub(r"<script.*?</script>|<style.*?</style>|<[^>]+>", " ", html, flags=re.I | re.S)
        text = re.sub(r"\s+", " ", text).strip()
        issues = []
        if len(text) < 120:
            issues.append("Sayfada çok az görünür içerik var")
        plow = (prompt or "").lower()
        if "istatistik kart" in plow:
            card_count = len(re.findall(r"class=[\"'][^\"']*(?:card|kart|stat)[^\"']*[\"']", html, flags=re.I))
            if card_count < 4:
                issues.append("İstenen istatistik kartları için yeterli görünür kart/panel yapısı yok")
        if any(x in plow for x in ("responsive", "mobil", "mobile")) and "@media" not in css.lower():
            issues.append("Responsive CSS görünmüyor")
        score = max(50, 92 - len(issues) * 18)
        return {"pass": not issues, "score": score, "issues": issues, "mode": "static", "screenshots": {}}

    def validate(self, project_dir: Path, prompt: str) -> dict:
        root = _web_root(project_dir)
        try:
            from playwright.sync_api import sync_playwright
        except Exception:
            return self._fallback_static(root, prompt)

        shots = root / ".turan" / "screenshots"
        shots.mkdir(parents=True, exist_ok=True)
        desktop = shots / "desktop.png"
        mobile = shots / "mobile.png"
        issues = []
        metrics = {}
        try:
            with sync_playwright() as p:
                browser = _launch_browser(p)
                page = browser.new_page(viewport={"width": 1440, "height": 1000})
                errors = []
                page.on("pageerror", lambda exc: errors.append(str(exc)))
                page.set_content(_browser_document(root, {}), wait_until="load", timeout=15000)
                page.screenshot(path=str(desktop), full_page=True)
                desktop_m = page.evaluate("""() => ({sw:document.documentElement.scrollWidth,cw:document.documentElement.clientWidth,body:((document.body.innerText||'').trim().length + Array.from(document.querySelectorAll('input,textarea')).map(e=>(e.placeholder||e.getAttribute('aria-label')||'')).join(' ').trim().length),cards:document.querySelectorAll('.card,[class*=card],[class*=stat],section,article').length})""")
                page.set_viewport_size({"width": 390, "height": 844})
                page.wait_for_timeout(180)
                page.screenshot(path=str(mobile), full_page=True)
                mobile_m = page.evaluate("""() => ({sw:document.documentElement.scrollWidth,cw:document.documentElement.clientWidth,body:((document.body.innerText||'').trim().length + Array.from(document.querySelectorAll('input,textarea')).map(e=>(e.placeholder||e.getAttribute('aria-label')||'')).join(' ').trim().length)})""")
                browser.close()
                metrics = {"desktop": desktop_m, "mobile": mobile_m, "page_errors": errors}
                if desktop_m["sw"] > desktop_m["cw"] + 3 or mobile_m["sw"] > mobile_m["cw"] + 3:
                    issues.append("Mobil/masaüstü yatay taşma tespit edildi")
                if desktop_m["body"] < 120:
                    issues.append("Sayfada çok az görünür içerik var")
                if "istatistik kart" in (prompt or "").lower() and desktop_m["cards"] < 4:
                    issues.append("İstenen istatistik kartları için yeterli görünür kart/panel yapısı yok")
                if errors:
                    issues.append("Tarayıcı JavaScript pageerror: " + errors[0][:180])
        except Exception:
            return self._fallback_static(root, prompt)

        vision_score = None
        vision_issues = []
        if self.llm and self.vision_model_enabled and desktop.exists():
            try:
                scoped = (
                    "Bu yerel web arayüzünün ekran görüntüsünü kullanıcı isteğine göre değerlendir. "
                    "Kullanıcının istemediği CPU/RAM/FAST/SMART/CODE/VISION/Voice gibi başka proje öğelerini zorunlu sayma. "
                    f"KULLANICI İSTEĞİ: {prompt[:3500]}\n"
                    "Sadece JSON döndür: {\"score\":0-100,\"issues\":[...],\"summary\":\"...\"}."
                )
                text = self.llm.chat("vision", [{"role":"user","content":scoped}], json_mode=True, images=[str(desktop)])
                obj = self.llm.parse_json(text)
                vision_score = int(obj.get("score", 80))
                vision_issues = [str(x) for x in obj.get("issues", [])][:6]
            except Exception:
                pass
        base_score = max(50, 96 - len(issues) * 18)
        score = int(round((base_score * 0.6 + vision_score * 0.4) if vision_score is not None else base_score))
        hard_fail = bool(issues)
        return {"pass": not hard_fail and score >= 65, "score": score, "issues": issues, "vision_issues": vision_issues, "vision_score": vision_score, "mode":"browser", "metrics":metrics, "screenshots":{"desktop":str(desktop),"mobile":str(mobile)}}


class FunctionalValidator:
    def _static(self, root: Path, prompt: str) -> dict:
        html = (root / "index.html").read_text(encoding="utf-8", errors="replace").lower()
        js = (root / "app.js").read_text(encoding="utf-8", errors="replace").lower()
        p = (prompt or "").lower()
        issues = []
        if any(x in p for x in ("görev ekle", "gorev ekle")) and not ("addeventlistener" in js and "click" in js and "input" in html):
            issues.append("Görev ekleme için gerçek click/input akışı tespit edilemedi")
        if "localstorage" in p and "localstorage" not in js:
            issues.append("localStorage davranışı eksik")
        if any(x in p for x in ("silme", "görev sil", "gorev sil")) and not any(x in js for x in ("remove", "delete", "filter")):
            issues.append("Silme davranışı işareti eksik")
        score = max(50, 96 - 20 * len(issues))
        return {"pass": not issues, "score":score, "issues":issues, "mode":"static"}

    def validate(self, project_dir: Path, prompt: str) -> dict:
        root = _web_root(project_dir)
        try:
            from playwright.sync_api import sync_playwright
        except Exception:
            return self._static(root, prompt)

        ptxt = (prompt or "").lower()
        issues = []
        evidence = []

        try:
            with sync_playwright() as p:
                browser = _launch_browser(p)
                page = browser.new_page(viewport={"width":1200,"height":850})
                page_errors=[]
                page.on("pageerror", lambda exc: page_errors.append(str(exc)))
                page.set_content(_browser_document(root, {}), wait_until="load", timeout=15000)

                storage_snapshot = {}

                if any(x in ptxt for x in ("görev ekle", "gorev ekle", "görev oluştur", "gorev olustur")):
                    inputs = page.locator("input[type=text],input:not([type]),textarea")
                    target_input = None
                    for i in range(min(inputs.count(), 12)):
                        loc = inputs.nth(i)
                        meta = " ".join(filter(None, [
                            loc.get_attribute("placeholder"),
                            loc.get_attribute("id"),
                            loc.get_attribute("name"),
                        ])).lower()
                        if any(x in meta for x in ("görev", "gorev", "task", "başlık", "baslik")):
                            target_input = loc
                            break
                    if target_input is None and inputs.count():
                        target_input = inputs.nth(0)

                    buttons = page.get_by_role("button")
                    add_btn = None
                    for i in range(min(buttons.count(), 20)):
                        loc = buttons.nth(i)
                        txt = (loc.inner_text() or "").lower()
                        if any(x in txt for x in ("ekle", "oluştur", "olustur", "add")):
                            add_btn = loc
                            break

                    if target_input is None or add_btn is None:
                        issues.append("Görev ekleme giriş alanı veya butonu bulunamadı")
                    else:
                        marker = "TURAN_TEST_GOREVI_7841"
                        target_input.fill(marker)
                        add_btn.click()
                        page.wait_for_timeout(250)
                        if marker.lower() not in page.locator("body").inner_text().lower():
                            issues.append("Görev Ekle butonu tıklanınca yeni görev DOM'da görünmedi")
                        else:
                            evidence.append("Görev ekleme gerçek tarayıcıda çalıştı")
                            try:
                                storage_snapshot = page.evaluate(
                                    "() => (window.localStorage && window.localStorage._dump) ? window.localStorage._dump() : {}"
                                )
                            except Exception:
                                storage_snapshot = {}

                            if "localstorage" in ptxt:
                                # Re-create the page from the project's real files using the
                                # stored data. This deterministically tests save + restore
                                # without relying on file:// or browser-origin policy.
                                page2 = browser.new_page(viewport={"width":1200,"height":850})
                                page2_errors=[]
                                page2.on("pageerror", lambda exc: page2_errors.append(str(exc)))
                                page2.set_content(
                                    _browser_document(root, storage_snapshot),
                                    wait_until="load",
                                    timeout=15000,
                                )
                                page2.wait_for_timeout(150)
                                if marker.lower() not in page2.locator("body").inner_text().lower():
                                    issues.append("localStorage sonrası görev yeniden yüklemede kayboldu")
                                else:
                                    evidence.append("localStorage kaydet/yükle akışı çalıştı")
                                if page2_errors:
                                    issues.append("JavaScript pageerror reload: " + page2_errors[0][:180])
                                page2.close()

                if page_errors:
                    issues.append("JavaScript pageerror: " + page_errors[0][:180])
                browser.close()
        except Exception as exc:
            static = self._static(root, prompt)
            static["browser_error"] = str(exc)
            return static

        score = max(50, 100 - 22 * len(issues))
        return {"pass": not issues, "score":score, "issues":issues, "evidence":evidence, "mode":"browser"}


class QualityGate:
    def __init__(self, web: WebValidator, visual: VisualValidator, functional: FunctionalValidator, threshold: int = 90):
        self.web, self.visual, self.functional, self.threshold = web, visual, functional, int(threshold)

    def combine(self, w: dict, v: dict, f: dict) -> dict:
        """Score already-collected validator evidence without launching browsers again.

        The deterministic pipeline runs structure, visual and functional validation
        immediately before the quality gate. Re-running visual/functional browsers
        inside QualityGate made Windows acceptance flaky and needlessly expensive.
        """
        score = round(w["score"] * 0.30 + v["score"] * 0.35 + f["score"] * 0.35)
        passed = bool(w["pass"] and v["pass"] and f["pass"] and score >= self.threshold)
        return {"pass":passed,"score":score,"threshold":self.threshold,"structure":w,"visual":v,"functional":f}

    def validate(self, project_dir: Path, prompt: str) -> dict:
        w = self.web.validate(project_dir, prompt)
        v = self.visual.validate(project_dir, prompt)
        f = self.functional.validate(project_dir, prompt)
        return self.combine(w, v, f)
