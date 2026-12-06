# Yanky

A simple downloader for YouTube, X, Instagram and the other sites
[yt-dlp](https://github.com/yt-dlp/yt-dlp) supports. Paste a link, pick a
quality, done. It has a download queue, pause/resume, an Audio mode, playlists
that download several items at once, a Library of what you've saved, and a built-in
sign-in for videos that need you to be logged in.

**Windows only.** Yanky is built and tested on Windows 10 and 11. It opens files in Explorer,
encrypts saved cookies with Windows' own protection (DPAPI), installs its helpers with winget
and stops downloads with Windows process tools, so it isn't expected to work on macOS or Linux.

## Getting started

**With the installer (easiest).** Run `Yanky-Setup-x.y.z.exe` (attached to each release on GitHub).
It installs for your user only (no admin prompt), adds a Start menu entry and an optional desktop
shortcut, can install Python, ffmpeg and Deno for you, and starts Yanky. To remove Yanky later, use
Windows Settings → Apps; it asks whether to keep or delete your settings and sign-ins.

**From the folder.**

1. **Unzip it** (right-click the zip → *Extract All…*). Don't run it from inside the zip.
2. **Double-click `Start Yanky.bat`.** No Python yet? It offers to install it for you (press **Y**).

**First launch (either way).** Yanky shows a short **Welcome** check. Press each **Install** button
it shows: yt-dlp, ffmpeg (for HD and MP3) and Deno (YouTube needs it). Each takes about a minute.
Then paste a link and press **Download** (or **Review**, if you picked that during the welcome steps).

Installs use **winget**, the installer built into Windows 10/11 (made by Microsoft), and nothing is
downloaded unless you press a button. No winget on your PC (older Windows)? Install
[Python](https://www.python.org/downloads/) (tick *"Add python.exe to PATH"*), and the check will
link to ffmpeg and Deno downloads instead. Prefer the terminal? `pip install -r requirements.txt`,
then `python yanky_web.py`.

**Windows asks "Do you want to run this file?" or shows SmartScreen:** that's normal for a
.bat or a setup file that came from the internet and isn't code-signed. Choose *Run* /
*More info → Run anyway*. For the zip, you can right-click it → *Properties* → tick *Unblock*
before extracting.

## What it does

- **Video or Audio.** One switch on the main screen. Audio saves MP3, M4A, Opus, FLAC or WAV,
  or the site's own audio untouched ("Original").
- **Review first (optional).** Shows the title, length, the qualities the video really offers and
  a size estimate before anything downloads. Playlists get a list to untick. Turn it on or off
  under Settings → Downloads → *When I paste a link*.
- **Several links at once.** Paste a few links, or drop links, or a `.txt` file with one link per
  line, onto the window: a sheet lists them (duplicates and ones you already saved are flagged) so
  you can add the lot, optionally into one folder. Optionally, Yanky can also collect links you
  copy (Settings → Links & clipboard) and offer them together. It's off until you turn it on.
- **Playlists.** Items download 1 to 4 at a time (3 by default). Each playlist goes in its own
  folder, named after the playlist, and files keep their numbers. Open **Items** on a playlist
  to pause, skip, retry or re-download single items. If a site rate-limits Yanky it slows down,
  waits, and carries on one at a time instead of failing the lot.
- **Library.** The button next to Settings lists everything Yanky has saved, with pictures, search
  and filters. Open a file, show it in its folder, copy the link, or download it again. If you move
  a file the row greys out; removing a row never deletes the file.
- **The queue and log.** Pick Compact, Default or Comfy rows (one choice for the queue, the
  Library and the item lists), with or without pictures. The log colours warnings, failures and
  finished items, can show only problems, copy or save its text, and expands to fill the queue's place.
- **Settings you can find.** Search them, pin the ones you use to the main screen (**Quick
  options**), and reset a whole section to its defaults. **Customize** on the main screen picks
  what sits there.
- **Speed limit, proxy and file names.** Settings → Network and → File names: cap the speed, use
  the system proxy, none or your own, and name files with a template (title, uploader, date, quality).
- **Subtitles** are embedded by default; Settings → Subtitles changes languages and whether they go
  in the file, beside it or both.
- **Private or deleted videos.** See *Finding archived copies* below.

## Finding archived copies

When a YouTube video fails because it is private or was deleted, Yanky shows a **Find archived
copies** button (on the failed item, the failed card, or the Review sheet). Playlists also get one
button that checks all their gone items, one at a time.

- It uses the free [Find YouTube Video](https://findyoutubevideo.thetechrobo.ca/) service by
  [TheTechRobo](https://github.com/TheTechRobo/youtubevideofinder) (Apache 2.0), which asks archive
  sites such as the Internet Archive whether they hold a copy. Yanky only calls its public web
  API and includes none of its code.
- It only looks when you press the button. The only thing sent is the video ID (the service sees
  your IP address, like any website). **Nothing is ever downloaded from an archive**: links open in
  your browser.
- **Treat results with care.** A video can disappear because its channel was hijacked, and a copy
  can be a different upload. Yanky reports what the service says (*Video copy*, *Info only*,
  *Comments*) and can't confirm a copy is the original.
- Settings → Links & clipboard → *Archive lookup* switches it off, skips the explanation screen, and
  controls whether results are remembered between sessions (found: 30 days, nothing found: 1 day).

## Updating

- **Yanky itself:** Settings → About & changelog → **Check for updates**. If there's a newer version,
  **Update now** downloads it, checks it against a published checksum, swaps it in and restarts Yanky.
  The previous version is kept ("Go back to it"). Yanky also looks once a day (only looks, never
  installs by itself); turn that off in the same place. Needs the project's GitHub page to be public.
- **yt-dlp** (the part that talks to the sites): Settings → yt-dlp & updates. Sites change often, and
  updating fixes most sudden errors.
- **What Yanky needs** (Python, yt-dlp, ffmpeg, Deno, the window library): Settings → Requirements shows
  what's in place and has a button for anything missing.

## Signing in (age-restricted / private / "sign in to confirm you're not a bot")

Settings (gear icon) → **Cookies & sign-in** → **Sign in to YouTube** (or X, Instagram,
or *Other site…*). Log in in the window that opens; Yanky saves the sign-in by
itself. No browser extension, and your browser can stay open.

Already have a `cookies.txt`? Drop it onto Yanky's window.

Your sign-ins are encrypted for your Windows account and stay on your PC.

## Files Yanky creates

Next to `yanky_web.py`, as you use it:

| File / folder | What it is |
|---|---|
| `yanky_settings.json` | Your settings |
| `yanky_queue.json` | The download queue |
| `yanky_library.json` | The Library list: what you've saved and where |
| `yanky_thumbs\` | Small pictures for the Library and queue. Settings can clear them; they come back |
| `yanky.log` | The log |
| `yanky_cache.json` | Saved results of the startup check, update check and tips |
| `yanky_archive.json` | Saved archive lookups (video IDs and what the archives reported). Settings can clear it |
| `update_backup\` | The version before the last update, for "Go back to it" |
| `cookies\` | Your encrypted sign-ins |
| `archives\` | Which playlist items are already saved, so a retry skips them |
| `webdata\` | The sign-in window's browser data |

**If you pass Yanky on to someone else (or copy this folder), only give them `yanky_web.py`,
all the `yk_*.py` files, `yanky_ui.html`, `yanky.ico`, `yanky.png`, `Start Yanky.bat`,
`requirements.txt` and this README** (or just the installer).
The rest holds your sign-ins and download history.

To reset Yanky, close it and delete those files and folders.

## Troubleshooting

- **A download fails**: the job card says why and usually has a button to fix it
  (*Sign in*, *Fix it…*, *Retry*). The log on the left shows the details.
- **Playlist items fail with "private" or "removed"**: those videos are gone from YouTube.
  Use **Find archived copies** to see whether an archive has them.
- **YouTube suddenly stops working**: update yt-dlp (Settings → yt-dlp & updates).
- **Nothing happens when starting**: run `python yanky_web.py --console --debug`
  in a terminal in this folder to see the error.

## For developers

How it is laid out:

| Where | What |
|---|---|
| `yanky_web.py` | The entry point: the `Api` class the page talks to (assembled from the mixins below), the window, and `VERSION` |
| `yk_*.py` | The engine in small parts: `yk_base` (settings, constants, helpers), `yk_jobs` (a download job, the playlist pool, the yt-dlp command), `yk_output` (reads yt-dlp's output line by line), `yk_archive`, `yk_cookies`, `yk_pages`, `yk_winutil`, `yk_changelog`, and `yk_api_*` (one file per feature area of `Api`) |
| `ui/` | The page's source: CSS and JavaScript in small files, listed in `ui/parts.txt` |
| `yanky_ui.html` | The page the app loads. Built from `ui/`, never edited by hand |
| `tests/`, `tools/` | Tests, and the build, release and feed-check scripts |
| `installer/yanky.iss` | The Inno Setup script for `Yanky-Setup-x.y.z.exe` |
| `update.json` | The update feed: version, notes and a SHA-256 for each file. Written by `tools/release.py` |
| `.github/workflows/` | Tests on every push; the installer build on a tag |

The engine files are flat (no subfolders) because the in-app updater only replaces files by plain name.

Working on it:

- Change the page: edit files in `ui/`, run `python tools/build_ui.py`, commit both.
- `python tests/run.py` runs every test (they use a fake yt-dlp and local stand-ins for GitHub and the
  lookup service, so they need no network). Name an area to run part of it, e.g. `python tests/test_pool.py update parser`.
- `python tests/browser/smoke.py` opens the real page in a headless browser (needs `playwright` and Chromium).
  `tests/MANUAL_CHECKS.md` lists what only a real PC can show, grouped into short sittings.
- To publish a release: `python tools/release.py 1.9.1 "First note" "Second note"` bumps the version, adds the
  release notes, rebuilds the page, rewrites `update.json` and runs the tests. Then look at `git diff`, commit and push.
- To also publish the installer: `git tag v1.9.1` and `git push origin v1.9.1` (or run the *Installer* workflow from the
  Actions tab with *publish* ticked, which needs no git commands). GitHub builds
  `Yanky-Setup-1.9.1.exe` and attaches it to a release (it refuses if the tag, `VERSION` and `update.json` disagree).
  The installer is built from `installer/yanky.iss`; keep it and any local copy of that script in step.
- GitHub also runs the tests on Linux and Windows on every push, and checks that `update.json` matches
  what GitHub serves, so a stale feed can't reach people.

Yanky is MIT licensed (see `LICENSE`).
