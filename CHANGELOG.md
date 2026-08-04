# Changelog

## v4.0.0 — the launch engine, rebuilt

This release is about the three things people actually complained about: clones
that **died**, clones that **lost capabilities** the original app had, and clones
that **didn't even show the app's icon**. All three had concrete root causes.

### Clones no longer die on launch
- **The real executable is now launched.** The strategy was picked by looking at
  one executable and then a *different* one was launched. Two disguises caused it:
  Squirrel's `Update.exe` (what Discord and GitHub Desktop shortcuts point at) and
  the Squirrel **stub** — a ~350 KB `App.exe` in the install root that only
  relaunches the real versioned binary and exits. Launching either one meant the
  clone "died" a second after opening, or worse, opened with no isolation at all
  while the UI claimed it was reliable. All target resolution now lives in one
  place (`core/target.py`) and every path — flags, environment, icon, tracking —
  derives from the same resolved exe.
- **Microsoft Store (MSIX) apps are activated properly.** Their `.exe` lives in a
  permission-protected folder and starting it directly can fail or strip the app's
  package identity. AppCloner now reads the package manifest, computes its AUMID
  and activates it through `IApplicationActivationManager`, which also returns the
  PID so the clone can still be tracked and closed.
- **Startup is actually watched.** The code promised to detect a process that died
  instantly and never did it. Now a clone's first seconds are monitored off the UI
  thread and the outcome is explained: alive, *handed off* to an already-open
  window (exit 0 — previously reported as success while nothing opened), or dead
  with its exit code translated (missing DLL, needs administrator, access denied…).
- Stale paths are repaired by version number rather than folder date, so an update
  that touches the old folder last no longer picks the wrong version.
- `--user-data-dir="D:\my folder"` kept its quotes and reached the app literally,
  pointing it at a path that does not exist. Quoted values are now unwrapped.
- A target that is not an app at all (`powershell.exe`, `cmd.exe`, `Update.exe`,
  `java.exe`…) is now called out instead of silently producing a clone that never
  opens a window.

### Clones keep the original app's capabilities
- **An app installed inside `%LOCALAPPDATA%` or `%APPDATA%` no longer loses its own
  files.** Redirecting those variables to an empty folder hid the app's own
  installation from itself — the exact cause of "the clone opens but half of it is
  missing". Its install folder is now re-attached with a directory junction (no
  administrator rights needed), so the app finds everything while its session data
  still goes to the clone.
- **WebView2 gets its own data folder.** Many modern desktop apps embed a web panel
  and keep the session there, so every clone was sharing one login. New clones
  isolate it; existing clones keep their current behaviour and can opt in from the
  clone panel — switching it on moves the data folder and would sign you out.
- More Electron/Chromium runtimes are detected (`icudtl.dat`, `resources.pak`,
  `v8_context_snapshot.bin`…), so fewer apps fall back to environment redirection,
  which does not isolate a Chromium at all.
- A profile flag you typed by hand is no longer duplicated and silently ignored.
- `AppData\Local\Temp` is created, as it exists in every real Windows profile.
- Your own environment variables are still applied last, but if one overrides the
  isolation you get told, and `Diagnostics` now shows them instead of hiding them.

### Clones look like the app they clone
- **Icon extraction worked on no machine at all.** `PrivateExtractIconsW` was
  requested from `shell32.dll`, which does not export it — it lives in
  `user32.dll`. Every extraction raised `AttributeError`, was swallowed, and fell
  back to a blurry 32 px path or to a letter avatar. Icons now come out at 256 px.
- **Store apps get their real icon.** It is not embedded in the `.exe` at all; it
  is declared in `AppxManifest.xml`, and the best variant (up to 256 px) is now
  read from the package.
- **Desktop shortcuts show the app, not Python.** `IconLocation` resolved to the
  launcher (`pythonw.exe` / `AppCloner.exe`) for every clone, because the cached
  icon is a PNG and Windows only draws `.ico` there. A true multi-resolution `.ico`
  (16→256) is now generated per clone, with a small dot in the clone's colour so
  two clones of the same app are distinguishable at a glance.
- Each clone gets its **own AppUserModelID**, so they no longer collapse into a
  single taskbar button with one icon.
- The icon cache is keyed by path *plus* size and date, so it refreshes when the
  app updates; imported configs and restored backups no longer keep a dead icon
  path from another machine.

### Data safety
- **A live clone's session is no longer wiped.** If the tracked process ended but
  the app was still running, an ephemeral clone (or `on close: wipe session`)
  destroyed a session in use. Now any surviving process of that app cancels the
  wipe. In "another Windows account" mode, where other users' processes cannot be
  inspected, nothing is ever wiped.
- Restoring from Trash no longer loses the session: the existing profile is set
  aside and only discarded once the restore succeeded, and a failed move keeps the
  Trash copy instead of deleting both.
- Junctions are removed before measuring, packaging, moving or deleting a profile,
  so a clone's size, its backup `.zip` and its Trash copy never swallow the app's
  whole installation. (`os.path.islink()` returns **False** for junctions.)
- `Clear cache` refuses to run while the clone is open, no longer deletes
  `Service Worker` / `CacheStorage` (which hold app state, not cache), and now
  reaches every Chromium profile instead of only `Default`.
- Deleting a clone waits for its process to really exit and removes its scheduled
  task, which otherwise threw an error every day at its hour.
- The event log is written under a lock, trimmed atomically and only when it grows,
  instead of rewriting the whole file on every single event.

### Honesty and diagnosis
- **"Revisar y reparar"** (clone menu): fixes the path, re-extracts the icon,
  regenerates shortcuts and reports the isolation method and what it found.
- The isolation checker no longer declares victory because eight files exist. For
  apps with a profile flag it looks for the app's actual session data; it separates
  "not isolated" from "no data yet"; and it says plainly when folder-based checking
  cannot confirm anything.
- `--help` and `--version` now print help instead of opening the manager window.
- New tests cover the blind spot that let all of this through: the suite checked
  that the real executable was *found*, never that it was the one *launched*.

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
