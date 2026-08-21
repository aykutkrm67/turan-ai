from __future__ import annotations

import math
import re
import time
from dataclasses import dataclass
from typing import Callable, Iterable


@dataclass(frozen=True)
class DesktopState:
    width: int
    height: int
    x: int
    y: int


@dataclass(frozen=True)
class MouseWaypoint:
    name: str
    nx: float
    ny: float
    source: str = "prompt"

    def clamped(self) -> "MouseWaypoint":
        return MouseWaypoint(
            self.name,
            max(0.02, min(0.98, float(self.nx))),
            max(0.02, min(0.98, float(self.ny))),
            self.source,
        )


class DesktopPathPlanner:
    """Deterministic local mouse-path compiler for Turkish desktop commands.

    The planner extracts explicit named screen positions, normalized percentage
    coordinates and a handful of common shapes. It does not click or type.
    Complex paths are converted to bounded waypoints before execution so a long
    natural-language command cannot become an unbounded cursor loop.
    """

    POSITIONS = {
        "sol üst": (0.10, 0.10), "sol ust": (0.10, 0.10), "sol-üst": (0.10, 0.10), "sol-ust": (0.10, 0.10),
        "üst orta": (0.50, 0.10), "ust orta": (0.50, 0.10), "üst-orta": (0.50, 0.10), "ust-orta": (0.50, 0.10),
        "sağ üst": (0.90, 0.10), "sag ust": (0.90, 0.10), "sağ-üst": (0.90, 0.10), "sag-ust": (0.90, 0.10),
        "sağ orta": (0.90, 0.50), "sag orta": (0.90, 0.50), "sağ-orta": (0.90, 0.50), "sag-orta": (0.90, 0.50),
        "sağ alt": (0.90, 0.90), "sag alt": (0.90, 0.90), "sağ-alt": (0.90, 0.90), "sag-alt": (0.90, 0.90),
        "alt orta": (0.50, 0.90), "alt-orta": (0.50, 0.90),
        "sol alt": (0.10, 0.90), "sol-alt": (0.10, 0.90),
        "sol orta": (0.10, 0.50), "sol-orta": (0.10, 0.50),
        "tam orta": (0.50, 0.50), "tam merkez": (0.50, 0.50), "merkez": (0.50, 0.50), "center": (0.50, 0.50),
        "orta": (0.50, 0.50),
    }

    _POS_PATTERN = re.compile(
        "|".join(re.escape(x) for x in sorted(POSITIONS, key=len, reverse=True)),
        re.IGNORECASE,
    )
    _PERCENT_PATTERN = re.compile(
        r"(?:yüzde|yuzde|%)\s*(\d{1,3})\s*(?:genişlik|genislik|width|x)"
        r"[^\d%]{0,80}(?:yüzde|yuzde|%)\s*(\d{1,3})\s*(?:yükseklik|yukseklik|height|y)",
        re.IGNORECASE,
    )
    _XY_PATTERN = re.compile(r"\bx\s*[=:]\s*(-?\d{1,5})\s*[,; ]+\s*y\s*[=:]\s*(-?\d{1,5})", re.IGNORECASE)

    def __init__(self, max_waypoints: int = 48):
        self.max_waypoints = max(2, min(int(max_waypoints), 96))

    @staticmethod
    def _shape_points(name: str) -> list[MouseWaypoint]:
        n = name.lower()
        if n == "corners":
            return [
                MouseWaypoint("sol üst", .10, .10, "shape"),
                MouseWaypoint("sağ üst", .90, .10, "shape"),
                MouseWaypoint("sağ alt", .90, .90, "shape"),
                MouseWaypoint("sol alt", .10, .90, "shape"),
            ]
        if n == "z":
            return [
                MouseWaypoint("Z sol üst", .10, .10, "shape"),
                MouseWaypoint("Z sağ üst", .90, .10, "shape"),
                MouseWaypoint("Z sol alt", .10, .90, "shape"),
                MouseWaypoint("Z sağ alt", .90, .90, "shape"),
            ]
        if n == "plus":
            return [
                MouseWaypoint("artı üst", .50, .10, "shape"),
                MouseWaypoint("artı merkez", .50, .50, "shape"),
                MouseWaypoint("artı alt", .50, .90, "shape"),
                MouseWaypoint("artı merkez", .50, .50, "shape"),
                MouseWaypoint("artı sol", .10, .50, "shape"),
                MouseWaypoint("artı merkez", .50, .50, "shape"),
                MouseWaypoint("artı sağ", .90, .50, "shape"),
                MouseWaypoint("artı merkez", .50, .50, "shape"),
            ]
        if n == "rectangle":
            return [
                MouseWaypoint("dikdörtgen sol üst", .12, .15, "shape"),
                MouseWaypoint("dikdörtgen sağ üst", .88, .15, "shape"),
                MouseWaypoint("dikdörtgen sağ alt", .88, .85, "shape"),
                MouseWaypoint("dikdörtgen sol alt", .12, .85, "shape"),
                MouseWaypoint("dikdörtgen kapanış", .12, .15, "shape"),
            ]
        if n == "zigzag":
            pts = []
            for i in range(8):
                x = .12 if i % 2 == 0 else .88
                y = .12 + (.76 * i / 7)
                pts.append(MouseWaypoint(f"zikzak {i+1}", x, y, "shape"))
            return pts
        if n == "circle":
            pts = []
            for i in range(12):
                a = (-math.pi / 2) + (2 * math.pi * i / 12)
                pts.append(MouseWaypoint(f"çember {i+1}", .5 + .34 * math.cos(a), .5 + .34 * math.sin(a), "shape"))
            pts.append(MouseWaypoint("çember kapanış", .50, .16, "shape"))
            return pts
        return []

    @staticmethod
    def _has_explicit_positions_near(text: str, start: int, window: int = 220, minimum: int = 3) -> bool:
        chunk = text[start:start + window]
        return len(list(DesktopPathPlanner._POS_PATTERN.finditer(chunk))) >= minimum

    def plan(self, prompt: str, screen_size: tuple[int, int] | None = None) -> list[MouseWaypoint]:
        text = (prompt or "").lower()
        events: list[tuple[int, int, list[MouseWaypoint]]] = []

        for m in self._POS_PATTERN.finditer(text):
            key = m.group(0).lower()
            nx, ny = self.POSITIONS[key]
            events.append((m.start(), 20, [MouseWaypoint(key, nx, ny, "named")]))

        for m in self._PERCENT_PATTERN.finditer(text):
            x = max(2, min(98, int(m.group(1)))) / 100.0
            y = max(2, min(98, int(m.group(2)))) / 100.0
            events.append((m.start(), 10, [MouseWaypoint(f"%{int(x*100)}/%{int(y*100)}", x, y, "percent")]))

        if screen_size:
            sw, sh = screen_size
            for m in self._XY_PATTERN.finditer(text):
                x = max(1, min(sw - 2, int(m.group(1)))) / max(1, sw - 1)
                y = max(1, min(sh - 2, int(m.group(2)))) / max(1, sh - 1)
                events.append((m.start(), 10, [MouseWaypoint(f"x={m.group(1)},y={m.group(2)}", x, y, "absolute")]))

        shape_specs = [
            (r"dört\s+köşe|dort\s+kose|köşeleri\s+dolaş|koseleri\s+dolas", "corners", 4),
            (r"\bz\s*(?:şekli|sekli|çiz|ciz)", "z", 3),
            (r"artı\s*(?:işareti|isareti|çiz|ciz)|\bplus\b", "plus", 4),
            (r"dikdörtgen|dikdortgen|kare\s*(?:çiz|ciz)", "rectangle", 3),
            (r"zikzak|zigzag", "zigzag", 3),
            (r"çember|cember|daire\s*(?:çiz|ciz)", "circle", 3),
        ]
        for pattern, shape, explicit_min in shape_specs:
            for m in re.finditer(pattern, text, re.IGNORECASE):
                # If the user immediately spells out the points of a shape, the
                # named points are already more faithful than auto-expansion.
                if self._has_explicit_positions_near(text, m.end(), minimum=explicit_min):
                    continue
                events.append((m.start(), 30, self._shape_points(shape)))

        # Useful natural-language fallbacks when there are no explicit points.
        if not events:
            if re.search(r"sağa\s+sola|saga\s+sola", text):
                events.append((0, 30, [MouseWaypoint("sağ", .80, .50, "fallback"), MouseWaypoint("sol", .20, .50, "fallback"), MouseWaypoint("merkez", .50, .50, "fallback")]))
            elif re.search(r"yukarı\s+aşağı|yukari\s+asagi", text):
                events.append((0, 30, [MouseWaypoint("yukarı", .50, .20, "fallback"), MouseWaypoint("aşağı", .50, .80, "fallback"), MouseWaypoint("merkez", .50, .50, "fallback")]))
            elif re.search(r"tur\s+at|ekranı\s+dolaş|ekrani\s+dolas", text):
                events.append((0, 30, self._shape_points("corners") + [MouseWaypoint("merkez", .50, .50, "fallback")]))
            else:
                events.append((0, 30, [MouseWaypoint("merkez", .50, .50, "fallback")]))

        events.sort(key=lambda row: (row[0], row[1]))
        points: list[MouseWaypoint] = []
        for _, _, group in events:
            for wp in group:
                wp = wp.clamped()
                if points and abs(points[-1].nx - wp.nx) < .004 and abs(points[-1].ny - wp.ny) < .004:
                    continue
                points.append(wp)
                if len(points) >= self.max_waypoints:
                    break
            if len(points) >= self.max_waypoints:
                break

        # Explicit "finish in center" intent always wins, without adding a
        # duplicate center if the path already ends there.
        finish_center = bool(re.search(r"(?:son\s+olarak|sonunda|en\s+son|merkeze\s+dön|merkeze\s+don).{0,80}(?:orta|merkez)|(?:merkeze\s+dön|merkeze\s+don)", text))
        if finish_center and points:
            if abs(points[-1].nx - .5) > .004 or abs(points[-1].ny - .5) > .004:
                if len(points) >= self.max_waypoints:
                    points[-1] = MouseWaypoint("final merkez", .50, .50, "final")
                else:
                    points.append(MouseWaypoint("final merkez", .50, .50, "final"))
        return points[: self.max_waypoints]


class DesktopMouseAgent:
    """Local, visible mouse controller for explicit user commands.

    No shell, hidden input, process injection or background clicks are used.
    PyAutoGUI failsafe stays enabled. Clicking remains disabled unless a later
    separately-approved feature explicitly enables it.
    """

    def __init__(self, enabled: bool = True, allow_click: bool = False, backend=None):
        self.enabled = bool(enabled)
        self.allow_click = bool(allow_click)
        self._backend = backend

    def _p(self):
        if not self.enabled:
            raise RuntimeError("Desktop mouse control devre dışı.")
        if self._backend is not None:
            p = self._backend
        else:
            try:
                import pyautogui
            except Exception as exc:
                raise RuntimeError("pyautogui bulunamadı.") from exc
            p = pyautogui
        try:
            p.FAILSAFE = True
            p.PAUSE = 0.04
        except Exception:
            pass
        return p

    def state(self) -> DesktopState:
        p = self._p()
        size = p.size()
        pos = p.position()
        return DesktopState(int(size.width), int(size.height), int(pos.x), int(pos.y))

    def move_to(self, x: int, y: int, duration: float = 0.8) -> dict:
        p = self._p()
        size = p.size()
        width, height = int(size.width), int(size.height)
        x = max(1, min(width - 2, int(x)))
        y = max(1, min(height - 2, int(y)))
        duration = max(0.15, min(float(duration), 3.0))
        before = p.position()
        p.moveTo(x, y, duration=duration)
        after = p.position()
        return {
            "ok": True,
            "before": {"x": int(before.x), "y": int(before.y)},
            "after": {"x": int(after.x), "y": int(after.y)},
            "screen": {"width": width, "height": height},
            "duration": duration,
        }

    def move_relative(self, dx: int, dy: int, duration: float = 0.6) -> dict:
        s = self.state()
        dx = max(-1600, min(1600, int(dx)))
        dy = max(-1200, min(1200, int(dy)))
        return self.move_to(s.x + dx, s.y + dy, duration)

    def move_normalized(self, nx: float, ny: float, duration: float = 0.8) -> dict:
        s = self.state()
        nx = max(0.02, min(0.98, float(nx)))
        ny = max(0.02, min(0.98, float(ny)))
        return self.move_to(round((s.width - 1) * nx), round((s.height - 1) * ny), duration)

    def move_path(
        self,
        waypoints: Iterable[MouseWaypoint],
        duration: float = 0.85,
        pause: float = 0.25,
        on_move: Callable[[int, int, MouseWaypoint, dict], None] | None = None,
        should_cancel: Callable[[], bool] | None = None,
    ) -> list[dict]:
        points = list(waypoints)
        rows: list[dict] = []
        total = len(points)
        for idx, wp in enumerate(points, 1):
            if should_cancel and should_cancel():
                raise RuntimeError("Desktop path kullanıcı tarafından durduruldu.")
            row = self.move_normalized(wp.nx, wp.ny, duration)
            row["waypoint"] = {"name": wp.name, "nx": wp.nx, "ny": wp.ny, "source": wp.source}
            row["index"] = idx
            row["total"] = total
            rows.append(row)
            if on_move:
                on_move(idx, total, wp, row)
            if pause > 0 and idx < total:
                time.sleep(max(0.0, min(float(pause), 2.0)))
        return rows

    def demo_center(self, duration: float = 0.9) -> dict:
        return self.move_normalized(0.5, 0.5, duration)

    def click(self, button: str = "left") -> dict:
        if not self.allow_click:
            raise RuntimeError("Desktop click kapalı. Önce ayrı click onayı/özelliği etkinleştirilmeli.")
        button = str(button).lower().strip()
        if button not in {"left", "right"}:
            raise RuntimeError("Yalnızca left/right click izinli.")
        p = self._p()
        p.click(button=button)
        return {"ok": True, "button": button}
