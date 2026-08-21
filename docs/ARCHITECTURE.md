# Turan AI Architecture

## Overview

Turan AI V23 is organized as a local orchestration layer around specialized agents. The central design goal is to ground every Windows task in observable machine state before any action is planned.

## Task lifecycle

1. **Intent contract**: determine domain, read-only state, internet permission, visible UI intent, verification requirement, and destructive-risk markers.
2. **Windows Intelligence**: gather read-only evidence from the active session, visible windows, processes, application catalog, known user paths, and available operator capabilities.
3. **Target lock**: resolve named applications/windows against real candidates.
4. **Model routing**: choose UI, smart, code, vision, or reviewer brain according to the work.
5. **Mission planning**: decompose multi-step work into milestones.
6. **Action**: execute through the narrowest suitable agent.
7. **Observation**: collect local state or visual/UI evidence.
8. **Validation**: run functional/visual/web/quality gates as applicable.
9. **Evidence review**: an independent reviewer decides whether completion is justified.
10. **Memory and audit**: persist useful results and traceable events.

## Main modules

| Module | Responsibility |
|---|---|
| `windows_intelligence.py` | Read-only Windows grounding and task contract |
| `task_engine.py` | Main tool/action orchestration |
| `mission_engine.py` / `mission_controller2.py` | Multi-step mission planning and recovery |
| `desktop_operator.py` | Visible Windows UI operation |
| `multi_brain.py` / `router.py` | Role-aware LLM routing |
| `validators.py` | Functional, visual, web and quality validation |
| `v20_core.py` | Evidence reviewer and reliability controls |
| `self_improve.py` | Isolated, test-gated candidate improvement |
| `policy.py` | File/network safety boundaries |
| `memory.py` / `db.py` | Local memory and persisted task state |
| `audit.py` | Structured local audit events |
| `control_room.py` | Local HTTP control room and API |

## Trust boundaries

Turan distinguishes between:

- **Reasoning**: model output is a proposal, never trusted as proof by itself.
- **Observation**: local OS/UI state is evidence.
- **Action**: performed only by explicit agent tools and policy gates.
- **Verification**: separate validators and reviewer determine success.

This separation is intended to reduce hallucinated actions and false completion reports.
