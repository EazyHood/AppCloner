<div align="center">

[![AppCloner](docs/banner.png)](https://github.com/EazyHood/AppCloner)

**Clone Windows apps with independent sessions.**
Run the same app several times, each clone signed in to a different account
(three Chromes, two Discords, two Telegrams…). WhatsApp works too — the classic
Electron build; the Microsoft Store build needs a separate Windows account.

[![Download](https://img.shields.io/github/v/release/EazyHood/AppCloner?label=Download&style=for-the-badge)](https://github.com/EazyHood/AppCloner/releases/latest)
[![Downloads](https://img.shields.io/github/downloads/EazyHood/AppCloner/total?style=for-the-badge&label=Downloads)](https://github.com/EazyHood/AppCloner/releases)
[![Ko-fi](https://img.shields.io/badge/Ko--fi-Donate-ff5e5b?style=for-the-badge&logo=kofi&logoColor=white)](https://ko-fi.com/eazyhood)
[![Sponsor](https://img.shields.io/badge/%E2%9D%A4%20Sponsor-EazyHood-db61a2?style=for-the-badge&logo=githubsponsors)](https://github.com/sponsors/EazyHood)
[![License](https://img.shields.io/badge/License-Free%20use%2C%20no%20resale-2b5fd0?style=for-the-badge)](LICENSE)

Professional UI with light / dark / system themes, soft shadows, and 6 languages
(English, Español, 中文, Português, Français, Deutsch). **Default language: English.**

![AppCloner demo](docs/demo.gif)

</div>

## Screenshots

| Light | Dark | Icons view |
|:-:|:-:|:-:|
| ![Light](docs/screenshot.png) | ![Dark](docs/screenshot-dark.png) | ![Icons](docs/screenshot-icons.png) |

## Install

- **Portable:** download `AppCloner.exe` from the [latest release](https://github.com/EazyHood/AppCloner/releases/latest).
  No Python or install needed — just double-click.
- **Installer:** an `AppCloner-Setup.exe` (creates shortcuts) is coming soon.
- **winget** (once published): `winget install EazyHood.AppCloner`.

**Requirements:** Windows 10/11 (64-bit). Portable `.exe` is ~33 MB.

**Before you run it:**
- The binary is **unsigned**, so Windows SmartScreen may warn on first run
  ("More info" → "Run anyway").
- Because it's a single-file PyInstaller build, some antivirus engines flag it as
  a **false positive**. The source is fully here — build it yourself if you prefer
  (see *From source / build*), and check the release with
  [VirusTotal](https://www.virustotal.com/) if in doubt.
- Verify your download against the `SHA256SUMS.txt` published with each release.

## Features

**Basics**
- Create, edit, duplicate, archive and delete clones (with a Trash / restore).
- Add "from installed apps" (including Microsoft Store apps).
- Create several clones at once; templates for repeated setups.
- Grid / list / icon views; search, sort, tags, groups, favorites.
- Shortcuts on the desktop, Start menu and startup; "Clone with AppCloner" in the
  File Explorer right-click menu.

**Isolation**
- By folder (`--user-data-dir` / profile) for browsers and Electron apps.
- By environment redirection for native apps.
- Sandboxie-Plus mode (a separate box per clone) and "another Windows account"
  for hard apps (Steam, Epic, Spotify, apps that store the session in the registry).
- A checker that flags whether a clone *looks* isolated (it inspects the clone's
  own data folder — a hint, not a guarantee).

**Power**
- Proxy and user-agent per clone (browsers).
- Access PIN to lock clones (asked in the manager), profile encryption (EFS),
  guest (ephemeral) clone.
- Launch profiles (open a group of clones with one click), scheduled openings.
- Open on a specific monitor and remember window position/size.
- Backup a clone (with its session) and restore it.
- Stats: RAM, process count and total usage time per clone.
- System tray, native notifications, update notice.
- Export/import the whole configuration.
- 6 languages and accessibility (UI scale, high contrast, reduce motion).
- Shortcuts: Ctrl+N new, Ctrl+F search, F5 refresh, Ctrl+Q close all,
  Ctrl+, preferences, Del delete selection.

See the [per-app compatibility table](docs/COMPATIBILITY.md).

## How isolation works

The original app is never copied or modified: each clone launches with its own
data space. It's a convenience for separating accounts, not a security boundary.
Some apps (session in the registry, non-Electron Store apps, global single
instance) need Sandboxie mode or a separate Windows account; AppCloner tells you.

Mind each app's terms of use.

## From source / build

`pip install -r requirements.txt` and `python -m appcloner`. For the .exe:
`pip install pyinstaller` and run `build.bat` (output in `dist\AppCloner.exe`).
Tests: `pytest -q`. Lint: `ruff check appcloner tests`.

## Contributing

Compatibility reports, app recipes and translations are welcome — see
[CONTRIBUTING.md](CONTRIBUTING.md).

## Support

AppCloner is free to use. If it helps you, consider a star on GitHub or a
donation via **[Ko-fi](https://ko-fi.com/eazyhood)** (or
[GitHub Sponsors](https://github.com/sponsors/EazyHood)). There are no paywalls
or locked features — everything above is free.

## Star history

If you find AppCloner useful, a ⭐ helps others discover it.

[![Star History Chart](https://api.star-history.com/svg?repos=EazyHood/AppCloner&type=Date)](https://star-history.com/#EazyHood/AppCloner&Date)

## License & ownership

Copyright © 2026 **EazyHood** — sole author and owner. All rights reserved.
You may use and share this software for free, but you may **not sell it**. See
[LICENSE](LICENSE).
