# Turan AI V23 Feature Catalog

This catalog documents capabilities present in the V23 codebase. Features that can affect the desktop, network, software installation, camera, microphone, virtual machines, or games are gated by configuration, allowlists, explicit user approval, or a combination of those controls.

## 1. Windows Intelligence

- Reads the real Windows session before acting.
- Builds a task context from running processes, accessible windows, installed applications, user folders, and available UI capabilities.
- Resolves application aliases against real processes instead of relying only on model text.
- Uses target locking to keep multi-step tasks attached to the intended app/window.

## 2. Visible computer operator

- UI Automation plus normal mouse and keyboard input.
- Foreground-window checks before sensitive visible operations.
- Screenshot/vision fallback when deterministic UI access is insufficient.
- Human-visible application opening, navigation, typing, clicking, hotkeys, and waiting.
- Disk/content verification for supported file-writing workflows.

## 3. Developer workflows

- Specialist visible workflow for Visual Studio Code.
- Can create folders, open VS Code, write text/code files through the visible UI, save them, and verify the resulting file on disk.
- Code Brain role for generation, debugging, refactoring, and repair work.
- Builder and repair subsystems for controlled project changes.
- Regression checks before promoting self-improvement candidates.

## 4. Multi-Brain routing

Turan AI can assign different roles to different local models:

| Brain | Typical responsibility |
|---|---|
| UI Brain | Fast Windows/UI decisions and classification |
| Smart Brain | Planning, root-cause analysis, complex reasoning |
| Code Brain | Coding, debugging, refactoring |
| Vision Brain | Screen/camera image analysis |
| Reviewer Brain | Independent evidence review and completion decision |

The model mapping is configurable and can be adapted to the Ollama models installed on the host.

## 5. Mission engine and verified autonomy

- Breaks compound goals into milestones.
- Persists mission state for long multi-step work.
- Tracks task status and intermediate results.
- Supports recovery paths instead of immediately declaring failure.
- Uses an independent reviewer for evidence-sensitive mutations.
- Avoids reporting completion when expected evidence is missing.

## 6. Memory and learning state

- Persistent conversation/task memory.
- Failure memory for recurring problems.
- Visual memory for UI-related observations.
- Research-source memory.
- Task and mission history.
- Audit trail for tool and operator actions.

## 7. Research and browser layer

- Web search and multi-source research workflows.
- Deep-research engine for larger questions.
- Source-aware summaries through the research agent.
- Browser access can be disabled independently.
- Network safety separates ordinary public internet access from private/localhost targets.

## 8. System Doctor

Bounded Windows diagnostics include:

- CPU, RAM, disk, network-interface and high-memory-process checks.
- DNS resolution and internet connectivity probes.
- Recommendations based on measured state.
- Low-risk actions such as DNS cache flush or Explorer restart where appropriate.
- Direct navigation to Windows settings pages for network, sound, display, storage, updates, microphone, camera and other supported areas.

## 9. Software preparation and installation

- Searches/identifies WinGet packages instead of blindly executing model-generated package names.
- Detects ambiguous package matches.
- Keeps installation approval separate from preparation.
- Uses interactive installation where the workflow requires user involvement.
- Verifies installation by querying the exact package ID after the operation.
- A stricter Package Agent also supports an explicit package allowlist.

## 10. Vision and environment observation

- Desktop screenshot capture and analysis.
- Optional camera frame capture and analysis.
- Vision model is separated from reasoning/UI roles.
- Camera diagnostics can be run independently before enabling camera workflows.

## 11. Voice

- Optional offline Turkish speech recognition through Vosk-compatible models.
- Optional text-to-speech through `pyttsx3`.
- Wake-word configuration support.
- Voice is disabled unless explicitly enabled.
- Large speech models are intentionally kept outside Git history.

## 12. Repair and self-improvement lab

- Web repair engine.
- Screenshot-aware visual repair flow.
- Transactional backups before promoted visual changes.
- Candidate generation separated from promotion.
- Syntax, safety and regression gates before self-improvement candidates are accepted.
- Rollback/recovery behavior when verification fails.

## 13. Backup and versioning

- Local backup manager for important Turan state/source folders.
- Versioning/failure state in the V20+ core.
- Repair-specific backup directories for transactional changes.

## 14. VirtualBox integration

Optional fixed-command VirtualBox controller:

- List VMs and running VMs.
- Start a VM in GUI mode.
- Send ACPI power action.
- Create snapshots.
- Restore named snapshots.

It intentionally does not expose arbitrary `VBoxManage` passthrough.

## 15. Game Agent

Optional visible-input controller intended for explicitly allowed processes:

- Normal visible keyboard/mouse events only.
- Process allowlist.
- Limited safe-key set.
- No process injection, memory reading, anti-cheat bypass, hidden input, or similar behavior.
- Online-game automation is disabled by default.

## 16. Control Room

- Local web-based command center.
- Task/agent status and operational controls.
- Designed to bind to localhost by default.
- Neural-command / multi-brain status views in the V22+ interface lineage.

## 17. Deployment and diagnostics

- Windows `TURAN.bat` setup/start menu.
- Python entry point through `run.py`.
- Docker Compose example.
- Service deployment example.
- Compile checks and regression test suite.
- Separate hardware-oriented diagnostics for camera/microphone and real Windows behavior.
- GitHub Actions CI configured for Windows.

## 18. Security boundaries

- Workspace/path restrictions for file operations.
- Audit logging.
- Feature flags for sensitive capabilities.
- User approval around software installation and other elevated changes.
- Private/localhost network separation.
- High-risk destructive operations are not treated as ordinary autonomous tasks.
- Security-critical sources are protected from self-improvement promotion paths.

For the detailed threat and permission model, see [`docs/SECURITY_MODEL.md`](docs/SECURITY_MODEL.md).
