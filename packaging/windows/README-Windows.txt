Checkpointer v0.1.0-alpha.1 for Windows (64-bit)
================================================

Experimental alpha, verified on Windows 10 22H2 64-bit. Windows 11 is expected to work but
has not been verified. Local only: no account, telemetry, paid service or background service.
Python does not need to be installed.

The files are not code-signed. Windows SmartScreen therefore shows "Windows protected your
PC" and "Unknown publisher" the first time; choose "More info" > "Run anyway". Some antivirus
products may scan or delay the first start. Check the files against SHA256SUMS.txt first:
  Get-FileHash -Algorithm SHA256 Checkpointer-v0.1.0-alpha.1-win64.exe

Choose one
----------
1. Install (recommended)
   Run Checkpointer-v0.1.0-alpha.1-win64-Setup.exe and confirm. It installs for the current user
   only (no administrator rights) into %LOCALAPPDATA%\Programs\Checkpointer, adds a
   Start menu entry and an entry in Settings > Apps.

2. Run without installing
   Start Checkpointer-v0.1.0-alpha.1-win64.exe. The first start unpacks the runtime into
   %LOCALAPPDATA%\Programs\Checkpointer\runtime (about 40 MB) and takes a few seconds.

3. Portable
   Extract Checkpointer-v0.1.0-alpha.1-win64-portable.zip completely and start
   Checkpointer\Checkpointer.exe. Nothing is unpacked elsewhere.

Uninstall
---------
Settings > Apps > Checkpointer > Uninstall, or run
  "%LOCALAPPDATA%\Programs\Checkpointer\Checkpointer.exe" --uninstall
Close Checkpointer first. The uninstaller also removes Checkpointer's own Claude Code
status line, limit alert and mod (settings.json is backed up first); other Claude settings
and skills are not touched. Portable copy: disconnect Claude Code in Settings > Integrations
before deleting the folder.
Program files, the Start menu entry and the unpacked runtime are
removed. Your settings and checkpoints are kept in %LOCALAPPDATA%\Checkpointer; delete that
folder yourself if you no longer need it. For the portable version, delete the folder.

Integrations
------------
On first start a setup wizard looks for Claude Code, Codex and Blender. It only checks
known folders. Codex needs no connection. For Claude Code it recommends, in one sheet:
- the Checkpointer mod (copied to %USERPROFILE%\.claude\skills\checkpointer-usage), which
  gives live 5-hour and weekly quotas, also in the Claude desktop app;
- the status line, for quotas in a terminal;
- a limit alert, which records only the time a usage limit stops a reply.
Nothing is changed before you confirm. Settings are backed up first, an existing status
line or foreign folder is never replaced, and each part can be removed any time in
Settings > Integrations. Nothing calls a model or creates extra usage. AI intervention
stays off.
  Checkpointer-v0.1.0-alpha.1-win64.exe --diagnose report.txt
writes a read-only integration report without file paths.

Check the runtime
-----------------
  Checkpointer-v0.1.0-alpha.1-win64.exe --self-test report.txt
writes a report and returns 0 when every module and the Tk window load correctly.

Command line
------------
The portable folder contains app\python.exe for the command-line tools, for example:
  Checkpointer\app\python.exe -I -m checkpointer_guard.cli --help

Integrity
---------
SHA256SUMS.txt lists the SHA-256 checksum of every file in this folder.
Checkpointer is released under the MIT licence. It and the third-party licences
(Python, Tcl/Tk, Microsoft runtime and the code compiled into Python) are in the
"licenses" folder. See SECURITY.md in the source repository for what is not yet verified.
