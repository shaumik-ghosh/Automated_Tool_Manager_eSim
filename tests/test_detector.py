"""
tests/test_detector.py
======================
Unit tests for modules/tool_detector.py.

Tests are designed to run correctly regardless of which eSim tools are
actually installed on the host machine.  External executables are mocked
so the test suite is fully self-contained and reproducible in CI/CD.

Run with:
    python -m pytest tests/test_detector.py -v
or (without pytest):
    python -m unittest tests/test_detector
"""

import sys
import os
import unittest
from unittest.mock import patch, MagicMock
import subprocess

# ---------------------------------------------------------------------------
# Make sure the project root is on sys.path so we can import 'modules.*'
# regardless of where the test runner is invoked from.
# ---------------------------------------------------------------------------
PROJECT_ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
if PROJECT_ROOT not in sys.path:
    sys.path.insert(0, PROJECT_ROOT)

from modules.tool_detector import (  # noqa: E402
    detect_all_tools,
    generate_tool_report,
    _which,
    _run,
    _extract_version,
    _detect_generic,
    _make_result,
)


# ===========================================================================
# Helper
# ===========================================================================

def _fake_run_ok(version_line: str):
    """Return a _run-compatible mock that yields *version_line*."""
    def _inner(args, timeout=10):
        return version_line
    return _inner


# ===========================================================================
# _extract_version
# ===========================================================================

class TestExtractVersion(unittest.TestCase):
    """Unit tests for the version-string extraction helper."""

    def test_simple_semver(self):
        self.assertEqual(_extract_version("git version 2.43.0"), "2.43.0")

    def test_major_minor_only(self):
        self.assertEqual(_extract_version("make 4.3"), "4.3")

    def test_long_version(self):
        self.assertEqual(_extract_version("gcc (Ubuntu 12.3.0) 12.3.0"), "12.3.0")

    def test_no_version_returns_none(self):
        self.assertIsNone(_extract_version("command not found"))

    def test_version_at_start(self):
        self.assertEqual(_extract_version("3.11.6 (main, Oct  2 2023)"), "3.11.6")


# ===========================================================================
# _make_result
# ===========================================================================

class TestMakeResult(unittest.TestCase):
    """Verify that _make_result produces correct dictionary shapes."""

    def test_installed_result(self):
        r = _make_result("Git", True, "2.43.0", "/usr/bin/git")
        self.assertEqual(r["name"], "Git")
        self.assertTrue(r["installed"])
        self.assertEqual(r["version"], "2.43.0")
        self.assertEqual(r["path"], "/usr/bin/git")
        self.assertIsNone(r["error"])

    def test_not_installed_result(self):
        r = _make_result("Ngspice", False, error="ngspice not found on PATH.")
        self.assertFalse(r["installed"])
        self.assertIsNone(r["version"])
        self.assertIsNone(r["path"])
        self.assertIn("not found", r["error"])

    def test_all_keys_present(self):
        r = _make_result("GCC", True)
        self.assertSetEqual(set(r.keys()), {"name", "installed", "version", "path", "error"})


# ===========================================================================
# _detect_generic  (mocked)
# ===========================================================================

class TestDetectGeneric(unittest.TestCase):
    """Test _detect_generic with mocked shutil.which and subprocess."""

    @patch("modules.tool_detector._which", return_value="/usr/bin/git")
    @patch("modules.tool_detector._run", return_value="git version 2.43.0")
    def test_tool_found_and_version_parsed(self, _mock_run, _mock_which):
        result = _detect_generic("Git", ["git"], ["--version"])
        self.assertTrue(result["installed"])
        self.assertEqual(result["version"], "2.43.0")
        self.assertEqual(result["path"], "/usr/bin/git")
        self.assertIsNone(result["error"])

    @patch("modules.tool_detector._which", return_value=None)
    def test_tool_not_found(self, _mock_which):
        result = _detect_generic("Ngspice", ["ngspice"], ["--version"])
        self.assertFalse(result["installed"])
        self.assertIsNotNone(result["error"])
        self.assertIsNone(result["version"])
        self.assertIsNone(result["path"])

    @patch("modules.tool_detector._which", return_value="/usr/bin/make")
    @patch("modules.tool_detector._run", side_effect=PermissionError("denied"))
    def test_permission_error_handled(self, _mock_run, _mock_which):
        result = _detect_generic("Make", ["make"], ["--version"])
        self.assertFalse(result["installed"])
        self.assertIn("Permission denied", result["error"])

    @patch("modules.tool_detector._which", return_value="/usr/bin/verilator")
    @patch("modules.tool_detector._run", side_effect=subprocess.TimeoutExpired(cmd="verilator", timeout=10))
    def test_timeout_handled(self, _mock_run, _mock_which):
        result = _detect_generic("Verilator", ["verilator"], ["--version"])
        self.assertTrue(result["installed"])   # path was found
        self.assertIn("timed out", result["error"])

    @patch("modules.tool_detector._which", return_value="/usr/bin/gcc")
    @patch("modules.tool_detector._run", side_effect=subprocess.SubprocessError("boom"))
    def test_subprocess_error_handled(self, _mock_run, _mock_which):
        result = _detect_generic("GCC", ["gcc"], ["--version"])
        self.assertTrue(result["installed"])
        self.assertIn("Subprocess error", result["error"])

    @patch("modules.tool_detector._which", side_effect=[None, "/usr/local/bin/kicad-cli"])
    @patch("modules.tool_detector._run", return_value="KiCad CLI 7.0.10")
    def test_fallback_to_second_candidate(self, _mock_run, _mock_which):
        """When the first candidate is missing, the second one should be used."""
        result = _detect_generic("KiCad", ["kicad", "kicad-cli"], ["--version"])
        self.assertTrue(result["installed"])
        self.assertEqual(result["path"], "/usr/local/bin/kicad-cli")

    @patch("modules.tool_detector._which", return_value="/usr/bin/xschem")
    @patch("modules.tool_detector._run", return_value="xschem 3.4.5")
    def test_version_without_patch(self, _mock_run, _mock_which):
        result = _detect_generic("Xschem", ["xschem"], ["--version"])
        self.assertTrue(result["installed"])
        self.assertIsNotNone(result["version"])


# ===========================================================================
# detect_all_tools  (mocked)
# ===========================================================================

class TestDetectAllTools(unittest.TestCase):
    """
    Test detect_all_tools() by mocking all external calls.
    This guarantees the function works correctly even when none of the
    eSim tools are installed on the CI/test machine.
    """

    def _make_which_map(self):
        return {
            "git":       "/usr/bin/git",
            "ngspice":   None,            # simulate "not installed"
            "kicad":     None,
            "kicad-cli": "/usr/bin/kicad-cli",
            "verilator": "/usr/bin/verilator",
            "xschem":    "/usr/bin/xschem",
            "make":      "/usr/bin/make",
            "gmake":     None,
            "gcc":       "/usr/bin/gcc",
            "gcc-12":    None,
            "gcc-11":    None,
        }

    def _fake_which(self, cmd):
        return self._make_which_map().get(cmd)

    def _fake_run(self, args, timeout=10):
        cmd = args[0]
        version_map = {
            "git":       "git version 2.43.0",
            "kicad-cli": "KiCad CLI 7.0.10",
            "verilator": "Verilator 5.016",
            "xschem":    "xschem 3.4.5",
            "make":      "GNU Make 4.3",
            "gcc":       "gcc (Ubuntu 12.3.0) 12.3.0",
        }
        return version_map.get(cmd, "")

    @patch("modules.tool_detector._run")
    @patch("modules.tool_detector._which")
    def test_returns_all_expected_keys(self, mock_which, mock_run):
        mock_which.side_effect = self._fake_which
        mock_run.side_effect = self._fake_run

        results = detect_all_tools()
        expected_keys = {"python", "git", "ngspice", "kicad", "verilator",
                         "xschem", "make", "gcc"}
        self.assertEqual(set(results.keys()), expected_keys)

    @patch("modules.tool_detector._run")
    @patch("modules.tool_detector._which")
    def test_python_always_installed(self, mock_which, mock_run):
        mock_which.side_effect = self._fake_which
        mock_run.side_effect = self._fake_run

        results = detect_all_tools()
        py = results["python"]
        self.assertTrue(py["installed"])
        self.assertIsNotNone(py["version"])
        self.assertIsNotNone(py["path"])

    @patch("modules.tool_detector._run")
    @patch("modules.tool_detector._which")
    def test_ngspice_not_installed(self, mock_which, mock_run):
        mock_which.side_effect = self._fake_which
        mock_run.side_effect = self._fake_run

        results = detect_all_tools()
        self.assertFalse(results["ngspice"]["installed"])
        self.assertIsNotNone(results["ngspice"]["error"])

    @patch("modules.tool_detector._run")
    @patch("modules.tool_detector._which")
    def test_git_installed_with_version(self, mock_which, mock_run):
        mock_which.side_effect = self._fake_which
        mock_run.side_effect = self._fake_run

        results = detect_all_tools()
        git = results["git"]
        self.assertTrue(git["installed"])
        self.assertEqual(git["version"], "2.43.0")

    @patch("modules.tool_detector._run")
    @patch("modules.tool_detector._which")
    def test_each_result_has_required_keys(self, mock_which, mock_run):
        mock_which.side_effect = self._fake_which
        mock_run.side_effect = self._fake_run

        results = detect_all_tools()
        required = {"name", "installed", "version", "path", "error"}
        for key, tool in results.items():
            with self.subTest(tool=key):
                self.assertEqual(set(tool.keys()), required)


# ===========================================================================
# generate_tool_report  (mocked)
# ===========================================================================

class TestGenerateToolReport(unittest.TestCase):
    """Test that generate_tool_report() returns a well-formed string."""

    def _mock_results(self):
        return {
            "python":    _make_result("Python",   True,  "3.11.6", "/usr/bin/python3"),
            "git":       _make_result("Git",      True,  "2.43.0", "/usr/bin/git"),
            "ngspice":   _make_result("Ngspice",  False, error="ngspice not found on PATH."),
            "kicad":     _make_result("KiCad",    False, error="kicad not found on PATH."),
            "verilator": _make_result("Verilator",True,  "5.016",  "/usr/bin/verilator"),
            "xschem":    _make_result("Xschem",   True,  "3.4.5",  "/usr/bin/xschem"),
            "make":      _make_result("Make",     True,  "4.3",    "/usr/bin/make"),
            "gcc":       _make_result("GCC",      True,  "12.3.0", "/usr/bin/gcc"),
        }

    def test_report_is_string(self):
        report = generate_tool_report(self._mock_results())
        self.assertIsInstance(report, str)

    def test_report_contains_header(self):
        report = generate_tool_report(self._mock_results())
        self.assertIn("Automated Tool Manager for eSim", report)

    def test_report_contains_all_tool_names(self):
        report = generate_tool_report(self._mock_results())
        for name in ["Python", "Git", "Ngspice", "KiCad", "Verilator",
                     "Xschem", "Make", "GCC"]:
            with self.subTest(name=name):
                self.assertIn(name, report)

    def test_report_shows_not_installed_for_missing(self):
        report = generate_tool_report(self._mock_results())
        self.assertIn("Not Installed", report)

    def test_report_shows_installed_for_present(self):
        report = generate_tool_report(self._mock_results())
        self.assertIn("[OK] Installed", report)

    def test_report_calls_detect_all_tools_when_no_arg(self):
        """When called with no argument, it must invoke detect_all_tools."""
        with patch("modules.tool_detector.detect_all_tools",
                   return_value=self._mock_results()) as mock_detect:
            generate_tool_report()
            mock_detect.assert_called_once()

    def test_report_contains_version_strings(self):
        report = generate_tool_report(self._mock_results())
        self.assertIn("3.11.6", report)
        self.assertIn("2.43.0", report)

    def test_report_contains_error_note(self):
        report = generate_tool_report(self._mock_results())
        self.assertIn("not found on PATH", report)


# ===========================================================================
# Integration smoke test  (uses real system)
# ===========================================================================

class TestIntegrationSmoke(unittest.TestCase):
    """
    Light integration tests that call the REAL detect_all_tools().
    These tests only verify the structure of the output — not specific
    values — so they pass regardless of what is installed on the machine.
    """

    @classmethod
    def setUpClass(cls):
        cls.results = detect_all_tools()
        cls.report  = generate_tool_report(cls.results)

    def test_results_is_dict(self):
        self.assertIsInstance(self.results, dict)

    def test_results_not_empty(self):
        self.assertGreater(len(self.results), 0)

    def test_python_always_present_in_real_run(self):
        self.assertIn("python", self.results)
        self.assertTrue(self.results["python"]["installed"])

    def test_every_entry_has_bool_installed(self):
        for key, tool in self.results.items():
            with self.subTest(tool=key):
                self.assertIsInstance(tool["installed"], bool)

    def test_report_is_non_empty_string(self):
        self.assertIsInstance(self.report, str)
        self.assertGreater(len(self.report), 0)


if __name__ == "__main__":
    unittest.main(verbosity=2)
