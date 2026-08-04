# Changelog

## v3.1.0
- Refreshed visual design: soft card shadows, gradient rails, gradient title
  underline, subtle gradient background, crisp icons, richer avatars.
- Default UI language is now English (still switchable to 5 more languages).
- "Support the project" button and donation links.

### Hardening (bugs, data-loss and security)
- Data safety: portable `.exe` now stores data in `%LOCALAPPDATA%\AppCloner`
  (auto-migrated) so moving/updating the exe no longer loses clones; sending a
  running clone to Trash no longer destroys its profile on a failed move;
  profiles/templates/settings are written atomically with a `.bak` fallback.
- Security: fixed a PowerShell command-injection via clone name in toast
  notifications; restore now blocks zip-slip path traversal in backups; system
  binaries (powershell/taskkill/cipher/schtasks) are invoked by absolute path;
  the access PIN is now enforced on the CLI/shortcut launch path too.
- Isolation: Sandboxie mode uses a separate box per clone; the "other Windows
  account" mode uses the target account's own profile (no environment leak);
  Discord/Squirrel shortcuts resolve to the real app exe; the isolation checker
  no longer counts Temp files as proof of isolation.
- Stability: the clone list is written under a lock (no more corruption from
  background jobs racing the poll); process detection validates the PID's image
  (no killing an unrelated process after PID reuse); disk-size scans run off the
  UI thread; single-instance guard prevents two managers clobbering the store.
- UX: clone cards respond to clicks across the whole card; Delete no longer fires
  while typing in search; permanent Trash deletion asks for confirmation.
- Packaging: version unified to 3.1.0 across pyproject/Inno/winget; CI smoke-tests
  the built exe and publishes SHA256SUMS; dependency versions capped.

## v3.0.0
Big expansion across 24 improvement areas.

- Isolation: Sandboxie-Plus mode, launch under another Windows account, and a
  real per-clone isolation checker.
- UI: third view (icons), groups with headers, multi-select with bulk actions,
  and a much larger clone context menu.
- First run: welcome wizard that detects apps and creates suggested clones.
- Accessibility: UI scale, high contrast, reduce motion, Windows accent color.
- Ease: "Clone with AppCloner" in File Explorer, Trash with restore.
- Automation: launch profiles, scheduled openings (Task Scheduler), on-close
  actions, CLI (`--launch`, `--profile`, `--clone`).
- Windows integration: system tray, native notifications, monitors.
- Reliability: event log, config backup and recovery.
- Security: per-clone PIN, EFS profile encryption, guest (ephemeral) clone.
- Storage: per-clone disk size, clear cache, limit warning.
- Backups: export/restore a clone with its session as `.acbackup`.
- Auto-update: notice when a new GitHub release exists.
- Distribution: Inno Setup installer, winget manifest, code-signing hook.
- Monitoring: RAM and process count per clone, total usage time.
- Windows: open on a specific monitor, remember window position/size.
- Network: proxy and user-agent per clone (browsers).
- Templates: create clones from a base config; save a clone as a template.
- Organization: groups, archive, reorder.
- Quality: pytest tests, GitHub Actions CI, ruff.
- Community: shareable compatibility recipes, issue templates.

## v2.0.0
Professional redesign (light/dark/system theme), ~25 features, "sometimes won't
open" fix, 6 languages, and Microsoft Store app support (Claude).

## v1.0.0
First version: folder/flag cloning, dark UI, packaged .exe.
