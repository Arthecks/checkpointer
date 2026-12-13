# Contributing to Checkpointer

Thank you for helping. Checkpointer is an early alpha, so clear bug reports matter as much as code.

## Reporting a bug

Open a **Bug report** issue. The template asks for the details that help most:
- your Windows version and Checkpointer version, and how you installed it (Setup, single EXE, portable or source);
- which tools are involved (Claude Code, Codex, Blender) and their versions;
- what you did, what you expected and what happened.

`Checkpointer.exe --diagnose report.txt` writes a read-only integration report without file paths. Attach it if it is relevant.

**Please do not share private data.** Never paste:
- tokens, API keys or `auth.json`;
- full session logs or conversation text;
- personal file paths;
- screenshots that show account details.

Report security problems privately as described in [SECURITY.md](SECURITY.md), not in a public issue.

## Suggesting a feature

Open a **Feature request** issue. Describe the problem first, then your idea. Checkpointer's principles decide what fits:

- **Local first.** No accounts, telemetry, network calls or paid services.
- **Observe, don't act.** Checkpointer never stops, restarts or controls an AI tool on its own, and never overwrites project files.
- **Honest data.** Show unknown or stale data as unknown or stale. Keep estimates apart from actual charges.
- **Consent.** Any change to another tool's settings is explained, confirmed, backed up and removable.

## Development setup

You need Python 3.10 or newer with Tk 8.6. There are no third-party runtime dependencies.

```powershell
git clone https://github.com/OWNER/checkpointer.git   # replace OWNER with the GitHub account
cd checkpointer
python Checkpointer.pyw                         # run the desktop app from source
$env:PYTHONPATH = "src"
python -m unittest discover -s tests            # the full test suite
```

On Windows, `py -3.13 -I -B packaging/windows/build.py` builds the release into `FINAL-WINDOWS/`. The build downloads nothing. It fails if a personal path, your user name or a common credential pattern would ship. To check for more personal markers, list them one per line in `packaging/windows/private-markers.txt`. Git ignores that file.

Read [ARCHITECTURE.md](ARCHITECTURE.md) before larger changes. The [technical reference](docs/REFERENCE.md) describes the command line tools.

## Pull requests

- Keep changes focused. One topic per pull request.
- Add or update tests. All tests must pass on Python 3.10 and 3.13.
- Keep provider-specific logic in its own adapter. Every user-facing string needs an English and a Turkish text (`src/checkpointer_guard/desktop/language.py`).
- Test only against disposable fixtures and temporary folders, never against real projects or your real `~/.claude` or `~/.codex`.
- Changes to the desktop design (the Liquid Glass look, layout and motion) need a short discussion in an issue first.
- Code, comments and public docs are written in English. The Turkish user guide is in [docs/GUIDE.tr.md](docs/GUIDE.tr.md).

By contributing, you agree that your contribution is licensed under the project's [MIT licence](LICENSE).
