from __future__ import annotations

import json
import re
import threading
import time
from typing import Any

from .multi_brain import ROLE_PROFILES, compatibility_score, recommended_assignments, role_status


class LLMError(RuntimeError):
    pass


class OllamaLLM:
    """Ollama wrapper with V21 live brain switching.

    The configured router still exposes FAST / SMART / CODE / VISION roles, but
    V21 can discover locally installed Ollama model tags at runtime and change
    the text "brain" without restarting Turan. A manual brain override affects
    FAST/SMART/CODE only; VISION remains on its vision-capable route.

    Automatic switching is deliberately conservative. It never interrupts an
    inference already in progress. When a call finishes above the slow
    threshold, the *next* call on that route may use a smaller/faster installed
    model. Manual selection always wins over automatic switching.
    """

    ROUTES = ("fast", "smart", "code", "vision", "reviewer")
    TEXT_ROUTES = ("fast", "smart", "code", "reviewer")

    def __init__(
        self,
        models: dict[str, str],
        performance: dict | None = None,
        *,
        settings=None,
        client=None,
    ):
        self.models = dict(models)
        self.performance = dict(performance or {})
        self.settings = settings
        self.mode = str(self.performance.get("mode", "auto") or "auto").lower()
        self.brain_override = str(self.performance.get("brain_override", "") or "").strip()
        self.strict_role_routing = bool(self.performance.get("strict_role_routing", False))
        if self.strict_role_routing:
            self.brain_override = ""
        self.auto_brain_switch = bool(self.performance.get("auto_brain_switch", True))
        self.slow_threshold_seconds = max(0.2, float(self.performance.get("slow_threshold_seconds", 12.0) or 12.0))
        self.model_list_ttl = max(1.0, float(self.performance.get("model_list_ttl_seconds", 5.0) or 5.0))
        self._runtime_route_override: dict[str, str] = {}
        self._stats: dict[str, dict[str, Any]] = {}
        self._installed_cache: list[dict[str, Any]] = []
        self._installed_cache_at = 0.0
        self._model_list_error = ""
        self._last_switch: dict[str, Any] = {}
        self._lock = threading.RLock()

        if client is not None:
            self.client = client
        else:
            try:
                import ollama
                self.client = ollama.Client()
            except Exception as exc:
                raise LLMError("ollama Python paketi bulunamadı.") from exc

    def model(self, route: str) -> str:
        route = str(route or "fast").lower()
        if route not in self.ROUTES:
            route = "fast"
        if self.mode == "fast" and route == "smart":
            route = "fast"
        elif self.mode == "smart" and route == "fast":
            route = "smart"

        with self._lock:
            if route in self.TEXT_ROUTES and self.brain_override and not self.strict_role_routing:
                return self.brain_override
            if route in self._runtime_route_override:
                return self._runtime_route_override[route]
            return self.models.get(route, self.models.get("fast", self.models.get("smart", "qwen3:4b")))

    def _keep_alive(self, route: str):
        route = str(route or "fast").lower()
        if route == "fast":
            return str(self.performance.get("fast_keep_alive", "30m"))
        if route == "smart":
            return str(self.performance.get("smart_keep_alive", "0"))
        if route == "vision":
            return str(self.performance.get("vision_keep_alive", "90s"))
        if route == "reviewer":
            return str(self.performance.get("reviewer_keep_alive", "5m"))
        return str(self.performance.get("code_keep_alive", "2m"))

    @staticmethod
    def _obj_value(obj: Any, *names: str, default=None):
        for name in names:
            if isinstance(obj, dict) and name in obj:
                return obj.get(name)
            try:
                value = getattr(obj, name)
            except Exception:
                continue
            if value is not None:
                return value
        return default

    def available_models(self, *, refresh: bool = False) -> list[dict[str, Any]]:
        now = time.monotonic()
        with self._lock:
            # Cache both successful and failed/empty list calls. If Ollama is
            # temporarily offline, the Control Center refresh loop must not
            # hammer the local daemon every ~2 seconds.
            if not refresh and self._installed_cache_at and now - self._installed_cache_at < self.model_list_ttl:
                return [dict(x) for x in self._installed_cache]
        try:
            raw = self.client.list()
            rows = self._obj_value(raw, "models", default=[]) or []
            out: list[dict[str, Any]] = []
            seen: set[str] = set()
            for item in rows:
                name = str(self._obj_value(item, "model", "name", default="") or "").strip()
                if not name or name in seen:
                    continue
                seen.add(name)
                size = self._obj_value(item, "size", default=0) or 0
                try:
                    size = int(size)
                except Exception:
                    size = 0
                details = self._obj_value(item, "details", default={}) or {}
                family = str(self._obj_value(details, "family", default="") or "")
                parameter_size = str(self._obj_value(details, "parameter_size", default="") or "")
                quantization = str(self._obj_value(details, "quantization_level", default="") or "")
                out.append({
                    "name": name,
                    "size": size,
                    "size_gb": round(size / 1024**3, 2) if size else 0,
                    "family": family,
                    "parameter_size": parameter_size,
                    "quantization": quantization,
                })
            out.sort(key=lambda x: (self._model_weight(x), x["name"].lower()))
            with self._lock:
                self._installed_cache = [dict(x) for x in out]
                self._installed_cache_at = now
                self._model_list_error = ""
            return out
        except Exception as exc:
            with self._lock:
                self._installed_cache_at = now
                self._model_list_error = str(exc)
            return []

    @staticmethod
    def _parameter_billions(text: str) -> float | None:
        m = re.search(r"(?<!\d)(\d+(?:\.\d+)?)\s*[bB](?![A-Za-z])", str(text or ""))
        if not m:
            return None
        try:
            return float(m.group(1))
        except Exception:
            return None

    @classmethod
    def _model_weight(cls, info: dict[str, Any]) -> float:
        # Prefer actual parameter metadata, then a tag like :4b, then file size.
        p = cls._parameter_billions(info.get("parameter_size", ""))
        if p is None:
            p = cls._parameter_billions(info.get("name", ""))
        if p is not None:
            return p
        size = int(info.get("size", 0) or 0)
        if size:
            return max(0.01, size / 1024**3)
        return 9999.0

    def _validate_installed(self, model: str) -> None:
        model = str(model or "").strip()
        if not model:
            raise LLMError("Model adı boş olamaz.")
        rows = self.available_models(refresh=True)
        names = {x["name"] for x in rows}
        if not rows and self._model_list_error:
            raise LLMError(f"Ollama model listesi okunamadı: {self._model_list_error}")
        if model not in names:
            raise LLMError(f"Model kurulu değil: {model}")

    def set_brain(self, model: str | None, *, persist: bool = True) -> str:
        """Set/clear the global text brain override.

        Empty model returns FAST/SMART/CODE to router-controlled operation.
        """
        model = str(model or "").strip()
        if self.strict_role_routing:
            if not model:
                model = str(self.models.get("fast") or "qwen3:4b")
            return self.switch_route_model("fast", model, persist=persist)
        if model:
            self._validate_installed(model)
        with self._lock:
            self.brain_override = model
            # Manual brain selection takes precedence; clear temporary speed
            # overrides so resetting manual mode has a predictable state.
            self._runtime_route_override.clear()
            self._last_switch = {
                "time": time.strftime("%Y-%m-%d %H:%M:%S"),
                "type": "manual_brain" if model else "brain_auto",
                "model": model or "router",
            }
        if persist and self.settings is not None:
            self.settings.set("performance.brain_override", model)
        return model

    def switch_route_model(self, route: str, model: str, *, persist: bool = True) -> str:
        route = str(route or "").lower().strip()
        if route not in self.ROUTES:
            raise LLMError("Geçersiz model rotası.")
        model = str(model or "").strip()
        self._validate_installed(model)
        if self.strict_role_routing:
            rows = self.available_models(refresh=False) or self.available_models(refresh=True)
            info = next((x for x in rows if x.get("name") == model), {"name": model})
            score = compatibility_score(route, info)
            minimum = 55 if route in {"fast", "vision", "reviewer"} else 45
            if score < minimum:
                raise LLMError(f"{model} modeli {route.upper()} rolüyle uyumlu değil (uyum={score}/100). Rol ayrımı korundu.")
        with self._lock:
            self.models[route] = model
            self._runtime_route_override.pop(route, None)
            self._last_switch = {
                "time": time.strftime("%Y-%m-%d %H:%M:%S"),
                "type": "route",
                "route": route,
                "model": model,
            }
        if persist and self.settings is not None:
            self.settings.set(f"models.{route}", model)
        return model

    def assign_recommended_roles(self, *, persist: bool = True) -> dict[str, str]:
        installed = self.available_models(refresh=True)
        if not installed:
            raise LLMError(self._model_list_error or "Kurulu Ollama modeli bulunamadı.")
        mapping = recommended_assignments(installed, self.models)
        for route, model in mapping.items():
            if model:
                self.switch_route_model(route, model, persist=persist)
        with self._lock:
            self.brain_override = ""
            self._last_switch = {"time": time.strftime("%Y-%m-%d %H:%M:%S"), "type": "role_auto_assign", "mapping": dict(mapping)}
        if persist and self.settings is not None:
            self.settings.set("performance.brain_override", "")
            self.settings.set("performance.strict_role_routing", True)
        return mapping

    def set_auto_brain_switch(self, enabled: bool, *, persist: bool = True) -> bool:
        with self._lock:
            self.auto_brain_switch = bool(enabled)
            if not self.auto_brain_switch:
                self._runtime_route_override.clear()
        if persist and self.settings is not None:
            self.settings.set("performance.auto_brain_switch", bool(enabled))
        return bool(enabled)

    def reset_runtime_overrides(self) -> None:
        with self._lock:
            self._runtime_route_override.clear()

    def _choose_faster_model(self, current: str) -> str | None:
        rows = self.available_models(refresh=False) or self.available_models(refresh=True)
        if not rows:
            fast = str(self.models.get("fast", "") or "")
            return fast if fast and fast != current else None

        # Embedding-only tags are poor candidates for a chat fallback.
        candidates = [x for x in rows if "embed" not in x["name"].lower()]
        if not candidates:
            return None

        configured_fast = str(self.models.get("fast", "") or "")
        names = {x["name"] for x in candidates}
        if configured_fast in names and configured_fast != current:
            return configured_fast

        current_info = next((x for x in candidates if x["name"] == current), None)
        current_weight = self._model_weight(current_info) if current_info else 9999.0
        smaller = [x for x in candidates if x["name"] != current and self._model_weight(x) < current_weight]
        pool = smaller or [x for x in candidates if x["name"] != current]
        if not pool:
            return None
        pool.sort(key=lambda x: (self._known_avg(x["name"]), self._model_weight(x), x["name"].lower()))
        return pool[0]["name"]

    def _known_avg(self, model: str) -> float:
        with self._lock:
            row = self._stats.get(model) or {}
            avg = row.get("avg_seconds")
        try:
            return float(avg) if avg is not None else 1e9
        except Exception:
            return 1e9

    def _record_call(self, model: str, route: str, seconds: float, *, error: str = "") -> None:
        with self._lock:
            row = dict(self._stats.get(model) or {})
            calls = int(row.get("calls", 0) or 0) + 1
            prev_avg = float(row.get("avg_seconds", 0.0) or 0.0)
            avg = seconds if calls == 1 else ((prev_avg * (calls - 1)) + seconds) / calls
            row.update({
                "calls": calls,
                "avg_seconds": round(avg, 3),
                "last_seconds": round(seconds, 3),
                "last_route": route,
                "last_error": error,
            })
            if seconds >= self.slow_threshold_seconds:
                row["slow_calls"] = int(row.get("slow_calls", 0) or 0) + 1
            if error:
                row["errors"] = int(row.get("errors", 0) or 0) + 1
            self._stats[model] = row

    def _maybe_auto_switch(self, route: str, model: str, seconds: float) -> None:
        if (
            not self.auto_brain_switch
            or self.brain_override
            or route in {"vision", "code", "reviewer"}
            or seconds < self.slow_threshold_seconds
        ):
            return
        fallback = self._choose_faster_model(model)
        if not fallback or fallback == model:
            return
        with self._lock:
            self._runtime_route_override[route] = fallback
            self._last_switch = {
                "time": time.strftime("%Y-%m-%d %H:%M:%S"),
                "type": "auto_slow",
                "route": route,
                "from": model,
                "model": fallback,
                "latency_seconds": round(seconds, 3),
            }

    def status(self, *, refresh: bool = False) -> dict[str, Any]:
        installed = self.available_models(refresh=refresh)
        with self._lock:
            routes = {route: self.model(route) for route in self.ROUTES}
            configured = dict(self.models)
            runtime_overrides = dict(self._runtime_route_override)
            stats = json.loads(json.dumps(self._stats))
            last_switch = dict(self._last_switch)
            override = self.brain_override
            auto_switch = self.auto_brain_switch
            list_error = self._model_list_error
        roles = role_status(installed, configured, routes)
        return {
            "brain_override": override,
            "brain_label": "STRICT ROLE ROUTER" if self.strict_role_routing else (override or "AUTO ROUTER"),
            "strict_role_routing": self.strict_role_routing,
            "role_profiles": ROLE_PROFILES,
            "roles": roles,
            "recommended": recommended_assignments(installed, configured),
            "auto_brain_switch": auto_switch,
            "slow_threshold_seconds": self.slow_threshold_seconds,
            "routes": routes,
            "configured": configured,
            "runtime_overrides": runtime_overrides,
            "installed": installed,
            "installed_count": len(installed),
            "model_list_error": list_error,
            "stats": stats,
            "last_switch": last_switch,
            "note": "Model değişikliği devam eden inference'ı kesmez; sonraki LLM çağrısında uygulanır.",
        }

    def chat(self, route: str, messages: list[dict], *, json_mode: bool = False, images: list[str] | None = None) -> str:
        route = str(route or "fast").lower()
        model = self.model(route)
        payload = [dict(m) for m in messages]
        if images and payload:
            payload[-1] = dict(payload[-1])
            payload[-1]["images"] = images
        kwargs: dict[str, Any] = {"model": model, "messages": payload, "stream": False, "keep_alive": self._keep_alive(route)}
        ctx = int(self.performance.get("num_ctx", 4096) or 4096)
        kwargs["options"] = {"num_ctx": max(2048, min(ctx, 8192)), "temperature": 0.0 if json_mode else 0.15}
        if json_mode:
            kwargs["format"] = "json"
        started = time.monotonic()
        try:
            out = self.client.chat(**kwargs)
            seconds = max(0.0, time.monotonic() - started)
            self._record_call(model, route, seconds)
            self._maybe_auto_switch(route, model, seconds)
            text = out.get("message", {}).get("content", "") if isinstance(out, dict) else out.message.content
            return self._strip_think(str(text or "")).strip()
        except Exception as exc:
            seconds = max(0.0, time.monotonic() - started)
            self._record_call(model, route, seconds, error=str(exc))
            raise LLMError(f"Ollama hatası ({model}): {exc}") from exc

    @staticmethod
    def _strip_think(text: str) -> str:
        text = re.sub(r"<think>.*?</think>", "", text, flags=re.I | re.S)
        text = re.sub(r"^\s*```(?:json)?\s*|\s*```\s*$", "", text, flags=re.I | re.S)
        return text.strip()

    @staticmethod
    def parse_json(text: str) -> dict:
        cleaned = OllamaLLM._strip_think(text)
        try:
            obj = json.loads(cleaned)
            if isinstance(obj, dict):
                return obj
        except Exception:
            pass
        m = re.search(r"\{.*\}", cleaned, flags=re.S)
        if m:
            try:
                obj = json.loads(m.group(0))
                if isinstance(obj, dict):
                    return obj
            except Exception:
                pass
        raise LLMError("Model geçerli JSON üretmedi.")


class FakeLLM:
    """Deterministic test double used by the bundled regression suite."""
    def __init__(self, scripted: list[dict | str] | None = None):
        self.scripted = list(scripted or [])
        self.models = {"fast": "fake", "smart": "fake", "code": "fake", "vision": "fake", "reviewer": "fake"}

    def model(self, route: str) -> str:
        return "fake"

    def chat(self, route: str, messages: list[dict], *, json_mode: bool = False, images=None) -> str:
        if not self.scripted:
            if json_mode:
                return json.dumps({"ok": True})
            return "OK"
        item = self.scripted.pop(0)
        return json.dumps(item, ensure_ascii=False) if isinstance(item, dict) else str(item)

    def status(self, *, refresh: bool = False) -> dict[str, Any]:
        return {
            "brain_override": "",
            "brain_label": "fake",
            "strict_role_routing": True,
            "role_profiles": ROLE_PROFILES,
            "roles": role_status(self.status_models() if False else [{"name":"fake"}], self.models, self.models),
            "recommended": dict(self.models),
            "auto_brain_switch": False,
            "routes": dict(self.models),
            "configured": dict(self.models),
            "runtime_overrides": {},
            "installed": [{"name": "fake", "size": 0, "size_gb": 0}],
            "installed_count": 1,
            "stats": {},
            "last_switch": {},
        }

    parse_json = staticmethod(OllamaLLM.parse_json)
