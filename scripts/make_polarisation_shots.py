"""Render the pictures of polarisation.html (img/polarisation*.png), without a visible display.

Run from the RayCrafter repository so that its environment is used:

    cd path/to/raycrafter
    QT_SCALE_FACTOR=2 QT_QPA_PLATFORM=offscreen uv run python \
        path/to/raycrafter-docs/scripts/make_polarisation_shots.py path/to/raycrafter-docs/img

The benches are those of the page's two examples. The numbers the page states are printed.
"""

import sys
import tempfile
from pathlib import Path

from PyQt6.QtCore import QPoint, QRect, QSettings, QTimer
from PyQt6.QtWidgets import QAbstractButton, QApplication

from make_screenshots import (
    area_of,
    new_window,
    redraw_design,
    save,
    save_detail,
    settle,
    show_plots,
    show_whole,
    with_menus,
)
from raycrafter.core import user_parts
from raycrafter.gui import analysis_modes
from raycrafter.gui.analysis_modes import Mode
from raycrafter.gui.main_window import MainWindow
from raycrafter.gui.style import app_palette, force_light_colour_scheme
from raycrafter.gui.tool_palette import Tool


def status(window: MainWindow) -> None:
    """Print what the status bar says, to hold against the page's text."""
    print(
        "   status:",
        window.collection_readout.text() if window.collection_readout.isVisible() else "",
        "|",
        window.glass_readout.text(),
    )


def drawer_is_open(app: QApplication, window: MainWindow) -> None:
    """Let a drawer finish sliding out."""
    from PyQt6.QtTest import QTest

    QTest.qWait(1000)
    settle(app, window)


def choose_part(app: QApplication, window: MainWindow, tool: Tool, part_number: str) -> None:
    """Take a tool, search its drawer for a part and click it."""
    window.tools.choose_tool(tool)
    browser = window.polarisation_browser
    browser.search_box.setText(part_number)
    settle(app, window)
    assert browser.choose(part_number), f"{part_number} is not in the list"
    drawer_is_open(app, window)


def select_plate(app: QApplication, window: MainWindow, axis_deg: float) -> None:
    """Turn the wave plate (element 0) to an axis, leaving it selected as the reader would."""
    window.model.set_polarisation_plate(0, {"axis_deg": axis_deg})
    redraw_design(app, window)
    window.side_view.set_selected_element(None)
    window.side_view.set_selected_element(0)
    window.side_view.fit_to_design()
    settle(app, window)


def dim_a_laser(app: QApplication, output_dir: Path) -> None:
    """Example 1: a half-wave plate, a polarising cube (then a Glan-Taylor) and a detector."""
    window = new_window(app)
    model = window.model
    model.set_field_value(0, "wavelength_nm", 633.0)
    model.set_field_value(0, "diameter_mm", 5.0)
    model.set_source_polarisation("linear", 90.0)
    redraw_design(app, window)

    window.tools.choose_tool(Tool.ADD_FIELD)
    settle(app, window)
    save(window.field_editor, output_dir, "polarisation-source")
    window.tools.choose_tool(Tool.MOVE)

    # The button under Window, showing the half-wave plate, with its menu open
    window.tools.choose_tool(Tool.ADD_HALF_WAVE_PLATE)
    window.tools.choose_tool(Tool.MOVE)
    settle(app, window)
    palette = window.tool_palette
    button = palette.widgetForAction(palette.tool_actions[Tool.ADD_HALF_WAVE_PLATE])
    place = button.mapTo(window, QPoint(button.width() + 4, 0))
    picture, area = with_menus(
        app, window, place, (palette.polarisation_family_menu, "Add half-wave plate")
    )
    area = QRect(0, area.top() - 34, 296, 244)
    save_detail(picture, area, output_dir, "polarisation-menu")

    choose_part(app, window, Tool.ADD_HALF_WAVE_PLATE, "WPH10M-633")
    save(window, output_dir, "polarisation-drawer")
    window.tools.choose_tool(Tool.MOVE)

    choose_part(app, window, Tool.ADD_BEAM_SPLITTER_CUBE, "PBS252")
    save(window.polarisation_browser, output_dir, "polarisation-drawer-cube")
    window.tools.choose_tool(Tool.MOVE)

    model.add_polarisation_part("WPH10M-633", front_z=39.1)
    model.add_polarisation_part("PBS252", front_z=67.3)
    model.set_detector(shape="round", diameter_mm=10.0)
    model.set_image_z(139.9)
    redraw_design(app, window)
    show_plots(window, Mode.FIELD, window.alignment_card_panel)

    for axis_deg, name in ((0.0, "0"), (22.5, "225"), (45.0, "45")):
        select_plate(app, window, axis_deg)
        save(window, output_dir, f"polarisation-dim-{name}")
        status(window)

    select_plate(app, window, 22.5)
    window.collection_readout.click()
    dialog = window.collection_readout.dialog
    app.processEvents()
    dialog.resize(560, 560)
    app.processEvents()
    save(dialog, output_dir, "polarisation-detector-table")
    dialog.close()

    # With a Glan-Taylor polariser in place of the cube
    window.side_view.set_selected_element(None)
    model.delete_element(1)
    model.add_polarisation_part("GT10-A", front_z=71.95, settings={"axis_deg": 90.0})
    redraw_design(app, window)
    select_plate(app, window, 22.5)
    save(window, output_dir, "polarisation-glan")
    status(window)
    window.hide()  # not close(): see CLAUDE.md


def light_coming_back(app: QApplication, output_dir: Path) -> None:
    """Example 2: a cube and a quarter-wave plate part the light a mirror sends back."""
    window = new_window(app)
    model, side_view = window.model, window.side_view
    model.set_source_polarisation("linear", 90.0)
    model.insert_element(model.make_cube(kind="polarising", z=50.0))
    redraw_design(app, window)
    side_view.set_selected_element(0)
    settle(app, window)
    save_bar(window, output_dir, "polarisation-cube-bar", 905)
    status(window)

    model.insert_element(model.make_polarisation_plate(z=85.4, kind="quarter_wave_plate"))
    redraw_design(app, window)
    side_view.set_selected_element(None)
    side_view.set_selected_element(1)
    settle(app, window)
    save_bar(window, output_dir, "polarisation-plate-bar", 930)

    model.add_lens("AC254-100-A")
    model.set_gap(1, 10.0)
    model.insert_element(model.make_mirror(model.state.elements[2].back_z + 97.14, incidence_deg=0.0))
    redraw_design(app, window)

    def picture_dialog_and_accept() -> None:
        dialog = app.activeModalWidget()
        assert dialog is not None, "the dialog should be open"
        show_whole(app, dialog)
        save(dialog, output_dir, "polarisation-dialog")
        next(
            b for b in dialog.findChildren(QAbstractButton) if b.text() == "Send the light back"
        ).click()

    side_view.set_selected_element(3)
    QTimer.singleShot(500, picture_dialog_and_accept)
    window.return_pass.ask()  # returns when the dialog is closed
    side_view.set_selected_element(None)
    window.statusBar().clearMessage()
    redraw_design(app, window)
    side_view.fit_to_design()
    settle(app, window)
    save(side_view, output_dir, "polarisation-bench")

    last = len(model.state.elements) - 1
    model.add_lens("AC254-150-A")
    model.set_gap(last, 40.0)
    model.autofocus()
    redraw_design(app, window)
    side_view.fit_to_design()
    show_plots(window, Mode.SUMMARY)
    window.folded.show_folded()
    settle(app, window)
    save(window, output_dir, "polarisation")
    status(window)
    print("   image", model.state.image_z - model.state.elements[-1].back_z, "behind the lens")
    window.folded.show_straight()
    settle(app, window)

    model.set_polarisation_plate(1, {"axis_deg": 30.0})
    redraw_design(app, window)
    side_view.set_selected_element(1)
    side_view.fit_to_design()
    settle(app, window)
    save(window, output_dir, "polarisation-turned")
    status(window)

    model.set_polarisation_plate(1, {"axis_deg": 45.0})
    redraw_design(app, window)
    window.glass_readout.click()
    dialog = window.glass_readout.dialog
    app.processEvents()
    dialog.resize(1080, 760)
    settle(app, window)
    save(dialog, output_dir, "polarisation-table")
    dialog.close()

    model.set_source_polarisation("linear", 45.0)
    model.set_polarisation_plate(1, {"axis_deg": 22.5})
    redraw_design(app, window)
    status(window)
    bar = window.statusBar()
    left = window.glass_readout.mapTo(window, QPoint(0, 0)).x()
    top = bar.mapTo(window, QPoint(0, 0)).y()
    area = QRect(window.width() - 495, top, 495, window.height() - top)
    print("   readout from x", left)
    save_detail(window.grab(), area.adjusted(0, window.height() - top - 39, 0, 0), output_dir, "polarisation-range")
    window.hide()


def save_bar(window: MainWindow, output_dir: Path, name: str, width: int) -> None:
    """The settings in the context bar over the side view."""
    top = area_of(window, window.tools.bar, margin=0).top()
    save_detail(window.grab(), QRect(76, max(top, 22), width, 52), output_dir, name)


def main(output_dir: Path) -> None:
    # Settings and a parts folder of its own, as make_screenshots.py has.
    settings = str(Path(tempfile.mkdtemp()) / "window_settings.ini")
    analysis_modes.window_settings = lambda: QSettings(settings, QSettings.Format.IniFormat)
    parts = Path(tempfile.mkdtemp())
    user_parts.default_parts_folder = lambda: parts
    app = QApplication(sys.argv)
    force_light_colour_scheme(app)
    app.setPalette(app_palette())
    dim_a_laser(app, output_dir)
    light_coming_back(app, output_dir)


if __name__ == "__main__":
    main(Path(sys.argv[1]))
