"""The release notes shown in Settings > About (newest first)."""



CHANGELOG: list[dict] = [
    {
        "version": "1.15.6.1",
        "date": "2026-12-11",
        "notes": [
            "Log: an item that is downloading now shows \"now\" in the time column.",
            "Log: slimmer rows, and the problem count in the small log is just a dot and a number so the header stays on one line.",
            "Log: small fix so the open/close arrow of an item never takes on the look of a Library chip.",
        ],
    },
    {
        "version": "1.15.6",
        "date": "2026-12-11",
        "notes": [
            "Log: two layouts. By item folds each download into one row (status, title, time and a circle with how many categories it holds) that opens into a step-by-step tracker. Timeline lists everything in time order with the item's name above its lines. The small log defaults to By item and the full view to Timeline, and each has its own switch.",
            "Log: common yt-dlp lines are reworded in plain language (the original is in the tooltip), a run of progress lines shows only the latest, and a category label shows once per run. Copy and Save log still write the raw lines.",
            "Log: opening the full view hides the small log until you go back to the queue. Esc also goes back.",
        ],
    },
    {
        "version": "1.15.5",
        "date": "2026-12-11",
        "notes": [
            "Library: a soft dark fade rises from the bottom of a card's picture while you point at it, so the Open and menu buttons stand out against bright thumbnails.",
            "Library fix: when a picture finished loading after the Library opened, it replaced the card's hover buttons. They now stay.",
        ],
    },
    {
        "version": "1.15.4",
        "date": "2026-12-11",
        "notes": [
            "Narrow window, new behaviour: the Library is a gallery of small cards, two across (one across in the thinnest window), and a card you point at lifts and grows. In the queue every item is a compact row: tap one to open it into the big card, and point at its picture to see it larger. Nothing resizes while you scroll any more, so the list no longer jumps back to the top.",
        ],
    },
    {
        "version": "1.15.3",
        "date": "2026-12-11",
        "notes": [
            "Settings: every section now opens at its top. Downloads and Cookies & sign-in used to open with their heading scrolled out of sight.",
        ],
    },
    {
        "version": "1.15.2",
        "date": "2026-12-11",
        "notes": [
            "Fixed: after an update the window could keep showing the old screen (old buttons and layout) even though the new one was installed. Yanky now clears the window's saved copy of the page whenever the page changes. Your sign-ins and settings are not touched.",
        ],
    },
    {
        "version": "1.15.1",
        "date": "2026-12-11",
        "notes": [
            "The Library now has the same two sizes as the queue, Compact and Default, instead of S, M and L. The Row size setting in Settings > Appearance sets both.",
        ],
    },
    {
        "version": "1.15.0",
        "date": "2026-12-11",
        "notes": [
            "A new look: quieter colours for information (quality, type and site chips, sizes, finished items) and brighter ones only where something needs you (the active download, warnings, errors, the main buttons). Panels and dialogs have rounder corners, and Settings sits on a darker page.",
            "Queue cards: the picture now sits inside the card at a fixed widescreen shape instead of stretching with it. Comfy is gone; Compact and Default remain, and a saved Comfy choice becomes Default.",
            "The Library is now a gallery of picture cards grouped under a band for each day, with Open, Show in folder and More over the picture. The list view is gone, and there is an S, M, L switch for the card size.",
            "Narrow windows: in the queue and the Library, the item near the top opens up into a big card while the others stay compact. A counter shows where you are and a Top button appears after scrolling.",
            "Settings > Requirements rows are slimmer, and passing checks are muted so only problems stand out.",
        ],
    },
    {
        "version": "1.14.6",
        "date": "2026-12-06",
        "notes": [
            "Small fixes from a UI check: warning lines in the log no longer show two warning signs, the Customize link in Quick options is easier to hit, and a few error messages now say what to do instead of just 'Invalid'.",
        ],
    },
    {
        "version": "1.14.5",
        "date": "2026-12-06",
        "notes": [
            "Queue cards line up: the picture now fills the card's height, so the picture and the card share a top and bottom edge, and the buttons sit on the bottom line. Comfy now means a bigger picture and a larger title, not just more padding.",
        ],
    },
    {
        "version": "1.14.4",
        "date": "2026-12-06",
        "notes": [
            "Settings > Requirements is now a page inside Settings, like the other sections, instead of a separate window. You can move between sections or go back without reopening Settings. Switching sections also starts at the top.",
        ],
    },
    {
        "version": "1.14.3",
        "date": "2026-12-06",
        "notes": [
            "Fixed: the yt-dlp check no longer says an update is available when you already have the latest. yt-dlp writes its version as 2026.12.06 and PyPI as 2026.12.6; they are now compared as numbers.",
        ],
    },
    {
        "version": "1.14.2",
        "date": "2026-12-06",
        "notes": [
            "Small tidy-up: removed leftover unused code. Nothing changes in how Yanky looks or works.",
        ],
    },
    {
        "version": "1.14.1",
        "date": "2026-12-06",
        "notes": [
            "Queue cards give the title its own line (up to two lines), with the chips and buttons on a row below, so long titles are no longer cut off by the buttons",
            "The log's Show link now appears only on done, warning and failed lines",
            "Tidied the page's styles and code (shared colour values, fewer inline styles, a picture on a running card is no longer reloaded on every refresh)",
        ],
    },
    {
        "version": "1.14.0",
        "date": "2026-12-06",
        "notes": [
            "Settings has a search box (press / to jump to it), a section list with icons and colours, a dot on sections you've changed, and Reset this section",
            "You can pin any single setting to Quick options, not just a whole section",
            "One row size (Compact, Default, Comfy) now covers the queue, the Library and the long lists, with a switch above the queue and a new Appearance section",
            "Queue rows show a picture once the link has been looked up",
            "The log panel marks done, warning and failed lines, has an All / Problems switch, Copy, a Show link to the queue item, and an expanded view with Save log; in a narrow window it folds under the queue",
        ],
    },
    {
        "version": "1.13.0",
        "date": "2026-12-06",
        "notes": [
            "Speed limit (Settings → Downloads): No limit, a few presets, or your own number. When a playlist downloads several items at once, the limit is shared between them.",
            "Proxy: use your system's (as before), none, or a custom address (http, https or socks5), with a Test button. It applies to downloads and to looking links up.",
            "File names: choose how single videos are named, with Insert buttons for title, uploader, date, quality and video ID, a live preview and Reset to default. Playlist files keep their number in front.",
        ],
    },
    {
        "version": "1.12.0",
        "date": "2026-12-06",
        "notes": [
            "Clipboard watcher (off by default, Settings → Downloads → Clipboard): while Yanky is open, links you copy gather in a note above the queue. One copied link offers \"Add it\"; several say \"N links copied\" with Review, which opens the Add links sheet so nothing downloads without a look.",
            "Links on sites yt-dlp has no specific support for are marked \"Not recognised\" in the note count and in the Add links sheet. They may still work, it is only a heads-up.",
        ],
    },
    {
        "version": "1.11.0",
        "date": "2026-12-06",
        "notes": [
            "Library: a new screen (the button next to Settings) that lists everything Yanky has saved, newest first and grouped by day. Search titles and sites, filter by video or audio or by site, and sort by date, size or name.",
            "Each row shows a small thumbnail and tidy chips for the site, quality, format and size. Video formats are blue and audio formats are yellow. Rows have Open, Show in folder and a menu with Download again, Copy link, Open the page and Remove from list. Removing a row never deletes the file.",
            "Row size: Compact, Default or Comfy (remembered). Files that were moved or deleted are greyed out as \"File not found\" with a Forget button and a one-click clean-up.",
            "Thumbnails are small local copies (about 15 KB each) saved when a download finishes; older downloads get theirs the first time the Library shows them. The footer shows the space used and clears them.",
            "The same quality and format chips now appear on queue cards and in the Review sheet.",
        ],
    },
    {
        "version": "1.10.0",
        "date": "2026-12-06",
        "notes": [
            "Add several links at once: paste more than one link, drag links onto the window, or drop a .txt file (one link per line). Yanky shows an \"Add links\" sheet first and nothing downloads until you press Add.",
            "The sheet groups links by site, flags duplicates, links already in your folder and lines that aren't links, and handles long lists with filtering and collapsible groups.",
            "One preset (video or audio, quality) applies to the whole batch, with an optional \"Put these in one folder\" box. Links wait in the queue until you start them, unless you tick \"Start downloading right away\".",
        ],
    },
    {
        "version": "1.9.1",
        "date": "2026-12-06",
        "notes": [
            "Clearer error messages for sites other than YouTube: login required, region blocked, a site that changed (update yt-dlp), a quality the video doesn't offer, copy-protected (DRM) videos, streams that haven't started, and connection problems now say what happened and what to do.",
            "A link that isn't a video page now says to paste the video's own page link.",
        ],
    },
    {
        "version": "1.9.0",
        "date": "2026-12-06",
        "notes": [
            "Under the hood: Yanky's engine is now split into small files (yk_*.py) instead of one 5,000-line file, and the page is built from small source files. Nothing changes in how Yanky looks or behaves.",
            "Reading yt-dlp's output now has its own tested parser, so changes in yt-dlp's wording are quicker to fix.",
            "Faster, safer releases going forward: one script prepares a version and runs the tests.",
        ],
    },
    {
        "version": "1.8.1",
        "date": "2026-12-06",
        "notes": [
            "Split progress: a video that comes as separate video and audio streams now shows one bar in two parts (blue video, yellow audio, sized by their real byte share) with an overall percentage, so the bar no longer jumps back to 0% when the audio starts.",
            "A dot at the end of the bar pulses in the colour of the current step: blue for video, yellow for audio, purple while merging.",
            "While merging, the two parts close into one soft white bar and a purple fill runs across it. yt-dlp doesn't report merge progress, so that fill is an estimate that finishes when the merge does.",
            "Single-stream downloads, audio-only downloads and playlists keep their usual bar.",
        ],
    },
    {
        "version": "1.8.0",
        "date": "2026-12-05",
        "notes": [
            "Vertical layout: below about 760 px wide Yanky switches to one column (paste, quick options, log, then the queue), so it works as a narrow window snapped to the side of the screen. The window can now be as small as 380 px wide.",
            "Popups, the review sheet and settings open as bottom sheets in narrow windows; settings becomes a list that opens each section, with a back button.",
            "Wide windows are unchanged.",
        ],
    },
    {
        "version": "1.7.3",
        "date": "2026-12-05",
        "notes": [
            "Polish: custom checkboxes and radio buttons (gold, with a small tick animation), pressed and hover feedback on buttons, pills, rows and cards, a clearer keyboard focus ring, thin scrollbars, sheets that fade in, scrolling that stops at the edge of a list instead of moving the page, and gentle snapping in Settings and the queue. Respects the system's reduced-motion setting",
        ],
    },
    {
        "version": "1.7.2",
        "date": "2026-12-05",
        "notes": [
            "Page media: when a link is a web page rather than a video, Yanky offers Scan this page. It reads the page once (no scripts, no links followed) and lists the video and audio files and YouTube/Vimeo embeds it points at, in the same sheet style as a playlist. Tick what you want; Check selected is optional",
        ],
    },
    {
        "version": "1.7.1",
        "date": "2026-12-05",
        "notes": [
            "Hold in queue: a third choice under When I paste a link, and Add to queue in the Review sheet, park a link on a card that fills in its title and size. Change the quality or switch to audio there, then press Start (or Start held for all of them). Held items survive a restart",
            "Already downloaded: pasting a video you've already saved says so and offers Show in folder instead of downloading it again. A different resolution or format is still allowed and flagged. Playlists leave videos you already have unticked in Review first",
            "Subtitles and chapters: video downloads can embed the video's own captions (English by default) and chapter markers, or keep a separate .srt. Settings › Downloads has the controls; a note appears once after your first video download",
        ],
    },
    {
        "version": "1.7.0",
        "date": "2026-12-05",
        "notes": [
            "The in-app updater now replaces whichever code files the update feed lists (still checked against their SHA-256 and compiled first), and Restore previous puts back, or removes, exactly those. No visible change: it lets future versions add files without a new installer",
        ],
    },
    {
        "version": "1.6.9",
        "date": "2026-12-05",
        "notes": [
            "Cancel and pause now stop yt-dlp and the ffmpeg it started, so nothing keeps running or holding the file in the background",
            "Yanky takes the finished file's exact path from yt-dlp itself, so Show in folder lands on the right file (the old log reading stays as a fallback)",
            "The window remembers its size and position, and ignores a saved spot that is no longer on any screen",
        ],
    },
    {
        "version": "1.6.8",
        "date": "2026-12-05",
        "notes": [
            "Show in folder / Open folder now reuses the Explorer window that already has that folder open: it selects the file, brings the window forward (or flashes it if Windows won't allow focus) instead of opening a new window every time",
        ],
    },
    {
        "version": "1.6.7",
        "date": "2026-12-05",
        "notes": [
            "Small or zoomed windows: the left column (link box, quick options, log) now scrolls instead of cutting the log off, and the Customize popup stays on screen and closes with Esc",
        ],
    },
    {
        "version": "1.6.6",
        "date": "2026-12-05",
        "notes": [
            "Small windows: the archive results list scrolls instead of being cut off, and the playlist items list keeps a usable height (the whole panel scrolls when the window is very short)",
        ],
    },
    {
        "version": "1.6.5",
        "date": "2026-12-05",
        "notes": [
            "Find archived copies: for a private or deleted YouTube video, a button asks the free Find YouTube Video service (by TheTechRobo) whether archive sites hold a copy. It only looks when you press it, sends only the video ID, and never downloads from an archive",
            "Playlists get one \u201cFind archived copies\u201d button for all their gone items, checked one at a time. Results always carry a caution: a hijacked channel or a different upload can look like the original",
            "Settings \u2192 Downloads: switch it off, skip the explanation screen, remember results between sessions, or clear them",
        ],
    },
    {
        "version": "1.6.4",
        "date": "2026-12-05",
        "notes": [
            "Each playlist downloads into its own folder, named after the playlist (Settings → Downloads to turn it off). Items keep their numbers.",
            "Review first shows the folder a playlist will be saved to",
        ],
    },
    {
        "version": "1.6.3",
        "date": "2026-12-05",
        "notes": [
            "Lighter on your PC: the log is written once a second instead of on every line, and the window polls less when idle",
            "A damaged or hand-edited settings, queue or cache file can no longer stop Yanky from opening",
        ],
    },
    {
        "version": "1.6.2",
        "date": "2026-12-05",
        "notes": [
            "A \"new version available\" window pops up once per version, on the home screen, with Update now / Later",
        ],
    },
    {
        "version": "1.6.1",
        "date": "2026-12-05",
        "notes": [
            "Welcome: the \"how do you like to work\" choice now has icons and a clear highlight, and you must pick one to continue",
            "Fixed: Audio mode showed no options after choosing \"Just download things\"",
        ],
    },
    {
        "version": "1.6.0",
        "date": "2026-12-05",
        "notes": [
            "Update button: Settings → About checks the project's GitHub page and updates Yanky in place",
            "An \"Update to vX\" chip appears at the top when a new version exists (looked for once a day, never installed by itself)",
            "Every download is checked against a published checksum, and the previous version is kept so you can go back",
        ],
    },
    {
        "version": "1.5.0",
        "date": "2026-12-05",
        "notes": [
            "Playlists download several items at once, with retries, back-off and rate-limit handling",
            "A flaky connection pauses and resumes the playlist instead of failing items",
            "Every download retries stalled connections and fragments; the queue file can't be left half-written",
            "Your PC no longer goes to sleep in the middle of a download",
            "Playlist items open in an overlay: progress ring per item, skip / pause / retry / download next / re-download",
            "Audio: Video | Audio switch, MP3 / M4A / Opus / original, bitrates, embedded tags",
            "Review first (Settings → Downloads): see quality and playlist items before anything downloads",
            "Three-step welcome (Settings → About to run it again), a Customize menu for Quick options, and a one-time offer to pin settings you keep changing",
        ],
    },
    {
        "version": "1.4.0",
        "date": "2026-12-05",
        "notes": [
            "Playlists: per-item tracker (saved / downloading / failed) with an overall progress bar",
            "Retrying or resuming a playlist skips what is already saved instead of starting over",
            "Quality now checks what the video really offers and falls back to the closest one",
            "The queue tag and file name show the quality you actually got",
        ],
    },
    {
        "version": "1.2.0",
        "date": "2026-12-01",
        "notes": [
            "Sign in to YouTube, X, Instagram or any site inside Yanky: no cookie exporting",
            "Sign-ins refresh themselves and failed downloads retry once",
            "Drop a cookies.txt or a link anywhere on the window",
            "YouTube challenge solver check (yt-dlp-ejs + Deno/Node)",
            "Remembers slow startup checks; welcome check on first launch",
            "New icon, plus a desktop shortcut button in About",
            "1.2.1: fixed the window not opening (only the tray icon appeared)",
        ],
    },
    {
        "version": "1.1.0",
        "date": "2026-12-01",
        "notes": [
            "New HTML interface (pywebview) replaces tkinter",
            "Settings moved into a popup with pinnable sections",
            "Requirements check on launch, with install / locate fixes",
            "ffmpeg can be pointed to a folder instead of needing PATH",
            "Mobile pairing removed",
        ],
    },
    {
        "version": "1.0.0",
        "date": "2026-08-07",
        "notes": [
            "Initial release",
            "Download queue with per-item quality, audio-only, cancel/pause/resume",
            "Cookie profiles with DPAPI encryption and domain auto-matching",
            "Browser-lock detection with friendly error hints",
            "Newest-first queue ordering, live quality and size display",
        ],
    },
]


__all__ = [
    "CHANGELOG",
]
