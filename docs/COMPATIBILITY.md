# Compatibility table

How apps behave when cloned. Tried another one? Open a "Compatibility" issue and
we'll add it.

Method legend:
- Folder = isolation via `--user-data-dir` / `-profile` / environment redirection
  (reliable, no admin).
- Sandboxie / Account = needs Sandboxie mode or a separate Windows account.

| App | Method | Isolation | Notes |
|-----|--------|-----------|-------|
| Chrome / Edge / Brave / Vivaldi | Folder (`--user-data-dir`) | Reliable | Each folder = a fully separate session |
| Opera / Opera GX | Folder (`--user-data-dir`) | With caveats | Point to `opera.exe`, not `launcher.exe` |
| Firefox | Folder (`-profile -no-remote`) | Reliable | |
| Telegram | Folder (`-workdir`) | Reliable | |
| Discord | Folder (`--multi-instance --user-data-dir`) | Reliable | Point to the versioned `Discord.exe` |
| Signal | Folder (`--user-data-dir`) | Reliable | |
| Slack | Folder (`--user-data-dir`) | With caveats | Store version won't; use the installed one |
| WhatsApp | Folder / Store | Limited | Electron yes; the Store one needs a separate account |
| Microsoft Teams | Folder / MSIX | Limited | Classic yes; the new one (ms-teams) no |
| Claude Desktop (Store) | Folder (`--user-data-dir`) | Reliable | It's Electron; its real WindowsApps .exe is launched |
| Spotify | Sandboxie / Account | Limited | Global single instance |
| Steam | Sandboxie / Account | Limited | Global lock; 1 account active per client |
| Epic Games | Sandboxie / Account | Limited | Single instance, no profile flag |
| Generic Electron app | Folder (`--user-data-dir`) | With caveats | May need its own multi-instance flag |
| Generic native app | Folder (environment) | With caveats | Fails if it uses fixed paths or the registry (HKCU) |

For the "Sandboxie / Account" ones, AppCloner offers those modes in the clone's
edit window (Isolation section).
