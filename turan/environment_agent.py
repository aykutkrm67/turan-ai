from __future__ import annotations

import time
from pathlib import Path


class EnvironmentAgent:
    """Combines screen/camera observation with optional spoken output, one explicit tick at a time."""
    def __init__(self,vision,voice=None):
        self.vision=vision;self.voice=voice

    def observe_screen(self,out: Path,question: str,speak: bool=False):
        img=self.vision.screenshot(out);result=self.vision.analyze(img,question)
        if speak and self.voice:
            self.voice.speak(str(result.get('summary','')))
        return result

    def observe_camera(self,out: Path,question: str,speak: bool=False):
        img=self.vision.camera_frame(out);result=self.vision.analyze(img,question)
        if speak and self.voice:self.voice.speak(str(result.get('summary','')))
        return result
