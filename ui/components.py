"""Theme, shared widgets and the background-task helper used across ConnTrace."""
from __future__ import annotations

import queue
import sys
import threading
import tkinter as tk
from collections.abc import Callable
from typing import Any

import customtkinter as ctk

from modules.connectivity import Status

APP_VERSION = "1.0.0"
IS_WINDOWS = sys.platform.startswith("win")

COLORS = {
    "bg": "#0A1426",
    "sidebar": "#0C182C",
    "surface": "#122038",
    "card": "#15243F",
    "border": "#22365C",
    "accent": "#2F80ED",
    "accent_hover": "#2468C8",
    "cyan": "#22D3EE",
    "text": "#E6EDF7",
    "muted": "#8DA0BF",
    "success": "#34D399",
    "warning": "#FBBF24",
    "error": "#F87171",
}

STATUS_COLORS = {
    Status.CONNECTED: COLORS["success"],
    Status.LIMITED: COLORS["warning"],
    Status.DISCONNECTED: COLORS["error"],
    Status.CHECKING: COLORS["cyan"],
}

_TEXT_STATUS_COLORS = {
    "Pass": COLORS["success"],
    "Connected": COLORS["success"],
    "Up": COLORS["success"],
    "Warning": COLORS["warning"],
    "Limited connectivity": COLORS["warning"],
    "Fail": COLORS["error"],
    "Disconnected": COLORS["error"],
    "Down": COLORS["error"],
    "Skipped": COLORS["muted"],
}

FONT_FAMILY = "Segoe UI" if IS_WINDOWS else "Helvetica"
MONO_FAMILY = "Consolas" if IS_WINDOWS else "Menlo"


def font(size: int, weight: str = "normal") -> ctk.CTkFont:
    return ctk.CTkFont(family=FONT_FAMILY, size=size, weight=weight)


def mono_font(size: int = 12) -> ctk.CTkFont:
    return ctk.CTkFont(family=MONO_FAMILY, size=size)


def run_async(
    widget: tk.Misc,
    task: Callable[[], Any],
    on_done: Callable[[Any], None],
    on_error: Callable[[Exception], None] | None = None,
) -> None:
    """Run task() on a worker thread; deliver the result to on_done on the Tk thread."""
    results: queue.Queue = queue.Queue()

    def worker() -> None:
        try:
            results.put((True, task()))
        except Exception as exc:  # surfaced to the UI through on_error
            results.put((False, exc))

    def poll() -> None:
        try:
            ok, payload = results.get_nowait()
        except queue.Empty:
            try:
                widget.after(60, poll)
            except tk.TclError:
                pass  # window was closed while the task was running
            return
        if ok:
            on_done(payload)
        elif on_error is not None:
            on_error(payload)
        else:
            raise payload

    threading.Thread(target=worker, daemon=True).start()
    widget.after(60, poll)


class Card(ctk.CTkFrame):
    def __init__(self, master: tk.Misc, **kwargs: Any) -> None:
        options = {
            "fg_color": COLORS["card"],
            "corner_radius": 16,
            "border_width": 1,
            "border_color": COLORS["border"],
        }
        options.update(kwargs)
        super().__init__(master, **options)


class StatusBadge(ctk.CTkFrame):
    def __init__(self, master: tk.Misc, size: int = 15) -> None:
        super().__init__(master, fg_color="transparent")
        self._dot = ctk.CTkLabel(self, text="●", font=font(size + 3), text_color=COLORS["muted"])
        self._dot.pack(side="left", padx=(0, 8))
        self._text = ctk.CTkLabel(self, text="", font=font(size, "bold"), text_color=COLORS["text"])
        self._text.pack(side="left")

    def set(self, status: Status) -> None:
        self._dot.configure(text_color=STATUS_COLORS.get(status, COLORS["muted"]))
        self._text.configure(text=status.value)


class MetricTile(Card):
    def __init__(self, master: tk.Misc, title: str) -> None:
        super().__init__(master)
        ctk.CTkLabel(self, text=title, font=font(12), text_color=COLORS["muted"], anchor="w").pack(
            fill="x", padx=18, pady=(16, 0)
        )
        self._value = ctk.CTkLabel(self, text="—", font=font(22, "bold"), text_color=COLORS["text"], anchor="w")
        self._value.pack(fill="x", padx=18, pady=(4, 0))
        self._sub = ctk.CTkLabel(self, text="", font=font(12), text_color=COLORS["muted"], anchor="w")
        self._sub.pack(fill="x", padx=18, pady=(2, 16))

    def set(self, value: str, sub: str = "") -> None:
        self._value.configure(text=value)
        self._sub.configure(text=sub)


class ResultTable(ctk.CTkFrame):
    """Scrollable table of text rows. Known status words are colour-coded."""

    def __init__(self, master: tk.Misc, headers: list[str]) -> None:
        super().__init__(master, fg_color="transparent")
        self._headers = headers
        self._scroll = ctk.CTkScrollableFrame(self, fg_color="transparent", corner_radius=0)
        self._scroll.pack(fill="both", expand=True)
        self._host = ctk.CTkFrame(self._scroll, fg_color="transparent")
        self._host.pack(fill="both", expand=True)
        self._host.grid_columnconfigure(0, weight=1)

    def set_rows(self, rows: list[tuple], empty_text: str = "Nothing to show yet.") -> None:
        for child in self._host.winfo_children():
            child.destroy()
        columns = len(self._headers)

        header = ctk.CTkFrame(self._host, fg_color="transparent")
        header.grid(row=0, column=0, sticky="ew")
        for col, text in enumerate(self._headers):
            header.grid_columnconfigure(col, weight=1)
            ctk.CTkLabel(header, text=text, font=font(11, "bold"), text_color=COLORS["muted"], anchor="w").grid(
                row=0, column=col, sticky="ew", padx=12, pady=(6, 6)
            )

        if not rows:
            ctk.CTkLabel(self._host, text=empty_text, font=font(13), text_color=COLORS["muted"], anchor="w").grid(
                row=1, column=0, sticky="w", padx=12, pady=12
            )
            return

        for index, row in enumerate(rows, start=1):
            line = ctk.CTkFrame(
                self._host,
                fg_color=COLORS["surface"] if index % 2 else "transparent",
                corner_radius=8,
            )
            line.grid(row=index, column=0, sticky="ew", pady=1)
            for col in range(columns):
                line.grid_columnconfigure(col, weight=1)
            for col, value in enumerate(row[:columns]):
                text = str(value)
                ctk.CTkLabel(
                    line,
                    text=text,
                    font=font(13),
                    text_color=_TEXT_STATUS_COLORS.get(text, COLORS["text"]),
                    anchor="w",
                    justify="left",
                ).grid(row=0, column=col, sticky="ew", padx=12, pady=9)


def page_header(master: tk.Misc, title: str, subtitle: str) -> ctk.CTkFrame:
    frame = ctk.CTkFrame(master, fg_color="transparent")
    ctk.CTkLabel(frame, text=title, font=font(26, "bold"), text_color=COLORS["text"], anchor="w").pack(fill="x")
    ctk.CTkLabel(frame, text=subtitle, font=font(13), text_color=COLORS["muted"], anchor="w").pack(fill="x")
    return frame


def section_title(master: tk.Misc, text: str) -> ctk.CTkLabel:
    return ctk.CTkLabel(master, text=text, font=font(15, "bold"), text_color=COLORS["text"], anchor="w")


def primary_button(master: tk.Misc, text: str, command: Callable[[], None], width: int = 160) -> ctk.CTkButton:
    return ctk.CTkButton(
        master,
        text=text,
        command=command,
        width=width,
        height=38,
        corner_radius=10,
        font=font(13, "bold"),
        fg_color=COLORS["accent"],
        hover_color=COLORS["accent_hover"],
        text_color="#FFFFFF",
    )


def secondary_button(master: tk.Misc, text: str, command: Callable[[], None], width: int = 140) -> ctk.CTkButton:
    return ctk.CTkButton(
        master,
        text=text,
        command=command,
        width=width,
        height=38,
        corner_radius=10,
        font=font(13),
        fg_color=COLORS["surface"],
        hover_color=COLORS["border"],
        border_width=1,
        border_color=COLORS["border"],
        text_color=COLORS["text"],
    )

