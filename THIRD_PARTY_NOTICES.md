# Third-party code

The compatibility package name `computer_mcp` is retained. The `actions/`, core
utility modules, CLI and package entry points originate from computer-mcp 0.0.7
(MIT), copied from the existing installed baseline to make this repository
self-contained rather than relying on edits to another distribution's files.
The Icon Control patch layer and execution guards are maintained in this repository.
Retained upstream module docstrings and the repository MIT license apply.
Runtime dependencies retain their own licenses and are declared in pyproject.toml.

## v1.5.0 Background Execution Design References (MIT)

The v1.5.0 background-first architecture draws design inspiration from the following
MIT-licensed open-source projects (clean-room adapted for Icon Control):

- `VortexJer/PC-Control` (MIT) — focus-safe UIA/Win32 routing, RichEdit TOM range writes, and static zero-focus-hijack gates.
- `wszx11/agent-control-fabric` (MIT) — No-Raise foreground hand-back contract, cross-process `ResourceLock`, offscreen `PrintWindow` capture, and `CreateDesktopW` isolation.
- `skulitom/Anode` (MIT) — Windows RDP Child Session seat-proxy model and edition capability gating.
- `openai/openai-cua-sample-app` (MIT) & `google-gemini/computer-use-preview` (Apache-2.0) — isolated environment abstraction and action intent conventions.
