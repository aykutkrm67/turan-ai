from __future__ import annotations


class ModelRouter:
    CODE_HINTS = ("kod", "python", "javascript", "html", "css", "web sitesi", "debug", "script", "api", "test yaz")
    VISION_HINTS = ("görsel", "goruntu", "kamera", "screenshot", "fotoğraf", "fotograf")
    SMART_HINTS = (
        "derin analiz", "detaylı analiz", "detayli analiz", "karmaşık", "karmasik",
        "teşhis et", "teshis et", "mimari", "strateji", "çelişki", "celiski",
        "çok aşamalı", "cok asamali", "nedenini bul", "kök neden", "kok neden",
    )

    def classify(self, prompt: str) -> str:
        p = (prompt or "").lower()
        if any(x in p for x in self.VISION_HINTS):
            return "vision"
        if any(x in p for x in self.CODE_HINTS):
            return "code"
        if any(x in p for x in self.SMART_HINTS):
            return "smart"
        # Everyday desktop, research, file and system commands are intentionally
        # FAST. The operator itself is deterministic for known commands.
        return "fast"
