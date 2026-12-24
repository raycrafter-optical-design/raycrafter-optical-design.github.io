"""Record the clip that opens the home page's carousel: a beam expander, the beam tilted, a lens
added to focus it, and the focus moved back and forth with the light on an alignment card.

Run from the RayCrafter repository so that its environment is used (ffmpeg must be installed):

    cd path/to/raycrafter
    QT_SCALE_FACTOR=1.5 QT_QPA_PLATFORM=offscreen uv run python path/to/raycrafter-docs/scripts/make_clip.py \
        path/to/raycrafter-docs/img [stills]

It writes ``drag-lens.mp4`` and its first frame, ``drag-lens.png``, shown until the clip has loaded.
With ``stills`` it writes only the first frame of each scene (``drag-lens-still-N.png``), to check
the look quickly. No display is needed.
"""

import math
import subprocess
import sys
import tempfile
from dataclasses import dataclass
from pathlib import Path

from PyQt6.QtCore import QSettings
from PyQt6.QtGui import QPixmap
from PyQt6.QtWidgets import QApplication

from make_screenshots import new_window, redraw_design, settle
from raycrafter.core import user_parts
from raycrafter.gui import analysis_modes
from raycrafter.gui.analysis_modes import Mode
from raycrafter.gui.main_window import MainWindow
from raycrafter.gui.style import app_palette, force_light_colour_scheme

NAME = "drag-lens"
FRAMES_PER_SECOND = 24
BEAM_MM = 5.0
TILT_DEG = 2.0
IMAGE_Z = 400.0  # the image plane before the focus is found
LENS_FROM_Z, LENS_TO_Z = 350.0, 310.0  # the focusing lens slides into place
FOCUS_SWING_MM = 30.0  # how far the image plane goes each side of the focus
VIEW_Z = (70.0, 445.0)  # the side view keeps this range throughout


@dataclass(frozen=True)
class Frame:
    """What one frame shows. Frames that are equal are drawn once."""

    angle_deg: float = 0.0
    lens_z: float | None = None  # the focusing lens's front, None before it is added
    image_z: float = IMAGE_Z


def eased(start: float, end: float, count: int) -> list[float]:
    """``count`` values from start to end, slow at both ends."""
    return [start + (end - start) * (1 - math.cos(math.pi * step / (count - 1))) / 2 for step in range(count)]


def scenes(focus_z: float) -> list[list[Frame]]:
    """The clip, scene by scene; ``focus_z`` is where the light focuses with the lens in place."""
    there = eased(0.0, TILT_DEG, 27)
    near, far = focus_z - FOCUS_SWING_MM, focus_z + FOCUS_SWING_MM
    swing = eased(focus_z, far, 16) + eased(far, near, 30) + eased(near, focus_z, 16)
    return [
        [Frame()] * 24,  # the beam expander
        [Frame(angle_deg=angle) for angle in there + there[::-1]],  # tilt the beam and bring it back
        [Frame(lens_z=LENS_FROM_Z)] * 10,  # a lens appears
        [Frame(lens_z=z) for z in eased(LENS_FROM_Z, LENS_TO_Z, 18)],  # and slides into place
        [Frame(lens_z=LENS_TO_Z, image_z=z) for z in eased(IMAGE_Z, focus_z, 18)],  # focus
        [Frame(lens_z=LENS_TO_Z, image_z=focus_z)] * 8,
        [Frame(lens_z=LENS_TO_Z, image_z=z) for z in swing + swing],  # through focus and back, twice
        [Frame(lens_z=LENS_TO_Z, image_z=focus_z)] * 30,
    ]


def build_expander(window: MainWindow) -> None:
    """Two achromats that double the width of a collimated beam."""
    model = window.model
    model.set_field_value(0, "diameter_mm", BEAM_MM)
    model.add_lens("AC254-050-A")
    model.add_lens("AC254-100-A")
    model.flip_lens(1)  # its curved side to the collimated light
    model.apply_gap_optimisation(model.optimise_gap(0, "collimate"), lock=True)
    model.set_image_z(IMAGE_Z)


def show(window: MainWindow, frame: Frame) -> None:
    """Put the design in the state of ``frame``."""
    model = window.model
    model.set_field_value(0, "angle_deg", frame.angle_deg)
    if frame.lens_z is not None:
        if len(model.state.elements) < 3:
            model.insert_lens("LA1509-A", frame.lens_z)
        model.state.elements[2].z = frame.lens_z
    model.set_image_z(frame.image_z)


def focus_z_with_lens() -> float:
    """Where the image plane focuses once the lens is in place, found on a design of its own."""
    from raycrafter.core.model import OpticalModel

    model = OpticalModel()
    model.new_design()

    class Holder:  # build_expander and show need only .model
        pass

    holder = Holder()
    holder.model = model
    build_expander(holder)
    show(holder, Frame(lens_z=LENS_TO_Z))
    return model.autofocus(move_source=False)


def draw(app: QApplication, window: MainWindow, frame: Frame) -> QPixmap:
    show(window, frame)
    redraw_design(app, window)
    view_box = window.side_view.getPlotItem().vb
    view_box.setXRange(*VIEW_Z, padding=0)
    settle(app, window)
    return window.grab()


def main(output_dir: Path, stills: bool) -> None:
    settings = str(Path(tempfile.mkdtemp()) / "window_settings.ini")
    analysis_modes.window_settings = lambda: QSettings(settings, QSettings.Format.IniFormat)
    parts = Path(tempfile.mkdtemp())
    user_parts.default_parts_folder = lambda: parts
    app = QApplication(sys.argv)
    force_light_colour_scheme(app)
    app.setPalette(app_palette())

    clip = scenes(focus_z_with_lens())
    window = new_window(app)
    build_expander(window)
    redraw_design(app, window)
    # Summary: the close-up of the focus, the alignment card and the PSF, side by side.
    window.set_analysis_mode(Mode.SUMMARY)
    for panel in (window.focal_rays_panel, window.alignment_card_panel, window.psf_panel):
        window.show_tab(panel)
    settle(app, window)

    if stills:
        for number, scene in enumerate(clip):
            draw(app, window, scene[0]).save(str(output_dir / f"{NAME}-still-{number}.png"))
        return

    frames = Path(tempfile.mkdtemp())
    drawn: dict[Frame, QPixmap] = {}
    last: Frame | None = None
    for number, frame in enumerate(frame for scene in clip for frame in scene):
        if frame not in drawn or (last is not None and frame.lens_z is None and last.lens_z is not None):
            drawn[frame] = draw(app, window, frame)
        last = frame
        drawn[frame].save(str(frames / f"{number:04d}.png"))
        if number == 0:
            drawn[frame].save(str(output_dir / f"{NAME}.png"))
    # The window is left open: closing a changed design asks whether to save it, and would wait for ever.

    subprocess.run(
        ["ffmpeg", "-y", "-loglevel", "error", "-framerate", str(FRAMES_PER_SECOND), "-i", str(frames / "%04d.png"),
         "-vf", "scale=trunc(iw/2)*2:trunc(ih/2)*2", "-c:v", "libx264", "-preset", "slow", "-crf", "24",
         "-pix_fmt", "yuv420p", "-movflags", "+faststart", "-an", str(output_dir / f"{NAME}.mp4")],
        check=True,
    )
    print("wrote", NAME)


if __name__ == "__main__":
    main(Path(sys.argv[1]), "stills" in sys.argv[2:])
