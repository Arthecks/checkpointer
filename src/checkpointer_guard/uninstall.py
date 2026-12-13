"""Run by the Windows uninstaller: remove Checkpointer's own Claude Code integrations.

Prints one line without paths and exits 1 if a part could not be removed.
"""
import sys

from .desktop.data import config_path
from .integrations import remove_claude


def main():
    # The same backup folder the desktop app uses before it changes Claude's settings.
    results = remove_claude(config_path().with_name("backups"))
    print("claude " + " ".join(f"{part}={state}" for part, state in results.items()))
    return 1 if "error" in results.values() else 0


if __name__ == "__main__":
    sys.exit(main())
