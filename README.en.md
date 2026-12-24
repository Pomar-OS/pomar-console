[🇧🇷 Português](README.md) · 🇺🇸 English

# Pomar Console

Live system messages with token search, Errors and Faults, crash reports and log files.

Part of **[Pomar OS](https://github.com/Pomar-OS/pomar-os)**, which brings the Mac way of working to any computer running Ubuntu 24.04, especially old Macs. Development happens in `pomar-os`; this repository is a copy synced on every release, for anyone who wants to study or reuse just this program. The interface is in Brazilian Portuguese (in Pomar OS this app is called **Console**).

![Console](https://raw.githubusercontent.com/Pomar-OS/pomar-os/main/docs/imagens/console.webp)

## What it does

- Start and Pause the journal stream; Now jumps to the newest message; Clear (⌘K)
- Yellow dots for errors and red for faults; the Errors and Faults button shows only those
- Mac-style token search: process:, message:, subsystem:, pid:, type: (also in Portuguese); a "-" excludes
- Details pane (⌘I) with time, process, PID, systemd unit, user and command
- Crash Reports (systemd-coredump), Diagnostic Reports (apport), System Journal, System and User Logs
- Copy (⌘C) and Save the selection or everything as text (⌘S, ⇧⌘S)
- Lightweight: keeps up to 20 thousand messages and redraws at most 4 times a second

## Shortcuts

| Shortcut | What it does |
|---|---|
| ⌥⌘R | start/pause |
| ⌘K | clear |
| ⌘I | details |
| ⇧⌘E | errors and faults only |
| ⌘F | search |
| ⌘S / ⇧⌘S | save all / the selection |

## Use

The easiest way is to install the whole of Pomar OS: see the [install guide](https://github.com/Pomar-OS/pomar-os/blob/main/docs/INSTALL.en.md).

To study or run just this program on Ubuntu 24.04 with KDE Plasma 5, the code is in `src/` (with `src/comum/`, the library shared by the apps). Dependencies for each app are listed in step `75-macos.sh` of pomar-os.

The names shown on screen come from the brand package (`src/comum/marca.py`).

## Tests

The `teste_*.py` files run headless (`QT_QPA_PLATFORM=offscreen`) with fake data and services.

## License and authors

GPL-3.0. Created by **Alan Grossi** and **Claude** (Anthropic), 2026.

