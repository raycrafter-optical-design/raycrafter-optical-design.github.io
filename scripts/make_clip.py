"""Record the clip that opens the home page's carousel, about 25 seconds long:

1. one achromat, in focus; a second appears and slides until the beam leaves collimated;
2. the beam swings up and down three times;
3. a 50 mm plano-convex lens appears and the image plane moves to its focus;
4. the beam swings once more, with the spot diagram and the ray fan following;
5. the Field plots: the alignment card, field curvature and RMS spot, with the beam all but on the axis;
6. the beam moves well off the axis, once.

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
from dataclasses import dataclass, replace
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
SECOND = FRAMES_PER_SECOND
BEAM_MM = 5.0
TILT_DEG = 2.0  # the beam's swing, up and down
FAR_TILT_DEG = 2.5  # and its last move, well off the axis
# The Field plots sweep the beam from the axis to its own angle, so exactly on the axis they have
# nothing to draw: field curvature is greyed. This is near enough the axis to look centred on the card.
NEAR_AXIS_DEG = 0.3
FIRST_LENS, SECOND_LENS, FOCUSING_LENS = "AC254-050-A", "AC254-100-A", "LA1131-A"  # LA1131-A: f = 50 mm
SECOND_FROM_Z = 300.0  # where the second achromat appears, before it slides to collimate the beam
FOCUSING_Z = 300.0  # the front of the focusing lens
IMAGE_Z = 400.0  # the image plane while the light is collimated
VIEW_Z = (70.0, 445.0)  # the side view keeps this range throughout


@dataclass(frozen=True)
class Frame:
    """What one frame shows. Frames that are equal are drawn once."""

    image_z: float
    second_z: float | None = None  # the second achromat's front, None before it is added
    focusing: bool = False  # whether the focusing lens is on the bench
    angle_deg: float = 0.0
    field_plots: bool = False  # the Field plots (card, field curvature, RMS spot), not the Rays plots


@dataclass(frozen=True)
class Places:
    """Positions found by tracing the design (mm)."""

    first_focus_z: float  # the focus of the first achromat alone
    collimated_z: float  # the second achromat's front when the beam leaves collimated
    focus_z: float  # the focus of all three lenses


def eased(start: float, end: float, count: int) -> list[float]:
    """``count`` values from start to end, slow at both ends."""
    return [start + (end - start) * (1 - math.cos(math.pi * step / (count - 1))) / 2 for step in range(count)]


def swing(extent: float, count: int) -> list[float]:
    """From 0 up to ``extent``, down to minus it and back to 0, in about ``count`` values."""
    return eased(0.0, extent, count // 4) + eased(extent, -extent, count // 2) + eased(-extent, 0.0, count // 4)


def scenes(places: Places) -> list[list[Frame]]:
    """The clip, scene by scene."""
    alone = Frame(places.first_focus_z)
    expander = Frame(IMAGE_Z, places.collimated_z)
    unfocused = replace(expander, focusing=True)
    focused = replace(unfocused, image_z=places.focus_z)
    card = replace(focused, field_plots=True, angle_deg=NEAR_AXIS_DEG)
    return [
        [alone] * round(1.5 * SECOND),  # one achromat, in focus
        [Frame(IMAGE_Z, SECOND_FROM_Z)] * round(0.6 * SECOND),  # a second appears
        [Frame(IMAGE_Z, z) for z in eased(SECOND_FROM_Z, places.collimated_z, round(1.6 * SECOND))],  # and slides
        [expander] * round(0.8 * SECOND),  # until the beam is collimated
        [replace(expander, angle_deg=angle) for angle in swing(TILT_DEG, 40) * 3],  # the beam up and down
        [expander] * SECOND,
        [unfocused] * round(0.7 * SECOND),  # the focusing lens appears
        [replace(unfocused, image_z=z) for z in eased(IMAGE_Z, places.focus_z, round(1.2 * SECOND))],  # focus
        [focused] * SECOND,
        [replace(focused, angle_deg=angle) for angle in swing(TILT_DEG, 64)],  # up and down: spot and ray fan
        [focused] * SECOND,
        [card] * round(1.6 * SECOND),  # the alignment card, field curvature and RMS spot
        [replace(card, angle_deg=angle) for angle in eased(NEAR_AXIS_DEG, FAR_TILT_DEG, round(1.5 * SECOND))],  # off the axis
        [replace(card, angle_deg=FAR_TILT_DEG)] * round(1.6 * SECOND),
    ]


def build_first(model) -> None:
    """A narrow beam and the first achromat."""
    model.set_field_value(0, "diameter_mm", BEAM_MM)
    model.add_lens(FIRST_LENS)


def show(window_or_model, frame: Frame) -> None:
    """Put the design in the state of ``frame``. Lenses are only ever added, never taken away."""
    model = getattr(window_or_model, "model", window_or_model)
    elements = model.state.elements
    model.set_field_value(0, "angle_deg", frame.angle_deg)
    if frame.second_z is not None:
        if len(elements) < 2:
            model.set_image_z(IMAGE_Z)  # out of the way of the new lens
            model.insert_lens(SECOND_LENS, frame.second_z)
            model.flip_lens(1)  # its curved side to the collimated light
        elements[1].z = frame.second_z
    if frame.focusing and len(elements) < 3:
        model.insert_lens(FOCUSING_LENS, FOCUSING_Z)
    model.set_image_z(frame.image_z)


def find_places() -> Places:
    """Trace a design of its own to find the foci and the collimating position."""
    from raycrafter.core.model import OpticalModel

    model = OpticalModel()
    model.new_design()
    build_first(model)
    first_focus_z = model.autofocus(move_source=False)
    show(model, Frame(IMAGE_Z, SECOND_FROM_Z))
    model.apply_gap_optimisation(model.optimise_gap(0, "collimate"))
    collimated_z = model.state.elements[1].z
    show(model, Frame(IMAGE_Z, collimated_z, focusing=True))
    return Places(first_focus_z, collimated_z, model.autofocus(move_source=False))


def show_plots_for(window: MainWindow, frame: Frame) -> None:
    """The Rays plots (spot, ray fan, through-focus) or the Field plots (card, field curvature
    zeroed on the axial focus, RMS spot against field angle)."""
    if frame.field_plots:
        window.set_analysis_mode(Mode.FIELD)
        window.curvature_panel.zero_checkbox.setChecked(True)
        window.quality_panel.choose("RMS spot")
        panels = (window.alignment_card_panel, window.curvature_panel, window.quality_panel)
    else:
        window.set_analysis_mode(Mode.RAYS)
        panels = (window.spot_panel, window.ray_fan_panel, window.through_focus_panel)
    for panel in panels:
        window.show_tab(panel)


def draw(app: QApplication, window: MainWindow, frame: Frame) -> QPixmap:
    show(window, frame)
    show_plots_for(window, frame)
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

    clip = scenes(find_places())
    window = new_window(app)
    build_first(window.model)
    redraw_design(app, window)

    if stills:
        for number, scene in enumerate(clip):
            draw(app, window, scene[0]).save(str(output_dir / f"{NAME}-still-{number}.png"))
        return

    frames = Path(tempfile.mkdtemp())
    drawn: dict[Frame, QPixmap] = {}
    for number, frame in enumerate(frame for scene in clip for frame in scene):
        if frame not in drawn:
            drawn[frame] = draw(app, window, frame)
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
