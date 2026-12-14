"""Dashboard: connection status, key addresses, quick diagnostics and recent activity."""
from __future__ import annotations

from typing import TYPE_CHECKING

import customtkinter as ctk

from modules.connectivity import ConnectivityReport, Status, run_connection_test, run_full_diagnostics
from modules.network_info import NetworkConfig, get_network_config
from ui.components import (
    COLORS,
    Card,
    MetricTile,
    ResultTable,
    StatusBadge,
    font,
    page_header,
    primary_button,
    run_async,
    secondary_button,
    section_title,
)

if TYPE_CHECKING:
    from main import ConnTraceApp


class DashboardPage(ctk.CTkFrame):
    def __init__(self, master: ctk.CTkFrame, app: ConnTraceApp) -> None:
        super().__init__(master, fg_color="transparent")
        self.app = app
        self._loaded = False
        self._busy = False

        page_header(self, "Dashboard", "Live overview of your connection, addresses and recent activity.").pack(
            fill="x", pady=(0, 20)
        )

        hero = Card(self)
        hero.pack(fill="x", pady=(0, 16))
        hero.grid_columnconfigure(0, weight=1)

        left = ctk.CTkFrame(hero, fg_color="transparent")
        left.grid(row=0, column=0, sticky="w", padx=22, pady=20)
        ctk.CTkLabel(left, text="Internet connection", font=font(12), text_color=COLORS["muted"], anchor="w").pack(
            anchor="w"
        )
        self._badge = StatusBadge(left, size=20)
        self._badge.pack(anchor="w", pady=(6, 4))
        self._checked = ctk.CTkLabel(
            left, text="Not checked yet", font=font(12), text_color=COLORS["muted"], anchor="w"
        )
        self._checked.pack(anchor="w")

        right = ctk.CTkFrame(hero, fg_color="transparent")
        right.grid(row=0, column=1, sticky="e", padx=22, pady=20)
        self._refresh_btn = secondary_button(right, "Refresh", self.refresh, width=120)
        self._refresh_btn.pack(side="left")
        self._quick_btn = primary_button(right, "Run Quick Diagnostics", self.quick_diagnostics, width=200)
        self._quick_btn.pack(side="left", padx=(10, 0))

        tiles = ctk.CTkFrame(self, fg_color="transparent")
        tiles.pack(fill="x", pady=(0, 16))
        for column in range(4):
            tiles.grid_columnconfigure(column, weight=1)
        self._local_ip = MetricTile(tiles, "Local IPv4 address")
        self._public_ip = MetricTile(tiles, "Public IP address")
        self._latency = MetricTile(tiles, "Current latency")
        self._interface = MetricTile(tiles, "Active interface")
        for column, tile in enumerate((self._local_ip, self._public_ip, self._latency, self._interface)):
            tile.grid(row=0, column=column, sticky="nsew", padx=(0 if column == 0 else 12, 0))

        activity = Card(self)
        activity.pack(fill="both", expand=True)
        section_title(activity, "Recent activity").pack(anchor="w", padx=18, pady=(16, 8))
        self._history = ResultTable(activity, ["Time", "Action", "Summary", "Status"])
        self._history.pack(fill="both", expand=True, padx=12, pady=(0, 12))
        self._render_history()

    def on_show(self) -> None:
        if not self._loaded:
            self.refresh()
        self._render_history()

    def refresh(self) -> None:
        if self._busy:
            return
        self._set_busy(True)
        self._badge.set(Status.CHECKING)
        timeout = self.app.settings.timeout
        include_public_ip = self.app.settings.public_ip_enabled

        def task() -> tuple[NetworkConfig, ConnectivityReport]:
            config = get_network_config(timeout, include_public_ip)
            return config, run_connection_test(timeout)

        run_async(self, task, on_done=self._refreshed, on_error=self._failed)

    def quick_diagnostics(self) -> None:
        if self._busy:
            return
        self._set_busy(True)
        self._badge.set(Status.CHECKING)
        timeout = self.app.settings.timeout
        include_public_ip = self.app.settings.public_ip_enabled
        run_async(
            self,
            lambda: run_full_diagnostics(timeout, include_public_ip),
            on_done=self._quick_done,
            on_error=self._failed,
        )

    def _refreshed(self, payload: tuple[NetworkConfig, ConnectivityReport]) -> None:
        config, connectivity = payload
        self._set_busy(False)
        self._loaded = True
        self.app.last_connectivity = connectivity
        self._show(config, connectivity)

    def _quick_done(self, snapshot) -> None:
        self._set_busy(False)
        self._loaded = True
        self.app.last_snapshot = snapshot
        self.app.last_connectivity = snapshot.connectivity
        self._show(snapshot.config, snapshot.connectivity)
        issues = sum(1 for check in snapshot.checks if check.status in ("Warning", "Fail"))
        summary = f"{issues} issue(s) found" if issues else "No issues found"
        self.app.add_log("Quick diagnostics", summary, snapshot.connectivity.status.value)
        self._render_history()

    def _failed(self, exc: Exception) -> None:
        self._set_busy(False)
        self._checked.configure(text=f"Check failed: {exc}", text_color=COLORS["error"])
        self.app.add_log("Dashboard check", str(exc), "Fail")
        self._render_history()

    def _show(self, config: NetworkConfig, connectivity: ConnectivityReport) -> None:
        self._badge.set(connectivity.status)
        self._checked.configure(
            text=f"Last checked {connectivity.checked_at:%H:%M:%S}", text_color=COLORS["muted"]
        )

        self._local_ip.set(config.local_ipv4 or "Not assigned", "Primary outbound address")
        if config.public_ip:
            self._public_ip.set(config.public_ip, "Via api.ipify.org")
        elif not self.app.settings.public_ip_enabled:
            self._public_ip.set("Disabled", "Enable public IP lookup in Settings")
        else:
            self._public_ip.set("Unavailable", config.public_ip_note)

        average = connectivity.average_latency_ms
        reachable = sum(1 for probe in connectivity.probes if probe.reachable)
        self._latency.set(
            f"{average:.0f} ms" if average is not None else "—",
            f"{reachable} of {len(connectivity.probes)} destinations reachable",
        )

        iface = next((item for item in config.interfaces if item.name == config.active_interface), None)
        state = "Up" if iface and iface.is_up else "Down"
        self._interface.set(
            config.active_interface or "None",
            f"{state} · gateway {config.gateway or 'not found'}",
        )

    def _render_history(self) -> None:
        rows = [
            (entry.time.strftime("%H:%M:%S"), entry.action, entry.summary, entry.status)
            for entry in self.app.log_entries[:6]
        ]
        self._history.set_rows(rows, empty_text="No activity yet. Run a quick diagnostic to get started.")

    def _set_busy(self, busy: bool) -> None:
        self._busy = busy
        state = "disabled" if busy else "normal"
        self._refresh_btn.configure(state=state)
        self._quick_btn.configure(state=state)

