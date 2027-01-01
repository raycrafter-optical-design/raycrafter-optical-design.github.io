# RayCrafter docs

The documentation site for RayCrafter: plain HTML and `style.css`, no build step. See `README.md`.

- `main` is the live site (GitHub Pages). Ask before pushing to it.
- Re-read a file immediately before you edit it, above all `.html` and `.md` files: people edit
  them while you work, and an edit based on an older copy overwrites their changes.
- Building or changing an interactive teaching page (anything in `teaching/`)? Read `TEACHING.md`
  first. For the regular documentation pages you do not need it.
- In a script that drives the RayCrafter window off screen (`scripts/make_screenshots.py`,
  `scripts/make_clip.py`), never `close()` a window whose design has been changed: closing asks
  "save changes?" in a dialog nobody can answer, and the script hangs for ever with no output.
  `hide()` it, or leave it open.
- Text runs as wide as the pictures on every documentation page: paragraphs, lists, notes and quotes
  fill the sheet. Do not give them a `max-width`, in `style.css` or in a page.
