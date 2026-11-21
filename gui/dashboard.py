"""
gui/dashboard.py
================
Main application window for Automated Tool Manager for eSim.
"""

import logging
import platform
import sys
import threading
from datetime import datetime
from pathlib import Path
from typing import Callable, Optional

import tkinter as tk
from tkinter import ttk, messagebox

# ---------------------------------------------------------------------------
# Ensure project root is importable regardless of cwd
# ---------------------------------------------------------------------------

_GUI_DIR = Path(__file__).resolve().parent
_PROJECT_ROOT = _GUI_DIR.parent

if str(_PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(_PROJECT_ROOT))

from gui.components import (
    PALETTE, FONTS, STATUS_COLORS,
    configure_ttk_style,
    SummaryCard, SectionHeader, HRule, ScrollableFrame,
    LogViewer, ConfirmDialog, InfoDialog,
    add_scrolled_treeview, build_treeview,
)

from modules.tool_detector import detect_all_tools, generate_tool_report

from modules.installer import (
    detect_os, OSFamily,
    get_install_plan, install_tool,
    generate_install_report, InstallPlanEntry,
)

from modules.updater import (
    check_for_updates, get_update_plan, update_tool,
    generate_update_report as _gen_update_report_txt, UpdateStatus,
)

from modules.compatibility import (
    check_all_compatibility,
    generate_compatibility_report as _gen_compat_report_txt,
    get_platform_warnings, CompatStatus,
)

from modules.configuration import ConfigManager

from modules.report_generator import (
    generate_detection_report,
    generate_installation_report,
    generate_update_report,
    generate_compatibility_report,
    generate_system_report,
    list_reports,
    FMT_TXT, FMT_JSON, FMT_CSV,
)

logger = logging.getLogger(__name__)

APP_TITLE = "Automated Tool Manager for eSim"
APP_VERSION = "1.0.0"

WIN_WIDTH = 1100
WIN_HEIGHT = 700


# ===========================================================================
# Helper functions
# ===========================================================================

def _status_tag(installed: bool) -> str:
    return "installed" if installed else "missing"


def _compat_tag(status: str) -> str:
    mapping = {
        CompatStatus.COMPATIBLE: "compatible",
        CompatStatus.INCOMPATIBLE: "missing",
        CompatStatus.UPDATE_RECOMMENDED: "update_rec",
        CompatStatus.NOT_INSTALLED: "missing",
        CompatStatus.UNKNOWN: "unknown",
    }
    return mapping.get(status, "")


# ===========================================================================
# Individual sections
# ===========================================================================

class _BaseSection(ttk.Frame):

    def __init__(self, parent, app: "ToolManagerApp"):
        super().__init__(parent, style="TFrame")
        self.app = app
        self._build()

    def _build(self):
        pass

    def _section_title(self, title: str) -> None:
        tk.Label(
            self,
            text=title,
            font=FONTS["title"],
            fg=PALETTE["text_bright"],
            bg=PALETTE["bg"],
        ).pack(anchor="w", padx=20, pady=(18, 4))

        HRule(self).pack(fill="x", padx=20, pady=(0, 10))


# ---------------------------------------------------------------------------
# Dashboard overview
# ---------------------------------------------------------------------------

class DashboardSection(_BaseSection):

    def _build(self):
        self._section_title("Dashboard")

        card_row = tk.Frame(self, bg=PALETTE["bg"])
        card_row.pack(fill="x", padx=20, pady=(0, 14))

        self._card_total = SummaryCard(
            card_row, "Total Tools", color=PALETTE["accent"]
        )
        self._card_installed = SummaryCard(
            card_row, "Installed", color=PALETTE["success"]
        )
        self._card_missing = SummaryCard(
            card_row, "Missing", color=PALETTE["error"]
        )
        self._card_updates = SummaryCard(
            card_row, "Updates Available", color=PALETTE["warning"]
        )

        for card in (
            self._card_total,
            self._card_installed,
            self._card_missing,
            self._card_updates,
        ):
            card.pack(side="left", padx=(0, 10))

        btn_row = tk.Frame(self, bg=PALETTE["bg"])
        btn_row.pack(anchor="w", padx=20, pady=(0, 10))

        ttk.Button(
            btn_row,
            text="  Refresh Detection",
            style="Accent.TButton",
            command=self._on_refresh,
        ).pack(side="left")

        self._status_lbl = tk.Label(
            btn_row,
            text="",
            font=FONTS["small"],
            fg=PALETTE["text_muted"],
            bg=PALETTE["bg"],
        )
        self._status_lbl.pack(side="left", padx=12)

        SectionHeader(self, "Tool Status").pack(
            anchor="w", padx=20, pady=(4, 4)
        )

        col_defs = [
            ("tool", "Tool", 160, "w"),
            ("version", "Installed Ver.", 130, "center"),
            ("status", "Status", 150, "center"),
            ("compat", "Compatibility", 180, "center"),
            ("path", "Path", 260, "w"),
        ]

        self._tree = add_scrolled_treeview(self, col_defs, height=14)
        self._tree.pack_configure(padx=20, pady=(0, 10))

        self.refresh_data(
            self.app.detection_results,
            self.app.compat_results,
        )

    def _on_refresh(self):
        self._status_lbl.configure(
            text="Detecting tools…",
            fg=PALETTE["accent"],
        )

        self.app.run_detection(
            callback=self._on_done,
            source="dashboard",
        )

    def _on_done(self):
        self._status_lbl.configure(
            text="Detection complete.",
            fg=PALETTE["success"],
        )

        self.refresh_data(
            self.app.detection_results,
            self.app.compat_results,
        )

    def refresh_data(self, detection: dict, compat: dict) -> None:
        for row in self._tree.get_children():
            self._tree.delete(row)

        total = 0
        installed_count = 0
        missing_count = 0

        for key, tool in detection.items():
            if key == "python":
                continue

            total += 1
            inst = tool.get("installed", False)

            if inst:
                installed_count += 1
            else:
                missing_count += 1

            status_str = (
                "[OK] Installed" if inst else "[--] Not Installed"
            )

            version = tool.get("version") or "N/A"
            path_str = tool.get("path") or "–"

            cr = compat.get(key)
            compat_str = cr.status if cr else "–"

            self._tree.insert(
                "",
                "end",
                values=(
                    tool.get("name", key.capitalize()),
                    version,
                    status_str,
                    compat_str,
                    path_str,
                ),
                tags=(_status_tag(inst),),
            )

        self._card_total.set_value(str(total))
        self._card_installed.set_value(str(installed_count))
        self._card_missing.set_value(str(missing_count))

        upd = sum(
            1 for c in compat.values()
            if c.status == CompatStatus.UPDATE_RECOMMENDED
        )
        self._card_updates.set_value(str(upd))


# ---------------------------------------------------------------------------
# Detect Tools
# ---------------------------------------------------------------------------

class DetectSection(_BaseSection):

    def _build(self):
        self._section_title("Detect Tools")

        btn_row = tk.Frame(self, bg=PALETTE["bg"])
        btn_row.pack(anchor="w", padx=20, pady=(0, 10))

        ttk.Button(
            btn_row,
            text="  Run Detection",
            style="Accent.TButton",
            command=self._on_detect,
        ).pack(side="left")

        self._spin_lbl = tk.Label(
            btn_row,
            text="",
            font=FONTS["small"],
            fg=PALETTE["accent"],
            bg=PALETTE["bg"],
        )
        self._spin_lbl.pack(side="left", padx=12)

        self._viewer = LogViewer(self, height=28)
        self._viewer.pack(
            fill="both", expand=True, padx=20, pady=(0, 10)
        )

        if self.app.detection_results:
            self._show_results(self.app.detection_results)

    def _on_detect(self):
        self._spin_lbl.configure(text="Running detection…")
        self._viewer.set_text(
            "Detecting installed tools — please wait…",
            "muted",
        )

        self.app.run_detection(
            callback=self._on_done,
            source="detect",
        )

    def _on_done(self):
        self._spin_lbl.configure(text="")
        self._show_results(self.app.detection_results)

    def _show_results(self, results: dict) -> None:
        self._viewer.set_text(generate_tool_report(results))


# ---------------------------------------------------------------------------
# Install Tools
# ---------------------------------------------------------------------------

class InstallSection(_BaseSection):

    def _build(self):
        self._section_title("Install Tools")
        self._os_family = detect_os()

        if self._os_family == OSFamily.WINDOWS:
            notice = tk.Label(
                self,
                text=(
                    "  Windows detected. Installation commands cannot be "
                    "executed automatically.\n"
                    "  Guidance for each tool is shown below."
                ),
                font=FONTS["small"],
                fg=PALETTE["warning"],
                bg=PALETTE["surface"],
                justify="left",
                pady=6,
                padx=10,
            )
            notice.pack(fill="x", padx=20, pady=(0, 8))

        ctrl_row = tk.Frame(self, bg=PALETTE["bg"])
        ctrl_row.pack(anchor="w", padx=20, pady=(0, 8))

        self._dry_run_var = tk.BooleanVar(value=False)

        ttk.Checkbutton(
            ctrl_row,
            text="Dry-run (preview only)",
            variable=self._dry_run_var,
        ).pack(side="left")

        ttk.Button(
            ctrl_row,
            text="  Refresh Missing Tools",
            command=self._refresh_plan,
        ).pack(side="left", padx=14)

        SectionHeader(self, "Missing Tools").pack(
            anchor="w", padx=20, pady=(4, 4)
        )

        col_defs = [
            ("tool", "Tool", 180, "w"),
            ("command", "Install Command / Guidance", 540, "w"),
            ("os", "OS", 100, "center"),
        ]

        self._tree = add_scrolled_treeview(self, col_defs, height=8)
        self._tree.pack_configure(padx=20)

        btn_row = tk.Frame(self, bg=PALETTE["bg"])
        btn_row.pack(anchor="w", padx=20, pady=8)

        ttk.Button(
            btn_row,
            text="  Install Selected",
            style="Accent.TButton",
            command=self._on_install_selected,
        ).pack(side="left")

        SectionHeader(self, "Installation Output").pack(
            anchor="w", padx=20, pady=(10, 4)
        )

        self._viewer = LogViewer(self, height=10)
        self._viewer.pack(
            fill="both", expand=True, padx=20, pady=(0, 10)
        )

        self._refresh_plan()

    def _refresh_plan(self):
        for row in self._tree.get_children():
            self._tree.delete(row)

        plan = get_install_plan(
            detection_results=self.app.detection_results,
            os_family=self._os_family,
        )

        if not plan:
            self._tree.insert(
                "",
                "end",
                values=("All tools installed", "", ""),
                tags=("installed",),
            )
            return

        for entry in plan:
            cmd = (
                entry.command_string()
                if entry.command
                else (
                    entry.guidance.splitlines()[0]
                    if entry.guidance
                    else "No command"
                )
            )

            self._tree.insert(
                "",
                "end",
                values=(
                    entry.tool_name,
                    cmd,
                    entry.os_family,
                ),
                tags=("missing",),
            )

    def _on_install_selected(self):
        selected = self._tree.selection()

        if not selected:
            messagebox.showwarning(
                "No Selection",
                "Please select one or more missing tools.",
                parent=self,
            )
            return

        valid_tools = []

        for item_id in selected:
            vals = self._tree.item(item_id, "values")
            tags = self._tree.item(item_id, "tags")

            if not vals:
                continue

            tool_name = str(vals[0]).strip()

            if tool_name.lower() == "all tools installed":
                continue

            if "missing" not in tags:
                continue

            valid_tools.append(tool_name)

        if not valid_tools:
            messagebox.showinfo(
                "Nothing to Install",
                "Please select a tool marked as missing.",
                parent=self,
            )
            return

        dry = self._dry_run_var.get()
        self._viewer.clear()

       

        for tool_name in valid_tools:
            self._viewer.append(
                f"Processing: {tool_name}",
                "info",
            )

            def _do_install(name=tool_name):
                result = install_tool(
                    name,
                    dry_run=dry,
                    confirm_callback=self._confirm,
                    os_family=self._os_family,
                )

                try:
                    self.after(
                        0,
                        self._show_install_result,
                        result,
                    )
                except RuntimeError:
                    pass

            threading.Thread(
                target=_do_install,
                daemon=True,
            ).start()

    def _confirm(self, prompt: str) -> str:
        result = ["n"]
        event = threading.Event()

        def _ask():
            try:
                dlg = ConfirmDialog(
                    self,
                    "Confirm Installation",
                    prompt,
                )
                result[0] = "y" if dlg.confirmed else "n"
            finally:
                event.set()

        try:
            self.after(0, _ask)
        except RuntimeError:
            return "n"

        if not event.wait(timeout=60):
            return "n"

        return result[0]

    def _show_install_result(self, result) -> None:
        self.app.install_history.append(result)

        if result.dry_run:
            self._viewer.append(result.stdout, "warning")

        elif result.cancelled:
            self._viewer.append(
                f"Cancelled: {result.tool_name}",
                "warning",
            )

        elif result.success:
            self._viewer.append(
                f"[OK] {result.tool_name} installed successfully.",
                "success",
            )

        else:
            self._viewer.append(
                f"[FAIL] {result.error}",
                "error",
            )


# ---------------------------------------------------------------------------
# Update Tools
# ---------------------------------------------------------------------------

class UpdateSection(_BaseSection):

    def _build(self):
        self._section_title("Update Tools")
        self._os_family = detect_os()

        ctrl_row = tk.Frame(self, bg=PALETTE["bg"])
        ctrl_row.pack(anchor="w", padx=20, pady=(0, 8))

        self._dry_run_var = tk.BooleanVar(value=False)

        ttk.Checkbutton(
            ctrl_row,
            text="Dry-run (preview only)",
            variable=self._dry_run_var,
        ).pack(side="left")

        ttk.Button(
            ctrl_row,
            text="  Check for Updates",
            command=self._on_check,
        ).pack(side="left", padx=14)

        self._status_lbl = tk.Label(
            ctrl_row,
            text="",
            font=FONTS["small"],
            fg=PALETTE["text_muted"],
            bg=PALETTE["bg"],
        )
        self._status_lbl.pack(side="left", padx=8)

        col_defs = [
            ("tool", "Tool", 160, "w"),
            ("installed", "Installed Ver.", 130, "center"),
            ("available", "Available Ver.", 130, "center"),
            ("status", "Status", 180, "center"),
        ]

        self._tree = add_scrolled_treeview(self, col_defs, height=9)
        self._tree.pack_configure(padx=20)

        btn_row = tk.Frame(self, bg=PALETTE["bg"])
        btn_row.pack(anchor="w", padx=20, pady=8)

        ttk.Button(
            btn_row,
            text="  Update Selected",
            style="Accent.TButton",
            command=self._on_update_selected,
        ).pack(side="left")

        SectionHeader(self, "Update Output").pack(
            anchor="w", padx=20, pady=(10, 4)
        )

        self._viewer = LogViewer(self, height=10)
        self._viewer.pack(
            fill="both", expand=True, padx=20, pady=(0, 10)
        )

        self._update_data: dict = {}

    def _on_check(self):
        self._status_lbl.configure(
            text="Checking...",
            fg=PALETTE["accent"],
        )

        for row in self._tree.get_children():
            self._tree.delete(row)

        self._set_busy(True)

        def _worker():
            try:
                data = check_for_updates(
                    detection_results=self.app.detection_results,
                    os_family=self._os_family,
                )
                self.after(0, self._populate, data)
            except Exception as exc:
                logger.exception("Update check failed")
                try:
                    self.after(0, self._check_error, str(exc))
                except RuntimeError:
                    pass

        threading.Thread(target=_worker, daemon=True).start()

    def _check_error(self, error: str):
        self._set_busy(False)
        self._status_lbl.configure(
            text="Update check failed.",
            fg=PALETTE["error"],
        )
        self._viewer.append(error, "error")

    def _set_busy(self, busy: bool) -> None:
        state = "disabled" if busy else "normal"
        try:
            for child in self.winfo_children():
                if isinstance(child, tk.Frame):
                    for widget in child.winfo_children():
                        if isinstance(widget, ttk.Button):
                            widget.configure(state=state)
        except Exception:
            logger.debug("Could not update busy state", exc_info=True)

    def _populate(self, data: dict) -> None:
        self._set_busy(False)
        self._update_data = data

        self._status_lbl.configure(
            text="Done.",
            fg=PALETTE["success"],
        )

        for row in self._tree.get_children():
            self._tree.delete(row)

        for key, info in data.items():
            tag = {
                UpdateStatus.UPDATE_AVAILABLE: "update_rec",
                UpdateStatus.UP_TO_DATE: "installed",
                UpdateStatus.NOT_INSTALLED: "missing",
                UpdateStatus.UNKNOWN: "unknown",
            }.get(info.status, "")

            self._tree.insert(
                "",
                "end",
                values=(
                    info.tool_name,
                    info.installed_version or "N/A",
                    info.available_version or "N/A",
                    info.status,
                ),
                tags=(tag,),
            )

    def _on_update_selected(self):
        selected = self._tree.selection()

        if not selected:
            messagebox.showwarning(
                "No Selection",
                "Please select one or more tools to update.",
                parent=self,
            )
            return

        dry = self._dry_run_var.get()
        self._viewer.clear()
        for item_id in selected:
            vals = self._tree.item(item_id, "values")

            if not vals:
                continue

            tool_name = str(vals[0]).lower()

            def _do_update(name=tool_name):
                result = update_tool(
                    name,
                    dry_run=dry,
                    confirm_callback=self._confirm,
                    os_family=self._os_family,
                )

                try:
                    self.after(0, self._show_result, result)
                except RuntimeError:
                    pass

            threading.Thread(
                target=_do_update,
                daemon=True,
            ).start()

    def _confirm(self, prompt: str) -> str:
        result = ["n"]
        event = threading.Event()

        def _ask():
            try:
                dlg = ConfirmDialog(
                    self,
                    "Confirm Update",
                    prompt,
                )
                result[0] = "y" if dlg.confirmed else "n"
            finally:
                event.set()

        try:
            self.after(0, _ask)
        except RuntimeError:
            return "n"

        if not event.wait(timeout=60):
            return "n"

        return result[0]

    def _show_result(self, result) -> None:
        if result.dry_run:
            self._viewer.append(result.stdout, "warning")

        elif result.cancelled:
            self._viewer.append(
                f"Cancelled: {result.tool_name}",
                "warning",
            )

        elif result.success:
            self._viewer.append(
                f"[OK] {result.tool_name}: "
                f"{result.old_version} → {result.new_version}",
                "success",
            )

        else:
            self._viewer.append(
                f"[FAIL] {result.error}",
                "error",
            )


# ---------------------------------------------------------------------------
# Compatibility Checker
# ---------------------------------------------------------------------------

class CompatibilitySection(_BaseSection):

    def _build(self):
        self._section_title("Compatibility Checker")

        btn_row = tk.Frame(self, bg=PALETTE["bg"])
        btn_row.pack(anchor="w", padx=20, pady=(0, 10))

        ttk.Button(
            btn_row,
            text="  Run Compatibility Check",
            style="Accent.TButton",
            command=self._on_check,
        ).pack(side="left")

        self._status_lbl = tk.Label(
            btn_row,
            text="",
            font=FONTS["small"],
            fg=PALETTE["text_muted"],
            bg=PALETTE["bg"],
        )
        self._status_lbl.pack(side="left", padx=10)

        col_defs = [
            ("tool", "Tool", 160, "w"),
            ("installed", "Installed", 120, "center"),
            ("required", "Min Required", 120, "center"),
            ("recommend", "Recommended", 120, "center"),
            ("status", "Status", 180, "center"),
            ("action", "Action", 220, "w"),
        ]

        self._tree = add_scrolled_treeview(self, col_defs, height=10)
        self._tree.pack_configure(padx=20)

        SectionHeader(self, "Platform Warnings").pack(
            anchor="w", padx=20, pady=(12, 4)
        )

        self._warn_viewer = LogViewer(self, height=5)
        self._warn_viewer.pack(
            fill="x", padx=20, pady=(0, 10)
        )

        if self.app.compat_results:
            self._populate(self.app.compat_results)

    def _on_check(self):
        self._status_lbl.configure(
            text="Checking...",
            fg=PALETTE["accent"],
        )
        self._set_busy(True)

        def _worker():
            try:
                results = check_all_compatibility(
                    detection_results=self.app.detection_results,
                )
                self.after(0, self._populate, results)
            except Exception as exc:
                logger.exception("Compatibility check failed")
                try:
                    self.after(0, self._check_error, str(exc))
                except RuntimeError:
                    pass

        threading.Thread(target=_worker, daemon=True).start()

    def _check_error(self, error: str):
        self._set_busy(False)
        self._status_lbl.configure(
            text="Check failed.",
            fg=PALETTE["error"],
        )
        self._warn_viewer.append(error, "error")

    def _set_busy(self, busy: bool) -> None:
        state = "disabled" if busy else "normal"
        try:
            for child in self.winfo_children():
                if isinstance(child, tk.Frame):
                    for widget in child.winfo_children():
                        if isinstance(widget, ttk.Button):
                            widget.configure(state=state)
        except Exception:
            logger.debug("Could not update busy state", exc_info=True)

    def _populate(self, results: dict) -> None:
        self._set_busy(False)

        self._status_lbl.configure(
            text="Done.",
            fg=PALETTE["success"],
        )

        for row in self._tree.get_children():
            self._tree.delete(row)

        for key, cr in results.items():
            self._tree.insert(
                "",
                "end",
                values=(
                    cr.tool_name,
                    cr.installed_version or "N/A",
                    cr.min_version or "N/A",
                    cr.recommended_version or "N/A",
                    cr.status,
                    cr.recommended_action or "",
                ),
                tags=(_compat_tag(cr.status),),
            )

        self._warn_viewer.clear()
        warnings = get_platform_warnings()

        if warnings:
            for warning in warnings:
                self._warn_viewer.append(warning, "warning")
        else:
            self._warn_viewer.append(
                "No platform warnings.",
                "muted",
            )


# ---------------------------------------------------------------------------
# Configuration
# ---------------------------------------------------------------------------

class ConfigurationSection(_BaseSection):

    _EDITABLE = [
        (
            "Default OS",
            "environment.default_os",
            "combo",
            ["auto", "ubuntu", "debian", "fedora", "windows", "unknown"],
        ),
        (
            "Preferred Package Mgr",
            "environment.preferred_package_manager",
            "combo",
            ["auto", "apt", "dnf"],
        ),
        (
            "Install Timeout (sec)",
            "timeouts.installation_timeout",
            "entry",
            None,
        ),
        (
            "Update Timeout (sec)",
            "timeouts.update_timeout",
            "entry",
            None,
        ),
        (
            "Log Level",
            "logging.level",
            "combo",
            ["DEBUG", "INFO", "WARNING", "ERROR", "CRITICAL"],
        ),
        (
            "Confirm Before Install",
            "behaviour.confirm_before_install",
            "bool",
            None,
        ),
        (
            "Confirm Before Update",
            "behaviour.confirm_before_update",
            "bool",
            None,
        ),
        (
            "Dry-run Default",
            "behaviour.dry_run_default",
            "bool",
            None,
        ),
        (
            "Auto Check Updates",
            "behaviour.auto_check_updates",
            "bool",
            None,
        ),
    ]

    def _build(self):
        self._section_title("Configuration")

        self._cfg = self.app.config_manager
        self._cfg.load_config()

        sf = ScrollableFrame(self)
        sf.pack(fill="both", expand=True, padx=20, pady=(0, 10))

        inner = sf.inner
        inner.configure(style="TFrame")

        self._vars: dict = {}

        for label, path, wtype, opts in self._EDITABLE:
            row = ttk.Frame(
                inner,
                style="Surface.TFrame",
                padding=(10, 6),
            )
            row.pack(fill="x", padx=4, pady=4)

            ttk.Label(
                row,
                text=label,
                style="Surface.TLabel",
                width=26,
                anchor="w",
            ).pack(side="left")

            current = self._cfg.get_setting(path)

            if wtype == "bool":
                var = tk.BooleanVar(value=bool(current))
                ttk.Checkbutton(row, variable=var).pack(side="left")
                self._vars[path] = var

            elif wtype == "combo":
                var = tk.StringVar(value=str(current))
                ttk.Combobox(
                    row,
                    textvariable=var,
                    values=opts,
                    state="readonly",
                    width=20,
                ).pack(side="left")
                self._vars[path] = var

            else:
                var = tk.StringVar(value=str(current))
                ttk.Entry(
                    row,
                    textvariable=var,
                    width=20,
                ).pack(side="left")
                self._vars[path] = var

        btn_row = ttk.Frame(
            inner,
            style="TFrame",
            padding=(4, 8),
        )
        btn_row.pack(anchor="w")

        ttk.Button(
            btn_row,
            text="  Save Settings",
            style="Accent.TButton",
            command=self._on_save,
        ).pack(side="left")

        ttk.Button(
            btn_row,
            text="  Reset Defaults",
            command=self._on_reset,
        ).pack(side="left", padx=10)

        self._msg_lbl = tk.Label(
            btn_row,
            text="",
            font=FONTS["small"],
            fg=PALETTE["text_muted"],
            bg=PALETTE["bg"],
        )
        self._msg_lbl.pack(side="left")

    def _on_save(self):
        errors = []

        for path, var in self._vars.items():
            raw = var.get()
            current = self._cfg.get_setting(path)

            if isinstance(current, int) and not isinstance(current, bool):
                try:
                    raw = int(raw)
                except (ValueError, TypeError):
                    errors.append(f"'{path}' must be an integer.")
                    continue

            ok = self._cfg.update_setting(path, raw)

            if not ok:
                errors.append(f"Invalid value for '{path}'.")

        if errors:
            messagebox.showerror(
                "Validation Errors",
                "\n".join(errors),
                parent=self,
            )
            return

        saved = self._cfg.save_config()

        if saved:
            self._msg_lbl.configure(
                text="Saved.",
                fg=PALETTE["success"],
            )
        else:
            self._msg_lbl.configure(
                text="Save failed — see logs.",
                fg=PALETTE["error"],
            )

    def _on_reset(self):
        dlg = ConfirmDialog(
            self,
            "Reset Configuration",
            "Reset all settings to defaults?",
        )

        if dlg.confirmed:
            self._cfg.reset_config()
            self._cfg.save_config()

            for path, var in self._vars.items():
                var.set(self._cfg.get_setting(path))

            self._msg_lbl.configure(
                text="Reset to defaults.",
                fg=PALETTE["warning"],
            )


# ---------------------------------------------------------------------------
# Logs & Reports
# ---------------------------------------------------------------------------

class LogsSection(_BaseSection):

    _REPORT_TYPES = [
        ("Detection", "detection"),
        ("Installation", "installation"),
        ("Update", "update"),
        ("Compatibility", "compatibility"),
        ("System", "system"),
    ]

    _FORMATS = [FMT_TXT, FMT_JSON, FMT_CSV]

    def _build(self):
        self._section_title("Logs & Reports")

        SectionHeader(self, "Application Log").pack(
            anchor="w", padx=20, pady=(0, 4)
        )

        log_btn_row = tk.Frame(self, bg=PALETTE["bg"])
        log_btn_row.pack(anchor="w", padx=20, pady=(0, 6))

        ttk.Button(
            log_btn_row,
            text="  Refresh",
            command=self._on_refresh,
        ).pack(side="left")

        ttk.Button(
            log_btn_row,
            text="  Clear Log",
            command=self._on_clear_log,
        ).pack(side="left", padx=10)

        self._log_status = tk.Label(
            log_btn_row,
            text="",
            font=FONTS["small"],
            fg=PALETTE["text_muted"],
            bg=PALETTE["bg"],
        )
        self._log_status.pack(side="left")

        self._viewer = LogViewer(self, height=14)
        self._viewer.pack(
            fill="both", expand=True, padx=20, pady=(0, 10)
        )

        SectionHeader(self, "Generate Report").pack(
            anchor="w", padx=20, pady=(4, 4)
        )

        gen_row = tk.Frame(self, bg=PALETTE["bg"])
        gen_row.pack(anchor="w", padx=20, pady=(0, 6))

        tk.Label(
            gen_row,
            text="Type:",
            font=FONTS["small"],
            fg=PALETTE["text_muted"],
            bg=PALETTE["bg"],
        ).pack(side="left")

        self._rpt_type_var = tk.StringVar(value="detection")

        ttk.Combobox(
            gen_row,
            textvariable=self._rpt_type_var,
            values=[label for label, _ in self._REPORT_TYPES],
            state="readonly",
            width=14,
        ).pack(side="left", padx=(4, 14))

        tk.Label(
            gen_row,
            text="Format:",
            font=FONTS["small"],
            fg=PALETTE["text_muted"],
            bg=PALETTE["bg"],
        ).pack(side="left")

        self._fmt_var = tk.StringVar(value=FMT_TXT)

        ttk.Combobox(
            gen_row,
            textvariable=self._fmt_var,
            values=self._FORMATS,
            state="readonly",
            width=6,
        ).pack(side="left", padx=(4, 14))

        ttk.Button(
            gen_row,
            text="  Generate & Save",
            style="Accent.TButton",
            command=self._on_generate,
        ).pack(side="left")

        self._rpt_path_lbl = tk.Label(
            self,
            text="",
            font=FONTS["small"],
            fg=PALETTE["success"],
            bg=PALETTE["bg"],
            anchor="w",
            wraplength=800,
        )
        self._rpt_path_lbl.pack(
            anchor="w", padx=20, pady=(0, 4)
        )

        SectionHeader(self, "Saved Reports").pack(
            anchor="w", padx=20, pady=(4, 4)
        )

        rpt_list_row = tk.Frame(self, bg=PALETTE["bg"])
        rpt_list_row.pack(anchor="w", padx=20, pady=(0, 4))

        ttk.Button(
            rpt_list_row,
            text="  Refresh List",
            command=self._on_refresh_list,
        ).pack(side="left")

        col_defs = [
            ("filename", "Filename", 320, "w"),
            ("size", "Size", 80, "center"),
            ("modified", "Last Modified", 160, "center"),
        ]

        self._rpt_tree = add_scrolled_treeview(
            self, col_defs, height=5
        )
        self._rpt_tree.pack_configure(
            padx=20, pady=(0, 10)
        )

        self._on_refresh()
        self._on_refresh_list()

    def _on_refresh(self):
        cfg = self.app.config_manager

        log_dir = cfg.get_setting("logging.log_directory", "logs")
        log_file = cfg.get_setting("logging.log_filename", "tool_manager.log")

        log_path = _PROJECT_ROOT / log_dir / log_file
        self._viewer.clear()

        if log_path.is_file():
            try:
                text = log_path.read_text(
                    encoding="utf-8",
                    errors="replace",
                )
                lines = text.splitlines()[-400:]

                self._viewer.set_text("\n".join(lines))
                self._log_status.configure(
                    text="",
                    fg=PALETTE["text_muted"],
                )

            except OSError as exc:
                self._viewer.append(
                    f"Cannot read log: {exc}",
                    "error",
                )
        else:
            self._viewer.append(
                f"Log file not found: {log_path}\n"
                "Logs will appear here after the first operation.",
                "muted",
            )

    def _on_clear_log(self):
        cfg = self.app.config_manager

        log_dir = cfg.get_setting("logging.log_directory", "logs")
        log_file = cfg.get_setting("logging.log_filename", "tool_manager.log")

        log_path = _PROJECT_ROOT / log_dir / log_file

        try:
            log_path.parent.mkdir(parents=True, exist_ok=True)
            log_path.write_text("", encoding="utf-8")

            self._viewer.set_text("Log cleared.", "muted")
            self._log_status.configure(
                text="Cleared.",
                fg=PALETTE["warning"],
            )

        except OSError as exc:
            self._log_status.configure(
                text=f"Clear failed: {exc}",
                fg=PALETTE["error"],
            )

    def _on_generate(self):
        label_to_key = {
            label: key for label, key in self._REPORT_TYPES
        }

        rpt_key = label_to_key.get(
            self._rpt_type_var.get(),
            self._rpt_type_var.get().lower(),
        )

        fmt = self._fmt_var.get()

        self._rpt_path_lbl.configure(
            text="Generating…",
            fg=PALETTE["accent"],
        )

        def _worker():
            path = self._run_generator(rpt_key, fmt)

            try:
                self.after(
                    0,
                    self._on_generate_done,
                    path,
                )
            except RuntimeError:
                pass

        threading.Thread(target=_worker, daemon=True).start()

    def _run_generator(
        self,
        rpt_key: str,
        fmt: str,
    ) -> Optional[Path]:

        det = self.app.detection_results
        compat = self.app.compat_results

        try:
            if rpt_key == "detection":
                return generate_detection_report(det, fmt=fmt)

            if rpt_key == "installation":
                return generate_installation_report(
                    self.app.install_history,
                    fmt=fmt,
                )

            if rpt_key == "update":
                return generate_update_report({}, fmt=fmt)

            if rpt_key == "compatibility":
                return generate_compatibility_report(
                    compat,
                    fmt=fmt,
                )

            if rpt_key == "system":
                return generate_system_report(
                    det,
                    compat,
                    fmt=fmt,
                )

        except Exception as exc:
            logger.exception(
                "LogsSection._run_generator error: %s",
                exc,
            )

        return None

    def _on_generate_done(self, path: Optional[Path]) -> None:
        if path:
            self._rpt_path_lbl.configure(
                text=f"Saved: {path}",
                fg=PALETTE["success"],
            )
            self._on_refresh_list()
        else:
            self._rpt_path_lbl.configure(
                text="Report generation failed — see application log.",
                fg=PALETTE["error"],
            )

    def _on_refresh_list(self):
        for row in self._rpt_tree.get_children():
            self._rpt_tree.delete(row)

        for p in list_reports():
            try:
                stat = p.stat()
                size = f"{stat.st_size / 1024:.1f} KB"
                ts = datetime.fromtimestamp(
                    stat.st_mtime
                ).strftime("%Y-%m-%d %H:%M")
            except OSError:
                size = "?"
                ts = "?"

            self._rpt_tree.insert(
                "",
                "end",
                values=(p.name, size, ts),
            )


# ---------------------------------------------------------------------------
# About
# ---------------------------------------------------------------------------

class AboutSection(_BaseSection):

    def _build(self):
        self._section_title("About")

        frame = ttk.Frame(
            self,
            style="Surface.TFrame",
            padding=24,
        )
        frame.pack(anchor="nw", padx=20, pady=10)

        lines = [
            (APP_TITLE, FONTS["title"], PALETTE["accent"]),
            (f"Version {APP_VERSION}", FONTS["body"], PALETTE["text_muted"]),
            ("", FONTS["body"], PALETTE["text"]),
            (
                "Automated dependency management for eSim (FOSSEE, IIT Bombay).",
                FONTS["body"],
                PALETTE["text"],
            ),
            ("", FONTS["body"], PALETTE["text"]),
            ("Modules", FONTS["subhead"], PALETTE["text_bright"]),
            (
                "  • tool_detector.py   – Automatic tool detection",
                FONTS["small"],
                PALETTE["text"],
            ),
            (
                "  • installer.py       – Installation manager",
                FONTS["small"],
                PALETTE["text"],
            ),
            (
                "  • updater.py         – Update manager",
                FONTS["small"],
                PALETTE["text"],
            ),
            (
                "  • compatibility.py   – Compatibility checker",
                FONTS["small"],
                PALETTE["text"],
            ),
            (
                "  • configuration.py   – Configuration manager",
                FONTS["small"],
                PALETTE["text"],
            ),
            (
                "  • logger.py          – Centralised logging system",
                FONTS["small"],
                PALETTE["text"],
            ),
            (
                "  • report_generator.py – Report generation (TXT/JSON/CSV)",
                FONTS["small"],
                PALETTE["text"],
            ),
            ("", FONTS["body"], PALETTE["text"]),
            (
                "License: FOSS (open source). Contributions welcome.",
                FONTS["small"],
                PALETTE["text_muted"],
            ),
            ("", FONTS["body"], PALETTE["text"]),
            (
                f"Python {platform.python_version()}  |  "
                f"{platform.system()} {platform.release()}",
                FONTS["small"],
                PALETTE["text_muted"],
            ),
        ]

        for text, font, color in lines:
            tk.Label(
                frame,
                text=text,
                font=font,
                fg=color,
                bg=PALETTE["surface"],
                anchor="w",
            ).pack(anchor="w", pady=1)


# ===========================================================================
# Sidebar navigation
# ===========================================================================

class Sidebar(ttk.Frame):

    _NAV_ITEMS = [
        ("dashboard", "  Dashboard"),
        ("detect", "  Detect Tools"),
        ("install", "  Install Tools"),
        ("update", "  Update Tools"),
        ("compat", "  Compatibility"),
        ("config", "  Configuration"),
        ("logs", "  Logs & Reports"),
        ("about", "  About"),
    ]

    def __init__(self, parent, switch_cb: Callable):
        super().__init__(
            parent,
            style="Sidebar.TFrame",
            width=190,
        )

        self.pack_propagate(False)
        self._switch_cb = switch_cb
        self._buttons: dict = {}
        self._active: Optional[str] = None

        self._build()

    def _build(self):
        tk.Label(
            self,
            text="eSim\nTool Manager",
            font=("Segoe UI", 11, "bold"),
            fg=PALETTE["accent"],
            bg=PALETTE["sidebar"],
            justify="center",
        ).pack(pady=(18, 10))

        HRule(self).pack(fill="x", padx=10, pady=(0, 6))

        for key, label in self._NAV_ITEMS:
            btn = ttk.Button(
                self,
                text=label,
                style="Nav.TButton",
                command=lambda k=key: self._on_click(k),
            )
            btn.pack(fill="x", padx=6, pady=1)
            self._buttons[key] = btn

    def _on_click(self, key: str) -> None:
        self.set_active(key)
        self._switch_cb(key)

    def set_active(self, key: str) -> None:
        if self._active and self._active in self._buttons:
            self._buttons[self._active].configure(
                style="Nav.TButton"
            )

        self._active = key

        if key in self._buttons:
            self._buttons[key].configure(
                style="NavActive.TButton"
            )


# ===========================================================================
# Main application window
# ===========================================================================

class ToolManagerApp(tk.Tk):

    def __init__(self):
        super().__init__()

        self.title(APP_TITLE)
        self.geometry(f"{WIN_WIDTH}x{WIN_HEIGHT}")
        self.minsize(900, 580)
        self.configure(bg=PALETTE["bg"])

        configure_ttk_style()

        # Shared application state
        self.detection_results: dict = {}
        self.compat_results: dict = {}
        self.install_history: list = []

        self.config_manager = ConfigManager()
        self.config_manager.load_config()

        self._sections: dict = {}
        self._current_key: str = ""
        self._detection_running = False

        self._build_layout()

        self._sidebar.set_active("dashboard")
        self._switch_section("dashboard")

        # Run initial detection in background.
        self.run_detection()

    def _build_layout(self):
        self._sidebar = Sidebar(
            self,
            switch_cb=self._switch_section,
        )
        self._sidebar.pack(side="left", fill="y")

        sep = tk.Frame(
            self,
            width=1,
            bg=PALETTE["border"],
        )
        sep.pack(side="left", fill="y")

        self._main = tk.Frame(
            self,
            bg=PALETTE["bg"],
        )
        self._main.pack(
            side="left",
            fill="both",
            expand=True,
        )

        section_classes = {
            "dashboard": DashboardSection,
            "detect": DetectSection,
            "install": InstallSection,
            "update": UpdateSection,
            "compat": CompatibilitySection,
            "config": ConfigurationSection,
            "logs": LogsSection,
            "about": AboutSection,
        }

        for key, cls in section_classes.items():
            section = cls(self._main, app=self)
            self._sections[key] = section

    def _switch_section(self, key: str) -> None:
        if key not in self._sections:
            return

        if self._current_key == key:
            return

        if self._current_key and self._current_key in self._sections:
            self._sections[self._current_key].place_forget()

        self._sections[key].place(
            relx=0,
            rely=0,
            relwidth=1,
            relheight=1,
        )

        self._current_key = key

    # ------------------------------------------------------------------
    # Background detection
    # ------------------------------------------------------------------

    def run_detection(
        self,
        callback=None,
        source: str = "",
    ) -> None:

        if self._detection_running:
            logger.debug(
                "Detection already running; ignoring duplicate request."
            )
            return

        self._detection_running = True

        def _worker():
            try:
                det = detect_all_tools()

                compat = check_all_compatibility(
                    detection_results=det
                )

            except Exception as exc:
                logger.exception(
                    "Background detection failed: %s",
                    exc,
                )

                try:
                    self.after(
                        0,
                        self._on_detection_error,
                        str(exc),
                        source,
                    )
                except RuntimeError:
                    self._detection_running = False

                return

            try:
                self.after(
                    0,
                    self._on_detection_done,
                    det,
                    compat,
                    callback,
                )
            except RuntimeError:
                self._detection_running = False

        threading.Thread(
            target=_worker,
            daemon=True,
        ).start()

    def _on_detection_error(
        self,
        error: str,
        source: str = "",
    ) -> None:

        self._detection_running = False

        logger.error("Detection failed: %s", error)

        if source == "dashboard":
            section = self._sections.get("dashboard")

            if section:
                section._status_lbl.configure(
                    text="Detection failed. See application log.",
                    fg=PALETTE["error"],
                )

        elif source == "detect":
            section = self._sections.get("detect")

            if section:
                section._spin_lbl.configure(
                    text="Detection failed."
                )
                section._viewer.set_text(
                    f"Detection failed:\n{error}",
                    "error",
                )

    def _on_detection_done(
        self,
        det: dict,
        compat: dict,
        callback,
    ) -> None:

        self._detection_running = False

        self.detection_results = det
        self.compat_results = compat

        # Refresh installation plan after detection completes.
        install_section = self._sections.get("install")

        if install_section:
            try:
                install_section._refresh_plan()
            except Exception as exc:
                logger.warning(
                    "Install plan refresh failed: %s",
                    exc,
                )

        # Refresh dashboard.
        dash = self._sections.get("dashboard")

        if dash:
            try:
                dash.refresh_data(det, compat)
            except Exception as exc:
                logger.warning(
                    "Dashboard refresh error: %s",
                    exc,
                )

        if callback:
            try:
                callback()
            except Exception as exc:
                logger.warning(
                    "Detection callback error: %s",
                    exc,
                )


# ===========================================================================
# Application entry point
# ===========================================================================

def main():
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s | %(levelname)s | %(name)s | %(message)s",
    )

    app = ToolManagerApp()
    app.mainloop()


if __name__ == "__main__":
    main()