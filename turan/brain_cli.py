from __future__ import annotations

from .runtime import Runtime

ROLE_ORDER = ("fast", "smart", "code", "vision", "reviewer")


def _print_status(rt: Runtime) -> dict:
    brain = rt.llm.status(refresh=True)
    print("\n=== TURAN V23 WINDOWS INTELLIGENCE MULTI-BRAIN CONTROL ===")
    print("Router      :", brain.get("brain_label", "STRICT ROLE ROUTER"))
    print("Role lock   :", "ACIK" if brain.get("strict_role_routing") else "KAPALI")
    print("Auto speed  :", "ACIK" if brain.get("auto_brain_switch") else "KAPALI")
    print("Slow esik   :", brain.get("slow_threshold_seconds"), "sn")
    roles = brain.get("roles") or {}
    for i, role in enumerate(ROLE_ORDER, start=1):
        r = roles.get(role) or {}
        print(f"[{i}] {r.get('label', role.upper()):14} -> {r.get('model') or '-'}  uyum={r.get('compatibility', 0)}/100")
    if brain.get("model_list_error"):
        print("Ollama hata :", brain["model_list_error"])
    return brain


def _change_role(rt: Runtime, role: str, brain: dict) -> None:
    r = (brain.get("roles") or {}).get(role) or {}
    rows = r.get("compatible_models") or []
    current = r.get("configured_model") or r.get("model") or ""
    print(f"\n--- {r.get('label', role.upper())} ---")
    print("YAPAR   :", "; ".join(r.get("does") or []))
    print("YAPMAZ  :", "; ".join(r.get("does_not") or []))
    for i, item in enumerate(rows, start=1):
        marker = "*" if item.get("name") == current else " "
        print(f"[{i}] {marker} {item.get('name')}  uyum={item.get('compatibility', 0)}/100")
    choice = input("Model no (bos=geri): ").strip()
    if not choice:
        return
    try:
        idx = int(choice) - 1
        if idx < 0 or idx >= len(rows):
            raise ValueError
        model = rows[idx]["name"]
        rt.llm.switch_route_model(role, model, persist=True)
        print(f"{role.upper()} modeli degisti: {model}")
    except ValueError:
        print("Gecersiz secim.")
    except Exception as exc:
        print("Rol kilidi modeli reddetti:", exc)


def interactive(home=None) -> int:
    rt = Runtime(home)
    while True:
        brain = _print_status(rt)
        print("\n[D] Uyumlu modelleri 5 role otomatik dagit")
        print("[A] Yavas-model otomatik hizlanmayi ac/kapat")
        print("[R] Gecici hiz rotalarini sifirla")
        print("[Q] Cikis")
        choice = input("Secim: ").strip().lower()
        if choice == "q":
            return 0
        if choice == "d":
            try:
                mapping = rt.llm.assign_recommended_roles(persist=True)
                print("Otomatik dagitim:", mapping)
            except Exception as exc:
                print("Dagitim basarisiz:", exc)
            continue
        if choice == "a":
            rt.llm.set_auto_brain_switch(not rt.llm.auto_brain_switch, persist=True)
            continue
        if choice == "r":
            rt.llm.reset_runtime_overrides()
            continue
        try:
            idx = int(choice) - 1
            if idx < 0 or idx >= len(ROLE_ORDER):
                raise ValueError
            _change_role(rt, ROLE_ORDER[idx], brain)
        except ValueError:
            print("Gecersiz secim.")


def main() -> int:
    return interactive()


if __name__ == "__main__":
    raise SystemExit(main())
