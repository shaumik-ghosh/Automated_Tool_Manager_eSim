"""
gui/app.py
==========
Entry point for the Automated Tool Manager for eSim GUI.

Usage
-----
    python -m gui.app
    # or
    from gui.app import main; main()
"""

import logging
import sys
from pathlib import Path

# ---------------------------------------------------------------------------
# Project root on sys.path
# ---------------------------------------------------------------------------
_GUI_DIR      = Path(__file__).resolve().parent
_PROJECT_ROOT = _GUI_DIR.parent
if str(_PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(_PROJECT_ROOT))


def _setup_logging() -> None:
    """
    Configure application-wide logging via modules.logger.setup_logger().

    Settings are read from ConfigManager (config/settings.json).
    Falls back to safe defaults if the config cannot be loaded.
    """
    from modules.configuration import ConfigManager
    from modules.logger import setup_logger

    cfg = ConfigManager()
    cfg.load_config()

    setup_logger(config_manager=cfg, force=True)
    logging.getLogger(__name__).info("GUI session started.")


def main() -> None:
    """Create and run the ToolManagerApp main loop."""
    _setup_logging()

    try:
        import tkinter as tk
    except ImportError:
        print("ERROR: Tkinter is not available on this Python installation.\n"
              "Install python3-tk (Linux) or use the full Python installer (Windows).",
              file=sys.stderr)
        sys.exit(1)

    from gui.dashboard import ToolManagerApp

    app = ToolManagerApp()
    app.mainloop()


if __name__ == "__main__":
    main()
