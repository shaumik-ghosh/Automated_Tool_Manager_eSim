"""
tests/test_compatibility.py
===========================
Unit tests for modules/compatibility.py.

All file I/O, detect_all_tools(), and detect_os() calls are mocked so the
suite runs fully offline and independently on any OS.

Run with:
    python -m unittest tests.test_compatibility -v
"""

import sys
import os
import json
import unittest
from unittest.mock import patch, mock_open, MagicMock

# ---------------------------------------------------------------------------
# Ensure project root is on sys.path
# ---------------------------------------------------------------------------
PROJECT_ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
if PROJECT_ROOT not in sys.path:
    sys.path.insert(0, PROJECT_ROOT)

from modules.compatibility import (    # noqa: E402
    _parse_version,
    _version_gte,
    _version_lt,
    load_compatibility_config,
    check_tool_compatibility,
    check_all_compatibility,
    get_platform_warnings,
    generate_compatibility_report,
    CompatResult,
    CompatStatus,
    DEFAULT_CONFIG_PATH,
)
from modules.installer import OSFamily  # noqa: E402


# ===========================================================================
# Minimal valid config used throughout many tests
# ===========================================================================

MINIMAL_CONFIG = {
    "schema_version": "1.0",
    "tools": {
        "python": {
            "display_name": "Python",
            "min_version": "3.8.0",
            "recommended_version": "3.10.0",
            "update_recommended_below": "3.9.0",
            "incompatible_below": "3.0.0",
            "notes": "Test note.",
            "supported_os": ["ubuntu", "debian", "fedora", "windows"],
        },
        "ngspice": {
            "display_name": "Ngspice",
            "min_version": "31.0",
            "recommended_version": "36.0",
            "update_recommended_below": "34.0",
            "incompatible_below": None,
            "notes": "Simulation engine.",
            "supported_os": ["ubuntu", "debian", "fedora"],
        },
        "verilator": {
            "display_name": "Verilator",
            "min_version": None,         # intentionally unknown
            "recommended_version": "5.0.0",
            "update_recommended_below": None,
            "incompatible_below": None,
            "notes": "No min version documented.",
            "supported_os": ["ubuntu", "debian", "fedora"],
        },
    }
}


def _all_installed(versions: dict = None) -> dict:
    defaults = {
        "python":    "3.11.6",
        "ngspice":   "36.0",
        "verilator": "5.016",
        "kicad":     "7.0.0",
        "xschem":    "3.4.0",
        "make":      "4.3",
        "gcc":       "12.2.0",
        "git":       "2.43.0",
    }
    if versions:
        defaults.update(versions)
    return {
        key: {
            "name": key.capitalize(), "installed": True,
            "version": ver, "path": f"/usr/bin/{key}", "error": None,
        }
        for key, ver in defaults.items()
    }


def _not_installed(tool_key: str) -> dict:
    base = _all_installed()
    base[tool_key] = {
        "name": tool_key.capitalize(), "installed": False,
        "version": None, "path": None, "error": "not found",
    }
    return base


# ===========================================================================
# _parse_version
# ===========================================================================

class TestParseVersion(unittest.TestCase):

    def test_three_part(self):
        self.assertEqual(_parse_version("3.11.6"), (3, 11, 6))

    def test_two_part(self):
        self.assertEqual(_parse_version("4.3"), (4, 3))

    def test_none(self):
        self.assertEqual(_parse_version(None), ())

    def test_empty(self):
        self.assertEqual(_parse_version(""), ())

    def test_distro_suffix_stripped(self):
        v = _parse_version("12ubuntu1")
        self.assertEqual(v[0], 12)

    def test_leading_zeros(self):
        self.assertEqual(_parse_version("3.08.0"), (3, 8, 0))


# ===========================================================================
# _version_gte / _version_lt
# ===========================================================================

class TestVersionComparison(unittest.TestCase):

    def test_gte_equal(self):
        self.assertTrue(_version_gte("3.11.6", "3.11.6"))

    def test_gte_newer(self):
        self.assertTrue(_version_gte("3.12.0", "3.11.0"))

    def test_gte_older(self):
        self.assertFalse(_version_gte("3.7.0", "3.8.0"))

    def test_gte_none_installed(self):
        self.assertIsNone(_version_gte(None, "3.8.0"))

    def test_gte_none_minimum(self):
        self.assertIsNone(_version_gte("3.11.0", None))

    def test_lt_true(self):
        self.assertTrue(_version_lt("3.7.0", "3.8.0"))

    def test_lt_false(self):
        self.assertFalse(_version_lt("3.9.0", "3.8.0"))

    def test_lt_none(self):
        self.assertIsNone(_version_lt(None, "3.8.0"))


# ===========================================================================
# load_compatibility_config
# ===========================================================================

class TestLoadCompatibilityConfig(unittest.TestCase):

    def test_loads_valid_json(self):
        json_str = json.dumps(MINIMAL_CONFIG)
        with patch("builtins.open", mock_open(read_data=json_str)):
            with patch("os.path.isfile", return_value=True):
                config = load_compatibility_config("/fake/path.json")
        self.assertIn("tools", config)
        self.assertIn("python", config["tools"])

    def test_returns_empty_when_file_not_found(self):
        with patch("os.path.isfile", return_value=False):
            config = load_compatibility_config("/nonexistent/path.json")
        self.assertEqual(config, {})

    def test_returns_empty_on_invalid_json(self):
        with patch("builtins.open", mock_open(read_data="{ not valid json")):
            with patch("os.path.isfile", return_value=True):
                config = load_compatibility_config("/fake/path.json")
        self.assertEqual(config, {})

    def test_returns_empty_on_os_error(self):
        with patch("builtins.open", side_effect=OSError("permission denied")):
            with patch("os.path.isfile", return_value=True):
                config = load_compatibility_config("/fake/path.json")
        self.assertEqual(config, {})

    def test_default_path_constant_exists(self):
        self.assertTrue(isinstance(DEFAULT_CONFIG_PATH, str))
        self.assertTrue(DEFAULT_CONFIG_PATH.endswith(".json"))

    def test_loads_actual_config_file(self):
        """Integration: the real config/tool_compatibility.json must be valid."""
        config = load_compatibility_config()   # uses default path
        self.assertIn("tools", config)
        self.assertGreater(len(config["tools"]), 0)


# ===========================================================================
# check_tool_compatibility
# ===========================================================================

class TestCheckToolCompatibility(unittest.TestCase):

    def _cfg(self, overrides: dict = None) -> dict:
        base = {
            "display_name": "Python",
            "min_version": "3.8.0",
            "recommended_version": "3.10.0",
            "update_recommended_below": "3.9.0",
            "incompatible_below": "3.0.0",
            "notes": "Test.",
            "supported_os": ["ubuntu", "debian", "fedora", "windows"],
        }
        if overrides:
            base.update(overrides)
        return base

    # --- Not installed ---

    def test_not_installed(self):
        r = check_tool_compatibility("python", None, self._cfg(),
                                     os_family=OSFamily.UBUNTU)
        self.assertEqual(r.status, CompatStatus.NOT_INSTALLED)
        self.assertIsNone(r.installed_version)

    # --- No min_version → UNKNOWN ---

    def test_unknown_when_no_min_version(self):
        cfg = self._cfg({"min_version": None})
        r = check_tool_compatibility("python", "3.11.6", cfg,
                                     os_family=OSFamily.UBUNTU)
        self.assertEqual(r.status, CompatStatus.UNKNOWN)

    # --- Unparseable version → UNKNOWN ---

    def test_unknown_on_unparseable_version(self):
        r = check_tool_compatibility("python", "unknown_version", self._cfg(),
                                     os_family=OSFamily.UBUNTU)
        self.assertEqual(r.status, CompatStatus.UNKNOWN)

    # --- Incompatible (below hard floor) ---

    def test_incompatible_below_floor(self):
        r = check_tool_compatibility("python", "2.7.18", self._cfg(),
                                     os_family=OSFamily.UBUNTU)
        self.assertEqual(r.status, CompatStatus.INCOMPATIBLE)

    # --- Incompatible (meets floor but below min) ---

    def test_incompatible_below_min(self):
        r = check_tool_compatibility("python", "3.6.9", self._cfg(),
                                     os_family=OSFamily.UBUNTU)
        self.assertEqual(r.status, CompatStatus.INCOMPATIBLE)

    # --- Update recommended ---

    def test_update_recommended(self):
        # 3.8.0 meets min (3.8.0) but is below update_recommended_below (3.9.0)
        r = check_tool_compatibility("python", "3.8.5", self._cfg(),
                                     os_family=OSFamily.UBUNTU)
        self.assertEqual(r.status, CompatStatus.UPDATE_RECOMMENDED)

    # --- Compatible ---

    def test_compatible(self):
        # 3.11.6 meets min (3.8.0) AND is above update_recommended_below (3.9.0)
        r = check_tool_compatibility("python", "3.11.6", self._cfg(),
                                     os_family=OSFamily.UBUNTU)
        self.assertEqual(r.status, CompatStatus.COMPATIBLE)

    def test_compatible_exact_minimum(self):
        # Exactly at minimum with no update threshold: should be compatible
        cfg = self._cfg({"update_recommended_below": None})
        r = check_tool_compatibility("python", "3.8.0", cfg,
                                     os_family=OSFamily.UBUNTU)
        self.assertEqual(r.status, CompatStatus.COMPATIBLE)

    # --- Result fields ---

    def test_result_contains_all_fields(self):
        r = check_tool_compatibility("python", "3.11.6", self._cfg(),
                                     os_family=OSFamily.UBUNTU)
        self.assertEqual(r.tool_key, "python")
        self.assertEqual(r.tool_name, "Python")
        self.assertEqual(r.installed_version, "3.11.6")
        self.assertEqual(r.min_version, "3.8.0")
        self.assertEqual(r.recommended_version, "3.10.0")
        self.assertIsInstance(r.explanation, str)
        self.assertIsInstance(r.recommended_action, str)

    # --- OS support flag ---

    def test_os_supported_true_for_ubuntu(self):
        r = check_tool_compatibility("python", "3.11.6", self._cfg(),
                                     os_family=OSFamily.UBUNTU)
        self.assertTrue(r.os_supported)

    def test_os_supported_false_for_unsupported_os(self):
        cfg = self._cfg({"supported_os": ["ubuntu", "debian"]})
        r = check_tool_compatibility("python", "3.11.6", cfg,
                                     os_family=OSFamily.WINDOWS)
        self.assertFalse(r.os_supported)

    # --- Explanation content ---

    def test_incompatible_explanation_mentions_min(self):
        r = check_tool_compatibility("python", "3.6.9", self._cfg(),
                                     os_family=OSFamily.UBUNTU)
        self.assertIn("3.6.9", r.explanation)
        self.assertIn("3.8.0", r.explanation)

    def test_compatible_action_is_no_action(self):
        r = check_tool_compatibility("python", "3.11.6", self._cfg(),
                                     os_family=OSFamily.UBUNTU)
        self.assertIn("No action required", r.recommended_action)

    def test_incompatible_action_mentions_update(self):
        r = check_tool_compatibility("python", "3.6.9", self._cfg(),
                                     os_family=OSFamily.UBUNTU)
        self.assertIn("Update", r.recommended_action)

    # --- Ngspice-like config (no incompatible_below) ---

    def test_no_incompatible_floor(self):
        cfg = {
            "display_name": "Ngspice",
            "min_version": "31.0",
            "recommended_version": "36.0",
            "update_recommended_below": "34.0",
            "incompatible_below": None,
            "notes": "",
            "supported_os": ["ubuntu"],
        }
        # Very old version, no hard floor: should be INCOMPATIBLE (below min)
        r = check_tool_compatibility("ngspice", "28.0", cfg,
                                     os_family=OSFamily.UBUNTU)
        self.assertEqual(r.status, CompatStatus.INCOMPATIBLE)


# ===========================================================================
# check_all_compatibility
# ===========================================================================

class TestCheckAllCompatibility(unittest.TestCase):

    @patch("modules.compatibility.load_compatibility_config",
           return_value=MINIMAL_CONFIG)
    @patch("modules.compatibility.detect_all_tools",
           return_value=_all_installed({"python": "3.11.6", "ngspice": "36.0",
                                        "verilator": "5.016"}))
    def test_returns_dict_with_all_tools(self, _det, _cfg):
        results = check_all_compatibility(os_family=OSFamily.UBUNTU)
        self.assertIn("python", results)
        self.assertIn("ngspice", results)
        self.assertIn("verilator", results)

    @patch("modules.compatibility.load_compatibility_config",
           return_value=MINIMAL_CONFIG)
    @patch("modules.compatibility.detect_all_tools",
           return_value=_all_installed({"python": "3.11.6"}))
    def test_all_results_are_CompatResult(self, _det, _cfg):
        results = check_all_compatibility(os_family=OSFamily.UBUNTU)
        for r in results.values():
            self.assertIsInstance(r, CompatResult)

    @patch("modules.compatibility.load_compatibility_config",
           return_value=MINIMAL_CONFIG)
    @patch("modules.compatibility.detect_all_tools",
           return_value=_not_installed("python"))
    def test_not_installed_tool_flagged(self, _det, _cfg):
        results = check_all_compatibility(os_family=OSFamily.UBUNTU)
        self.assertEqual(results["python"].status, CompatStatus.NOT_INSTALLED)

    @patch("modules.compatibility.load_compatibility_config", return_value={})
    @patch("modules.compatibility.detect_all_tools", return_value=_all_installed())
    def test_empty_config_returns_empty_dict(self, _det, _cfg):
        results = check_all_compatibility(os_family=OSFamily.UBUNTU)
        self.assertEqual(results, {})

    @patch("modules.compatibility.load_compatibility_config",
           return_value=MINIMAL_CONFIG)
    @patch("modules.compatibility.detect_all_tools",
           return_value=_all_installed({"python": "3.11.6", "ngspice": "36.0",
                                        "verilator": "5.016"}))
    def test_compatible_tool(self, _det, _cfg):
        results = check_all_compatibility(os_family=OSFamily.UBUNTU)
        self.assertEqual(results["python"].status, CompatStatus.COMPATIBLE)

    @patch("modules.compatibility.load_compatibility_config",
           return_value=MINIMAL_CONFIG)
    @patch("modules.compatibility.detect_all_tools",
           return_value=_all_installed({"python": "2.7.18"}))
    def test_incompatible_tool(self, _det, _cfg):
        results = check_all_compatibility(os_family=OSFamily.UBUNTU)
        self.assertEqual(results["python"].status, CompatStatus.INCOMPATIBLE)

    @patch("modules.compatibility.load_compatibility_config",
           return_value=MINIMAL_CONFIG)
    @patch("modules.compatibility.detect_all_tools",
           return_value=_all_installed({"python": "3.8.5"}))
    def test_update_recommended_tool(self, _det, _cfg):
        # 3.8.5 meets min (3.8.0) but is below update_recommended_below (3.9.0)
        results = check_all_compatibility(os_family=OSFamily.UBUNTU)
        self.assertEqual(results["python"].status, CompatStatus.UPDATE_RECOMMENDED)

    @patch("modules.compatibility.load_compatibility_config",
           return_value=MINIMAL_CONFIG)
    @patch("modules.compatibility.detect_all_tools",
           return_value=_all_installed({"verilator": "5.016"}))
    def test_no_min_version_gives_unknown(self, _det, _cfg):
        # verilator has min_version: null in MINIMAL_CONFIG
        results = check_all_compatibility(os_family=OSFamily.UBUNTU)
        self.assertEqual(results["verilator"].status, CompatStatus.UNKNOWN)

    @patch("modules.compatibility.load_compatibility_config",
           return_value=MINIMAL_CONFIG)
    @patch("modules.compatibility.detect_all_tools",
           return_value=_all_installed())
    def test_accepts_prebuilt_detection_results(self, _det, _cfg):
        pre = _all_installed({"python": "3.11.0", "ngspice": "36.0",
                               "verilator": "5.0"})
        results = check_all_compatibility(detection_results=pre,
                                          os_family=OSFamily.UBUNTU)
        self.assertIn("python", results)

    def test_integration_with_real_config(self):
        """Check that the real JSON config can be loaded and processed."""
        # Passes pre-built detection results so no subprocess is called,
        # but does NOT mock load_compatibility_config so the real JSON file is used.
        pre = _all_installed()
        results = check_all_compatibility(detection_results=pre,
                                          os_family=OSFamily.UBUNTU)
        # Real config defines these tools
        self.assertIn("python", results)
        self.assertIn("git", results)
        self.assertIn("ngspice", results)


# ===========================================================================
# get_platform_warnings
# ===========================================================================

class TestGetPlatformWarnings(unittest.TestCase):

    def test_windows_produces_warnings(self):
        warnings = get_platform_warnings(os_family=OSFamily.WINDOWS)
        self.assertGreater(len(warnings), 0)
        # At least one warning should mention Windows
        self.assertTrue(any("Windows" in w for w in warnings))

    def test_ubuntu_produces_no_warnings(self):
        warnings = get_platform_warnings(os_family=OSFamily.UBUNTU)
        self.assertEqual(warnings, [])

    def test_debian_produces_no_warnings(self):
        warnings = get_platform_warnings(os_family=OSFamily.DEBIAN)
        self.assertEqual(warnings, [])

    def test_unknown_os_produces_warning(self):
        warnings = get_platform_warnings(os_family=OSFamily.UNKNOWN)
        self.assertGreater(len(warnings), 0)

    def test_fedora_produces_notice(self):
        warnings = get_platform_warnings(os_family=OSFamily.FEDORA)
        self.assertGreater(len(warnings), 0)
        self.assertTrue(any("Fedora" in w for w in warnings))

    def test_returns_list(self):
        warnings = get_platform_warnings(os_family=OSFamily.UBUNTU)
        self.assertIsInstance(warnings, list)


# ===========================================================================
# generate_compatibility_report
# ===========================================================================

class TestGenerateCompatibilityReport(unittest.TestCase):

    def _make_results(self):
        return {
            "python": CompatResult(
                "python", "Python", "3.11.6", "3.8.0", "3.10.0",
                CompatStatus.COMPATIBLE, "Meets requirements.", "No action required."),
            "ngspice": CompatResult(
                "ngspice", "Ngspice", None, "31.0", "36.0",
                CompatStatus.NOT_INSTALLED, "Not installed.", "Install Ngspice."),
            "git": CompatResult(
                "git", "Git", "2.17.0", "2.17.0", "2.35.0",
                CompatStatus.UPDATE_RECOMMENDED, "Update recommended.", "Update Git."),
            "gcc": CompatResult(
                "gcc", "GCC", "6.5.0", "7.0.0", "11.0.0",
                CompatStatus.INCOMPATIBLE, "Below minimum.", "Update GCC."),
            "verilator": CompatResult(
                "verilator", "Verilator", "5.016", None, "5.0.0",
                CompatStatus.UNKNOWN, "No min version.", "Verify manually."),
        }

    def test_report_is_string(self):
        r = generate_compatibility_report(self._make_results(),
                                          os_family=OSFamily.UBUNTU)
        self.assertIsInstance(r, str)

    def test_report_contains_header(self):
        r = generate_compatibility_report(self._make_results(),
                                          os_family=OSFamily.UBUNTU)
        self.assertIn("Compatibility Report", r)

    def test_report_contains_all_tool_names(self):
        r = generate_compatibility_report(self._make_results(),
                                          os_family=OSFamily.UBUNTU)
        for name in ["Python", "Ngspice", "Git", "GCC", "Verilator"]:
            with self.subTest(name=name):
                self.assertIn(name, r)

    def test_report_shows_compatible(self):
        r = generate_compatibility_report(self._make_results(),
                                          os_family=OSFamily.UBUNTU)
        self.assertIn("COMPATIBLE", r)

    def test_report_shows_incompatible(self):
        r = generate_compatibility_report(self._make_results(),
                                          os_family=OSFamily.UBUNTU)
        self.assertIn("INCOMPATIBLE", r)

    def test_report_shows_update_recommended(self):
        r = generate_compatibility_report(self._make_results(),
                                          os_family=OSFamily.UBUNTU)
        self.assertIn("UPDATE RECOMMENDED", r)

    def test_report_shows_not_installed(self):
        r = generate_compatibility_report(self._make_results(),
                                          os_family=OSFamily.UBUNTU)
        self.assertIn("NOT INSTALLED", r)

    def test_report_shows_unknown(self):
        r = generate_compatibility_report(self._make_results(),
                                          os_family=OSFamily.UBUNTU)
        self.assertIn("UNKNOWN", r)

    def test_report_shows_versions(self):
        r = generate_compatibility_report(self._make_results(),
                                          os_family=OSFamily.UBUNTU)
        self.assertIn("3.11.6", r)
        self.assertIn("3.8.0", r)

    def test_report_calls_check_all_when_no_arg(self):
        with patch("modules.compatibility.check_all_compatibility",
                   return_value=self._make_results()) as mock_check:
            generate_compatibility_report(os_family=OSFamily.UBUNTU)
            mock_check.assert_called_once()

    def test_windows_report_contains_warning(self):
        r = generate_compatibility_report(self._make_results(),
                                          os_family=OSFamily.WINDOWS)
        self.assertIn("Windows", r)

    def test_summary_counts_in_report(self):
        # 1 COMPATIBLE, 1 INCOMPATIBLE, 1 UPDATE_RECOMMENDED, 1 NOT_INSTALLED, 1 UNKNOWN
        r = generate_compatibility_report(self._make_results(),
                                          os_family=OSFamily.UBUNTU)
        self.assertIn("Compatible  : 1", r)
        self.assertIn("Incompatible: 1", r)


# ===========================================================================
# CompatResult shape
# ===========================================================================

class TestCompatResultShape(unittest.TestCase):

    def test_all_attributes_accessible(self):
        r = CompatResult(
            tool_key="gcc", tool_name="GCC",
            installed_version="12.2.0", min_version="7.0.0",
            recommended_version="11.0.0",
            status=CompatStatus.COMPATIBLE,
            explanation="Meets requirements.",
            recommended_action="No action.",
            os_supported=True,
        )
        self.assertEqual(r.tool_key, "gcc")
        self.assertEqual(r.tool_name, "GCC")
        self.assertEqual(r.installed_version, "12.2.0")
        self.assertEqual(r.min_version, "7.0.0")
        self.assertEqual(r.recommended_version, "11.0.0")
        self.assertEqual(r.status, CompatStatus.COMPATIBLE)
        self.assertTrue(r.os_supported)


# ===========================================================================
# CompatStatus constants
# ===========================================================================

class TestCompatStatusConstants(unittest.TestCase):

    def test_all_constants_are_strings(self):
        for attr in ["COMPATIBLE", "INCOMPATIBLE", "UPDATE_RECOMMENDED",
                     "NOT_INSTALLED", "UNKNOWN"]:
            with self.subTest(attr=attr):
                self.assertIsInstance(getattr(CompatStatus, attr), str)

    def test_constants_are_distinct(self):
        statuses = [
            CompatStatus.COMPATIBLE, CompatStatus.INCOMPATIBLE,
            CompatStatus.UPDATE_RECOMMENDED, CompatStatus.NOT_INSTALLED,
            CompatStatus.UNKNOWN,
        ]
        self.assertEqual(len(set(statuses)), 5)


# ===========================================================================
# Integration smoke test — uses real config + real detect_all_tools
# ===========================================================================

class TestIntegrationSmoke(unittest.TestCase):
    """
    Light integration test that calls the REAL check_all_compatibility()
    with the REAL config file. Only validates structure, not specific values.
    """

    @classmethod
    def setUpClass(cls):
        cls.results = check_all_compatibility(os_family=OSFamily.UBUNTU)
        cls.report  = generate_compatibility_report(cls.results,
                                                     os_family=OSFamily.UBUNTU)

    def test_results_is_dict(self):
        self.assertIsInstance(self.results, dict)

    def test_results_not_empty(self):
        self.assertGreater(len(self.results), 0)

    def test_all_entries_are_CompatResult(self):
        for key, r in self.results.items():
            with self.subTest(tool=key):
                self.assertIsInstance(r, CompatResult)

    def test_every_entry_has_valid_status(self):
        valid = {CompatStatus.COMPATIBLE, CompatStatus.INCOMPATIBLE,
                 CompatStatus.UPDATE_RECOMMENDED, CompatStatus.NOT_INSTALLED,
                 CompatStatus.UNKNOWN}
        for key, r in self.results.items():
            with self.subTest(tool=key):
                self.assertIn(r.status, valid)

    def test_report_is_non_empty_string(self):
        self.assertIsInstance(self.report, str)
        self.assertGreater(len(self.report), 0)

    def test_report_contains_header(self):
        self.assertIn("Compatibility Report", self.report)


if __name__ == "__main__":
    unittest.main(verbosity=2)
