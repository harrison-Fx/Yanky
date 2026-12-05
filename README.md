# Yanky

A simple downloader for YouTube, X, Instagram and the other sites
[yt-dlp](https://github.com/yt-dlp/yt-dlp) supports. Paste a link, pick a
quality, done. It has a download queue, pause/resume, MP3 mode, playlists,
and a built-in sign-in for videos that need you to be logged in.

Windows only.

## Getting started

1. **Unzip the folder** (right-click the zip → *Extract All…*). Don't run it from inside the zip.
2. **Double-click `Start Yanky.bat`.**
   - No Python yet? It offers to install it for you (press **Y**).
   - First launch: Yanky offers to install `pywebview` (it draws the window), then shows a
     **Welcome** check. Press each **Install** button it shows: yt-dlp, ffmpeg (for HD and
     MP3) and Deno (YouTube needs it). Each one takes about a minute.
3. Paste a link and press **Add**.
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
| `yanky_cache.json` | Saved results of the startup check |
| `cookies\` | Your encrypted sign-ins |
| `archives\` | Which playlist items are already saved, so a retry skips them |
| `webdata\` | The sign-in window's browser data |

**If you pass Yanky on to someone else (or copy this folder), only give them `yanky_web.py`,
`yanky_ui.html`, `yanky.ico`, `yanky.png`, `Start Yanky.bat`, `requirements.txt`
and this README.**
The rest holds your sign-ins and download history.

To reset Yanky, close it and delete those files and folders.

## Troubleshooting

- **A download fails**: the job card says why and usually has a button to fix it
  (*Sign in*, *Fix it…*, *Retry*). The log on the left shows the details.
- **YouTube suddenly stops working**: update yt-dlp (Settings → yt-dlp & updates).
  Sites change often, and updating fixes most sudden errors.
- **Nothing happens when starting**: run `python yanky_web.py --console --debug`
  in a terminal in this folder to see the error.
