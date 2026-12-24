"""Record the home page's short clip: a lens slid along the axis, with the rays and plots following.

Run from the RayCrafter repository so that its environment is used (ffmpeg must be installed):

    cd path/to/raycrafter
    QT_SCALE_FACTOR=1.5 QT_QPA_PLATFORM=offscreen uv run python path/to/raycrafter-docs/scripts/make_clip.py \
        path/to/raycrafter-docs/img

It writes ``drag-lens.mp4`` and its first frame, ``drag-lens.png``, shown before the clip plays and
instead of it for readers who ask for reduced motion. No display is needed.
"""

import math
import subprocess
import sys
import tempfile
from pathlib import Path

from PyQt6.QtCore import QSettings
from PyQt6.QtWidgets import QApplication

from make_screenshots import new_window, redraw_design, settle, show_plots, two_lenses
from raycrafter.core import user_parts
from raycrafter.gui import analysis_modes
from raycrafter.gui.analysis_modes import Mode
from raycrafter.gui.style import app_palette, force_light_colour_scheme

NAME = "drag-lens"
FRAMES_PER_SECOND = 24
START_GAP_MM, END_GAP_MM = 30.0, 75.0
MOVE_FRAMES = 44  # one way
HOLD_FRAMES = 14  # still, at each end


def gaps() -> list[float]:
    """The gap between the lenses in each frame: out, hold, back, hold, eased at both ends."""
    out = [
        START_GAP_MM + (END_GAP_MM - START_GAP_MM) * (1 - math.cos(math.pi * step / (MOVE_FRAMES - 1))) / 2
        for step in range(MOVE_FRAMES)
    ]
    return out + [END_GAP_MM] * HOLD_FRAMES + out[::-1] + [START_GAP_MM] * HOLD_FRAMES


def main(output_dir: Path) -> None:
    settings = str(Path(tempfile.mkdtemp()) / "window_settings.ini")
    analysis_modes.window_settings = lambda: QSettings(settings, QSettings.Format.IniFormat)
    parts = Path(tempfile.mkdtemp())
    user_parts.default_parts_folder = lambda: parts
    app = QApplication(sys.argv)
    force_light_colour_scheme(app)
    app.setPalette(app_palette())

    window = new_window(app)
    two_lenses(window)
    redraw_design(app, window)
    show_plots(window, Mode.RAYS, window.spot_panel)
    settle(app, window)

    frames = Path(tempfile.mkdtemp())
    for number, gap_mm in enumerate(gaps()):
        # The image plane keeps its distance behind the second lens, so the focus leaves it and returns.
        window.model.set_gap(0, gap_mm)
        redraw_design(app, window)
        picture = window.grab()
        picture.save(str(frames / f"{number:04d}.png"))
        if number == 0:
            picture.save(str(output_dir / f"{NAME}.png"))
    # The window is left open: closing a changed design asks whether to save it, and would wait for ever.

    subprocess.run(
        ["ffmpeg", "-y", "-loglevel", "error", "-framerate", str(FRAMES_PER_SECOND), "-i", str(frames / "%04d.png"),
         "-vf", "scale=trunc(iw/2)*2:trunc(ih/2)*2", "-c:v", "libx264", "-preset", "slow", "-crf", "24",
         "-pix_fmt", "yuv420p", "-movflags", "+faststart", "-an", str(output_dir / f"{NAME}.mp4")],
        check=True,
    )
    print("wrote", NAME)


if __name__ == "__main__":
    main(Path(sys.argv[1]))
