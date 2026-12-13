"""Start the local source checkout without installing a package.

``--claude-statusline`` runs the Claude Code status line bridge instead of the window.
"""

from pathlib import Path
import sys

if __name__ == "__main__":
    sys.path.insert(0, str(Path(__file__).resolve().parent / "src"))
    if "--claude-statusline" in sys.argv[1:]:
        from checkpointer_guard.ai.adapters.claude_statusline import main
    else:
        from checkpointer_guard.desktop.app import main

    main()
