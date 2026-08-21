from __future__ import annotations

from pathlib import Path
import time


class VisionAgent:
    def __init__(self, llm=None, enabled: bool = True, camera_enabled: bool = False, camera_index: int = 0):
        self.llm = llm
        self.enabled = enabled
        self.camera_enabled = camera_enabled
        self.camera_index = int(camera_index)

    def screenshot(self, out: Path) -> Path:
        if not self.enabled:
            raise RuntimeError("Vision devre dışı.")
        try:
            from PIL import ImageGrab
        except Exception as exc:
            raise RuntimeError("Pillow/ImageGrab bulunamadı.") from exc
        out = Path(out)
        out.parent.mkdir(parents=True, exist_ok=True)
        ImageGrab.grab(all_screens=True).save(out)
        return out

    def camera_frame(self, out: Path) -> Path:
        if not self.enabled or not self.camera_enabled:
            raise RuntimeError("Kamera devre dışı.")
        try:
            import cv2
        except Exception as exc:
            raise RuntimeError("OpenCV bulunamadı.") from exc
        cap = cv2.VideoCapture(self.camera_index)
        try:
            ok, frame = cap.read()
            if not ok:
                raise RuntimeError("Kameradan kare alınamadı.")
            out = Path(out); out.parent.mkdir(parents=True, exist_ok=True)
            cv2.imwrite(str(out), frame)
            return out
        finally:
            cap.release()

    def analyze(self, image: Path, question: str) -> dict:
        if not self.llm:
            return {"ok": False, "error": "Vision modeli bağlı değil."}
        prompt = (
            "Görüntüyü yalnızca verilen görev bağlamında analiz et. Kişi kimliği tahmini yapma. "
            f"Soru/Görev: {question}\n"
            "Kısa JSON döndür: {\"summary\":\"...\",\"observations\":[...],\"confidence\":0-100}."
        )
        text = self.llm.chat("vision", [{"role":"user","content":prompt}], json_mode=True, images=[str(image)])
        return self.llm.parse_json(text)
