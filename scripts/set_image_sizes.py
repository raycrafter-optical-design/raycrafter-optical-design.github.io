"""Write each picture's width and height into its ``<img>`` tag, so that a page keeps its layout
while its pictures load.

Run it after adding a picture to a page, or after regenerating pictures or a generated page:

    python3 scripts/set_image_sizes.py

It rewrites the ``<img src="img/...">`` tags of each ``.html`` page and of the sources of the
generated pages (``scripts/*_source.html``). The sizes are the files' own, in pixels; the style
sheet scales the pictures (``img { height: auto }``). Needs Pillow.
"""

from __future__ import annotations

import re
from pathlib import Path

from PIL import Image

DOCS = Path(__file__).resolve().parent.parent
IMG = re.compile(r'<img\b[^>]*?\bsrc="(img/[^"]+)"[^>]*>')
SIZE = re.compile(r'\s(?:width|height)="\d+"')


def with_size(match: re.Match) -> str:
    """The tag with the width and height of its file, or unchanged if the file is missing."""
    tag, file = match.group(0), DOCS / match.group(1)
    if file.suffix == ".svg":  # its size is set by hand: Pillow cannot read it
        return tag
    if not file.exists():
        print("missing", match.group(1))
        return tag
    width, height = Image.open(file).size
    tag = SIZE.sub("", tag)
    return tag[:-1].rstrip() + f' width="{width}" height="{height}">'


def main() -> None:
    for path in sorted([*DOCS.glob("*.html"), *(DOCS / "scripts").glob("*_source.html")]):
        text = path.read_text(encoding="utf-8")
        new = IMG.sub(with_size, text)
        if new != text:
            path.write_text(new, encoding="utf-8")
            print("updated", path.relative_to(DOCS))


if __name__ == "__main__":
    main()
