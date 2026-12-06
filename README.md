# Yanky

A simple downloader for YouTube, X, Instagram and the other sites
[yt-dlp](https://github.com/yt-dlp/yt-dlp) supports. Paste a link, pick a
quality, done. It has a download queue, pause/resume, an Audio mode, playlists
that download several items at once, and a built-in sign-in for videos that need
you to be logged in.

**Windows only.** Yanky is built and tested on Windows 10 and 11. It opens files in Explorer,
encrypts saved cookies with Windows' own protection (DPAPI), installs its helpers with winget
and stops downloads with Windows process tools, so it isn't expected to work on macOS or Linux.

## Getting started

1. **Unzip the folder** (right-click the zip → *Extract All…*). Don't run it from inside the zip.
2. **Double-click `Start Yanky.bat`.**
   - No Python yet? It offers to install it for you (press **Y**).
   - First launch: Yanky offers to install `pywebview` (it draws the window), then shows a
     **Welcome** check. Press each **Install** button it shows: yt-dlp, ffmpeg (for HD and
     MP3) and Deno (YouTube needs it). Each one takes about a minute.
3. Paste a link and press **Download** (or **Review**, if you picked that during the welcome steps).
4. Optional: Settings → **About & changelog** → **Create desktop shortcut** puts Yanky on
   your desktop with its icon.

Installs use **winget**, the installer built into Windows 10/11 (made by Microsoft). Everything
installs for your user only: no admin prompt, and nothing is downloaded unless you press a button.

No winget on your PC (older Windows)? Install [Python](https://www.python.org/downloads/)
(tick *"Add python.exe to PATH"*), and the check will link to ffmpeg and Deno downloads instead.
Prefer the terminal? `pip install -r requirements.txt`, then `python yanky_web.py`.

**Windows asks "Do you want to run this file?" or shows SmartScreen:** that's normal for a
.bat that came in a zip from the internet. Choose *Run* / *More info → Run anyway*. To skip it,
right-click the zip → *Properties* → tick *Unblock* before extracting.

## What it does

- **Video or Audio.** One switch on the main screen. Audio saves MP3, M4A, Opus, FLAC or WAV,
  or the site's own audio untouched ("Original").
- **Review first (optional).** Shows the title, length, the qualities the video really offers and
  a size estimate before anything downloads. Playlists get a list to untick. Turn it on or off
  under Settings → Downloads → *When I paste a link*.
- **Playlists.** Items download 1 to 4 at a time (3 by default). Each playlist goes in its own
  folder, named after the playlist, and files keep their numbers. Open **Items** on a playlist
  to pause, skip, retry or re-download single items. If a site rate-limits Yanky it slows down,
  waits, and carries on one at a time instead of failing the lot.
- **Your layout.** **Customize** on the main screen picks which options sit there, and a first-run
  welcome sets a sensible starting point.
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
- Settings → Downloads → *Archive lookup* switches it off, skips the explanation screen, and
  controls whether results are remembered between sessions (found: 30 days, nothing found: 1 day).

## Updating

Settings → About → **Check for updates**. If there's a newer version, **Update now** downloads it, checks it
against a published checksum, swaps it in and restarts Yanky. The previous version is kept ("Go back to it").
Yanky also looks once a day (only looks, never installs by itself); turn that off in the same place.
Needs the project's GitHub page to be public. The installed (.exe) build updates through its installer instead.

## Signing in (age-restricted / private / "sign in to confirm you're not a bot")

Settings (gear icon) → **Cookies** → **Sign in to YouTube** (or X, Instagram,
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
| `yanky.log` | The log |
| `yanky_cache.json` | Saved results of the startup check, update check and tips |
| `yanky_archive.json` | Saved archive lookups (video IDs and what the archives reported). Settings can clear it |
| `update_backup\` | The version before the last update, for "Go back to it" |
| `cookies\` | Your encrypted sign-ins |
| `archives\` | Which playlist items are already saved, so a retry skips them |
| `webdata\` | The sign-in window's browser data |

**If you pass Yanky on to someone else (or copy this folder), only give them `yanky_web.py`,
all the `yk_*.py` files, `yanky_ui.html`, `yanky.ico`, `yanky.png`, `Start Yanky.bat`,
`requirements.txt` and this README.**
The rest holds your sign-ins and download history.

To reset Yanky, close it and delete those files and folders.

## Troubleshooting

- **A download fails**: the job card says why and usually has a button to fix it
  (*Sign in*, *Fix it…*, *Retry*). The log on the left shows the details.
- **Playlist items fail with "private" or "removed"**: those videos are gone from YouTube.
  Use **Find archived copies** to see whether an archive has them.
- **YouTube suddenly stops working**: update yt-dlp (Settings → yt-dlp & updates).
  Sites change often, and updating fixes most sudden errors.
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
| `tests/`, `tools/` | Tests, and the build and release scripts |

The files are flat (no subfolders) because the in-app updater only replaces files by plain name.

Working on it:

- Change the page: edit files in `ui/`, run `python tools/build_ui.py`, commit both.
- `python tests/test_pool.py` runs every engine test (or name an area: `python tests/test_pool.py update parser`).
  They use a fake yt-dlp and local stand-ins for GitHub and the lookup service, so they need no network.
- `python tests/browser/smoke.py` opens the real page in a headless browser (needs `playwright` and Chrome).
- To publish a release: `python tools/release.py 1.9.1 "First note" "Second note"` bumps the version, adds the
  release notes, rebuilds the page, rewrites `update.json` and runs the tests. Then look at `git diff`, commit and push.

Yanky is MIT licensed (see `LICENSE`).
