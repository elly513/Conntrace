"""ConnTrace: network diagnostic and troubleshooting tool. Entry point."""
from __future__ import annotations

import os
import tkinter as tk
from dataclasses import dataclass
from datetime import datetime

import customtkinter as ctk

from ui.components import COLORS
from ui.dashboard import DashboardPage
from ui.pages import ConnectionTestPage, DnsPage, NetworkInfoPage, ReportsPage, SettingsPage
from ui.sidebar import Sidebar

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
ICON_PATH = os.path.join(BASE_DIR, "assets", "icons", "ConnTrace.ico")

PAGES = {
    "Dashboard": DashboardPage,
    "Connection Test": ConnectionTestPage,
    "DNS Diagnostics": DnsPage,
    "Network Information": NetworkInfoPage,
    "Diagnostic Reports": ReportsPage,
    "Settings": SettingsPage,
}


@dataclass
class AppSettings:
    timeout: float = 4.0
    public_ip_enabled: bool = True


@dataclass
class LogEntry:
    time: datetime
    action: str
    summary: str
    status: str


class ConnTraceApp(ctk.CTk):
    def __init__(self) -> None:
        super().__init__()
        ctk.set_appearance_mode("dark")
        ctk.set_default_color_theme("blue")

        self.title("ConnTrace – Network Diagnostics")
        self.geometry("1200x780")
        self.minsize(1040, 680)
        self.configure(fg_color=COLORS["bg"])
        self._apply_icon()

        self.settings = AppSettings()
        self.log_entries: list[LogEntry] = []
        self.last_snapshot = None
        self.last_connectivity = None

        self.grid_columnconfigure(1, weight=1)
        self.grid_rowconfigure(0, weight=1)

        self.sidebar = Sidebar(self, list(PAGES), on_select=self.show_page)
        self.sidebar.grid(row=0, column=0, sticky="ns")

        self.container = ctk.CTkFrame(self, fg_color="transparent")
        self.container.grid(row=0, column=1, sticky="nsew", padx=28, pady=24)
        self.container.grid_rowconfigure(0, weight=1)
        self.container.grid_columnconfigure(0, weight=1)

        self.pages: dict[str, ctk.CTkFrame] = {}
        for name, page_class in PAGES.items():
            page = page_class(self.container, self)
            page.grid(row=0, column=0, sticky="nsew")
            self.pages[name] = page

        self.show_page("Dashboard")

    def _apply_icon(self) -> None:
        if os.path.exists(ICON_PATH):
            try:
                self.iconbitmap(ICON_PATH)
            except tk.TclError:
                pass

    def show_page(self, name: str) -> None:
        page = self.pages[name]
        page.tkraise()
        self.sidebar.set_active(name)
        on_show = getattr(page, "on_show", None)
        if on_show is not None:
            on_show()

    def add_log(self, action: str, summary: str, status: str) -> None:
        self.log_entries.insert(0, LogEntry(datetime.now(), action, summary, status))
        del self.log_entries[50:]


def main() -> None:
    app = ConnTraceApp()
    app.mainloop()


if __name__ == "__main__":
    main()

