"""
tests/test_gui.py
=================
Headless-safe unit tests for the GUI package.

Strategy
--------
* Tkinter requires a display (or a virtual one).  We detect availability
  once at module load time and skip ALL rendering tests when Tkinter/Tk
  is not usable (e.g. CI without DISPLAY).
* Logic that does NOT require a Tk root (components constants, helper
  functions, backend integration via mocks) always runs.
* When Tkinter IS available we use a hidden root (withdraw()) so windows
  never appear on screen.

Run with:
    python -m unittest tests.test_gui -v
"""

import copy
import os
import sys
import threading
import unittest
from unittest.mock import MagicMock, patch

# ---------------------------------------------------------------------------
# Project root on sys.path
# ---------------------------------------------------------------------------
PROJECT_ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
if PROJECT_ROOT not in sys.path:
    sys.path.insert(0, PROJECT_ROOT)

# ---------------------------------------------------------------------------
# Detect Tkinter availability ONCE
# ---------------------------------------------------------------------------
_TK_AVAILABLE = False
_TK_ROOT = None

def _try_tk():
    global _TK_AVAILABLE, _TK_ROOT
    try:
        import tkinter as tk
        root = tk.Tk()
        root.withdraw()
        _TK_ROOT = root
        _TK_AVAILABLE = True
    except Exception:
        _TK_AVAILABLE = False

_try_tk()

requires_tk = unittest.skipUnless(_TK_AVAILABLE,
    "Tkinter display not available — skipping widget tests")

# ---------------------------------------------------------------------------
# Always-importable non-widget helpers
# ---------------------------------------------------------------------------
from gui.components import (
    PALETTE, FONTS, STATUS_COLORS,
    configure_ttk_style,
)


# ===========================================================================
# Tests that never need a display
# ===========================================================================

class TestPaletteConstants(unittest.TestCase):
    """Palette / font / status-color dicts must be properly formed."""

    def test_palette_has_required_keys(self):
        for key in ("bg", "sidebar", "surface", "accent", "success",
                    "warning", "error", "text"):
            with self.subTest(key=key):
                self.assertIn(key, PALETTE)

    def test_palette_values_are_hex_strings(self):
        for key, val in PALETTE.items():
            with self.subTest(key=key):
                self.assertIsInstance(val, str)
                self.assertTrue(val.startswith("#"),
                                msg=f"Palette[{key}]={val!r} not a hex colour")

    def test_fonts_have_required_keys(self):
        for key in ("title", "heading", "body", "small", "mono", "nav"):
            with self.subTest(key=key):
                self.assertIn(key, FONTS)

    def test_font_values_are_tuples(self):
        for key, val in FONTS.items():
            with self.subTest(key=key):
                self.assertIsInstance(val, tuple)
                self.assertGreaterEqual(len(val), 2)

    def test_status_colors_non_empty(self):
        self.assertGreater(len(STATUS_COLORS), 0)

    def test_status_colors_are_hex(self):
        for status, colour in STATUS_COLORS.items():
            with self.subTest(status=status):
                self.assertTrue(colour.startswith("#"),
                                msg=f"STATUS_COLORS[{status!r}]={colour!r}")


class TestBackendImports(unittest.TestCase):
    """GUI dashboard imports from backend modules must resolve without error."""

    def test_import_dashboard(self):
        try:
            import gui.dashboard as _dash
        except ImportError as exc:
            self.fail(f"gui.dashboard failed to import: {exc}")

    def test_import_app(self):
        try:
            import gui.app as _app
        except ImportError as exc:
            self.fail(f"gui.app failed to import: {exc}")

    def test_dashboard_exports_app_title(self):
        from gui.dashboard import APP_TITLE, APP_VERSION
        self.assertIsInstance(APP_TITLE, str)
        self.assertGreater(len(APP_TITLE), 0)
        self.assertIsInstance(APP_VERSION, str)

    def test_dashboard_window_dimensions(self):
        from gui.dashboard import WIN_WIDTH, WIN_HEIGHT
        self.assertGreater(WIN_WIDTH, 0)
        self.assertGreater(WIN_HEIGHT, 0)


class TestHelperFunction(unittest.TestCase):
    """Non-widget helpers in dashboard.py."""

    def test_status_tag_installed(self):
        from gui.dashboard import _status_tag
        self.assertEqual(_status_tag(True),  "installed")
        self.assertEqual(_status_tag(False), "missing")

    def test_compat_tag_mapping(self):
        from gui.dashboard import _compat_tag
        from modules.compatibility import CompatStatus
        self.assertEqual(_compat_tag(CompatStatus.COMPATIBLE),        "compatible")
        self.assertEqual(_compat_tag(CompatStatus.INCOMPATIBLE),      "missing")
        self.assertEqual(_compat_tag(CompatStatus.UPDATE_RECOMMENDED),"update_rec")
        self.assertEqual(_compat_tag(CompatStatus.NOT_INSTALLED),     "missing")
        self.assertEqual(_compat_tag(CompatStatus.UNKNOWN),           "unknown")
        self.assertEqual(_compat_tag(""),                              "")


# ===========================================================================
# Tests that require a Tk display
# ===========================================================================

@requires_tk
class TestConfigureTtkStyle(unittest.TestCase):

    def test_returns_style_object(self):
        import tkinter.ttk as ttk
        style = configure_ttk_style()
        self.assertIsInstance(style, ttk.Style)


@requires_tk
class TestSummaryCard(unittest.TestCase):

    def setUp(self):
        import tkinter as tk
        self.root = _TK_ROOT
        self.frame = tk.Frame(self.root)

    def tearDown(self):
        self.frame.destroy()

    def test_summary_card_creates(self):
        from gui.components import SummaryCard
        card = SummaryCard(self.frame, title="Test", value="42")
        card.pack()
        self.assertIsNotNone(card)

    def test_summary_card_set_value(self):
        from gui.components import SummaryCard
        card = SummaryCard(self.frame, title="Test", value="0")
        card.set_value("99")
        # No exception means pass


@requires_tk
class TestStatusBadge(unittest.TestCase):

    def setUp(self):
        import tkinter as tk
        self.root = _TK_ROOT
        self.frame = tk.Frame(self.root)

    def tearDown(self):
        self.frame.destroy()

    def test_badge_creates_for_known_status(self):
        from gui.components import StatusBadge
        badge = StatusBadge(self.frame, "COMPATIBLE")
        badge.pack()
        self.assertIsNotNone(badge)

    def test_badge_creates_for_unknown_status(self):
        from gui.components import StatusBadge
        badge = StatusBadge(self.frame, "SOME_WEIRD_STATUS")
        badge.pack()
        self.assertIsNotNone(badge)

    def test_set_status(self):
        from gui.components import StatusBadge
        badge = StatusBadge(self.frame, "COMPATIBLE")
        badge.set_status("INCOMPATIBLE")
        self.assertEqual(badge.cget("text"), "INCOMPATIBLE")


@requires_tk
class TestScrollableFrame(unittest.TestCase):

    def setUp(self):
        import tkinter as tk
        self.root = _TK_ROOT
        self.frame = tk.Frame(self.root)

    def tearDown(self):
        self.frame.destroy()

    def test_creates_inner(self):
        from gui.components import ScrollableFrame
        sf = ScrollableFrame(self.frame)
        sf.pack()
        self.assertIsNotNone(sf.inner)

    def test_children_added_to_inner(self):
        import tkinter.ttk as ttk
        from gui.components import ScrollableFrame
        sf = ScrollableFrame(self.frame)
        sf.pack()
        label = ttk.Label(sf.inner, text="hello")
        label.pack()
        self.assertIn(label, sf.inner.winfo_children())


@requires_tk
class TestLogViewer(unittest.TestCase):

    def setUp(self):
        import tkinter as tk
        self.root = _TK_ROOT
        self.frame = tk.Frame(self.root)

    def tearDown(self):
        self.frame.destroy()

    def test_creates_without_error(self):
        from gui.components import LogViewer
        lv = LogViewer(self.frame)
        lv.pack()
        self.assertIsNotNone(lv)

    def test_append_does_not_raise(self):
        from gui.components import LogViewer
        lv = LogViewer(self.frame)
        lv.append("Hello World", "info")

    def test_clear_does_not_raise(self):
        from gui.components import LogViewer
        lv = LogViewer(self.frame)
        lv.append("some text")
        lv.clear()

    def test_set_text_does_not_raise(self):
        from gui.components import LogViewer
        lv = LogViewer(self.frame)
        lv.set_text("full replacement text", "success")


@requires_tk
class TestBuildTreeview(unittest.TestCase):

    def setUp(self):
        import tkinter as tk
        self.root = _TK_ROOT
        self.frame = tk.Frame(self.root)

    def tearDown(self):
        self.frame.destroy()

    def test_creates_treeview(self):
        import tkinter.ttk as ttk
        from gui.components import build_treeview
        cols = [("a", "Col A", 100, "w"), ("b", "Col B", 80, "center")]
        tree = build_treeview(self.frame, cols)
        self.assertIsInstance(tree, ttk.Treeview)

    def test_columns_configured(self):
        from gui.components import build_treeview
        cols = [("x", "X Col", 120, "w"), ("y", "Y Col", 100, "center")]
        tree = build_treeview(self.frame, cols)
        self.assertIn("x", tree["columns"])
        self.assertIn("y", tree["columns"])


@requires_tk
class TestToolManagerApp(unittest.TestCase):
    """
    Test the main ToolManagerApp window.
    Backend calls are mocked so no real detection/subprocess happens.
    """

    def _make_fake_detection(self):
        return {
            "python":    {"name": "Python",   "installed": True,  "version": "3.11.6", "path": "/usr/bin/python3", "error": None},
            "git":       {"name": "Git",      "installed": True,  "version": "2.43.0", "path": "/usr/bin/git",     "error": None},
            "ngspice":   {"name": "Ngspice",  "installed": False, "version": None,     "path": None,               "error": "not found"},
            "kicad":     {"name": "KiCad",    "installed": False, "version": None,     "path": None,               "error": "not found"},
            "verilator": {"name": "Verilator","installed": True,  "version": "5.016",  "path": "/usr/bin/verilator","error": None},
            "xschem":    {"name": "Xschem",   "installed": False, "version": None,     "path": None,               "error": "not found"},
            "make":      {"name": "Make",     "installed": True,  "version": "4.3",    "path": "/usr/bin/make",     "error": None},
            "gcc":       {"name": "GCC",      "installed": True,  "version": "12.2.0", "path": "/usr/bin/gcc",      "error": None},
        }

    def _make_fake_compat(self):
        from modules.compatibility import CompatResult, CompatStatus
        return {
            "python": CompatResult("python", "Python", "3.11.6", "3.8.0", "3.10.0",
                                   CompatStatus.COMPATIBLE, "OK", "No action."),
            "git":    CompatResult("git",    "Git",    "2.43.0", "2.17.0","2.35.0",
                                   CompatStatus.COMPATIBLE, "OK", "No action."),
        }

    @patch("gui.dashboard.detect_all_tools")
    @patch("gui.dashboard.check_all_compatibility")
    def test_app_creates(self, mock_compat, mock_det):
        mock_det.return_value    = self._make_fake_detection()
        mock_compat.return_value = self._make_fake_compat()
        from gui.dashboard import ToolManagerApp
        app = ToolManagerApp()
        app.withdraw()
        self.assertIsNotNone(app)
        app.destroy()

    @patch("gui.dashboard.detect_all_tools")
    @patch("gui.dashboard.check_all_compatibility")
    def test_all_sections_built(self, mock_compat, mock_det):
        mock_det.return_value    = self._make_fake_detection()
        mock_compat.return_value = self._make_fake_compat()
        from gui.dashboard import ToolManagerApp
        app = ToolManagerApp()
        app.withdraw()
        expected = {"dashboard", "detect", "install", "update",
                    "compat", "config", "logs", "about"}
        self.assertEqual(set(app._sections.keys()), expected)
        app.destroy()

    @patch("gui.dashboard.detect_all_tools")
    @patch("gui.dashboard.check_all_compatibility")
    def test_switch_section(self, mock_compat, mock_det):
        mock_det.return_value    = self._make_fake_detection()
        mock_compat.return_value = self._make_fake_compat()
        from gui.dashboard import ToolManagerApp
        app = ToolManagerApp()
        app.withdraw()
        for section_key in app._sections:
            app._switch_section(section_key)
            self.assertEqual(app._current_key, section_key)
        app.destroy()

    @patch("gui.dashboard.detect_all_tools")
    @patch("gui.dashboard.check_all_compatibility")
    def test_detection_results_stored(self, mock_compat, mock_det):
        fake = self._make_fake_detection()
        mock_det.return_value    = fake
        mock_compat.return_value = self._make_fake_compat()
        from gui.dashboard import ToolManagerApp
        app = ToolManagerApp()
        app.withdraw()
        # Give the background thread a moment
        app.update()
        # detection_results is populated
        self.assertIsInstance(app.detection_results, dict)
        app.destroy()

    @patch("gui.dashboard.detect_all_tools")
    @patch("gui.dashboard.check_all_compatibility")
    def test_config_manager_loaded(self, mock_compat, mock_det):
        mock_det.return_value    = self._make_fake_detection()
        mock_compat.return_value = self._make_fake_compat()
        from gui.dashboard import ToolManagerApp
        from modules.configuration import ConfigManager
        app = ToolManagerApp()
        app.withdraw()
        self.assertIsInstance(app.config_manager, ConfigManager)
        app.destroy()


@requires_tk
class TestDashboardSection(unittest.TestCase):

    def _make_fake_detection(self):
        return {
            "git":     {"name": "Git",    "installed": True,  "version": "2.43.0", "path": "/usr/bin/git",    "error": None},
            "ngspice": {"name": "Ngspice","installed": False, "version": None,     "path": None,              "error": "not found"},
        }

    def _make_fake_compat(self):
        from modules.compatibility import CompatResult, CompatStatus
        return {
            "git": CompatResult("git", "Git", "2.43.0", "2.17.0", "2.35.0",
                                CompatStatus.COMPATIBLE, "OK", ""),
        }

    @patch("gui.dashboard.detect_all_tools")
    @patch("gui.dashboard.check_all_compatibility")
    def test_refresh_data_does_not_raise(self, mock_compat, mock_det):
        mock_det.return_value    = self._make_fake_detection()
        mock_compat.return_value = self._make_fake_compat()
        from gui.dashboard import ToolManagerApp
        app = ToolManagerApp()
        app.withdraw()
        dash = app._sections["dashboard"]
        dash.refresh_data(self._make_fake_detection(), self._make_fake_compat())
        app.destroy()

    @patch("gui.dashboard.detect_all_tools")
    @patch("gui.dashboard.check_all_compatibility")
    def test_cards_present(self, mock_compat, mock_det):
        mock_det.return_value    = self._make_fake_detection()
        mock_compat.return_value = self._make_fake_compat()
        from gui.dashboard import ToolManagerApp
        app = ToolManagerApp()
        app.withdraw()
        dash = app._sections["dashboard"]
        self.assertTrue(hasattr(dash, "_card_total"))
        self.assertTrue(hasattr(dash, "_card_installed"))
        self.assertTrue(hasattr(dash, "_card_missing"))
        self.assertTrue(hasattr(dash, "_card_updates"))
        app.destroy()


@requires_tk
class TestSidebarNavigation(unittest.TestCase):

    @patch("gui.dashboard.detect_all_tools")
    @patch("gui.dashboard.check_all_compatibility")
    def test_sidebar_buttons_exist(self, mock_compat, mock_det):
        mock_det.return_value    = {}
        mock_compat.return_value = {}
        from gui.dashboard import ToolManagerApp
        app = ToolManagerApp()
        app.withdraw()
        expected = {"dashboard", "detect", "install", "update",
                    "compat", "config", "logs", "about"}
        self.assertEqual(set(app._sidebar._buttons.keys()), expected)
        app.destroy()

    @patch("gui.dashboard.detect_all_tools")
    @patch("gui.dashboard.check_all_compatibility")
    def test_set_active_changes_style(self, mock_compat, mock_det):
        mock_det.return_value    = {}
        mock_compat.return_value = {}
        from gui.dashboard import ToolManagerApp
        app = ToolManagerApp()
        app.withdraw()
        sidebar = app._sidebar
        sidebar.set_active("about")
        self.assertEqual(sidebar._active, "about")
        app.destroy()


@requires_tk
class TestInstallSectionWithMocks(unittest.TestCase):

    @patch("gui.dashboard.detect_all_tools")
    @patch("gui.dashboard.check_all_compatibility")
    @patch("gui.dashboard.get_install_plan")
    def test_install_section_refresh_plan_no_missing(
            self, mock_plan, mock_compat, mock_det):
        mock_det.return_value    = {}
        mock_compat.return_value = {}
        mock_plan.return_value   = []  # all installed
        from gui.dashboard import ToolManagerApp
        app = ToolManagerApp()
        app.withdraw()
        section = app._sections["install"]
        section._refresh_plan()
        # Tree should have one "All installed" row
        rows = section._tree.get_children()
        self.assertEqual(len(rows), 1)
        vals = section._tree.item(rows[0], "values")
        self.assertIn("installed", vals[0].lower())
        app.destroy()

    @patch("gui.dashboard.detect_all_tools")
    @patch("gui.dashboard.check_all_compatibility")
    @patch("gui.dashboard.get_install_plan")
    def test_install_section_shows_missing(
            self, mock_plan, mock_compat, mock_det):
        from modules.installer import InstallPlanEntry, OSFamily
        fake_entry = InstallPlanEntry(
            tool_key="ngspice", tool_name="Ngspice", installed=False,
            command=["sudo", "apt", "install", "-y", "ngspice"],
            guidance=None, os_family=OSFamily.UBUNTU,
        )
        mock_det.return_value    = {}
        mock_compat.return_value = {}
        mock_plan.return_value   = [fake_entry]
        from gui.dashboard import ToolManagerApp
        app = ToolManagerApp()
        app.withdraw()
        section = app._sections["install"]
        section._refresh_plan()
        rows = section._tree.get_children()
        self.assertEqual(len(rows), 1)
        vals = section._tree.item(rows[0], "values")
        self.assertEqual(vals[0], "Ngspice")
        app.destroy()


@requires_tk
class TestCompatibilitySectionWithMocks(unittest.TestCase):

    @patch("gui.dashboard.detect_all_tools")
    @patch("gui.dashboard.check_all_compatibility")
    @patch("gui.dashboard.get_platform_warnings")
    def test_populate_does_not_raise(
            self, mock_warn, mock_compat, mock_det):
        from modules.compatibility import CompatResult, CompatStatus
        fake_results = {
            "python": CompatResult("python", "Python", "3.11.6", "3.8.0", "3.10.0",
                                   CompatStatus.COMPATIBLE, "OK", "No action."),
        }
        mock_det.return_value    = {}
        mock_compat.return_value = fake_results
        mock_warn.return_value   = []
        from gui.dashboard import ToolManagerApp
        app = ToolManagerApp()
        app.withdraw()
        section = app._sections["compat"]
        section._populate(fake_results)
        rows = section._tree.get_children()
        self.assertEqual(len(rows), 1)
        app.destroy()


@requires_tk
class TestConfigurationSectionWithMocks(unittest.TestCase):

    @patch("gui.dashboard.detect_all_tools")
    @patch("gui.dashboard.check_all_compatibility")
    def test_config_section_has_vars(self, mock_compat, mock_det):
        mock_det.return_value    = {}
        mock_compat.return_value = {}
        from gui.dashboard import ToolManagerApp
        app = ToolManagerApp()
        app.withdraw()
        section = app._sections["config"]
        self.assertIsInstance(section._vars, dict)
        self.assertGreater(len(section._vars), 0)
        app.destroy()

    @patch("gui.dashboard.detect_all_tools")
    @patch("gui.dashboard.check_all_compatibility")
    def test_save_valid_settings_does_not_raise(self, mock_compat, mock_det):
        mock_det.return_value    = {}
        mock_compat.return_value = {}
        from gui.dashboard import ToolManagerApp
        app = ToolManagerApp()
        app.withdraw()
        section = app._sections["config"]
        # Setting valid values should not raise
        for path, var in section._vars.items():
            current = section._cfg.get_setting(path)
            var.set(current)
        section._on_save()   # should not throw
        app.destroy()


@requires_tk
class TestLogsSection(unittest.TestCase):

    @patch("gui.dashboard.detect_all_tools")
    @patch("gui.dashboard.check_all_compatibility")
    def test_logs_section_handles_missing_log(self, mock_compat, mock_det):
        mock_det.return_value    = {}
        mock_compat.return_value = {}
        from gui.dashboard import ToolManagerApp
        app = ToolManagerApp()
        app.withdraw()
        section = app._sections["logs"]
        # Pointing at non-existent log should not raise
        section._on_refresh()
        app.destroy()


if __name__ == "__main__":
    unittest.main(verbosity=2)
