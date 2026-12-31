"""Pictures of the window for the rows under the examples on seidel-lens.html.

Each picture is the side view with one analysis plot under it. The pictures are
img/seidel-shot-*.png. Run from the RayCrafter repository (no display is needed):

    cd path/to/raycrafter
    uv run python path/to/raycrafter-docs/scripts/make_seidel_shots.py
"""

import os
import sys
import tempfile
from pathlib import Path

os.environ["QT_QPA_PLATFORM"] = "offscreen"
os.environ["QT_SCALE_FACTOR"] = "2"  # sharp when opened full size

from PyQt6.QtCore import QPoint, Qt
from PyQt6.QtGui import QColor, QPainter, QPixmap
from PyQt6.QtWidgets import QApplication

from raycrafter import Bench
from raycrafter.gui.analysis_modes import Mode
from raycrafter.gui.main_window import MainWindow
from raycrafter.gui.style import force_light_colour_scheme

IMG = Path(__file__).resolve().parent.parent / "img"
WINDOW_SIZE = (1150, 780)
TERMS = ["w040", "w131", "w222", "w220", "w311"]
# plot name: (the analysis mode, the window's plot panel)
PLOTS = {
    "spot": (Mode.RAYS, "spot_panel"),
    "fan": (Mode.RAYS, "ray_fan_panel"),
    "wavefront": (Mode.FIELD, "quality_panel"),
}


def shoot(app, window, bench, name, plot, limit, field=0):
    """Show ``bench``'s design in the window and save the side view above ``plot``.

    ``limit`` is the plot's scale, the same for every picture of a row: um either side of zero
    for a spot or ray fan, the largest RMS wavefront in waves for "wavefront".
    """
    bench.select_field(field)
    with tempfile.TemporaryDirectory() as folder:
        path = Path(folder) / "shot.raycrafter"
        bench.save_project(str(path))
        window.model.load_project(str(path))
        window.files.show_replaced_design()
    mode, panel_name = PLOTS[plot]
    panel = getattr(window, panel_name)
    window.set_analysis_mode(mode)
    window.show_tab(panel)
    if plot == "wavefront":
        panel.choose("RMS wavefront")
    window.update_timer.stop()
    window.slow_timer.stop()
    window.recompute_and_redraw()
    window.update_slow_plots()
    for _ in range(10):
        app.processEvents()
    if plot == "wavefront":
        panel.shown_plot().setYRange(0, limit, padding=0.02)
    elif plot == "fan":
        getattr(panel, "plot_widget", panel).setYRange(-limit, limit, padding=0)
    else:
        getattr(panel, "plot_widget", panel).setRange(xRange=(-limit, limit), yRange=(-limit, limit), padding=0)
    app.processEvents()
    top, bottom = window.side_view.grab(), panel.grab()
    ratio = top.devicePixelRatio()
    width = bottom.width()
    top = top.scaledToWidth(width, Qt.TransformationMode.SmoothTransformation)
    picture = QPixmap(width, top.height() + bottom.height())
    picture.fill(QColor("white"))
    top.setDevicePixelRatio(1)
    bottom.setDevicePixelRatio(1)
    painter = QPainter(picture)
    painter.drawPixmap(QPoint(0, 0), top)
    painter.drawPixmap(QPoint(0, top.height()), bottom)
    painter.end()
    picture.save(str(IMG / f"seidel-shot-{name}.png"))
    print(name, picture.width(), picture.height(), ratio)


def lens_bench(**terms):
    """The lens of example 1: f = 100 mm, filled by beams at 0 and 5 degrees."""
    bench = Bench(empty=True)
    bench.add_field(angle_deg=5.0)
    bench.select_field(0)
    lens = bench.add_aberrated_lens(100.0, diameter_mm=25.4, fill=True)
    bench.set_lens_aberrations(lens.index, **{f"{k}_waves": terms.get(k, 0.0) for k in TERMS})
    return bench, lens


def pair_bench(gap_mm):
    """Example 3."""
    bench = Bench(empty=True)
    bench.set_field(0, diameter_mm=50.8, wavelength_nm=550.0)
    bench.add_field(angle_deg=1.5)
    bench.add_field(angle_deg=3.0)
    bench.select_field(0)
    lens = bench.add_aberrated_lens(
        200.0, diameter_mm=50.8, w040_waves=1.0, w222_waves=1.0, fill=True
    )
    if gap_mm is not None:
        bench.add_aberrated_lens(
            1e6, front_z_mm=lens.front_z_mm + gap_mm, diameter_mm=50.8, full_field_deg=3.0,
            w040_waves=-1.0, w222_waves=-1.0,
        )
    bench.autofocus("wavefront")
    return bench


def corrected_bench(part, corrected):
    """Example 4: a real lens, alone or behind a corrector with minus its Seidel terms."""
    bench = Bench(empty=True)
    real = bench.add_lens(part)
    bench.set_field(0, diameter_mm=25.4, wavelength_nm=550.0)
    bench.add_field(angle_deg=0.5)
    bench.add_field(angle_deg=1.0)
    bench.select_field(0)
    bench.set_stop(real.index)
    bench.autofocus("wavefront")
    if corrected:
        terms = bench.seidel().wavefront_coefficients_waves
        bench.add_aberrated_lens(
            1e6, front_z_mm=real.front_z_mm - 1.0, diameter_mm=25.4, full_field_deg=1.0,
            **{f"{name.lower()}_waves": -value for name, value in terms.items()},
        )
        bench.autofocus("wavefront")
    return bench


def stop_bench(distance_mm):
    """Example 5."""
    bench, lens = lens_bench()
    bench.set_lens_aberrations(lens.index, w040_waves=1.0)
    if distance_mm:
        stop = bench.add_aperture(front_z_mm=lens.front_z_mm - distance_mm, diameter_mm=25.4)
        bench.set_stop(stop.index)
        bench.set_fields_fill_stop(True)
    bench.autofocus()
    return bench


def main():
    app = QApplication(sys.argv)
    force_light_colour_scheme(app)
    window = MainWindow()
    window.resize(*WINDOW_SIZE)
    window.show()

    for term in TERMS:
        bench, _ = lens_bench(**{term: 1.0})
        bench.autofocus()
        shoot(app, window, bench, f"term-{term}", "fan", 30, field=1)

    for name, fill in (("filled", True), ("small", False)):
        bench = Bench(empty=True)
        bench.add_aberrated_lens(
            100.0, w040_waves=1.0, w131_waves=0.5, w222_waves=0.25, fill=True
        )
        bench.set_fields_fill_stop(fill)
        bench.autofocus()
        shoot(app, window, bench, f"fill-{name}", "fan", 15)

    for name, terms in (
        ("w040", {"w040": 1}), ("w131", {"w131": 1}), ("both", {"w040": 1, "w131": 1}),
        ("balanced", {"w040": 1, "w220": -1}),
    ):
        bench, lens = lens_bench(**terms)
        bench.set_image_z(lens.front_z_mm + 100.0)
        shoot(app, window, bench, f"add-{name}", "spot", 30, field=1)

    for name, gap in (("alone", None), ("contact", 0.0), ("apart", 10.0)):
        shoot(app, window, pair_bench(gap), f"cancel-{name}", "wavefront", 0.3)

    for name, part, limit in (("singlet", "LA1509-A", 1.2), ("doublet", "AC254-100-A", 0.25)):
        for state, corrected in (("before", False), ("after", True)):
            bench = corrected_bench(part, corrected)
            shoot(app, window, bench, f"correct-{name}-{state}", "wavefront", limit)

    for distance in (0, 10, 25, 50):
        shoot(app, window, stop_bench(distance), f"stop-{distance}", "spot", 20, field=1)


if __name__ == "__main__":
    main()
