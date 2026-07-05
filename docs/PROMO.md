# Promotion kit (copy-paste)

Ready-to-post text to give AppCloner visibility. **Post from your own accounts**
and follow each community's self-promotion rules. Keep it honest:

- It's **free** and **source-available** (the code is public), but **not** OSI
  "open source" — the license forbids reselling it. So don't call it "open
  source" or submit it to strict open-source-only lists; say "free / source
  available" instead.
- The binary is **unsigned**, so Windows SmartScreen shows a prompt on first run
  ("More info" → "Run anyway"). Mention it — it builds trust.

Links:
- Repo: https://github.com/EazyHood/AppCloner
- Download: https://github.com/EazyHood/AppCloner/releases/latest
- Site: https://eazyhood.github.io/AppCloner/

## How to post without getting flagged
Self-promo blasts from a fresh account get auto-removed or shadowbanned, which
hurts the project. Do this instead:
1. Use an account with some history. Comment/participate a bit first.
2. One post per community, spaced over days — not the same day everywhere.
3. Read each subreddit's rules; some require a "[self-promo]" flair or only
   allow links in a weekly thread.
4. Reply to comments — engagement is what actually drives stars.

---

## Reddit
Good fits: r/Windows, r/software, r/windowsapps, r/coolgithubprojects,
r/SideProject. (Skip r/opensource — it requires an OSI license.)

Title: AppCloner — run the same Windows app with multiple accounts at once (free)

Body:
I built AppCloner, a small Windows tool to clone apps so each clone has its own
isolated login — e.g. two WhatsApps, three Chromes, two Discords at the same
time. It uses each app's own profile flag for browsers/Electron, environment
redirection for native apps, and optional Sandboxie / separate-Windows-account
modes for the tricky ones (Steam, Epic, Spotify).

It's free and portable (a single .exe), light/dark themes, 6 languages. The code
is public on GitHub. Heads-up: the exe is unsigned, so SmartScreen will ask you
to confirm on first run. Feedback and app-compatibility reports welcome.
Repo: https://github.com/EazyHood/AppCloner

## Hacker News (Show HN)
Show HN: AppCloner – run the same Windows app with multiple accounts
https://github.com/EazyHood/AppCloner

(First comment) I wanted separate logins for the same app without juggling
browser profiles. AppCloner launches each clone with its own data space
(--user-data-dir / profile for Chromium & Electron, env redirection for native
apps) and offers Sandboxie / separate-account modes when folder isolation isn't
enough. Free, single portable exe; code is public, though the license is
"free but no resale" rather than OSI open source.

## X / Twitter
AppCloner 🪟 — run the same Windows app with multiple accounts at once.
Two WhatsApps, three Chromes, two Discords, each with its own login. Free.
👉 https://github.com/EazyHood/AppCloner #Windows #WindowsApps

## dev.to / blog
Title: Running the same Windows app with multiple accounts — how AppCloner does it
Angle: explain profile isolation (--user-data-dir), environment redirection, the
Store/registry/single-instance limits, and how Sandboxie / a second Windows
account solve the hard cases. Link the repo.

## Software directories (accept free / source-available Windows tools)
These are great for a Windows utility and don't require an OSI license:
- **AlternativeTo** (alternativeto.net) — submit as an alternative to Sandboxie,
  Shadow, multi-instance managers, "dual space" tools. Category: System &
  utilities. Platform: Windows. License: Free.
- **Softpedia** (softpedia.com) — "Submit software"; they test and host it.
- **MajorGeeks / Softonic / FileHorse** — freeware directories; submit via their
  "submit software" forms.

## Product Hunt
Tagline: Run the same Windows app with multiple accounts, at once.
Description: AppCloner clones Windows apps so each clone keeps its own login,
fully isolated. Browsers, Electron and Store apps supported; Sandboxie / second
Windows account for the hard ones. Free, portable, 6 languages.
