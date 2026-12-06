# Things to try on a real PC

The automated tests cover the engine and the page in a fake setup. These are the things only a real Windows window, a real site and real files can show.

The list is grouped into short sittings, so each thing you do ticks off as many boxes as possible. Do a sitting whenever it suits you; note anything odd (what you did, what you expected).

Suggested order: **1 Install, 2 Mixed batch, 3 Library, 4 Log, 5 Settings tour, 6 Narrow window, 7 Clipboard and tray.** Sittings 8 to 10 are for when the situation comes up.

---

## 1. Install and first start (when you rebuild the installer)
Needs: a PC or folder without Yanky, or an uninstalled one.
- [ ] A fresh install on a clean folder contains all `yk_*.py` files and starts.
- [ ] Starts without a console window flashing, and the tray icon is there.
- [ ] Settings → About shows the new version and its notes.
- [ ] Uninstall asks about your data. Answer No: reinstall still has your settings and sign-ins.
- [ ] Uninstall again and answer Yes: nothing stale is left in the folder (Library, thumbnails, archives, settings).

## 2. One mixed batch (the big one)
Paste these in one go, separated by spaces or new lines, and add them from the sheet:
a YouTube video, a Vimeo video, an X video, a login-only or region-locked video, a private or deleted YouTube video, a link you already downloaded, a plain web page address, a line that isn't a link, and a short playlist.

Ticks off:
- [ ] The Add links sheet opens. The already-saved link is flagged and "Skip already downloaded" unticks it. The non-link line goes under "Needs attention".
- [ ] "Put these in one folder" creates the folder in your download folder.
- [ ] Queue pictures: the YouTube link shows its picture straight away; the other sites show theirs once the info lookup finishes (note which sites get one, either is fine).
- [ ] Chips: video chip is blue, audio chip is yellow; Done cards show the size.
- [ ] Vimeo and X: the split progress bar (video / audio / merge) behaves.
- [ ] The login-only or region-locked video gives a plain message, not raw yt-dlp text.
- [ ] The private or deleted YouTube video: "Find archived copies" works.
- [ ] The playlist: folder named after it, files numbered. Pause it midway, resume, and retry only the failed items.
- [ ] Subtitles: embedded in the file by default. Switch to "file", then "both", and download one more video to see each.
- [ ] The Review sheet (paste mode "review") shows the site chip.
- [ ] "Scan this page" on a page with an embedded video.

## 3. Library (right after sitting 2, so it has real files)
- [ ] The button next to Settings opens it; Escape closes it.
- [ ] YouTube rows show thumbnails (new downloads straight away, older ones after a moment). A Vimeo or X row gets a thumbnail or the film/music icon; note which.
- [ ] Compact, Default and Comfy all look right, and the choice survives a restart.
- [ ] Open plays the file in your player; Show in folder selects it in Explorer.
- [ ] Move one downloaded file elsewhere: the row greys out as "File not found". Forget removes the row, "Clean up" removes all such rows. The file itself is never deleted.
- [ ] ⋯ → Download again… opens the Review sheet and really downloads a second copy.
- [ ] ⋯ → Copy link and Open the page.
- [ ] Footer: "Thumbnails: … Clear" empties them, and they come back as you scroll.
- [ ] 500+ items (if you ever get there): scrolling and "Show more" stay smooth.

## 4. Log panel (while or just after sitting 2, it will have all line types)
- [ ] Warnings are gold, failures orange, done green. Problems shows only warnings and failures.
- [ ] "Show" next to a line scrolls the queue to that item.
- [ ] Copy puts the text on the clipboard; paste it somewhere and check there is no proxy password in it.
- [ ] Expand: the log fills the queue's spot. "Back to queue" and Esc both return.
- [ ] Save log in the expanded view writes a .txt where you pick.

## 5. Settings tour (one visit, about five minutes)
- [ ] Search: type "proxy", "folder" and "cover". Go jumps to the setting and flashes it; "Back to results" returns; "/" focuses the box.
- [ ] Change something in a section: it gets a gold dot, and "Reset this section" puts it back. Your folders, sign-ins and pins are not touched.
- [ ] Pin a single setting (say Speed limit) with its pin button: it shows under Quick options and works there. Unpin it again.
- [ ] Your old pins (Cookies, Notifications and so on) are still there after updating.
- [ ] Appearance: the row size switch above the queue changes the queue, the Library, and the playlist/Review lists together. Turn pictures off and on again.
- [ ] Requirements opens as a page inside Settings (sidebar and the back arrow keep working, no second window). "Check again" and the Update / Install buttons work from there.
- [ ] Network: set a speed limit and a real proxy if you have one; "Test" gives a sensible answer. Set it back afterwards.
- [ ] File names: the template preview ("Looks like…") matches what a real download is called.

## 6. Narrow window (half the screen; do it with a few jobs in the queue)
- [ ] Queue cards: the title sits on its own row, buttons don't overlap it, nothing scrolls sideways.
- [ ] Log folds under the queue; a new failure lights the orange dot and "1 problem".
- [ ] Settings search and sections still read well.
- [ ] Library: no size switch, rows still readable.
- [ ] Drag a link onto the narrow window; the Add links sheet fits.
- [ ] The Review sheet, the playlist items window and the archive sheet fit (the automated tests can't open these).

## 7. Clipboard watcher and tray
- [ ] Off by default. Turn it on in Settings → Downloads → Clipboard.
- [ ] Copy one link: the note shows "From clipboard…" with Add it.
- [ ] Copy three links one after another: "3 links copied", Review opens the sheet.
- [ ] Copy an ordinary web page address: counted as "not recognised".
- [ ] Dismiss with the ×, copy the same link again: it comes back.
- [ ] Minimise to the tray, copy a link, bring Yanky back: is the note there?

## 8. Drag and drop (any time you have a few links open in a browser)
- [ ] Drag 2 or 3 links from a browser's address bar onto the window.
- [ ] Drag a `.txt` file (one link per line, `#` lines ignored).

## 9. Long lists (only when you actually have one)
- [ ] 30+ links: groups collapse, the filter works, "Show N more" works.

## 10. Updating itself (next time there is a release and you're on an older install)
- [ ] "Update to v…" in the header installs, restarts, and keeps your queue and settings.
- [ ] After an update that adds a new file, it still starts. If it doesn't: note the error text.
