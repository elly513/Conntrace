"""Feature pages: connection test, DNS diagnostics, network information, reports and settings."""
from __future__ import annotations

import os
import platform
from tkinter import filedialog
from typing import TYPE_CHECKING

import customtkinter as ctk
import psutil

from modules.connectivity import ConnectivityReport, Status, run_connection_test, run_full_diagnostics
from modules.dns_diagnostics import PREDEFINED_DOMAINS, DnsResult, normalise_domain, resolve_domain, resolve_many
from modules.network_info import InterfaceInfo, format_bytes, get_interfaces
from modules.report_generator import build_report, default_filename, save_report
from ui.components import (
    APP_VERSION,
    COLORS,
    Card,
    MetricTile,
    ResultTable,
    StatusBadge,
    font,
    mono_font,
    page_header,
    primary_button,
    run_async,
    secondary_button,
    section_title,
)

if TYPE_CHECKING:
    from main import ConnTraceApp

TIMEOUT_CHOICES = ("2 seconds", "4 seconds", "6 seconds", "10 seconds")


def _short_list(values: list[str]) -> str:
    if not values:
        return "—"
    extra = len(values) - 1
    return values[0] + (f"  +{extra}" if extra else "")


class ConnectionTestPage(ctk.CTkFrame):
    def __init__(self, master: ctk.CTkFrame, app: ConnTraceApp) -> None:
        super().__init__(master, fg_color="transparent")
        self.app = app
        self._busy = False

        page_header(
            self, "Connection Test", "Measures reachability and latency to public DNS resolvers over TCP port 443."
        ).pack(fill="x", pady=(0, 20))

        toolbar = ctk.CTkFrame(self, fg_color="transparent")
        toolbar.pack(fill="x", pady=(0, 16))
        self._run_btn = primary_button(toolbar, "Run Connection Test", self.run_test, width=200)
        self._run_btn.pack(side="left")

        metrics = ctk.CTkFrame(self, fg_color="transparent")
        metrics.pack(fill="x", pady=(0, 16))
        for column in range(3):
            metrics.grid_columnconfigure(column, weight=1)

        status_card = Card(metrics)
        status_card.grid(row=0, column=0, sticky="nsew", padx=(0, 12))
        ctk.CTkLabel(status_card, text="Overall status", font=font(12), text_color=COLORS["muted"], anchor="w").pack(
            fill="x", padx=18, pady=(16, 4)
        )
        self._badge = StatusBadge(status_card, size=18)
        self._badge.pack(anchor="w", padx=18, pady=(0, 16))

        self._latency = MetricTile(metrics, "Average latency")
        self._latency.grid(row=0, column=1, sticky="nsew", padx=(0, 12))
        self._reachable = MetricTile(metrics, "Reachable destinations")
        self._reachable.grid(row=0, column=2, sticky="nsew")

        table_card = Card(self)
        table_card.pack(fill="both", expand=True)
        section_title(table_card, "Destinations").pack(anchor="w", padx=18, pady=(16, 8))
        self._table = ResultTable(table_card, ["Destination", "Address", "Result", "Latency", "Detail"])
        self._table.pack(fill="both", expand=True, padx=12, pady=(0, 12))

    def on_show(self) -> None:
        if self.app.last_connectivity is not None:
            self._render(self.app.last_connectivity)

    def run_test(self) -> None:
        if self._busy:
            return
        self._busy = True
        self._run_btn.configure(state="disabled", text="Running…")
        self._badge.set(Status.CHECKING)
        timeout = self.app.settings.timeout
        run_async(
            self,
            lambda: run_connection_test(timeout),
            on_done=self._finished,
            on_error=self._failed,
        )

    def _finished(self, report: ConnectivityReport) -> None:
        self._busy = False
        self._run_btn.configure(state="normal", text="Run Connection Test")
        self.app.last_connectivity = report
        self._render(report)
        reachable = sum(1 for probe in report.probes if probe.reachable)
        self.app.add_log("Connection test", f"{reachable} of {len(report.probes)} reachable", report.status.value)

    def _failed(self, exc: Exception) -> None:
        self._busy = False
        self._run_btn.configure(state="normal", text="Run Connection Test")
        self._table.set_rows([], empty_text=f"The test could not complete: {exc}")
        self.app.add_log("Connection test", f"Failed: {exc}", "Fail")

    def _render(self, report: ConnectivityReport) -> None:
        self._badge.set(report.status)
        reachable = [probe for probe in report.probes if probe.reachable]
        average = report.average_latency_ms
        self._latency.set(
            f"{average:.0f} ms" if average is not None else "—",
            "Across reachable destinations",
        )
        self._reachable.set(
            f"{len(reachable)} of {len(report.probes)}",
            f"Checked at {report.checked_at:%H:%M:%S}",
        )
        rows = []
        for probe in report.probes:
            rows.append((
                probe.label,
                f"{probe.host}:{probe.port}",
                "Pass" if probe.reachable else "Fail",
                f"{probe.latency_ms:.1f} ms" if probe.reachable and probe.latency_ms is not None else "—",
                "Reachable" if probe.reachable else (probe.error or "Unreachable"),
            ))
        self._table.set_rows(rows)


class DnsPage(ctk.CTkFrame):
    def __init__(self, master: ctk.CTkFrame, app: ConnTraceApp) -> None:
        super().__init__(master, fg_color="transparent")
        self.app = app
        self._busy = False

        page_header(
            self, "DNS Diagnostics", "Checks whether domain names resolve through the DNS servers this computer uses."
        ).pack(fill="x", pady=(0, 20))

        query = Card(self)
        query.pack(fill="x", pady=(0, 16))
        section_title(query, "Resolve a domain").pack(anchor="w", padx=18, pady=(16, 8))

        row = ctk.CTkFrame(query, fg_color="transparent")
        row.pack(fill="x", padx=18)
        self._entry = ctk.CTkEntry(
            row,
            placeholder_text="example.com",
            width=340,
            height=38,
            corner_radius=10,
            border_color=COLORS["border"],
            fg_color=COLORS["surface"],
            text_color=COLORS["text"],
            font=font(13),
        )
        self._entry.pack(side="left")
        self._entry.bind("<Return>", lambda _event: self.resolve_entry())
        self._resolve_btn = primary_button(row, "Resolve", self.resolve_entry, width=120)
        self._resolve_btn.pack(side="left", padx=(10, 0))
        self._test_all_btn = secondary_button(row, "Test All Predefined", self.test_all, width=170)
        self._test_all_btn.pack(side="left", padx=(10, 0))

        self._error = ctk.CTkLabel(query, text="", font=font(12), text_color=COLORS["error"], anchor="w")
        self._error.pack(fill="x", padx=18, pady=(6, 0))

        chips = ctk.CTkFrame(query, fg_color="transparent")
        chips.pack(fill="x", padx=18, pady=(8, 16))
        ctk.CTkLabel(chips, text="Predefined", font=font(12), text_color=COLORS["muted"]).pack(
            side="left", padx=(0, 10)
        )
        for domain in PREDEFINED_DOMAINS:
            ctk.CTkButton(
                chips,
                text=domain,
                height=28,
                width=20 + 8 * len(domain),
                corner_radius=14,
                font=font(12),
                fg_color=COLORS["surface"],
                hover_color=COLORS["border"],
                border_width=1,
                border_color=COLORS["border"],
                text_color=COLORS["text"],
                command=lambda name=domain: self.resolve(name),
            ).pack(side="left", padx=(0, 6))

        results = Card(self)
        results.pack(fill="both", expand=True)
        section_title(results, "Results").pack(anchor="w", padx=18, pady=(16, 8))
        self._table = ResultTable(results, ["Domain", "Status", "Resolved addresses", "Time", "Detail"])
        self._table.pack(fill="both", expand=True, padx=12, pady=(0, 12))
        self._table.set_rows([], empty_text="Enter a domain or choose a predefined one to start.")

    def resolve_entry(self) -> None:
        try:
            domain = normalise_domain(self._entry.get())
        except ValueError as exc:
            self._error.configure(text=str(exc))
            return
        self._entry.delete(0, "end")
        self._entry.insert(0, domain)
        self.resolve(domain)

    def resolve(self, domain: str) -> None:
        self._error.configure(text="")
        timeout = self.app.settings.timeout
        self._start(lambda: resolve_many([domain], timeout))

    def test_all(self) -> None:
        self._error.configure(text="")
        timeout = self.app.settings.timeout
        self._start(lambda: resolve_many(PREDEFINED_DOMAINS, timeout))

    def _start(self, task) -> None:
        if self._busy:
            return
        self._set_busy(True)
        run_async(self, task, on_done=self._finished, on_error=self._failed)

    def _finished(self, results: list[DnsResult]) -> None:
        self._set_busy(False)
        rows = []
        for result in results:
            rows.append((
                result.domain,
                "Pass" if result.success else "Fail",
                ", ".join(result.addresses[:4]) or "—",
                f"{result.elapsed_ms:.0f} ms",
                "—" if result.success else (result.error or "Unknown error"),
            ))
        self._table.set_rows(rows)
        resolved = sum(1 for result in results if result.success)
        status = "Pass" if resolved == len(results) else "Fail" if resolved == 0 else "Warning"
        label = results[0].domain if len(results) == 1 else "Predefined domains"
        self.app.add_log("DNS lookup", f"{label}: {resolved} of {len(results)} resolved", status)

    def _failed(self, exc: Exception) -> None:
        self._set_busy(False)
        self._error.configure(text=f"Lookup failed: {exc}")

    def _set_busy(self, busy: bool) -> None:
        self._busy = busy
        state = "disabled" if busy else "normal"
        self._resolve_btn.configure(state=state)
        self._test_all_btn.configure(state=state)


class NetworkInfoPage(ctk.CTkFrame):
    def __init__(self, master: ctk.CTkFrame, app: ConnTraceApp) -> None:
        super().__init__(master, fg_color="transparent")
        self.app = app
        self._loaded = False
        self._busy = False

        page_header(
            self, "Network Information", "Interfaces, addresses, link state and traffic counters since start-up."
        ).pack(fill="x", pady=(0, 20))

        toolbar = ctk.CTkFrame(self, fg_color="transparent")
        toolbar.pack(fill="x", pady=(0, 16))
        self._refresh_btn = secondary_button(toolbar, "Refresh", self.refresh, width=120)
        self._refresh_btn.pack(side="left")
        self._totals = ctk.CTkLabel(toolbar, text="", font=font(12), text_color=COLORS["muted"])
        self._totals.pack(side="left", padx=16)

        card = Card(self)
        card.pack(fill="both", expand=True)
        self._table = ResultTable(card, ["Interface", "State", "IPv4", "IPv6", "MAC address", "Sent", "Received"])
        self._table.pack(fill="both", expand=True, padx=12, pady=12)

    def on_show(self) -> None:
        if not self._loaded:
            self.refresh()

    def refresh(self) -> None:
        if self._busy:
            return
        self._busy = True
        self._refresh_btn.configure(state="disabled")
        run_async(self, get_interfaces, on_done=self._render, on_error=self._failed)

    def _render(self, interfaces: list[InterfaceInfo]) -> None:
        self._busy = False
        self._loaded = True
        self._refresh_btn.configure(state="normal")
        rows = [
            (
                iface.name,
                "Up" if iface.is_up else "Down",
                _short_list(iface.ipv4),
                _short_list(iface.ipv6),
                iface.mac or "—",
                format_bytes(iface.bytes_sent),
                format_bytes(iface.bytes_recv),
            )
            for iface in interfaces
        ]
        self._table.set_rows(rows, empty_text="No network interfaces were found.")
        sent = sum(iface.bytes_sent for iface in interfaces)
        received = sum(iface.bytes_recv for iface in interfaces)
        self._totals.configure(text=f"All interfaces: {format_bytes(sent)} sent · {format_bytes(received)} received")

    def _failed(self, exc: Exception) -> None:
        self._busy = False
        self._refresh_btn.configure(state="normal")
        self._table.set_rows([], empty_text=f"Could not read interfaces: {exc}")


class ReportsPage(ctk.CTkFrame):
    def __init__(self, master: ctk.CTkFrame, app: ConnTraceApp) -> None:
        super().__init__(master, fg_color="transparent")
        self.app = app
        self._busy = False
        self._report_text: str | None = None

        page_header(
            self, "Diagnostic Reports", "Run a full diagnostic pass and export the findings as a plain-text report."
        ).pack(fill="x", pady=(0, 20))

        toolbar = ctk.CTkFrame(self, fg_color="transparent")
        toolbar.pack(fill="x", pady=(0, 16))
        self._generate_btn = primary_button(toolbar, "Generate Report", self.generate, width=170)
        self._generate_btn.pack(side="left")
        self._export_btn = secondary_button(toolbar, "Export as TXT", self.export, width=150)
        self._export_btn.pack(side="left", padx=(10, 0))
        self._export_btn.configure(state="disabled")
        self._status = ctk.CTkLabel(toolbar, text="", font=font(12), text_color=COLORS["muted"])
        self._status.pack(side="left", padx=16)

        card = Card(self)
        card.pack(fill="both", expand=True)
        self._preview = ctk.CTkTextbox(
            card,
            font=mono_font(12),
            fg_color=COLORS["surface"],
            text_color=COLORS["text"],
            border_width=0,
            corner_radius=12,
            wrap="none",
        )
        self._preview.pack(fill="both", expand=True, padx=14, pady=14)
        self._set_preview(
            "Choose Generate Report to run the full set of checks. "
            "The report appears here so you can review it before exporting."
        )

    def generate(self) -> None:
        if self._busy:
            return
        self._busy = True
        self._generate_btn.configure(state="disabled", text="Generating…")
        self._status.configure(text="Running diagnostics…", text_color=COLORS["muted"])
        timeout = self.app.settings.timeout
        include_public_ip = self.app.settings.public_ip_enabled
        run_async(
            self,
            lambda: run_full_diagnostics(timeout, include_public_ip),
            on_done=self._generated,
            on_error=self._failed,
        )

    def export(self) -> None:
        if not self._report_text:
            return
        path = filedialog.asksaveasfilename(
            parent=self,
            title="Export diagnostic report",
            initialfile=default_filename(),
            defaultextension=".txt",
            filetypes=[("Text file", "*.txt"), ("All files", "*.*")],
        )
        if not path:
            return
        try:
            save_report(path, self._report_text)
        except OSError as exc:
            self._status.configure(text=f"Export failed: {exc.strerror or exc}", text_color=COLORS["error"])
            return
        self._status.configure(text=f"Saved {os.path.basename(path)}", text_color=COLORS["success"])
        self.app.add_log("Report exported", os.path.basename(path), "Pass")

    def _generated(self, snapshot) -> None:
        self._busy = False
        self._generate_btn.configure(state="normal", text="Generate Report")
        self.app.last_snapshot = snapshot
        self.app.last_connectivity = snapshot.connectivity
        self._report_text = build_report(snapshot)
        self._set_preview(self._report_text)
        self._export_btn.configure(state="normal")
        self._status.configure(
            text=f"Generated at {snapshot.generated_at:%H:%M:%S}", text_color=COLORS["muted"]
        )
        issues = sum(1 for check in snapshot.checks if check.status in ("Warning", "Fail"))
        summary = f"{issues} issue(s) identified" if issues else "No issues identified"
        self.app.add_log("Diagnostic report", summary, snapshot.connectivity.status.value)

    def _failed(self, exc: Exception) -> None:
        self._busy = False
        self._generate_btn.configure(state="normal", text="Generate Report")
        self._status.configure(text=f"Diagnostics failed: {exc}", text_color=COLORS["error"])
        self.app.add_log("Diagnostic report", f"Failed: {exc}", "Fail")

    def _set_preview(self, text: str) -> None:
        self._preview.configure(state="normal")
        self._preview.delete("1.0", "end")
        self._preview.insert("1.0", text)
        self._preview.configure(state="disabled")


class SettingsPage(ctk.CTkFrame):
    def __init__(self, master: ctk.CTkFrame, app: ConnTraceApp) -> None:
        super().__init__(master, fg_color="transparent")
        self.app = app

        page_header(self, "Settings", "Adjust how ConnTrace runs its checks. Settings last for this session only.").pack(
            fill="x", pady=(0, 20)
        )

        checks = Card(self)
        checks.pack(fill="x", pady=(0, 16))
        section_title(checks, "Network checks").pack(anchor="w", padx=18, pady=(16, 12))

        timeout_row = ctk.CTkFrame(checks, fg_color="transparent")
        timeout_row.pack(fill="x", padx=18)
        text_block = ctk.CTkFrame(timeout_row, fg_color="transparent")
        text_block.pack(side="left")
        ctk.CTkLabel(text_block, text="Request timeout", font=font(13), text_color=COLORS["text"], anchor="w").pack(
            anchor="w"
        )
        ctk.CTkLabel(
            text_block,
            text="How long each connection or lookup may run before it is reported as failed.",
            font=font(12),
            text_color=COLORS["muted"],
            anchor="w",
        ).pack(anchor="w")
        self._timeout_menu = ctk.CTkOptionMenu(
            timeout_row,
            values=list(TIMEOUT_CHOICES),
            command=self._set_timeout,
            width=160,
            fg_color=COLORS["surface"],
            button_color=COLORS["border"],
            button_hover_color=COLORS["accent"],
            dropdown_fg_color=COLORS["card"],
            text_color=COLORS["text"],
        )
        self._timeout_menu.set(f"{app.settings.timeout:g} seconds")
        self._timeout_menu.pack(side="right")

        ctk.CTkFrame(checks, height=1, fg_color=COLORS["border"]).pack(fill="x", padx=18, pady=16)

        self._public_switch = ctk.CTkSwitch(
            checks,
            text="Look up public IP address",
            font=font(13),
            text_color=COLORS["text"],
            progress_color=COLORS["accent"],
            command=self._toggle_public_ip,
        )
        if app.settings.public_ip_enabled:
            self._public_switch.select()
        self._public_switch.pack(anchor="w", padx=18)
        ctk.CTkLabel(
            checks,
            text=(
                "When on, ConnTrace asks api.ipify.org for your public IP address. "
                "No other personal data is sent. Turn this off to keep every check local."
            ),
            font=font(12),
            text_color=COLORS["muted"],
            wraplength=760,
            justify="left",
            anchor="w",
        ).pack(anchor="w", padx=18, pady=(6, 18))

        privacy = Card(self)
        privacy.pack(fill="x", pady=(0, 16))
        section_title(privacy, "Privacy").pack(anchor="w", padx=18, pady=(16, 8))
        ctk.CTkLabel(
            privacy,
            text=(
                "ConnTrace runs read-only diagnostics and never scans other devices. "
                "Results are kept in memory and written to disk only when you export a report."
            ),
            font=font(13),
            text_color=COLORS["muted"],
            wraplength=760,
            justify="left",
            anchor="w",
        ).pack(anchor="w", padx=18, pady=(0, 18))

        session = Card(self)
        session.pack(fill="x", pady=(0, 16))
        section_title(session, "Session").pack(anchor="w", padx=18, pady=(16, 8))
        session_row = ctk.CTkFrame(session, fg_color="transparent")
        session_row.pack(fill="x", padx=18, pady=(0, 18))
        secondary_button(session_row, "Clear activity log", self._clear_session, width=180).pack(side="left")
        self._session_status = ctk.CTkLabel(session_row, text="", font=font(12), text_color=COLORS["muted"])
        self._session_status.pack(side="left", padx=16)

        about = Card(self)
        about.pack(fill="x")
        section_title(about, "About").pack(anchor="w", padx=18, pady=(16, 8))
        ctk.CTkLabel(
            about,
            text=(
                f"ConnTrace {APP_VERSION}  ·  Python {platform.python_version()}  ·  "
                f"psutil {psutil.__version__}"
            ),
            font=font(12),
            text_color=COLORS["muted"],
            anchor="w",
        ).pack(anchor="w", padx=18, pady=(0, 18))

    def _set_timeout(self, choice: str) -> None:
        self.app.settings.timeout = float(choice.split()[0])

    def _toggle_public_ip(self) -> None:
        self.app.settings.public_ip_enabled = bool(self._public_switch.get())

    def _clear_session(self) -> None:
        self.app.log_entries.clear()
        self.app.last_snapshot = None
        self.app.last_connectivity = None
        self._session_status.configure(text="Activity log cleared.")

