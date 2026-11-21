"""
tests/test_updater.py
=====================
Unit tests for modules/updater.py.

All external calls (subprocess, detect_all_tools, detect_os) are mocked so
the suite runs fully offline on any OS, including Windows development machines.

Run with:
    python -m unittest tests.test_updater -v
"""

import sys
import os
import subprocess
import unittest
from unittest.mock import patch, MagicMock

# ---------------------------------------------------------------------------
# Ensure project root is on sys.path
# ---------------------------------------------------------------------------
PROJECT_ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
if PROJECT_ROOT not in sys.path:
    sys.path.insert(0, PROJECT_ROOT)

from modules.updater import (           # noqa: E402
    compare_versions,
    _parse_version,
    check_for_updates,
    get_update_command,
    get_update_plan,
    update_tool,
    verify_update,
    generate_update_report,
    ToolUpdateInfo,
    UpdateResult,
    UpdateStatus,
    _UPDATE_DB,
    _WINDOWS_UPDATE_GUIDANCE,
    _query_apt_version,
    _query_dnf_version,
)
from modules.installer import OSFamily  # noqa: E402


# ===========================================================================
# Fixtures
# ===========================================================================

def _all_installed(versions: dict = None) -> dict:
    """Return a fake detect_all_tools() result with every tool installed."""
    default_versions = {
        "python": "3.11.6", "git": "2.40.0", "ngspice": "36.0",
        "kicad": "7.0.0", "verilator": "5.010", "xschem": "3.4.0",
        "make": "4.3", "gcc": "12.2.0",
    }
    if versions:
        default_versions.update(versions)
    return {
        key: {
            "name": key.capitalize(), "installed": True,
            "version": ver, "path": f"/usr/bin/{key}", "error": None,
        }
        for key, ver in default_versions.items()
    }


def _all_missing() -> dict:
    tools = ["python", "git", "ngspice", "kicad", "verilator", "xschem", "make", "gcc"]
    return {
        key: {
            "name": key.capitalize(), "installed": False,
            "version": None, "path": None, "error": "not found",
        }
        for key in tools
    }


def _partial_installed(missing: list) -> dict:
    result = _all_installed()
    for key in missing:
        result[key]["installed"] = False
        result[key]["version"]   = None
        result[key]["path"]      = None
    return result


# ===========================================================================
# _parse_version
# ===========================================================================

class TestParseVersion(unittest.TestCase):

    def test_three_part(self):
        self.assertEqual(_parse_version("2.43.0"), (2, 43, 0))

    def test_two_part(self):
        self.assertEqual(_parse_version("4.3"), (4, 3))

    def test_none_returns_empty(self):
        self.assertEqual(_parse_version(None), ())

    def test_empty_string(self):
        self.assertEqual(_parse_version(""), ())

    def test_distro_suffix(self):
        # "12ubuntu1" should extract "12"
        v = _parse_version("12ubuntu1")
        self.assertEqual(v[0], 12)

    def test_complex_version(self):
        v = _parse_version("36+dfsg-1")
        self.assertGreater(len(v), 0)
        self.assertEqual(v[0], 36)


# ===========================================================================
# compare_versions
# ===========================================================================

class TestCompareVersions(unittest.TestCase):

    def test_update_available(self):
        self.assertEqual(compare_versions("2.40.0", "2.43.0"),
                         UpdateStatus.UPDATE_AVAILABLE)

    def test_up_to_date(self):
        self.assertEqual(compare_versions("2.43.0", "2.43.0"),
                         UpdateStatus.UP_TO_DATE)

    def test_installed_newer_than_available(self):
        # Edge case: installed is newer (e.g. self-compiled)
        self.assertEqual(compare_versions("2.50.0", "2.43.0"),
                         UpdateStatus.UP_TO_DATE)

    def test_installed_none(self):
        self.assertEqual(compare_versions(None, "2.43.0"), UpdateStatus.UNKNOWN)

    def test_available_none(self):
        self.assertEqual(compare_versions("2.43.0", None), UpdateStatus.UNKNOWN)

    def test_both_none(self):
        self.assertEqual(compare_versions(None, None), UpdateStatus.UNKNOWN)

    def test_minor_update(self):
        self.assertEqual(compare_versions("4.3", "4.4"), UpdateStatus.UPDATE_AVAILABLE)

    def test_major_update(self):
        self.assertEqual(compare_versions("7.0.0", "8.0.0"), UpdateStatus.UPDATE_AVAILABLE)

    def test_patch_update(self):
        self.assertEqual(compare_versions("2.43.0", "2.43.1"),
                         UpdateStatus.UPDATE_AVAILABLE)


# ===========================================================================
# _query_apt_version  (mocked subprocess)
# ===========================================================================

class TestQueryAptVersion(unittest.TestCase):

    APT_POLICY_OUTPUT = (
        b"ngspice:\n"
        b"  Installed: 36+dfsg-1\n"
        b"  Candidate: 37+dfsg-1\n"
        b"  Version table:\n"
    )

    @patch("subprocess.run")
    def test_parses_candidate_version(self, mock_run):
        mock_run.return_value = MagicMock(
            stdout=self.APT_POLICY_OUTPUT, stderr=b"", returncode=0)
        version = _query_apt_version("ngspice")
        self.assertEqual(version, "37+dfsg-1")

    @patch("subprocess.run", side_effect=FileNotFoundError)
    def test_returns_none_when_apt_missing(self, _):
        self.assertIsNone(_query_apt_version("ngspice"))

    @patch("subprocess.run", side_effect=subprocess.TimeoutExpired(cmd="apt-cache", timeout=15))
    def test_returns_none_on_timeout(self, _):
        self.assertIsNone(_query_apt_version("ngspice"))

    @patch("subprocess.run")
    def test_returns_none_when_no_candidate_line(self, mock_run):
        mock_run.return_value = MagicMock(
            stdout=b"ngspice:\n  Installed: (none)\n", stderr=b"", returncode=0)
        self.assertIsNone(_query_apt_version("ngspice"))

    @patch("subprocess.run")
    def test_returns_none_when_candidate_is_none(self, mock_run):
        mock_run.return_value = MagicMock(
            stdout=b"ngspice:\n  Installed: (none)\n  Candidate: (none)\n",
            stderr=b"", returncode=0)
        self.assertIsNone(_query_apt_version("ngspice"))


# ===========================================================================
# _query_dnf_version  (mocked subprocess)
# ===========================================================================

class TestQueryDnfVersion(unittest.TestCase):

    DNF_INFO_OUTPUT = (
        b"Name         : git\n"
        b"Version      : 2.43.0\n"
        b"Release      : 1.fc39\n"
        b"Architecture : x86_64\n"
    )

    @patch("subprocess.run")
    def test_parses_version(self, mock_run):
        mock_run.return_value = MagicMock(
            stdout=self.DNF_INFO_OUTPUT, stderr=b"", returncode=0)
        version = _query_dnf_version("git")
        self.assertEqual(version, "2.43.0")

    @patch("subprocess.run", side_effect=FileNotFoundError)
    def test_returns_none_when_dnf_missing(self, _):
        self.assertIsNone(_query_dnf_version("git"))

    @patch("subprocess.run", side_effect=subprocess.TimeoutExpired(cmd="dnf", timeout=20))
    def test_returns_none_on_timeout(self, _):
        self.assertIsNone(_query_dnf_version("git"))

    @patch("subprocess.run")
    def test_returns_none_when_no_version_line(self, mock_run):
        mock_run.return_value = MagicMock(
            stdout=b"Name : git\nRelease: 1.fc39\n", stderr=b"", returncode=0)
        self.assertIsNone(_query_dnf_version("git"))


# ===========================================================================
# get_update_command
# ===========================================================================

class TestGetUpdateCommand(unittest.TestCase):

    def test_ubuntu_git(self):
        cmd = get_update_command("git", os_family=OSFamily.UBUNTU)
        self.assertIsInstance(cmd, list)
        self.assertIn("apt", cmd)
        self.assertIn("git", cmd)
        self.assertIn("--only-upgrade", cmd)

    def test_fedora_ngspice(self):
        cmd = get_update_command("ngspice", os_family=OSFamily.FEDORA)
        self.assertIsInstance(cmd, list)
        self.assertIn("dnf", cmd)
        self.assertIn("upgrade", cmd)

    def test_debian_gcc(self):
        cmd = get_update_command("gcc", os_family=OSFamily.DEBIAN)
        self.assertIsNotNone(cmd)
        self.assertIn("gcc", cmd)

    def test_windows_returns_none(self):
        self.assertIsNone(get_update_command("git", os_family=OSFamily.WINDOWS))

    def test_unknown_os_returns_none(self):
        self.assertIsNone(get_update_command("git", os_family=OSFamily.UNKNOWN))

    def test_unknown_tool_returns_none(self):
        self.assertIsNone(get_update_command("fakeTool_XYZ", os_family=OSFamily.UBUNTU))

    def test_case_insensitive(self):
        cmd_lower = get_update_command("gcc", os_family=OSFamily.UBUNTU)
        cmd_upper = get_update_command("GCC", os_family=OSFamily.UBUNTU)
        self.assertEqual(cmd_lower, cmd_upper)

    def test_all_db_tools_have_ubuntu_command(self):
        for tool_key in _UPDATE_DB:
            with self.subTest(tool=tool_key):
                cmd = get_update_command(tool_key, os_family=OSFamily.UBUNTU)
                self.assertIsNotNone(cmd)

    def test_all_db_tools_have_fedora_command(self):
        for tool_key in _UPDATE_DB:
            with self.subTest(tool=tool_key):
                cmd = get_update_command(tool_key, os_family=OSFamily.FEDORA)
                self.assertIsNotNone(cmd)

    def test_all_db_tools_return_none_on_windows(self):
        for tool_key in _UPDATE_DB:
            with self.subTest(tool=tool_key):
                self.assertIsNone(
                    get_update_command(tool_key, os_family=OSFamily.WINDOWS))


# ===========================================================================
# check_for_updates
# ===========================================================================

class TestCheckForUpdates(unittest.TestCase):

    @patch("modules.updater._query_apt_version", return_value="2.43.0")
    @patch("modules.updater.detect_all_tools",
           return_value=_all_installed({"git": "2.40.0"}))
    def test_update_available(self, _det, _apt):
        results = check_for_updates(os_family=OSFamily.UBUNTU)
        self.assertEqual(results["git"].status, UpdateStatus.UPDATE_AVAILABLE)
        self.assertEqual(results["git"].available_version, "2.43.0")
        self.assertEqual(results["git"].installed_version, "2.40.0")

    @patch("modules.updater._query_apt_version", return_value="2.43.0")
    @patch("modules.updater.detect_all_tools",
           return_value=_all_installed({"git": "2.43.0"}))
    def test_up_to_date(self, _det, _apt):
        results = check_for_updates(os_family=OSFamily.UBUNTU)
        self.assertEqual(results["git"].status, UpdateStatus.UP_TO_DATE)

    @patch("modules.updater.detect_all_tools",
           return_value=_partial_installed(["ngspice"]))
    def test_not_installed(self, _det):
        results = check_for_updates(os_family=OSFamily.UBUNTU)
        self.assertEqual(results["ngspice"].status, UpdateStatus.NOT_INSTALLED)
        self.assertIsNone(results["ngspice"].installed_version)

    @patch("modules.updater.detect_all_tools", return_value=_all_installed())
    def test_windows_all_unknown(self, _det):
        results = check_for_updates(os_family=OSFamily.WINDOWS)
        for tool_key, info in results.items():
            with self.subTest(tool=tool_key):
                self.assertEqual(info.status, UpdateStatus.UNKNOWN)

    @patch("modules.updater.detect_all_tools", return_value=_all_installed())
    def test_unsupported_os_all_unknown(self, _det):
        results = check_for_updates(os_family=OSFamily.UNKNOWN)
        for info in results.values():
            self.assertEqual(info.status, UpdateStatus.UNKNOWN)

    @patch("modules.updater._query_apt_version", return_value=None)
    @patch("modules.updater.detect_all_tools", return_value=_all_installed())
    def test_query_failure_gives_unknown(self, _det, _apt):
        results = check_for_updates(os_family=OSFamily.UBUNTU)
        for info in results.values():
            if info.status != UpdateStatus.NOT_INSTALLED:
                self.assertEqual(info.status, UpdateStatus.UNKNOWN)

    @patch("modules.updater._query_apt_version", return_value="2.43.0")
    @patch("modules.updater.detect_all_tools", return_value=_all_installed())
    def test_results_are_ToolUpdateInfo(self, _det, _apt):
        results = check_for_updates(os_family=OSFamily.UBUNTU)
        for info in results.values():
            self.assertIsInstance(info, ToolUpdateInfo)

    @patch("modules.updater._query_dnf_version", return_value="2.43.0")
    @patch("modules.updater.detect_all_tools",
           return_value=_all_installed({"git": "2.40.0"}))
    def test_fedora_uses_dnf(self, _det, _dnf):
        results = check_for_updates(os_family=OSFamily.FEDORA)
        self.assertEqual(results["git"].status, UpdateStatus.UPDATE_AVAILABLE)

    @patch("modules.updater._query_apt_version", return_value="2.43.0")
    @patch("modules.updater.detect_all_tools", return_value=_all_installed())
    def test_all_expected_keys_present(self, _det, _apt):
        results = check_for_updates(os_family=OSFamily.UBUNTU)
        expected = set(_UPDATE_DB.keys())
        self.assertEqual(set(results.keys()), expected)


# ===========================================================================
# get_update_plan
# ===========================================================================

class TestGetUpdatePlan(unittest.TestCase):

    def _make_check_results(self, statuses: dict) -> dict:
        """Build a fake check_for_updates result dict."""
        out = {}
        for key, status in statuses.items():
            out[key] = ToolUpdateInfo(
                tool_key=key, tool_name=key.capitalize(),
                installed_version="1.0.0",
                available_version="2.0.0" if status == UpdateStatus.UPDATE_AVAILABLE else "1.0.0",
                status=status,
            )
        return out

    def test_plan_contains_only_update_available(self):
        check = self._make_check_results({
            "git":     UpdateStatus.UPDATE_AVAILABLE,
            "ngspice": UpdateStatus.UP_TO_DATE,
            "kicad":   UpdateStatus.NOT_INSTALLED,
            "gcc":     UpdateStatus.UPDATE_AVAILABLE,
        })
        plan = get_update_plan(update_check_results=check)
        keys = {e.tool_key for e in plan}
        self.assertIn("git", keys)
        self.assertIn("gcc", keys)
        self.assertNotIn("ngspice", keys)
        self.assertNotIn("kicad", keys)

    def test_empty_plan_when_all_up_to_date(self):
        check = self._make_check_results({
            k: UpdateStatus.UP_TO_DATE for k in _UPDATE_DB
        })
        self.assertEqual(get_update_plan(update_check_results=check), [])

    def test_plan_entries_are_ToolUpdateInfo(self):
        check = self._make_check_results({"git": UpdateStatus.UPDATE_AVAILABLE})
        plan = get_update_plan(update_check_results=check)
        for entry in plan:
            self.assertIsInstance(entry, ToolUpdateInfo)


# ===========================================================================
# verify_update
# ===========================================================================

class TestVerifyUpdate(unittest.TestCase):

    @patch("modules.updater.detect_all_tools",
           return_value=_all_installed({"git": "2.43.0"}))
    def test_upgraded_true_when_version_increased(self, _):
        result = verify_update("git", previous_version="2.40.0")
        self.assertTrue(result["installed"])
        self.assertEqual(result["version"], "2.43.0")
        self.assertTrue(result["upgraded"])

    @patch("modules.updater.detect_all_tools",
           return_value=_all_installed({"git": "2.43.0"}))
    def test_upgraded_false_when_same_version(self, _):
        result = verify_update("git", previous_version="2.43.0")
        self.assertFalse(result["upgraded"])

    @patch("modules.updater.detect_all_tools",
           return_value=_all_missing())
    def test_not_installed(self, _):
        result = verify_update("git", previous_version="2.40.0")
        self.assertFalse(result["installed"])
        self.assertFalse(result["upgraded"])

    @patch("modules.updater.detect_all_tools", return_value=_all_installed())
    def test_unknown_tool_returns_not_installed(self, _):
        result = verify_update("totally_fake_tool_xyz")
        self.assertFalse(result["installed"])

    @patch("modules.updater.detect_all_tools",
           return_value=_all_installed({"gcc": "12.3.0"}))
    def test_no_previous_version_still_works(self, _):
        result = verify_update("gcc", previous_version=None)
        self.assertTrue(result["installed"])
        self.assertFalse(result["upgraded"])  # can't compare without old version


# ===========================================================================
# update_tool — not installed
# ===========================================================================

class TestUpdateToolNotInstalled(unittest.TestCase):

    @patch("modules.updater.detect_all_tools", return_value=_partial_installed(["ngspice"]))
    def test_error_when_not_installed(self, _):
        result = update_tool("ngspice", os_family=OSFamily.UBUNTU)
        self.assertFalse(result.success)
        self.assertIsNotNone(result.error)
        self.assertIn("not installed", result.error.lower())

    @patch("modules.updater.detect_all_tools", return_value=_partial_installed(["ngspice"]))
    def test_no_subprocess_when_not_installed(self, _):
        with patch("subprocess.run") as mock_proc:
            update_tool("ngspice", os_family=OSFamily.UBUNTU)
            mock_proc.assert_not_called()


# ===========================================================================
# update_tool — unknown tool
# ===========================================================================

class TestUpdateToolUnknown(unittest.TestCase):

    @patch("modules.updater.detect_all_tools", return_value=_all_installed())
    def test_error_for_unknown_tool(self, _):
        result = update_tool("fakeTool_XYZ", os_family=OSFamily.UBUNTU)
        self.assertFalse(result.success)
        self.assertIn("recognised", result.error)


# ===========================================================================
# update_tool — Windows guidance
# ===========================================================================

class TestUpdateToolWindows(unittest.TestCase):

    @patch("modules.updater.detect_all_tools", return_value=_all_installed())
    def test_no_subprocess_on_windows(self, _):
        with patch("subprocess.run") as mock_proc:
            update_tool("git", os_family=OSFamily.WINDOWS)
            mock_proc.assert_not_called()

    @patch("modules.updater.detect_all_tools", return_value=_all_installed())
    def test_error_contains_windows_guidance(self, _):
        result = update_tool("git", os_family=OSFamily.WINDOWS)
        self.assertFalse(result.success)
        self.assertIn("Windows", result.error)

    @patch("modules.updater.detect_all_tools", return_value=_all_installed())
    def test_all_tools_give_guidance_on_windows(self, _mock_det):
        for tool_key in _UPDATE_DB:
            det = _all_installed()
            det[tool_key]["installed"] = True
            with patch("modules.updater.detect_all_tools", return_value=det):
                result = update_tool(tool_key, os_family=OSFamily.WINDOWS)
            with self.subTest(tool=tool_key):
                self.assertFalse(result.success)
                self.assertIsNotNone(result.error)


# ===========================================================================
# update_tool — unsupported OS
# ===========================================================================

class TestUpdateToolUnsupportedOS(unittest.TestCase):

    @patch("modules.updater.detect_all_tools", return_value=_all_installed())
    def test_unsupported_os_gives_error(self, _):
        result = update_tool("gcc", os_family=OSFamily.UNKNOWN)
        self.assertFalse(result.success)
        self.assertIsNotNone(result.error)
        self.assertIn("No update command is available", result.error)

    @patch("modules.updater.detect_all_tools", return_value=_all_installed())
    def test_no_subprocess_on_unsupported_os(self, _):
        with patch("subprocess.run") as mock_proc:
            update_tool("gcc", os_family=OSFamily.UNKNOWN)
            mock_proc.assert_not_called()


# ===========================================================================
# update_tool — dry run
# ===========================================================================

class TestUpdateToolDryRun(unittest.TestCase):

    @patch("modules.updater.detect_all_tools", return_value=_all_installed())
    def test_dry_run_no_subprocess(self, _):
        with patch("subprocess.run") as mock_proc:
            update_tool("make", dry_run=True, os_family=OSFamily.UBUNTU)
            mock_proc.assert_not_called()

    @patch("modules.updater.detect_all_tools", return_value=_all_installed())
    def test_dry_run_stdout_has_command(self, _):
        result = update_tool("make", dry_run=True, os_family=OSFamily.UBUNTU)
        self.assertTrue(result.dry_run)
        self.assertIn("DRY RUN", result.stdout)
        self.assertIn("make", result.stdout)

    @patch("modules.updater.detect_all_tools", return_value=_all_installed())
    def test_dry_run_success_is_false(self, _):
        result = update_tool("make", dry_run=True, os_family=OSFamily.UBUNTU)
        self.assertFalse(result.success)
        self.assertTrue(result.dry_run)


# ===========================================================================
# update_tool — user cancellation
# ===========================================================================

class TestUpdateToolCancellation(unittest.TestCase):

    @patch("modules.updater.detect_all_tools", return_value=_all_installed())
    def test_cancel_with_n(self, _):
        with patch("subprocess.run") as mock_proc:
            result = update_tool("gcc", confirm_callback=lambda _: "n",
                                 os_family=OSFamily.UBUNTU)
            mock_proc.assert_not_called()
        self.assertTrue(result.cancelled)
        self.assertFalse(result.success)

    @patch("modules.updater.detect_all_tools", return_value=_all_installed())
    def test_cancel_with_no(self, _):
        result = update_tool("gcc", confirm_callback=lambda _: "no",
                             os_family=OSFamily.UBUNTU)
        self.assertTrue(result.cancelled)

    @patch("modules.updater.detect_all_tools", return_value=_all_installed())
    def test_cancel_with_empty_string(self, _):
        result = update_tool("gcc", confirm_callback=lambda _: "",
                             os_family=OSFamily.UBUNTU)
        self.assertTrue(result.cancelled)

    @patch("modules.updater.detect_all_tools", return_value=_all_installed())
    def test_keyboard_interrupt_treated_as_cancel(self, _):
        def raise_it(_):
            raise KeyboardInterrupt
        result = update_tool("gcc", confirm_callback=raise_it,
                             os_family=OSFamily.UBUNTU)
        self.assertTrue(result.cancelled)


# ===========================================================================
# update_tool — successful update
# ===========================================================================

class TestUpdateToolSuccess(unittest.TestCase):

    def _proc_ok(self):
        p = MagicMock()
        p.returncode = 0
        p.stdout     = b"Upgrade complete.\n"
        return p

    @patch("modules.updater.verify_update",
           return_value={"installed": True, "version": "2.43.0", "upgraded": True})
    @patch("modules.updater.detect_all_tools",
           return_value=_all_installed({"git": "2.40.0"}))
    def test_success(self, _det, _ver):
        with patch("subprocess.run", return_value=self._proc_ok()):
            result = update_tool("git", confirm_callback=lambda _: "y",
                                 os_family=OSFamily.UBUNTU)
        self.assertTrue(result.success)
        self.assertEqual(result.new_version, "2.43.0")
        self.assertEqual(result.return_code, 0)
        self.assertIsNone(result.error)

    @patch("modules.updater.verify_update",
           return_value={"installed": True, "version": "2.43.0", "upgraded": True})
    @patch("modules.updater.detect_all_tools",
           return_value=_all_installed({"git": "2.40.0"}))
    def test_stdout_captured(self, _det, _ver):
        with patch("subprocess.run", return_value=self._proc_ok()):
            result = update_tool("git", confirm_callback=lambda _: "y",
                                 os_family=OSFamily.UBUNTU)
        self.assertIn("Upgrade complete", result.stdout)

    @patch("modules.updater.verify_update",
           return_value={"installed": True, "version": "2.43.0", "upgraded": False})
    @patch("modules.updater.detect_all_tools",
           return_value=_all_installed({"git": "2.43.0"}))
    def test_success_but_no_upgrade(self, _det, _ver):
        """rc=0 + already up-to-date → success=True with informational error note."""
        with patch("subprocess.run", return_value=self._proc_ok()):
            result = update_tool("git", confirm_callback=lambda _: "y",
                                 os_family=OSFamily.UBUNTU)
        self.assertTrue(result.success)
        # An informational note should be set, but it is NOT a failure
        self.assertIsNotNone(result.error)


# ===========================================================================
# update_tool — failed update
# ===========================================================================

class TestUpdateToolFailure(unittest.TestCase):

    def _proc_fail(self, rc=1):
        p = MagicMock()
        p.returncode = rc
        p.stdout     = b"E: Unable to locate package\n"
        return p

    @patch("modules.updater.detect_all_tools", return_value=_all_installed())
    def test_nonzero_exit_code(self, _):
        with patch("subprocess.run", return_value=self._proc_fail(1)):
            result = update_tool("verilator", confirm_callback=lambda _: "y",
                                 os_family=OSFamily.UBUNTU)
        self.assertFalse(result.success)
        self.assertEqual(result.return_code, 1)
        self.assertIn("exit", result.error.lower())

    @patch("modules.updater.detect_all_tools", return_value=_all_installed())
    def test_file_not_found(self, _):
        with patch("subprocess.run", side_effect=FileNotFoundError("apt not found")):
            result = update_tool("kicad", confirm_callback=lambda _: "y",
                                 os_family=OSFamily.UBUNTU)
        self.assertFalse(result.success)
        self.assertIn("not found", result.error.lower())

    @patch("modules.updater.detect_all_tools", return_value=_all_installed())
    def test_permission_error(self, _):
        with patch("subprocess.run", side_effect=PermissionError("denied")):
            result = update_tool("kicad", confirm_callback=lambda _: "y",
                                 os_family=OSFamily.UBUNTU)
        self.assertFalse(result.success)
        self.assertIn("Permission denied", result.error)

    @patch("modules.updater.detect_all_tools", return_value=_all_installed())
    def test_timeout(self, _):
        with patch("subprocess.run",
                   side_effect=subprocess.TimeoutExpired(cmd="apt", timeout=300)):
            result = update_tool("kicad", confirm_callback=lambda _: "y",
                                 os_family=OSFamily.UBUNTU)
        self.assertFalse(result.success)
        self.assertIn("timed out", result.error.lower())

    @patch("modules.updater.detect_all_tools", return_value=_all_installed())
    def test_subprocess_error(self, _):
        with patch("subprocess.run",
                   side_effect=subprocess.SubprocessError("boom")):
            result = update_tool("kicad", confirm_callback=lambda _: "y",
                                 os_family=OSFamily.UBUNTU)
        self.assertFalse(result.success)
        self.assertIn("Subprocess error", result.error)


# ===========================================================================
# update_tool — post-update verification failure
# ===========================================================================

class TestUpdateToolVerificationFailure(unittest.TestCase):

    @patch("modules.updater.verify_update",
           return_value={"installed": False, "version": None, "upgraded": False})
    @patch("modules.updater.detect_all_tools", return_value=_all_installed())
    def test_not_on_path_after_update(self, _det, _ver):
        proc = MagicMock()
        proc.returncode = 0
        proc.stdout     = b"Done.\n"
        with patch("subprocess.run", return_value=proc):
            result = update_tool("xschem", confirm_callback=lambda _: "y",
                                 os_family=OSFamily.UBUNTU)
        self.assertFalse(result.success)
        self.assertIsNotNone(result.error)


# ===========================================================================
# generate_update_report
# ===========================================================================

class TestGenerateUpdateReport(unittest.TestCase):

    def _fake_check_results(self):
        return {
            "git":       ToolUpdateInfo("git",       "Git",       "2.40.0", "2.43.0", UpdateStatus.UPDATE_AVAILABLE),
            "ngspice":   ToolUpdateInfo("ngspice",   "Ngspice",   None,     None,     UpdateStatus.NOT_INSTALLED, "not installed"),
            "kicad":     ToolUpdateInfo("kicad",     "KiCad",     "7.0.0",  "7.0.0",  UpdateStatus.UP_TO_DATE),
            "verilator": ToolUpdateInfo("verilator", "Verilator", "5.010",  None,     UpdateStatus.UNKNOWN, "query failed"),
            "xschem":    ToolUpdateInfo("xschem",    "Xschem",    "3.4.0",  "3.5.0",  UpdateStatus.UPDATE_AVAILABLE),
            "make":      ToolUpdateInfo("make",      "Make",      "4.3",    "4.3",    UpdateStatus.UP_TO_DATE),
            "gcc":       ToolUpdateInfo("gcc",       "Gcc",       "12.2.0", "12.3.0", UpdateStatus.UPDATE_AVAILABLE),
        }

    def test_report_is_string(self):
        report = generate_update_report(self._fake_check_results(),
                                        os_family=OSFamily.UBUNTU)
        self.assertIsInstance(report, str)

    def test_report_contains_header(self):
        report = generate_update_report(self._fake_check_results(),
                                        os_family=OSFamily.UBUNTU)
        self.assertIn("Update Status Report", report)

    def test_report_contains_all_tool_names(self):
        report = generate_update_report(self._fake_check_results(),
                                        os_family=OSFamily.UBUNTU)
        for name in ["Git", "Ngspice", "KiCad", "Verilator", "Xschem", "Make", "Gcc"]:
            with self.subTest(name=name):
                self.assertIn(name, report)

    def test_report_shows_update_available(self):
        report = generate_update_report(self._fake_check_results(),
                                        os_family=OSFamily.UBUNTU)
        self.assertIn("Update Available", report)

    def test_report_shows_up_to_date(self):
        report = generate_update_report(self._fake_check_results(),
                                        os_family=OSFamily.UBUNTU)
        self.assertIn("Up to date", report)

    def test_report_shows_not_installed(self):
        report = generate_update_report(self._fake_check_results(),
                                        os_family=OSFamily.UBUNTU)
        self.assertIn("Not Installed", report)

    def test_report_calls_check_for_updates_when_no_arg(self):
        """When called with no argument, it must invoke check_for_updates."""
        with patch("modules.updater.check_for_updates",
                   return_value=self._fake_check_results()) as mock_check:
            generate_update_report(os_family=OSFamily.UBUNTU)
            mock_check.assert_called_once()

    def test_report_counts_updates_correctly(self):
        # 3 tools are UPDATE_AVAILABLE in our fixture
        report = generate_update_report(self._fake_check_results(),
                                        os_family=OSFamily.UBUNTU)
        self.assertIn("3", report)

    def test_report_shows_version_numbers(self):
        report = generate_update_report(self._fake_check_results(),
                                        os_family=OSFamily.UBUNTU)
        self.assertIn("2.40.0", report)
        self.assertIn("2.43.0", report)


# ===========================================================================
# Windows guidance coverage
# ===========================================================================

class TestWindowsUpdateGuidance(unittest.TestCase):

    def test_all_db_tools_have_windows_guidance(self):
        for tool_key in _UPDATE_DB:
            with self.subTest(tool=tool_key):
                self.assertIn(tool_key, _WINDOWS_UPDATE_GUIDANCE,
                              msg=f"Missing Windows update guidance for '{tool_key}'")

    def test_guidance_strings_non_empty(self):
        for key, guidance in _WINDOWS_UPDATE_GUIDANCE.items():
            with self.subTest(tool=key):
                self.assertIsInstance(guidance, str)
                self.assertGreater(len(guidance.strip()), 0)


# ===========================================================================
# UpdateResult default shape
# ===========================================================================

class TestUpdateResultShape(unittest.TestCase):

    def test_default_values(self):
        r = UpdateResult("gcc", "GCC", old_version="12.2.0")
        self.assertEqual(r.tool_key, "gcc")
        self.assertEqual(r.tool_name, "GCC")
        self.assertEqual(r.old_version, "12.2.0")
        self.assertFalse(r.success)
        self.assertFalse(r.dry_run)
        self.assertFalse(r.cancelled)
        self.assertEqual(r.stdout, "")
        self.assertIsNone(r.error)
        self.assertIsNone(r.new_version)
        self.assertIsNone(r.return_code)


# ===========================================================================
# ToolUpdateInfo shape
# ===========================================================================

class TestToolUpdateInfoShape(unittest.TestCase):

    def test_all_attributes_accessible(self):
        info = ToolUpdateInfo(
            tool_key="git", tool_name="Git",
            installed_version="2.40.0", available_version="2.43.0",
            status=UpdateStatus.UPDATE_AVAILABLE,
            error=None,
        )
        self.assertEqual(info.tool_key, "git")
        self.assertEqual(info.tool_name, "Git")
        self.assertEqual(info.installed_version, "2.40.0")
        self.assertEqual(info.available_version, "2.43.0")
        self.assertEqual(info.status, UpdateStatus.UPDATE_AVAILABLE)
        self.assertIsNone(info.error)


if __name__ == "__main__":
    unittest.main(verbosity=2)
