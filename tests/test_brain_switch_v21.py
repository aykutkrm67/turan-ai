from __future__ import annotations

import tempfile
import time
import unittest
from pathlib import Path

from turan.config import Settings
from turan.llm import LLMError, OllamaLLM


class SettingsStub:
    def __init__(self):
        self.values = {}

    def set(self, key, value):
        self.values[key] = value


class FakeOllamaClient:
    def __init__(self, models=None, delay=0.0, list_error=None):
        self._models = list(models or [])
        self.delay = float(delay)
        self.list_error = list_error
        self.chat_models = []

    def list(self):
        if self.list_error:
            raise RuntimeError(self.list_error)
        return {"models": self._models}

    def chat(self, **kwargs):
        self.chat_models.append(kwargs.get("model"))
        if self.delay:
            time.sleep(self.delay)
        return {"message": {"content": "OK"}}


MODELS = [
    {"model": "qwen3:4b", "size": 2_500_000_000, "details": {"family": "qwen3", "parameter_size": "4B", "quantization_level": "Q4_K_M"}},
    {"model": "qwen3:8b", "size": 5_200_000_000, "details": {"family": "qwen3", "parameter_size": "8B", "quantization_level": "Q4_K_M"}},
    {"model": "qwen2.5-coder:7b", "size": 4_600_000_000, "details": {"family": "qwen2", "parameter_size": "7B"}},
    {"model": "gemma3:4b", "size": 3_100_000_000, "details": {"family": "gemma3", "parameter_size": "4B"}},
]


def make_llm(client=None, performance=None, settings=None):
    return OllamaLLM(
        {"fast": "qwen3:4b", "smart": "qwen3:8b", "code": "qwen2.5-coder:7b", "vision": "gemma3:4b"},
        performance or {"mode": "auto", "auto_brain_switch": True, "slow_threshold_seconds": 12.0},
        settings=settings,
        client=client or FakeOllamaClient(MODELS),
    )


class BrainSwitchV21Tests(unittest.TestCase):
    def test_discovers_installed_ollama_models(self):
        llm = make_llm()
        rows = llm.available_models(refresh=True)
        self.assertEqual({r["name"] for r in rows}, {m["model"] for m in MODELS})
        row = next(x for x in rows if x["name"] == "qwen3:4b")
        self.assertEqual(row["parameter_size"], "4B")
        self.assertGreater(row["size_gb"], 2.0)

    def test_manual_brain_hot_switch_affects_text_not_vision(self):
        settings = SettingsStub()
        client = FakeOllamaClient(MODELS)
        llm = make_llm(client=client, settings=settings)
        llm.set_brain("qwen3:8b")
        self.assertEqual(llm.model("fast"), "qwen3:8b")
        self.assertEqual(llm.model("smart"), "qwen3:8b")
        self.assertEqual(llm.model("code"), "qwen3:8b")
        self.assertEqual(llm.model("vision"), "gemma3:4b")
        self.assertEqual(settings.values["performance.brain_override"], "qwen3:8b")
        llm.chat("code", [{"role": "user", "content": "test"}])
        self.assertEqual(client.chat_models[-1], "qwen3:8b")

    def test_auto_router_restores_specialist_routes(self):
        llm = make_llm()
        llm.set_brain("qwen3:8b", persist=False)
        llm.set_brain("", persist=False)
        self.assertEqual(llm.model("fast"), "qwen3:4b")
        self.assertEqual(llm.model("code"), "qwen2.5-coder:7b")
        self.assertEqual(llm.model("vision"), "gemma3:4b")

    def test_route_model_can_be_changed_independently_and_persisted(self):
        settings = SettingsStub()
        llm = make_llm(settings=settings)
        llm.switch_route_model("code", "qwen3:8b")
        self.assertEqual(llm.model("code"), "qwen3:8b")
        self.assertEqual(settings.values["models.code"], "qwen3:8b")
        with self.assertRaises(LLMError):
            llm.switch_route_model("wrong", "qwen3:4b")

    def test_rejects_model_that_is_not_installed(self):
        llm = make_llm()
        with self.assertRaises(LLMError):
            llm.set_brain("not-installed:99b", persist=False)

    def test_slow_smart_call_switches_next_call_to_fast_model(self):
        client = FakeOllamaClient(MODELS, delay=0.02)
        llm = make_llm(client=client, performance={
            "mode": "auto",
            "auto_brain_switch": True,
            "slow_threshold_seconds": 0.005,
            "model_list_ttl_seconds": 1,
        })
        llm.slow_threshold_seconds = 0.005
        self.assertEqual(llm.model("smart"), "qwen3:8b")
        llm.chat("smart", [{"role": "user", "content": "slow"}])
        self.assertEqual(client.chat_models[-1], "qwen3:8b")
        self.assertEqual(llm.model("smart"), "qwen3:4b")
        st = llm.status()
        self.assertEqual(st["runtime_overrides"]["smart"], "qwen3:4b")
        self.assertEqual(st["last_switch"]["type"], "auto_slow")

    def test_manual_brain_has_priority_over_auto_slow_switch(self):
        client = FakeOllamaClient(MODELS, delay=0.02)
        llm = make_llm(client=client, performance={
            "mode": "auto",
            "auto_brain_switch": True,
            "slow_threshold_seconds": 0.005,
        })
        llm.set_brain("qwen3:8b", persist=False)
        llm.chat("fast", [{"role": "user", "content": "slow"}])
        self.assertEqual(llm.model("fast"), "qwen3:8b")
        self.assertEqual(llm.status()["runtime_overrides"], {})

    def test_auto_switch_can_be_disabled_and_clears_runtime_override(self):
        client = FakeOllamaClient(MODELS, delay=0.02)
        llm = make_llm(client=client, performance={"auto_brain_switch": True, "slow_threshold_seconds": 0.005})
        llm.slow_threshold_seconds = 0.005
        llm.chat("smart", [{"role": "user", "content": "slow"}])
        self.assertTrue(llm.status()["runtime_overrides"])
        llm.set_auto_brain_switch(False, persist=False)
        self.assertFalse(llm.status()["auto_brain_switch"])
        self.assertEqual(llm.status()["runtime_overrides"], {})

    def test_list_failure_is_reported_without_crashing_status(self):
        llm = make_llm(client=FakeOllamaClient(MODELS, list_error="ollama offline"))
        st = llm.status(refresh=True)
        self.assertEqual(st["installed_count"], 0)
        self.assertIn("offline", st["model_list_error"])

    def test_v21_settings_defaults_are_merged_into_old_config(self):
        with tempfile.TemporaryDirectory() as td:
            home = Path(td)
            (home / "config").mkdir(parents=True)
            (home / "config" / "settings.json").write_text('{"version":"OLD","performance":{"mode":"auto"}}', encoding="utf-8")
            s = Settings(home)
            self.assertEqual(s.get("version"), "TURAN-2.3-WINDOWS-INTELLIGENCE")
            self.assertTrue(s.get("performance.auto_brain_switch"))
            self.assertEqual(s.get("performance.brain_override"), "")
            self.assertEqual(float(s.get("performance.slow_threshold_seconds")), 12.0)

    def test_control_center_contains_live_brain_controls(self):
        html = (Path(__file__).resolve().parents[1] / "assets" / "control_room_v4.html").read_text(encoding="utf-8")
        self.assertIn('id="brainSelect"', html)
        self.assertIn("/api/brain", html)
        self.assertIn("/api/model", html)
        self.assertIn("Yavaşsa otomatik hızlan", html)


if __name__ == "__main__":
    unittest.main()
