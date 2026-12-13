# Third-party notices

Checkpointer's own code, images, animations and logo are covered by the [MIT licence](LICENSE). This file lists everything else that is in this repository or in the Windows release, with its licence. It is a good-faith inventory, not legal advice.

The Claude Code card icon (`icon-claude.png`) is an original speech-bubble glyph made by [brand/make_assistant_icon.py](brand/make_assistant_icon.py). It is not Anthropic's logo.

## Windows release (FINAL-WINDOWS)

The release bundles an unmodified, trimmed copy of the local CPython build. The `licenses` folder of every release carries the full texts listed below.

| Component | Version | Licence | Text in the release |
|---|---|---|---|
| CPython runtime (`python313.dll`, standard library, `pythonw.exe`) | 3.13.7 | PSF License Version 2 | `Python-LICENSE.txt` |
| Code compiled into the CPython build: libffi, zlib, libmpdec (mpdecimal), mimalloc, SipHash, dtoa and others listed by CPython | as shipped with 3.13.7 (zlib 1.3.1, libmpdec 4.0.0) | MIT, zlib, BSD-2-Clause and others, as named in each section | `Python-incorporated-software.txt`, taken from CPython's own documentation, and `Python-LICENSE.txt` |
| Tcl/Tk (`tcl86t.dll`, `tk86t.dll`, script libraries) | 8.6 | Tcl/Tk licence (BSD-style) | `Tcl-Tk-LICENSE.txt` |
| Microsoft Visual C++ runtime (`vcruntime140.dll`, `vcruntime140_1.dll`) | as shipped with CPython | Microsoft Distributable Code | the "Additional Conditions for this Windows binary build" section in `Python-LICENSE.txt` |

The release leaves out the CPython extension modules that wrap OpenSSL, SQLite, bzip2, xz and expat (`_ssl`, `_hashlib`, `_sqlite3`, `_bz2`, `_lzma`, `pyexpat`), so those libraries are not shipped.

The launcher (`Checkpointer.exe`) is compiled from [Launcher.cs](packaging/windows/Launcher.cs) by the .NET Framework 4 compiler that ships with Windows. It uses the .NET Framework already on the machine and does not include it.

**Not bundled:**
- **FFmpeg.** If FFmpeg is already on PATH, Checkpointer starts it as a separate program to play the decorative clips. Without it, Checkpointer shows still images instead.
- **Fonts.** The interface uses Segoe UI, a font that comes with Windows.
- **Blender, Claude Code and Codex.** Checkpointer only detects these programs and talks to them. It does not include any of their code.

## Design references (not included)

The glass interaction studies drew on three MIT-licensed agent design guides from [MengTo/Skills](https://github.com/MengTo/Skills/tree/cca600cf28d1787f155074d1e623317a72bfe113/agent-skills/ui), copyright 2026 Meng To: `moss-glass-controls`, `refract-liquid-glass` and `shade-glass-button-press`. This repository and the Windows release include none of their files.

## Trademarks

Claude and Claude Code are trademarks of Anthropic. Codex is a trademark of OpenAI. Blender is a trademark of the Blender Foundation. Python is a trademark of the Python Software Foundation. Checkpointer uses these names only to identify the programs it works with. It is not affiliated with, endorsed by or sponsored by any of these organisations.
