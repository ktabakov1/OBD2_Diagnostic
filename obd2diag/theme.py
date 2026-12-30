"""Colours, fonts and ttk styles."""

import sys
import tkinter.font as tkfont
from tkinter import ttk

BG = "#f3f5f8"
CARD = "#ffffff"
BORDER = "#dde2ea"
TEXT = "#1f2733"
MUTED = "#6b7585"
HEADER = "#1b2433"
ACCENT = "#2563eb"
ACCENT_DARK = "#1d4ed8"
DANGER = "#dc2626"
DANGER_DARK = "#b91c1c"
GOOD = "#22c55e"
WARN = "#f59e0b"
STRIPE = "#f8fafc"


def enable_high_dpi():
    """Stop Windows from stretching (and blurring) the window."""
    if sys.platform == "win32":
        import ctypes

        try:
            ctypes.windll.shcore.SetProcessDpiAwareness(1)
        except (AttributeError, OSError):
            pass


def apply(root):
    """Style the application and return its named fonts."""
    default = tkfont.nametofont("TkDefaultFont")
    families = set(tkfont.families(root))
    family = next(
        (f for f in ("Segoe UI", "Helvetica Neue", "DejaVu Sans") if f in families),
        default.actual("family"),
    )
    mono = next(
        (f for f in ("Consolas", "Menlo", "DejaVu Sans Mono") if f in families), "Courier"
    )
    for name in ("TkDefaultFont", "TkTextFont", "TkHeadingFont"):
        tkfont.nametofont(name).configure(family=family, size=10)

    fonts = {
        "title": tkfont.Font(root, family=family, size=15, weight="bold"),
        "bold": tkfont.Font(root, family=family, size=10, weight="bold"),
        "value": tkfont.Font(root, family=family, size=22, weight="bold"),
        "mono": tkfont.Font(root, family=mono, size=9),
    }

    root.configure(background=BG)
    root.option_add("*TCombobox*Listbox.background", CARD)
    root.option_add("*TCombobox*Listbox.selectBackground", ACCENT)

    style = ttk.Style(root)
    style.theme_use("clam")
    style.configure(
        ".", background=BG, foreground=TEXT, font=default,
        bordercolor=BORDER, lightcolor=BORDER, darkcolor=BORDER,
        troughcolor=BG, focuscolor=ACCENT,
    )
    style.configure("Card.TFrame", background=CARD)
    style.configure("Muted.TLabel", foreground=MUTED)
    style.configure("Header.TFrame", background=HEADER)
    style.configure("Header.TLabel", background=HEADER, foreground="#ffffff")

    def button(name, background, active, foreground, border):
        style.configure(
            name, background=background, foreground=foreground, padding=(14, 6),
            bordercolor=border, lightcolor=background, darkcolor=background,
        )
        style.map(
            name,
            background=[("disabled", "#e5e8ee"), ("active", active)],
            lightcolor=[("disabled", "#e5e8ee"), ("active", active)],
            darkcolor=[("disabled", "#e5e8ee"), ("active", active)],
            foreground=[("disabled", "#9aa3b2")],
            bordercolor=[("disabled", BORDER)],
        )

    button("TButton", CARD, "#eef2f8", TEXT, BORDER)
    button("Accent.TButton", ACCENT, ACCENT_DARK, "#ffffff", ACCENT)
    button("Danger.TButton", DANGER, DANGER_DARK, "#ffffff", DANGER)

    style.configure("TCombobox", fieldbackground=CARD, padding=4, arrowsize=14)
    style.map("TCombobox", fieldbackground=[("readonly", CARD)])

    style.configure("TNotebook", borderwidth=0, tabmargins=(0, 0, 0, 0))
    style.configure("TNotebook.Tab", padding=(18, 7), background=BG, foreground=MUTED)
    style.map(
        "TNotebook.Tab",
        background=[("selected", CARD)],
        foreground=[("selected", ACCENT)],
        lightcolor=[("selected", CARD)],
        padding=[("selected", (18, 7))],
        expand=[("selected", (0, 0, 0, 0))],
    )

    style.configure(
        "Treeview", background=CARD, fieldbackground=CARD,
        rowheight=default.metrics("linespace") + 10, borderwidth=0,
    )
    style.map("Treeview", background=[("selected", ACCENT)], foreground=[("selected", "#ffffff")])
    style.configure("Treeview.Heading", background=BG, foreground=MUTED, padding=(6, 6), relief="flat")
    style.map("Treeview.Heading", background=[("active", BG)])
    return fonts
