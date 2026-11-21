"""
gui/components.py
=================
Reusable Tkinter/ttk widget building-blocks for the eSim Tool Manager GUI.

All widgets are pure Tkinter — no third-party libraries required.
Colours, fonts and spacing are defined here so the whole application
stays visually consistent and can be restyled from one place.
"""

import tkinter as tk
from tkinter import ttk
from typing import Callable, Optional


# ---------------------------------------------------------------------------
# Design tokens
# ---------------------------------------------------------------------------

PALETTE = {
    "bg":           "#1e2127",   # main background (dark)
    "sidebar":      "#17191e",   # sidebar background
    "surface":      "#282c34",   # card / panel background
    "border":       "#3a3f4b",   # subtle separator colour
    "accent":       "#61afef",   # primary blue
    "accent_hover": "#528bbd",
    "success":      "#98c379",   # green
    "warning":      "#e5c07b",   # amber
    "error":        "#e06c75",   # red
    "unknown":      "#c678dd",   # purple
    "text":         "#abb2bf",   # body text
    "text_bright":  "#dcdfe4",   # headings
    "text_muted":   "#5c6370",   # disabled / secondary
}

FONTS = {
    "title":    ("Segoe UI", 15, "bold"),
    "heading":  ("Segoe UI", 11, "bold"),
    "subhead":  ("Segoe UI", 10, "bold"),
    "body":     ("Segoe UI", 10),
    "small":    ("Segoe UI",  9),
    "mono":     ("Consolas",  9),
    "nav":      ("Segoe UI", 10, "bold"),
    "nav_sm":   ("Segoe UI",  9),
}

# Status → colour mapping (used by StatusBadge and TreeView row tags)
STATUS_COLORS = {
    # detection
    "[OK] Installed":    PALETTE["success"],
    "[--] Not Installed": PALETTE["error"],
    # compatibility
    "COMPATIBLE":          PALETTE["success"],
    "INCOMPATIBLE":        PALETTE["error"],
    "UPDATE_RECOMMENDED":  PALETTE["warning"],
    "NOT_INSTALLED":       PALETTE["error"],
    "UNKNOWN":             PALETTE["unknown"],
    # updater
    "update-available":  PALETTE["warning"],
    "up-to-date":        PALETTE["success"],
    "not-installed":     PALETTE["error"],
    # generic
    "OK":      PALETTE["success"],
    "ERROR":   PALETTE["error"],
    "WARNING": PALETTE["warning"],
    "INFO":    PALETTE["accent"],
}


# ---------------------------------------------------------------------------
# Utility
# ---------------------------------------------------------------------------

def configure_ttk_style() -> ttk.Style:
    """
    Apply a dark theme to ttk widgets.
    Returns the configured Style object.
    """
    style = ttk.Style()
    try:
        style.theme_use("clam")
    except tk.TclError:
        pass  # fallback to whatever is available

    bg  = PALETTE["bg"]
    sf  = PALETTE["surface"]
    bdr = PALETTE["border"]
    txt = PALETTE["text"]
    tbr = PALETTE["text_bright"]
    acc = PALETTE["accent"]

    # General
    style.configure(".",
                    background=bg, foreground=txt,
                    font=FONTS["body"], bordercolor=bdr)

    # TFrame
    style.configure("TFrame", background=bg)
    style.configure("Surface.TFrame", background=sf)
    style.configure("Sidebar.TFrame", background=PALETTE["sidebar"])

    # TLabel
    style.configure("TLabel", background=bg, foreground=txt)
    style.configure("Surface.TLabel", background=sf, foreground=txt)
    style.configure("Title.TLabel", background=bg, foreground=tbr,
                    font=FONTS["title"])
    style.configure("Heading.TLabel", background=sf, foreground=tbr,
                    font=FONTS["heading"])
    style.configure("Subhead.TLabel", background=sf, foreground=tbr,
                    font=FONTS["subhead"])
    style.configure("Muted.TLabel", background=sf, foreground=PALETTE["text_muted"],
                    font=FONTS["small"])

    # TButton
    style.configure("TButton",
                    background=PALETTE["border"], foreground=tbr,
                    font=FONTS["body"], relief="flat", padding=(10, 5))
    style.map("TButton",
              background=[("active", acc), ("pressed", PALETTE["accent_hover"])],
              foreground=[("active", "#ffffff")])

    style.configure("Accent.TButton",
                    background=acc, foreground="#ffffff",
                    font=FONTS["body"], relief="flat", padding=(10, 5))
    style.map("Accent.TButton",
              background=[("active", PALETTE["accent_hover"])])

    # Nav button
    style.configure("Nav.TButton",
                    background=PALETTE["sidebar"],
                    foreground=PALETTE["text"],
                    font=FONTS["nav"], relief="flat",
                    anchor="w", padding=(14, 8))
    style.map("Nav.TButton",
              background=[("active", PALETTE["border"]),
                          ("selected", PALETTE["border"])],
              foreground=[("active", tbr)])

    style.configure("NavActive.TButton",
                    background=PALETTE["border"],
                    foreground=acc,
                    font=FONTS["nav"], relief="flat",
                    anchor="w", padding=(14, 8))

    # TEntry
    style.configure("TEntry",
                    fieldbackground=sf, foreground=tbr,
                    insertcolor=tbr, bordercolor=bdr,
                    lightcolor=bdr, darkcolor=bdr)

    # TCombobox
    style.configure("TCombobox",
                    fieldbackground=sf, background=sf,
                    foreground=tbr, selectbackground=acc,
                    arrowcolor=txt)
    style.map("TCombobox",
              fieldbackground=[("readonly", sf)],
              foreground=[("readonly", tbr)])

    # Treeview
    style.configure("Treeview",
                    background=sf, fieldbackground=sf,
                    foreground=txt, rowheight=26,
                    bordercolor=bdr, relief="flat")
    style.configure("Treeview.Heading",
                    background=PALETTE["border"],
                    foreground=tbr, font=FONTS["subhead"],
                    relief="flat")
    style.map("Treeview",
              background=[("selected", acc)],
              foreground=[("selected", "#ffffff")])

    # Scrollbar
    style.configure("TScrollbar",
                    background=bdr, troughcolor=bg,
                    arrowcolor=txt, relief="flat")

    # Separator
    style.configure("TSeparator", background=bdr)

    # Notebook (tabs)
    style.configure("TNotebook", background=bg, bordercolor=bdr)
    style.configure("TNotebook.Tab",
                    background=PALETTE["border"], foreground=txt,
                    padding=(10, 5))
    style.map("TNotebook.Tab",
              background=[("selected", sf)],
              foreground=[("selected", acc)])

    # Checkbutton
    style.configure("TCheckbutton",
                    background=sf, foreground=txt)

    # Scale / Progressbar
    style.configure("TProgressbar",
                    troughcolor=bdr, background=acc, thickness=8)

    return style


# ---------------------------------------------------------------------------
# Reusable components
# ---------------------------------------------------------------------------

class StatusBadge(tk.Label):
    """
    A coloured pill-shaped label that shows a status string.

    Parameters
    ----------
    parent : tk widget
    status : str
        A key into STATUS_COLORS (e.g. ``"COMPATIBLE"``).
    text   : str, optional
        Display text.  Defaults to *status*.
    """

    def __init__(self, parent, status: str, text: Optional[str] = None, **kwargs):
        colour = STATUS_COLORS.get(status, PALETTE["text_muted"])
        display = text or status
        super().__init__(
            parent,
            text=display,
            font=FONTS["small"],
            fg=PALETTE["bg"],
            bg=colour,
            padx=6, pady=2,
            relief="flat",
            **kwargs,
        )

    def set_status(self, status: str, text: Optional[str] = None) -> None:
        colour = STATUS_COLORS.get(status, PALETTE["text_muted"])
        self.configure(bg=colour, text=text or status)


class SummaryCard(ttk.Frame):
    """
    A fixed-size card widget displaying a metric with a label.

    Parameters
    ----------
    parent : tk widget
    title  : str   — label displayed above the number.
    value  : str   — the metric value.
    color  : str   — hex colour for the value text.
    width  : int   — card width in pixels.
    """

    def __init__(self, parent, title: str, value: str = "–",
                 color: Optional[str] = None, width: int = 160, **kwargs):
        super().__init__(parent, style="Surface.TFrame",
                         width=width, height=90, **kwargs)
        self.pack_propagate(False)
        self.grid_propagate(False)

        self._value_var = tk.StringVar(value=value)
        self._title = title

        colour = color or PALETTE["accent"]

        ttk.Label(self, text=title, style="Muted.TLabel").pack(pady=(12, 0))
        tk.Label(self,
                 textvariable=self._value_var,
                 font=("Segoe UI", 22, "bold"),
                 fg=colour,
                 bg=PALETTE["surface"]).pack(pady=(2, 10))

    def set_value(self, value: str) -> None:
        self._value_var.set(value)


class SectionHeader(ttk.Label):
    """Bold section-title label with a bottom separator."""

    def __init__(self, parent, text: str, **kwargs):
        super().__init__(parent, text=text, style="Heading.TLabel", **kwargs)


class HRule(ttk.Separator):
    """Full-width horizontal rule."""

    def __init__(self, parent, **kwargs):
        super().__init__(parent, orient="horizontal", **kwargs)


class ScrollableFrame(ttk.Frame):
    """
    A vertically scrollable ttk.Frame container.

    Usage::

        sf = ScrollableFrame(parent)
        sf.pack(fill="both", expand=True)
        # add widgets to sf.inner
        ttk.Label(sf.inner, text="hello").pack()
    """

    def __init__(self, parent, **kwargs):
        super().__init__(parent, **kwargs)

        self._canvas = tk.Canvas(self,
                                 bg=PALETTE["bg"],
                                 highlightthickness=0)
        scrollbar = ttk.Scrollbar(self, orient="vertical",
                                  command=self._canvas.yview)
        self._canvas.configure(yscrollcommand=scrollbar.set)

        scrollbar.pack(side="right", fill="y")
        self._canvas.pack(side="left", fill="both", expand=True)

        self.inner = ttk.Frame(self._canvas)
        self._window_id = self._canvas.create_window(
            (0, 0), window=self.inner, anchor="nw")

        self.inner.bind("<Configure>", self._on_inner_configure)
        self._canvas.bind("<Configure>", self._on_canvas_configure)
        self._canvas.bind_all("<MouseWheel>", self._on_mousewheel)

    def _on_inner_configure(self, _event=None) -> None:
        self._canvas.configure(
            scrollregion=self._canvas.bbox("all"))

    def _on_canvas_configure(self, event) -> None:
        self._canvas.itemconfig(self._window_id, width=event.width)

    def _on_mousewheel(self, event) -> None:
        self._canvas.yview_scroll(int(-1 * (event.delta / 120)), "units")


class LogViewer(ttk.Frame):
    """
    Read-only scrollable text box for displaying log output.

    Parameters
    ----------
    parent : tk widget
    height : int — number of visible text rows.
    """

    def __init__(self, parent, height: int = 20, **kwargs):
        super().__init__(parent, style="Surface.TFrame", **kwargs)

        self._text = tk.Text(
            self,
            height=height,
            wrap="word",
            state="disabled",
            bg=PALETTE["surface"],
            fg=PALETTE["text"],
            insertbackground=PALETTE["text_bright"],
            font=FONTS["mono"],
            relief="flat",
            padx=8, pady=6,
        )
        scrollbar = ttk.Scrollbar(self, orient="vertical",
                                  command=self._text.yview)
        self._text.configure(yscrollcommand=scrollbar.set)

        scrollbar.pack(side="right", fill="y")
        self._text.pack(side="left", fill="both", expand=True)

        # colour tags
        self._text.tag_configure("info",    foreground=PALETTE["accent"])
        self._text.tag_configure("success", foreground=PALETTE["success"])
        self._text.tag_configure("warning", foreground=PALETTE["warning"])
        self._text.tag_configure("error",   foreground=PALETTE["error"])
        self._text.tag_configure("muted",   foreground=PALETTE["text_muted"])

    def append(self, text: str, tag: str = "") -> None:
        """Append *text* at the end, optionally with a colour *tag*."""
        self._text.configure(state="normal")
        self._text.insert("end", text + "\n", tag if tag else ())
        self._text.see("end")
        self._text.configure(state="disabled")

    def clear(self) -> None:
        self._text.configure(state="normal")
        self._text.delete("1.0", "end")
        self._text.configure(state="disabled")

    def set_text(self, text: str, tag: str = "") -> None:
        self.clear()
        self.append(text, tag)


class ConfirmDialog(tk.Toplevel):
    """
    Modal yes/no confirmation dialog.

    Parameters
    ----------
    parent  : tk widget
    title   : str
    message : str

    Attributes
    ----------
    confirmed : bool — True when the user clicked Yes.
    """

    def __init__(self, parent, title: str, message: str):
        super().__init__(parent)
        self.title(title)
        self.resizable(False, False)
        self.configure(bg=PALETTE["bg"])
        self.grab_set()
        self.confirmed = False

        frame = ttk.Frame(self, style="Surface.TFrame", padding=20)
        frame.pack(fill="both", expand=True)

        ttk.Label(frame, text=message, style="Surface.TLabel",
                  wraplength=380, justify="left").pack(pady=(0, 16))

        btn_row = ttk.Frame(frame, style="Surface.TFrame")
        btn_row.pack()

        ttk.Button(btn_row, text="Yes",
                   style="Accent.TButton",
                   command=self._on_yes).pack(side="left", padx=(0, 8))
        ttk.Button(btn_row, text="No",
                   command=self._on_no).pack(side="left")

        self.protocol("WM_DELETE_WINDOW", self._on_no)
        self._center(parent)
        self.wait_window()

    def _on_yes(self):
        self.confirmed = True
        self.destroy()

    def _on_no(self):
        self.confirmed = False
        self.destroy()

    def _center(self, parent) -> None:
        self.update_idletasks()
        pw = parent.winfo_rootx() + parent.winfo_width()  // 2
        ph = parent.winfo_rooty() + parent.winfo_height() // 2
        w, h = self.winfo_width(), self.winfo_height()
        self.geometry(f"+{pw - w // 2}+{ph - h // 2}")


class InfoDialog(tk.Toplevel):
    """Simple read-only information dialog."""

    def __init__(self, parent, title: str, message: str):
        super().__init__(parent)
        self.title(title)
        self.resizable(False, False)
        self.configure(bg=PALETTE["bg"])
        self.grab_set()

        frame = ttk.Frame(self, style="Surface.TFrame", padding=20)
        frame.pack(fill="both", expand=True)

        ttk.Label(frame, text=message, style="Surface.TLabel",
                  wraplength=420, justify="left").pack(pady=(0, 16))
        ttk.Button(frame, text="OK",
                   style="Accent.TButton",
                   command=self.destroy).pack()
        self._center(parent)
        self.wait_window()

    def _center(self, parent) -> None:
        self.update_idletasks()
        pw = parent.winfo_rootx() + parent.winfo_width()  // 2
        ph = parent.winfo_rooty() + parent.winfo_height() // 2
        w, h = self.winfo_width(), self.winfo_height()
        self.geometry(f"+{pw - w // 2}+{ph - h // 2}")


def build_treeview(parent, columns: list, show: str = "headings",
                   height: int = 10) -> ttk.Treeview:
    """
    Create a styled Treeview with *columns* and return it.

    Parameters
    ----------
    columns : list[tuple(id, heading, width, anchor)]
    """
    col_ids = [c[0] for c in columns]
    tree = ttk.Treeview(parent, columns=col_ids, show=show, height=height)
    for col_id, heading, width, anchor in columns:
        tree.heading(col_id, text=heading)
        tree.column(col_id, width=width, anchor=anchor, minwidth=60)

    # Row-status colour tags
    tree.tag_configure("installed",   foreground=PALETTE["success"])
    tree.tag_configure("missing",     foreground=PALETTE["error"])
    tree.tag_configure("warning",     foreground=PALETTE["warning"])
    tree.tag_configure("unknown",     foreground=PALETTE["unknown"])
    tree.tag_configure("compatible",  foreground=PALETTE["success"])
    tree.tag_configure("update_rec",  foreground=PALETTE["warning"])
    tree.tag_configure("even_row",    background=PALETTE["surface"])
    tree.tag_configure("odd_row",     background=PALETTE["bg"])

    return tree


def add_scrolled_treeview(parent, columns: list,
                           height: int = 10) -> ttk.Treeview:
    """
    Build a Treeview + vertical scrollbar, pack both into *parent*.
    Returns the Treeview widget.
    """
    frame = ttk.Frame(parent)
    frame.pack(fill="both", expand=True)

    tree = build_treeview(frame, columns, height=height)
    vsb  = ttk.Scrollbar(frame, orient="vertical", command=tree.yview)
    tree.configure(yscrollcommand=vsb.set)
    vsb.pack(side="right", fill="y")
    tree.pack(side="left", fill="both", expand=True)
    return tree
