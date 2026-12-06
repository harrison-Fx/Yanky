# Things to try on a real PC

The automated tests cover the engine and the page in a fake setup. These are the things only a real Windows window, a real site and real files can show. Do them whenever you naturally meet them; tick as you go, and note anything odd (what you did, what you expected).

## After any update
- [ ] Settings → About shows the new version and its notes.
- [ ] Yanky starts without a console window flashing, and the tray icon is there.

## Updating itself (1.8.1 → newer)
- [ ] "Update to v…" in the header installs, restarts, and keeps your queue and settings.
- [ ] After an update that adds a new file (1.9.0 did), it still starts. If it doesn't: note the error text.

## Link intake (1.10)
- [ ] Paste 3 links separated by spaces or new lines: the Add links sheet opens.
- [ ] Drag 2 or 3 links from a browser's address bar onto the window.
- [ ] Drag a `.txt` file (one link per line, `#` lines ignored).
- [ ] Drag a link while the window is narrow (half the screen).
- [ ] A long list (30+ links): groups collapse, filter works, "Show N more" works.
- [ ] "Put these in one folder" creates the folder in your download folder.
- [ ] A link that is already saved is flagged; "Skip already downloaded" unticks it.
- [ ] A line that isn't a link goes under "Needs attention".

## Library (1.11)
- [ ] The button next to Settings opens it; Escape closes it.
- [ ] YouTube rows show thumbnails (new downloads straight away, older ones after a moment).
- [ ] A Vimeo or X download: does it get a thumbnail, or the film/music icon? Either is fine, just note which.
- [ ] Compact, Default and Comfy all look right, and the choice survives a restart.
- [ ] Open plays the file in your player; Show in folder selects it in Explorer.
- [ ] Move a downloaded file elsewhere: the row greys out as "File not found". Forget removes the row, "Clean up" removes all such rows. The file is never deleted.
- [ ] ⋯ → Download again… opens the Review sheet and really downloads a second copy.
- [ ] ⋯ → Copy link, Open the page.
- [ ] Footer: "Thumbnails: … Clear" empties them, and they come back as you scroll.
- [ ] Narrow window: no size switch, rows still readable.
- [ ] 500+ items (if you ever get there): scrolling and "Show more" stay smooth.

## Chips
- [ ] Queue cards: video chip is blue, audio chip is yellow; Done cards show the size.
- [ ] Review sheet shows the site chip.

## Clipboard watcher (1.12)
- [ ] Off by default. Turn it on in Settings → Downloads → Clipboard.
- [ ] Copy one link: note shows "From clipboard…" with Add it.
- [ ] Copy three links one after another: "3 links copied", Review opens the sheet.
- [ ] Copy an ordinary web page address: counted as "not recognised".
- [ ] Minimised to the tray, copy a link, bring Yanky back: is the note there?
- [ ] Dismiss with the ×, copy the same link again: it comes back.

## Settings, row size and log (1.14)
- [ ] Settings: type in the search box ("proxy", "folder", "cover"). Go jumps to the setting, flashes it, and "Back to results" returns. "/" focuses the box.
- [ ] Change something in a section: it gets a gold dot, and "Reset this section" puts it back. Your folders, sign-ins and pins are not touched.
- [ ] Pin a single setting (say Speed limit) with its pin button: it shows under Quick options and works there. Unpin it again.
- [ ] Your old pins (Cookies, Notifications and so on) are still there after updating.
- [ ] Row size switch above the queue: Compact, Default and Comfy change the queue, the Library, and the playlist/Review lists.
- [ ] Queue pictures: YouTube links show their picture straight away; other sites show it once the info lookup finishes. Turn pictures off in Settings > Appearance.
- [ ] Log: warnings are gold, failures orange, done green. Problems shows only those. Copy puts the text on the clipboard (no proxy password in it).
- [ ] "Show" next to a line scrolls the queue to that item.
- [ ] Expand button: the log fills the queue's spot, Back to queue returns, Esc returns. Save log writes a .txt where you pick.
- [ ] Narrow window: the log folds under the queue; a new failure lights the orange dot and "1 problem".

## Real sites (whenever you use them)
- [ ] Friendly errors: a login-only or region-locked video gives a plain message, not raw yt-dlp text.
- [ ] Vimeo and X: split progress bar (video / audio / merge) behaves.
- [ ] Private or deleted YouTube video: "Find archived copies" works.
- [ ] Subtitles: embedded in the file by default; "file" and "both" modes behave.
- [ ] Scan this page on a page with an embedded video.
- [ ] A playlist: folder named after it, resume after a pause, retry of failed items only.

## Installer (once, when you next rebuild it)
- [ ] A fresh install on a clean folder contains all `yk_*.py` files and starts.
- [ ] Uninstall and reinstall keeps nothing stale.
