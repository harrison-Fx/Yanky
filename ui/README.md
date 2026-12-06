# ui/

`yanky_ui.html` is built from the files here, in the order listed in `parts.txt`.
Edit a part, then run `python tools/build_ui.py` and commit both the part and the rebuilt `yanky_ui.html`.
The tests fail if the two disagree. The app still loads the one built file, so nothing changes for updates or installs.

- `css/`   styles, in cascade order (later files win)
- `js/`    the page's script, one file per area, run top to bottom as a single script (no modules)
- `*.html` the head, the page markup and the closing tags
