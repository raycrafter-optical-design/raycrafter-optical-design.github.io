"""Picture the published designs in RayCrafter's 3D view, without showing a window.

Unlike ``make_screenshots.py`` this needs a real display (OpenGL cannot be drawn off screen). Run it
from the RayCrafter repository, once for each picture: a second 3D view in one process stays empty.

    cd path/to/raycrafter
    for name in twinkle remote-focusing parabolic; do
        uv run python path/to/raycrafter-docs/scripts/make_3d_pictures.py path/to/raycrafter-docs/img $name
    done

Each is written as ``published-NAME.png``, cut to the drawing.
"""

import sys
from pathlib import Path

import numpy as np
from PyQt6.QtCore import QRect, Qt
from PyQt6.QtGui import QImage
from PyQt6.QtWidgets import QApplication

from raycrafter.core.model import OpticalModel
from raycrafter.gui.view_3d import View3D

DESIGNS = {
    "twinkle": ("twinkle", {}),
    "remote-focusing": ("remote_focusing", {"system": "rupprecht_2"}),
    "parabolic": ("parabolic_scan_engine", {}),
}
MARGIN_PX = 80


def cut_to_drawing(image: QImage) -> QImage:
    """The picture without the empty paper around the drawing, but for a margin."""
    image = image.convertToFormat(QImage.Format.Format_RGB32)
    data = image.constBits().asstring(image.sizeInBytes())
    pixels = np.frombuffer(data, np.uint8).reshape(image.height(), image.width(), 4)[..., :3].astype(int)
    drawn = np.abs(pixels - pixels[0, 0]).max(axis=2) > 8
    rows, columns = np.flatnonzero(drawn.any(axis=1)), np.flatnonzero(drawn.any(axis=0))
    left, top, right, bottom = (int(edge) for edge in (columns[0], rows[0], columns[-1], rows[-1]))
    area = QRect(left, top, right - left + 1, bottom - top + 1)
    return image.copy(area.adjusted(-MARGIN_PX, -MARGIN_PX, MARGIN_PX, MARGIN_PX).intersected(image.rect()))


def main(output_dir: Path, name: str) -> None:
    app = QApplication(sys.argv)
    kind, inputs = DESIGNS[name]
    model = OpticalModel()
    model.new_design()
    model.add_instrument(kind, inputs)
    view = View3D()
    view.setAttribute(Qt.WidgetAttribute.WA_DontShowOnScreen)
    view.resize(1280, 840)
    view.show()
    app.processEvents()
    view.show_scene(model.build_scene())
    app.processEvents()
    cut_to_drawing(view.gl_view.grabFramebuffer()).save(str(output_dir / f"published-{name}.png"))
    print("wrote", f"published-{name}")


if __name__ == "__main__":
    main(Path(sys.argv[1]), sys.argv[2])
