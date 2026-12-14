# ConnTrace – Network Diagnostic & Troubleshooting Tool

ConnTrace is a desktop application for understanding, monitoring and troubleshooting network connectivity. It reports the state of your connection, measures latency to public resolvers, tests DNS resolution, runs a set of rule-based diagnostic checks and exports the findings as a plain-text report.

It is aimed at IT support staff, students and everyday users who want a clear answer to "why is my connection not working?"

## Key features

- **Dashboard**: connection status, local and public IP, current latency, active interface and recent activity.
- **Connection test**: TCP reachability and latency to three public DNS resolvers, run in parallel.
- **DNS diagnostics**: resolve any domain, or test a predefined set, with clear error messages.
- **Network information**: every interface with IPv4/IPv6 addresses, MAC address, link state and traffic counters.
- **Diagnostic checks**: interface availability, default gateway reachability, internet connectivity, DNS resolution, DNS configuration and latency. Each check reports a status, a result and a suggested action.
- **Reports**: a full diagnostic run exported as a TXT file containing configuration, test results, identified problems and recommended solutions.
- **Responsive interface**: all network work runs on background threads with configurable timeouts.

## Technologies used

- Python 3.10+
- [CustomTkinter](https://github.com/TomSchimansky/CustomTkinter) for the interface
- [psutil](https://github.com/giampaolo/psutil) for interface and traffic information
- `socket` for TCP probes and DNS resolution
- `subprocess` for `ping` and the operating system's network commands
- `threading` to keep the interface responsive

## Project structure

```
ConnTrace/
├── main.py                     Entry point and window shell
├── requirements.txt
├── README.md
├── assets/
│   └── icons/                  Place ConnTrace.ico here to set the window icon
├── modules/                    Diagnostic logic (no GUI code)
│   ├── network_info.py         Interfaces, addresses, gateway, DNS servers, public IP
│   ├── connectivity.py         TCP probes, ping, diagnostic checks, full snapshot
│   ├── dns_diagnostics.py      Timed forward DNS resolution
│   └── report_generator.py     TXT report builder and writer
└── ui/                         Interface
    ├── components.py           Theme, shared widgets, background task helper
    ├── sidebar.py              Navigation
    ├── dashboard.py            Dashboard page
    └── pages.py                Connection test, DNS, network info, reports, settings
```

## Installation

Requirements: Windows 10 or Windows 11 (primary target), Python 3.10 or newer.

```bash
cd ConnTrace
python -m venv .venv
.venv\Scripts\activate
pip install -r requirements.txt
```

## Running the application

```bash
python main.py
```

## Privacy

- All checks are read-only. ConnTrace does not scan networks or devices.
- The only external request is the optional public IP lookup to `https://api.ipify.org`. It can be turned off in **Settings**, after which every check stays local.
- Results are held in memory for the current session. Nothing is written to disk unless you export a report.

## Example diagnostic output

The report below is illustrative; your values will differ.

```
ConnTrace DIAGNOSTIC REPORT
========================================================================
Generated : 2026-12-14 09:41:07
Host      : DESKTOP-7K2QF1

Network configuration
---------------------
Local IPv4 address : 192.168.1.42
Public IP address  : 203.0.113.18
Default gateway    : 192.168.1.1
DNS servers        : 192.168.1.1
Active interface   : Wi-Fi

Connectivity test
-----------------
Status          : Connected
Average latency : 24.6 ms
  Cloudflare DNS   1.1.1.1:443  OK, 18.2 ms
  Google DNS       8.8.8.8:443  OK, 26.9 ms
  Quad9 DNS        9.9.9.9:443  OK, 28.6 ms

Diagnostic checks
-----------------
  [Pass] Network interface: Wi-Fi is up with address 192.168.1.42
  [Warning] DNS configuration: ...
  [Pass] DNS resolution: 6 of 6 test domains resolved
```

## Known limitations

- Gateway reachability uses ICMP ping. Routers that block ICMP are reported as a warning, not a failure.
- Default gateway and DNS server discovery on Windows parse `ipconfig` output. Non-English Windows installations may use different labels, in which case those fields show "Not found".
- Connectivity probes use TCP port 443. Networks that block outbound HTTPS to public resolvers will show as limited or disconnected even if general browsing works.
- The public IP lookup depends on the external service being available.
- Traffic counters are totals since the system started, not per-session rates.
- Screenshots are not included yet. Add them to `assets/screenshots/` and link them here.

## Future improvements

- Live traffic graphs and latency history.
- Traceroute and route inspection.
- Wi-Fi signal strength and SSID details.
- Scheduled diagnostics with optional, opt-in report archiving.
- Packaging as a single Windows executable.
- Localised output for Windows command parsing.

