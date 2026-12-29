"""Render the screenshots used in the documentation, without needing a visible display.

Run from the RayCrafter repository so that its environment is used:

    cd path/to/raycrafter
    QT_SCALE_FACTOR=2 QT_QPA_PLATFORM=offscreen uv run python path/to/raycrafter-docs/scripts/make_screenshots.py \
        path/to/raycrafter-docs/img [NAME ...]

NAME picks some of the pictures (``PICTURES``, e.g. ``seidel``); with none, all are made.

The 3D view has no picture: OpenGL cannot be drawn off screen. The comparison of named
designs and the report's Seidel card are web pages, so this script only writes them (to
``comparison.html`` and ``seidel_card.html`` in the system's temporary folder); picture them
with a headless browser, for example:

    chrome --headless --window-size=1100,1000 --screenshot=img/comparison.png comparison.html
    chrome --headless --hide-scrollbars --window-size=1000,385 --virtual-time-budget=3000 \
        --screenshot=img/seidel-card.png seidel_card.html

The page on tolerancing takes two names. ``tolerancing`` draws its dialog and its bench. Its reports
come from ``tolerancing-runs``, made only when named: two analyses of 500 builds each, some 10
minutes. That writes the plots, and in the temporary folder ``tolerancing_tube.html`` and
``tolerancing_scan.html`` (the reports) with their numbers in ``.json`` files of the same names. The
picture of the top of the report is then

    chrome --headless --hide-scrollbars --force-device-scale-factor=2 --window-size=1180,1120 \
        --virtual-time-budget=5000 --screenshot=img/tolerancing-report.png tolerancing_tube.html

``img/tolerancing-errors.png`` is the card "Which errors cost most" of ``tolerancing_scan.html``, cut
out of the same kind of picture made 2660 high.

The page on finding lenses takes two names as well. ``finding-lenses`` draws all its pictures from one
search that was kept, ``scripts/finding_lenses_search.json.gz``: under a minute. ``finding-lenses-search``,
made only when named, does that search again and keeps it: one to two minutes. Do that first where
the words of the result have changed, as they are kept with it.
"""

import gc
import gzip
import json
import sys
import tempfile
import time
from pathlib import Path

from PyQt6.QtCore import QEvent, QPoint, QPointF, QRect, QSettings, Qt, QTimer
from PyQt6.QtGui import QPainter, QPixmap
from PyQt6.QtTest import QTest
from PyQt6.QtWidgets import QAbstractButton, QApplication, QMessageBox

from raycrafter import Bench
from raycrafter.core import user_parts
from raycrafter.core.examples import two_photon_cousa
from raycrafter.core.objective import AplanaticObjective
from raycrafter.core.placement import make_lens
from raycrafter.core.search_report import (
    progress_from_plain,
    progress_to_plain,
    report_from_plain,
    report_to_plain,
)
from raycrafter.core.tolerance_advice import result_and_advice
from raycrafter.gui import analysis_modes
from raycrafter.gui.analysis_modes import Mode
from raycrafter.gui.docked_views import DockedView
from raycrafter.gui.main_window import MainWindow
from raycrafter.gui.search_actions import BETTER_LENS_ENTRY
from raycrafter.gui.style import app_palette, force_light_colour_scheme
from raycrafter.gui.tolerance_actions import ToleranceDialog
from raycrafter.gui.tool_palette import Tool
from raycrafter.report import tolerance_figures
from raycrafter.report.comparison import ComparedDesign, build_comparison_html


def settle(app: QApplication, window: MainWindow) -> None:
    """Let pending timers and redraws finish, including the slow analysis plots."""
    # Twice: the first pass lays out the widgets, the second draws at their final sizes.
    for _ in range(2):
        window.update_timer.stop()
        window.slow_timer.stop()
        window.recompute_and_redraw()
        window.update_slow_plots()
        for _ in range(5):
            app.processEvents()
        # Widgets replaced by new ones go only when their deferred deletion is handled.
        app.sendPostedEvents(None, QEvent.Type.DeferredDelete)


def save(widget, output_dir: Path, name: str) -> None:
    """Save a screenshot of one widget as a PNG."""
    widget.grab().save(str(output_dir / f"{name}.png"))
    print("wrote", name)


def show_whole(app: QApplication, dialog) -> None:
    """Give a dialog the size it asks for: Qt opens one no larger than two thirds of the screen, and
    the off-screen display is small."""
    width = dialog.sizeHint().width()
    dialog.resize(width, max(dialog.sizeHint().height(), dialog.layout().totalHeightForWidth(width)))
    app.processEvents()


def save_detail(picture: QPixmap, area: QRect, output_dir: Path, name: str) -> None:
    """Save part of a picture; ``area`` is in the widget's own pixels, not the screen's."""
    ratio = picture.devicePixelRatio()
    scaled = QRect(*(round(value * ratio) for value in area.getRect()))
    picture.copy(scaled).save(str(output_dir / f"{name}.png"))
    print("wrote", name)


def area_of(window: MainWindow, *widgets, margin: int = 6) -> QRect:
    """The part of the window that holds all these widgets, with a margin (px)."""
    area = QRect()
    for widget in widgets:
        area = area.united(QRect(widget.mapTo(window, QPoint(0, 0)), widget.size()))
    return area.adjusted(-margin, -margin, margin, margin).intersected(window.rect())


def pane_of(window: MainWindow, panel) -> QRect:
    """The part of the window that holds a plot with its heading."""
    return area_of(window, window.tabs_holding(panel), margin=0)


def point_on_bench(window: MainWindow, z: float, y: float) -> QPoint:
    """Where a point of the side view (mm) is in the window."""
    view = window.side_view
    scene = view.getPlotItem().vb.mapViewToScene(QPointF(z, y))
    return view.viewport().mapTo(window, view.mapFromScene(scene))


def with_menus(app: QApplication, window: MainWindow, place: QPoint, *menus) -> tuple[QPixmap, QRect]:
    """The window with a menu open at ``place``, and the area the menus cover. ``menus`` are
    (menu, text of its entry to highlight); each after the first is that entry's submenu.

    A menu is a window of its own, so it is drawn onto the window's picture.
    """
    picture, area = window.grab(), QRect()
    for menu, text in menus:
        entry = next(action for action in menu.actions() if action.text() == text)
        menu.popup(window.mapToGlobal(place))
        menu.setActiveAction(entry)
        app.processEvents()
        painter = QPainter(picture)
        painter.drawPixmap(place, menu.grab())
        painter.end()
        area = area.united(QRect(place, menu.size()))
        place = place + QPoint(menu.width() - 4, menu.actionGeometry(entry).top() - 4)
    for menu, _text in reversed(menus):
        menu.close()
    app.processEvents()
    return picture, area


def save_examples_menu(app: QApplication, window: MainWindow, example: str, output_dir: Path, name: str) -> None:
    """Help > Examples, open at one example."""
    bar = window.menuBar()
    help_place = bar.mapTo(window, bar.actionGeometry(window.help_menu.menuAction()).bottomLeft())
    examples = next(action for action in window.help_menu.actions() if action.text() == "Examples")
    picture, area = with_menus(
        app, window, help_place, (window.help_menu, "Examples"), (examples.menu(), example)
    )
    area = area.adjusted(-60, -24, 16, 12).intersected(window.rect())
    save_detail(picture, area, output_dir, name)


def save_replace_menu(app: QApplication, window: MainWindow, index: int, output_dir: Path, name: str) -> None:
    """A lens's menu, open at "Replace with same f…"."""
    place = point_on_bench(window, window.model.state.elements[index].z + 3.0, 4.0)
    menu = window.build_element_menu(index)
    picture, area = with_menus(app, window, place, (menu, "Replace with same f…"))
    save_detail(picture, area.adjusted(-220, -110, 60, 12).intersected(window.rect()), output_dir, name)


def save_status(window: MainWindow, output_dir: Path, name: str, width: int, right: bool = False) -> None:
    """The left or right end of the bar along the bottom of the window, ``width`` px of it."""
    left = window.width() - width if right else 44
    top = window.focus_button.mapTo(window, QPoint(0, 0)).y() - 9
    save_detail(window.grab(), QRect(left, top, width, window.height() - top), output_dir, name)


def replace_lens(app: QApplication, window: MainWindow, index: int, part_number: str) -> None:
    """Replace a lens and refocus, as the walkthroughs do."""
    window.model.replace_lens(index, window.model.make_lens(part_number))
    window.model.autofocus()
    redraw_design(app, window)


def wait_for(app: QApplication, job, seconds: float = 40.0) -> None:
    """Let a plot worked out on a thread (a ``PhantomJob``) finish and be drawn."""
    end = time.monotonic() + seconds
    while job.busy and time.monotonic() < end:
        app.processEvents()
        time.sleep(0.02)
    assert not job.busy, "the plot is still being worked out"
    for _ in range(5):
        app.processEvents()


def new_window(app: QApplication) -> MainWindow:
    """A shown window with an empty bench and one 10 mm beam (File > New), kept at its usual
    size."""
    window = MainWindow()
    window.resize(1280, 840)
    window.model.new_design()
    window.side_view.rebuild_element_graphics()
    window.show()
    app.processEvents()
    return window


def redraw_design(app: QApplication, window: MainWindow) -> None:
    """Draw a design that was changed through the model, behind the window's back."""
    window.side_view.rebuild_element_graphics()
    window.field_editor.refresh()
    settle(app, window)


def add_paraxial_lens(model, focal_length_mm: float, z: float) -> None:
    """Put an ideal thin lens on the bench at z (mm)."""
    model.insert_element(model.make_paraxial_lens(focal_length_mm, z))


def show_plots(window: MainWindow, mode: Mode, *panels) -> None:
    """Switch to an analysis mode and bring these plots to the front of their panes."""
    window.set_analysis_mode(mode)
    for panel in panels:
        window.show_tab(panel)


def two_lenses(window: MainWindow) -> None:
    """Two achromats and two beams, at 0 and 3 degrees, coloured by angle."""
    model = window.model
    model.add_lens("AC254-100-A")
    model.add_lens("AC254-050-A")
    model.set_gap(0, 30.0)
    model.add_field()
    model.state.fields[1].angle_deg = 3.0
    model.set_colour_rule("angle")
    model.select_field(0)
    model.autofocus()


def main_window_pictures(app: QApplication, output_dir: Path) -> None:
    """The main window, and the panels its tools and menus show."""
    window = new_window(app)
    window.model.new_design_from_example("Galilean telescope")
    redraw_design(app, window)
    window.side_view.fit_to_design()
    show_plots(window, Mode.SUMMARY, window.spot_panel, window.footprint_panel, window.psf_panel)
    settle(app, window)
    save(window, output_dir, "main-window")
    window.close()

    window = new_window(app)
    two_lenses(window)
    redraw_design(app, window)
    show_plots(window, Mode.RAYS, window.spot_panel)
    settle(app, window)
    save(window, output_dir, "rays-mode")
    show_plots(window, Mode.SUMMARY)

    window.tools.choose_tool(Tool.ADD_FIELD)
    window.model.select_field(1)
    window.field_editor.refresh()
    settle(app, window)
    save(window.field_editor, output_dir, "field-panel")
    window.tools.choose_tool(Tool.MOVE)

    window.tools.choose_tool(Tool.ADD_CATALOGUE_LENS)
    window.lens_browser.search_box.setText("AC254-1")
    settle(app, window)
    save(window, output_dir, "lens-browser")
    window.tools.choose_tool(Tool.MOVE)

    window.model.add_aperture(diameter_mm=8.0)
    window.model.autofocus()
    redraw_design(app, window)
    window.docked.show_view(DockedView.BENCH)
    settle(app, window)
    save(window, output_dir, "bench-viewer")
    window.docked.show_view(DockedView.PLOTS)


def gap_pictures(app: QApplication, output_dir: Path) -> None:
    """The side view with a source plane, a Plossl pair and locked gaps."""
    window = new_window(app)
    model = window.model
    model.add_lens("AC254-200-A")
    model.add_lens("AC254-150-A")
    model.set_gap(0, 90.0)
    model.make_plossl(1)
    model.set_source_gap_locked(False)
    model.set_source_gap(60.0)
    model.autofocus()
    model.set_gap_locked(2, True)  # the gap to the image plane
    redraw_design(app, window)
    save(window.side_view, output_dir, "gaps")


def gaps_window_pictures(app: QApplication, output_dir: Path) -> None:
    """"Gaps and assemblies": two achromats that are to relay an object at 1x in less than 300 mm,
    and the window "Optimise several gaps" with what it found."""
    window = new_window(app)
    window.lock_focus_button.setChecked(False)  # the example starts out of focus
    model = window.model
    model.set_finite_object(True)
    model.state.fields[0].numerical_aperture = 0.05
    model.add_field()
    model.state.fields[1].height_y_mm = 2.0
    model.select_field(0)
    model.set_colour_rule("auto")
    model.add_lens("AC254-100-A")
    model.flip_lens(0)
    model.add_lens("AC254-100-A")
    model.set_source_gap(70.0)
    model.set_gap(0, 100.0)
    model.set_gap(1, 70.0)
    redraw_design(app, window)

    window.show_gaps_window()
    gaps = window.gaps_window
    gaps.magnification_box.setValue(1.0)
    gaps.longest_box.setValue(300.0)
    settle(app, window)
    gaps.optimise_button.click()
    end = time.monotonic() + 600
    while gaps.is_running and time.monotonic() < end:
        app.processEvents()
        time.sleep(0.05)
    assert gaps.result is not None, gaps.last_words or "the search is still running"
    print([(gap["before_mm"], gap["after_mm"]) for gap in gaps.result["gaps"]])
    print(gaps.message.text())
    show_whole(app, gaps)
    save(gaps, output_dir, "gaps-window")
    gaps.close()  # ends its worker process; the main window is left open (see CLAUDE.md)
    window.hide()


def focal_point_pictures(app: QApplication, output_dir: Path) -> None:
    """A 4f relay with the second lens selected, so that its focal points are marked."""
    window = new_window(app)
    model = window.model
    add_paraxial_lens(model, 100.0, z=80.0)
    add_paraxial_lens(model, 150.0, z=330.0)
    model.state.image_z = 480.0
    redraw_design(app, window)
    window.side_view.set_selected_element(1)
    window.side_view.guide.update()
    app.processEvents()
    save(window.side_view, output_dir, "focal-points")


def stop_pictures(app: QApplication, output_dir: Path) -> None:
    """An aperture as the stop between two lenses, with the beams filling it.

    The stop is kept away from the first lens's focal plane, where a beam shrinks to a
    point and so cannot fill it.
    """
    window = new_window(app)
    model = window.model
    add_paraxial_lens(model, 100.0, z=50.0)
    add_paraxial_lens(model, 100.0, z=250.0)
    model.insert_element(model.make_aperture(100.0, diameter_mm=6.0))
    model.add_field()
    model.state.fields[1].angle_deg = 3.0
    model.set_colour_rule("angle")
    model.select_field(0)
    model.set_stop(1)
    model.set_fields_fill_stop(True)
    model.state.image_z = 350.0
    redraw_design(app, window)
    unfilled = [values for values in model.trace_fast().stop_values if values is None]
    assert not unfilled, "every beam should fill the stop"
    save(window.side_view, output_dir, "aperture-stop")


def detector_pictures(app: QApplication, output_dir: Path) -> None:
    """A defocused image plane with a detector smaller than the spots."""
    window = new_window(app)
    two_lenses(window)
    model = window.model
    model.state.image_z += 12.0
    model.set_detector(shape="rectangle", width_mm=4.0, height_mm=3.0)
    redraw_design(app, window)
    show_plots(window, Mode.RAYS, window.detector_panel)
    settle(app, window)
    window.side_view.detector.set_selected(True)
    window.tools.on_detector_selected(True)
    app.processEvents()
    save(window, output_dir, "detector")


def named_detector_pictures(app: QApplication, output_dir: Path) -> None:
    """"Detector and image surface": the PMT5101/M behind a lens, with its housing."""
    window = new_window(app)
    model = window.model
    model.add_lens("AC254-050-A")
    model.state.fields[0].diameter_mm = 8.0
    model.add_field()
    model.state.fields[1].angle_deg = 2.0
    model.set_colour_rule("angle")
    model.select_field(0)
    model.autofocus()
    model.set_detector(part_number="PMT5101/M")
    redraw_design(app, window)
    show_plots(window, Mode.RAYS, window.detector_panel)
    window.side_view.fit_to_design()
    settle(app, window)
    window.side_view.detector.set_selected(True)
    window.tools.on_detector_selected(True)
    settle(app, window)  # the bar lays itself out again
    save(window, output_dir, "detector-pmt")


def microscope_pictures(app: QApplication, output_dir: Path) -> None:
    """The basic microscope example with a real tube lens, showing grid distortion."""
    window = new_window(app)
    model = window.model
    model.new_design_from_example("Basic microscope")
    model.replace_lens(1, model.make_lens("AC254-200-A"))
    model.state.fields[1].height_y_mm = 0.8
    model.autofocus()
    redraw_design(app, window)
    show_plots(window, Mode.SUMMARY, window.spot_panel, window.distortion_panel, window.mtf_panel)
    settle(app, window)
    save(window, output_dir, "microscope")


def analysis_tab_pictures(app: QApplication, output_dir: Path) -> None:
    """The newer plot tabs: close-ups of the focus, the wavefront and colour."""
    window = new_window(app)
    model = window.model
    model.add_lens("LA1509-A")
    model.state.fields[0].diameter_mm = 8.0
    model.state.fields[0].wavelength_nm = 486.1
    for wavelength_nm in (587.6, 656.3):
        model.add_field()
        model.state.fields[-1].wavelength_nm = wavelength_nm
    model.select_field(1)
    model.autofocus()

    redraw_design(app, window)
    show_plots(window, Mode.WAVEFRONT, window.opd_fan_panel, window.psf_panel, window.mtf_panel)
    settle(app, window)
    save(window, output_dir, "wavefront")


def scan_system_pictures(app: QApplication, output_dir: Path) -> None:
    """The 4f scan system example: collimated output, back aperture and vignetting."""
    window = new_window(app)
    window.model.new_design_from_example("4f scan system")
    redraw_design(app, window)
    show_plots(
        window, Mode.FIELD, window.footprint_panel, window.curvature_panel, window.back_aperture_panel
    )
    window.side_view.fit_to_design()
    settle(app, window)
    save(window, output_dir, "scan-system")


def light_guide_pictures(app: QApplication, output_dir: Path) -> None:
    """The "Relay imaging an optical fibre" example, with its field panel and the image of the
    core in the spot diagram."""
    window = new_window(app)
    window.model.new_design_from_example("Relay imaging an optical fibre")
    window.tools.choose_tool(Tool.ADD_FIELD)
    redraw_design(app, window)
    window.side_view.fit_to_design()
    settle(app, window)
    save(window, output_dir, "light-guide")
    save(window.field_editor, output_dir, "light-guide-panel")
    window.tools.choose_tool(Tool.MOVE)


def phantom_pictures(app: QApplication, output_dir: Path) -> None:
    """The "Relay imaging a tissue phantom" example with the phantom's controls."""
    window = new_window(app)
    window.model.new_design_from_example("Relay imaging a tissue phantom")
    window.tools.choose_tool(Tool.ADD_FIELD)
    redraw_design(app, window)
    window.side_view.fit_to_design()
    settle(app, window)
    end = time.monotonic() + 40
    while window.phantom_results.is_computing and time.monotonic() < end:
        app.processEvents()
        time.sleep(0.02)
    save(window, output_dir, "phantom")
    window.tools.choose_tool(Tool.MOVE)


def objective_microscope(window: MainWindow, datasheet: bool) -> None:
    """A 20x microscope looking at a point that fills NA 0.8, and one 0.3 mm off the axis: the
    objective (f = 9 mm) is a datasheet objective, or else a paraxial lens of the same focal
    length; the tube lens is a paraxial lens of 180 mm."""
    model = window.model
    objective_z = model.state.source_z + 9.0
    if datasheet:
        objective = AplanaticObjective(9.0, 0.8, working_distance_mm=2.0)
        model.insert_element(model.make_objective(objective, z=objective_z))
    else:
        add_paraxial_lens(model, 9.0, objective_z)
    model.set_finite_object(True)
    model.state.fields[0].numerical_aperture = 0.8
    add_paraxial_lens(model, 180.0, objective_z + 60.0)
    model.add_field()
    model.state.fields[1].height_y_mm = 0.3
    model.set_colour_rule("auto")
    model.select_field(0)
    model.autofocus()


def objective_pictures(app: QApplication, output_dir: Path) -> None:
    """The datasheet objective: its tool's drawer, without and with a field limit, and the same
    microscope with it and with a paraxial lens in its place."""
    window = new_window(app)
    window.tools.choose_tool(Tool.ADD_OBJECTIVE)
    QTest.qWait(600)  # the drawer slides out
    settle(app, window)
    save(window, output_dir, "objective-drawer")
    kinds = window.objective_panel.kind_box
    kinds.setCurrentIndex(kinds.findText("Front aperture"))
    kinds.activated.emit(kinds.currentIndex())  # as if chosen with the mouse
    settle(app, window)
    save(window, output_dir, "objective-field-limit")
    window.tools.choose_tool(Tool.MOVE)

    for datasheet, name in ((True, "objective-microscope"), (False, "objective-paraxial")):
        window = new_window(app)
        objective_microscope(window, datasheet)
        redraw_design(app, window)
        window.side_view.fit_to_design()
        show_plots(window, Mode.SUMMARY, window.spot_panel, window.psf_panel)
        settle(app, window)
        save(window, output_dir, name)


def cousa_pictures(app: QApplication, output_dir: Path) -> None:
    """The Cousa from its published lenses and its black box, each in the example's scan engine; then
    1 mm of cover glass, before and after its correction collar is turned."""

    def show(window: MainWindow, name: str) -> None:
        window.panes.set_mode(Mode.WAVEFRONT, front=window.two_photon_panel)
        window.two_photon_panel.choose("Spot")
        settle(app, window)
        window.two_photon_panel.wait()
        settle(app, window)
        save(window, output_dir, name)

    def select(window: MainWindow, index: int) -> None:
        window.tools.select_element(window.model.state.elements[index])
        app.processEvents()

    for black_box, name in ((False, "cousa-lenses"), (True, "cousa-black-box")):
        window = new_window(app)
        window.model.state = two_photon_cousa()
        if black_box:
            box = window.model.catalog["Pacific Optica Cousa"]
            objective_z = window.model.state.elements[3].z
            window.model.state.elements[3] = make_lens(box, objective_z)
        window.model.autofocus()
        redraw_design(app, window)
        select(window, 3)
        show(window, name)

    window = new_window(app)
    window.model.state = two_photon_cousa()
    window.model.set_window(4, thickness_mm=1.0)
    redraw_design(app, window)
    select(window, 3)
    show(window, "cousa-collar-wrong")
    window.context_bar.collar_settings.best_button.click()
    show(window, "cousa-collar-turned")


def teaching_pictures(app: QApplication, output_dir: Path) -> None:
    """The teaching overlays on two paraxial lenses with a stop between them."""
    window = new_window(app)
    model = window.model
    add_paraxial_lens(model, 150.0, z=150.0)
    add_paraxial_lens(model, 100.0, z=250.0)
    model.insert_element(model.make_aperture(200.0, diameter_mm=14.0))
    model.add_field()
    model.state.fields[1].angle_deg = 5.0
    model.select_field(1)
    model.set_stop(1)
    model.autofocus()
    window.set_teaching_groups({"rays", "pupils"})
    redraw_design(app, window)
    save(window.side_view, output_dir, "teaching-rays")

    # Lenses closer together keep the focal points and principal planes apart in the picture.
    model.state.elements[0].z, model.state.elements[1].z = 150.0, 190.0
    model.state.elements[2].z = 230.0
    model.autofocus()
    window.set_teaching_groups({"cardinal", "lengths"})
    redraw_design(app, window)
    save(window.side_view, output_dir, "teaching-cardinal")


def vignetting_pictures(app: QApplication, output_dir: Path) -> None:
    """The vignetting plot of a design whose small second lens cuts off tilted beams."""
    window = new_window(app)
    model = window.model
    model.add_lens("AC254-100-A")
    model.add_lens("AC127-050-A")
    model.set_gap(0, 55.0)
    model.state.fields[0].diameter_mm = 12.0
    model.add_field()
    model.state.fields[1].angle_deg = 8.0
    model.select_field(0)
    model.autofocus()
    redraw_design(app, window)
    show_plots(window, Mode.FIELD, window.vignetting_panel)
    settle(app, window)
    save(window.vignetting_panel, output_dir, "vignetting")


def focus_notice_pictures(app: QApplication, output_dir: Path) -> None:
    """The bar that says a lens change took a plane off a focal point."""
    window = new_window(app)
    window.model.new_design_from_example("Basic microscope")
    redraw_design(app, window)
    window.model.replace_lens(0, window.model.make_paraxial_lens(9.0, z=0.0))
    redraw_design(app, window)
    assert window.focus_notice.isVisible(), "the notice should be showing"
    save(window, output_dir, "focus-notice")


def glass_pictures(app: QApplication, output_dir: Path) -> None:
    """The window of transmission and pulse dispersion, at 920 nm."""
    window = new_window(app)
    model = window.model
    model.add_lens("AC254-100-B")
    model.add_lens("AC254-050-B")
    model.state.fields[0].wavelength_nm = 920.0
    model.autofocus()
    redraw_design(app, window)
    window.glass_readout.show_dialog()
    settle(app, window)
    save(window.glass_readout.dialog, output_dir, "glass")
    window.glass_readout.dialog.close()


def image_simulation_pictures(app: QApplication, output_dir: Path) -> None:
    """A chessboard as a single plano-convex lens images it."""
    window = new_window(app)
    model = window.model
    model.add_lens("LA1509-A")
    model.state.fields[0].diameter_mm = 10.0
    model.state.fields[0].wavelength_nm = 587.6
    model.add_field()
    model.state.fields[1].angle_deg = 12.0
    model.select_field(0)
    model.autofocus()
    redraw_design(app, window)
    window.show_image_simulation()
    simulation = window.image_window
    app.processEvents()
    simulation.light_box.setCurrentIndex(simulation.light_box.findData("white"))
    simulation.render_image()
    simulation.wait_until_rendered()
    for _ in range(5):
        app.processEvents()
    save(simulation, output_dir, "image-simulation")
    simulation.close()


def image_simulation_blur_pictures(app: QApplication, output_dir: Path) -> None:
    """A photograph as a plano-convex lens images it with a wide beam, then with a narrow one:
    the simulated image alone, for "When the picture is blurred" (raycrafter #538)."""
    window = new_window(app)
    model = window.model
    model.add_lens("LA1509-A")
    model.state.fields[0].wavelength_nm = 587.6
    model.add_field()
    model.state.fields[1].angle_deg = 12.0
    model.select_field(0)
    window.show_image_simulation()
    simulation = window.image_window
    app.processEvents()
    simulation.picture_box.setCurrentIndex(simulation.picture_box.findData("London dog days"))
    for beam_diameter_mm, name in ((20.0, "blurred"), (5.0, "improved")):
        for light in model.state.fields:
            light.diameter_mm = beam_diameter_mm
        model.autofocus()
        redraw_design(app, window)
        simulation.render_image()
        simulation.wait_until_rendered()
        for _ in range(5):
            app.processEvents()
        # The image alone: the plot leaves room above and below it.
        plot, item = simulation.image_plot, simulation.image_item
        area = plot.mapFromScene(item.sceneBoundingRect()).boundingRect().adjusted(-2, -2, 2, 2)
        save_detail(plot.grab(), area, output_dir, f"image-simulation-{name}")
    simulation.hide()  # not close(): see CLAUDE.md


def design_pictures(app: QApplication, output_dir: Path) -> None:
    """Two named designs: their comparison page."""
    window = new_window(app)
    two_lenses(window)
    model = window.model
    model.add_named_design("Achromat pair", "AC254-100-A then AC254-050-A")
    model.replace_lens(1, model.make_lens("LA1131-A"))
    model.autofocus()
    model.add_named_design("Singlet second", "LA1131-A as the second lens")
    designs = [ComparedDesign(d.name, d.note, d.state) for d in model.named_designs]
    page = Path(tempfile.gettempdir()) / "comparison.html"
    page.write_text(build_comparison_html(designs), encoding="utf-8")
    print("wrote", page)


def drawer_pictures(app: QApplication, output_dir: Path) -> None:
    """The drawers of the Scanner, Cube and Custom tools, over an empty bench."""
    window = new_window(app)
    for tool, name in (
        (Tool.ADD_SCANNER, "scanner-drawer"),
        (Tool.ADD_CAGE_CUBE, "cube-drawer"),
        (Tool.ADD_CUSTOM_LENS, "custom-drawer"),
    ):
        window.tools.choose_tool(tool)
        QTest.qWait(1000)  # the drawer slides out
        settle(app, window)
        save(window, output_dir, name)
        window.tools.choose_tool(Tool.MOVE)
        settle(app, window)


def scanner_pictures(app: QApplication, output_dir: Path) -> None:
    """The parabolic scan engine example, with its spots on the alignment card."""
    window = new_window(app)
    window.model.new_design_from_example("Parabolic scan engine from catalogue parts")
    redraw_design(app, window)
    show_plots(window, Mode.FIELD, window.alignment_card_panel)
    window.side_view.fit_to_design()
    settle(app, window)
    save(window, output_dir, "scan-engine")


def double_pass_pictures(app: QApplication, output_dir: Path) -> None:
    """The steps of "Sending the light back": a two-lens relay, a flat mirror, the dialog, the
    way back, and a lens behind it."""
    window = new_window(app)
    model, side_view = window.model, window.side_view
    model.add_lens("AC254-100-A")
    model.add_lens("AC254-050-A")
    model.flip_lens(1)
    model.set_gap(0, 140.497)  # what Collimate output gives
    redraw_design(app, window)

    # The mirror, placed at 45 degrees as every new one, then selected and set square to the light
    model.insert_element(model.make_mirror(300.0))
    redraw_design(app, window)
    side_view.set_selected_element(2)
    window.tools.bar.mirror_settings.incidence_box.setValue(0.0)
    settle(app, window)
    assert model.state.elements[2].incidence_deg == 0.0
    save_detail(window.grab(), QRect(76, 22, 890, 52), output_dir, "double-pass-mirror")
    side_view.set_selected_element(None)
    model.set_gap(1, 40.0)
    redraw_design(app, window)
    side_view.fit_to_design()
    settle(app, window)

    # The command and its dialog
    edit_menu = next(a.menu() for a in window.menuBar().actions() if a.text().startswith("Edit"))
    bar = window.menuBar()
    place = bar.mapTo(window, bar.actionGeometry(edit_menu.menuAction()).bottomLeft())
    picture, area = with_menus(app, window, place, (edit_menu, "Send the light back\u2026"))
    save_detail(picture, area.adjusted(-60, -24, 60, 12).intersected(window.rect()), output_dir, "double-pass-menu")

    def picture_dialog_and_accept() -> None:
        dialog = app.activeModalWidget()
        assert dialog is not None, "the dialog should be open"
        show_whole(app, dialog)
        save(dialog, output_dir, "double-pass-dialog")
        next(
            b for b in dialog.findChildren(QAbstractButton) if b.text() == "Send the light back"
        ).click()

    QTimer.singleShot(500, picture_dialog_and_accept)
    window.return_pass.ask()  # returns when the dialog is closed
    window.statusBar().clearMessage()
    side_view.fit_to_design()
    settle(app, window)
    save(side_view, output_dir, "double-pass-bench")

    # A lens behind the way back focuses the light
    model.add_lens("AC254-150-A")
    model.set_gap(4, 50.0)
    model.autofocus()
    redraw_design(app, window)
    side_view.fit_to_design()
    settle(app, window)
    save(window, output_dir, "double-pass")

    # Where things are in space, with the return mirror tilted
    side_view.set_selected_element(2)
    window.tools.bar.mirror_settings.incidence_box.setValue(1.0)
    settle(app, window)
    assert model.state.elements[2].tilt_deg == 1.0
    side_view.set_selected_element(None)
    window.folded.show_folded()
    settle(app, window)
    save(side_view.parentWidget(), output_dir, "double-pass-fold")
    window.folded.show_straight()
    model.undo()
    redraw_design(app, window)
    assert model.state.elements[2].tilt_deg == 0.0

    # A lens being placed on the way back is drawn on both passes
    window.tools.choose_tool(Tool.ADD_CATALOGUE_LENS)
    window.lens_browser.search_box.setText("LA1509-A")
    settle(app, window)
    window.lens_browser.select_part_number("LA1509-A")
    settle(app, window)
    view_box = side_view.getPlotItem().vb
    side_view.move_ghost(side_view.placement, view_box.mapViewToScene(QPointF(440.0, 0.0)))
    app.processEvents()
    save(side_view, output_dir, "double-pass-placing")
    window.tools.choose_tool(Tool.MOVE)

    dialog = ToleranceDialog(window, model)
    dialog.show()
    show_whole(app, dialog)
    save(dialog, output_dir, "double-pass-tolerances")
    dialog.close()


def tube_lens_of_two_achromats() -> Bench:
    """The example of the page on tolerancing: 200 mm, for an 18 mm beam at 555 nm and +-2.5 deg."""
    bench = Bench(empty=True)
    bench.set_field(0, diameter_mm=18.0, wavelength_nm=555.0)
    bench.add_lens("ACT508-400-A", front_z_mm=100.0)
    bench.add_lens("AC508-300-A", front_z_mm=300.0)
    bench.set_gap(0, 100.0)
    bench.lock_source_gap(False)
    bench.set_source_z(bench.elements[0].front_z_mm - 100.0)  # the objective's back aperture
    for angle_deg in (1.25, 2.5):
        bench.add_field(angle_deg=angle_deg)
    bench.select_field(0)
    bench.autofocus()
    return bench


def scan_lens_with_a_gap_to_set() -> Bench:
    """The page's second example: the 75 mm scan lens whose builds were checked against Zemax
    (evaluation's ``tolerancing_scan_lens_D``): 5.5 mm beam, +-11 deg, 920 nm."""
    lenses = [
        ("ACN254-040-A", False, 0.27),
        ("ACT508-400-C", False, 3.66),
        ("AC300-100-B", True, 3.98),
        ("AC508-150-B", True, 33.36),
        ("LA5215", False, None),
    ]
    bench = Bench(empty=True)
    for number, (part_number, flipped, _gap) in enumerate(lenses):
        bench.add_lens(part_number, front_z_mm=100.0 + 1000.0 * number)  # the gaps are set below
        if flipped:
            bench.flip_lens(number)
    for number, (_part_number, _flipped, gap_mm) in enumerate(lenses):
        if gap_mm is not None:
            bench.set_gap(number, gap_mm)
    bench.lock_source_gap(False)
    bench.set_source_z(bench.elements[0].front_z_mm - 18.0)  # the scanner
    bench.set_field(0, diameter_mm=5.5, wavelength_nm=920.0)
    for angle_deg in (5.5, 11.0):
        bench.add_field(angle_deg=angle_deg)
    bench.select_field(0)
    bench.autofocus()
    return bench


def tolerancing_pictures(app: QApplication, output_dir: Path) -> None:
    """The tube lens of the page on tolerancing, and the dialog as it opens on it."""
    window = new_window(app)
    window.model.state = tube_lens_of_two_achromats().state()
    redraw_design(app, window)
    window.side_view.fit_to_design()
    settle(app, window)
    save(window.side_view, output_dir, "tolerancing-bench")
    dialog = ToleranceDialog(window, window.model)
    dialog.show()
    show_whole(app, dialog)
    save(dialog, output_dir, "tolerancing-dialog")
    dialog.close()
    window.hide()  # not closed: closing a changed design asks whether to save it


def tolerancing_run_pictures(app: QApplication, output_dir: Path) -> None:
    """The reports of the page's two examples with the default tolerances, their numbers, and the
    plots of what setting a gap wins on the scan lens."""
    steps = 0

    def free_memory(_fraction: float, _text: str) -> None:
        nonlocal steps  # the traced optics are freed by the garbage collector alone
        steps += 1
        if steps % 25 == 0:
            gc.collect()

    folder = Path(tempfile.gettempdir())
    for name, title, bench in (
        ("tube", "Tube lens of two achromats", tube_lens_of_two_achromats()),
        ("scan", "Scan lens, 75 mm", scan_lens_with_a_gap_to_set()),
    ):
        result = bench.tolerance_analysis(progress=free_memory)
        bench.write_tolerance_report(folder / f"tolerancing_{name}.html", result, title)
        numbers = json.dumps(result_and_advice(result))
        (folder / f"tolerancing_{name}.json").write_text(numbers, encoding="utf-8")
        print("wrote", folder / f"tolerancing_{name}.html")
    for figure, name in (
        (tolerance_figures.draw_yield(result), "tolerancing-gap-yield"),
        (tolerance_figures.draw_shim(result, 0), "tolerancing-gap-travel"),
    ):
        figure.savefig(output_dir / f"{name}.png", dpi=200, facecolor="white")
        print("wrote", name)


FOUND_SEARCH = Path(__file__).with_name("finding_lenses_search.json.gz")
# The page's example, where it differs from what the form starts with: a Nikon 16x of NA 0.8
TUBE_LENS_ASKED = {
    "objective_x": 16.0,
    "objective_na": 0.8,
    "field_mm": 1.0,
    "from_nm": 920.0,
    "to_nm": 1040.0,
    "together": False,
    "most_lenses": 2,
}


def search_window_of(app: QApplication, window: MainWindow):
    """Edit > Find lenses: the search window, at its usual size (the off-screen display is small)."""
    window.find_lenses_action.trigger()
    found = window.lens_searches.search_window
    found.resize(1180, 720)
    app.processEvents()
    return found


def wait_until(app: QApplication, is_done, longest_s: float) -> None:
    """Let the window go on until ``is_done()``; it fails after ``longest_s``."""
    started = time.monotonic()
    while not is_done():
        app.processEvents()
        time.sleep(0.05)
        assert time.monotonic() - started < longest_s, "it took too long"


def finding_lenses_search(app: QApplication, output_dir: Path) -> None:
    """Do the page's tube lens search in the window, and keep what it found and how it looked while
    the best designs were toleranced (``FOUND_SEARCH``)."""
    window = new_window(app)
    search_window = search_window_of(app, window)
    search_window.choose("tube lens")
    search_window.values_page.set_values(TUBE_LENS_ASKED)
    started = time.monotonic()
    search_window.start()
    seen = []

    def has_ended() -> bool:
        running = search_window.running
        if running is None:
            return True
        progress = running.progress()
        if not seen and progress.stage < len(progress.stages) and progress.best is not None:
            if progress.stages[progress.stage].startswith("Tolerancing") and progress.fraction > 0.5:
                seen.append(progress_to_plain(progress))
        return False

    wait_until(app, has_ended, 1800.0)
    kept = {
        "seconds": round(time.monotonic() - started),
        "progress": seen[0],
        "report": report_to_plain(search_window.report),
        "benches": search_window.search.benches,
    }
    FOUND_SEARCH.write_bytes(gzip.compress(json.dumps(kept).encode(), mtime=0))
    print("wrote", FOUND_SEARCH.name, "after", kept["seconds"], "s")
    window.lens_searches.stop()
    window.hide()


def finding_lenses_pictures(app: QApplication, output_dir: Path) -> None:
    """The search window at each step of the page's example, with what ``finding_lenses_search`` kept,
    and "Find a better lens" in a lens's menu."""
    kept = json.loads(gzip.decompress(FOUND_SEARCH.read_bytes()))
    window = new_window(app)
    search_window = search_window_of(app, window)
    save(search_window, output_dir, "finding-lenses-choose")

    search_window.choose("tube lens")
    search_window.values_page.set_values(TUBE_LENS_ASKED)
    app.processEvents()
    save(search_window, output_dir, "finding-lenses-values")

    values = search_window.values_page.values()
    search_window.running_asked = search_window.search.form.asked(values)
    search_window.show_page(search_window.running_page)
    search_window.running_page.show_progress(progress_from_plain(kept["progress"]))
    app.processEvents()
    save(search_window, output_dir, "finding-lenses-search")

    search_window.search.take_designs(kept["benches"], values)
    report = report_from_plain(kept["report"])
    search_window.reports["tube lens"] = report
    search_window.go_to_step(3)  # compare
    best = report.designs[0]

    def curve_is_fine() -> bool:  # the curve is worked out at more angles when first looked at
        curve = search_window.curves.curve_of(best)
        return curve is not None and not curve.can_be_finer

    wait_until(app, curve_is_fine, 120.0)
    app.processEvents()
    save(search_window, output_dir, "finding-lenses-compare")
    search_window.look_closer()
    app.processEvents()
    save(search_window, output_dir, "finding-lenses-closer")
    search_window.open_design()
    settle(app, window)
    print("on the bench:", [element.name for element in window.model.state.elements])

    menu = window.build_element_menu(0)
    place = point_on_bench(window, window.model.state.elements[0].z, 0.0)
    picture, area = with_menus(app, window, place, (menu, BETTER_LENS_ENTRY))
    save_detail(picture, area.adjusted(-260, -120, 260, 20), output_dir, "finding-lenses-menu")
    window.lens_searches.stop()
    window.hide()


def choose_text(box, text: str) -> None:
    """Choose the entry of a drop-down that reads ``text``, as a user does."""
    row = box.findText(text)
    assert row >= 0, f"no entry {text!r}"
    box.setCurrentIndex(row)
    box.activated.emit(row)


def click_bench(app: QApplication, window: MainWindow, z: float) -> None:
    """Click on the axis of the side view at z (mm), to place what a tool holds or to select."""
    place = window.side_view.viewport().mapFrom(window, point_on_bench(window, z, 0.0))
    QTest.mouseClick(window.side_view.viewport(), Qt.MouseButton.LeftButton, pos=place)
    settle(app, window)


def family_menu(app: QApplication, window: MainWindow, menu, tool: Tool, entry: str) -> tuple[QPixmap, QRect]:
    """The window with the menu of a palette button open where its corner opens it, and the area
    of the button and the menu. ``tool`` is the one the button shows."""
    palette = window.tool_palette
    button = palette.widgetForAction(palette.tool_actions[tool])
    place = button.mapTo(window, QPoint(button.width() + 4, 0))
    picture, area = with_menus(app, window, place, (menu, entry))
    return picture, area.united(area_of(window, button))


def polarisation_pictures(app: QApplication, output_dir: Path) -> None:
    """The steps of "Polarisation and beam splitter cubes": linear light through a polarising cube,
    a quarter-wave plate and a lens to a flat mirror, and back out of the cube's side to a second
    lens. The parts are placed with the mouse, as the page says."""
    window = new_window(app)
    model, side_view = window.model, window.side_view

    # 1: the light
    row = window.field_editor.polarisation_row
    choose_text(row.kind_box, "Linear")
    window.tools.choose_tool(Tool.ADD_FIELD)
    settle(app, window)
    window.tools.choose_tool(Tool.MOVE)
    settle(app, window)

    # 2: the cube
    palette = window.tool_palette
    menu = palette.polarisation_family_menu
    next(each for each in menu.actions() if each.text() == "Add beam splitter cube").trigger()
    choose_text(window.context_bar.cube_settings.kind_box, "polarising")
    settle(app, window)
    click_bench(app, window, 60.0)
    save_detail(window.grab(), QRect(76, 22, 905, 52), output_dir, "polarisation-cube-bar")

    # 3: the wave plate, 10 mm behind it
    palette.tool_actions[Tool.ADD_QUARTER_WAVE_PLATE].trigger()
    settle(app, window)
    click_bench(app, window, 110.0)
    save_detail(window.grab(), QRect(76, 22, 930, 52), output_dir, "polarisation-plate-bar")
    model.set_gap(0, 10.0)

    # 4 and 5: the lens, and the mirror on its focal point
    model.add_lens("AC254-100-A")
    model.set_gap(1, 10.0)
    model.insert_element(model.make_mirror(220.0))
    redraw_design(app, window)
    side_view.set_selected_element(3)
    window.tools.bar.mirror_settings.incidence_box.setValue(0.0)
    settle(app, window)
    move_menu = next(
        each.menu() for each in window.build_element_menu(3).actions() if each.text() == "Move to"
    )
    next(each for each in move_menu.actions() if each.text().startswith("F\u2032 of")).trigger()
    side_view.set_selected_element(None)
    settle(app, window)

    # 6: the light sent back, as far as the cube
    def accept() -> None:
        dialog = app.activeModalWidget()
        assert dialog is not None, "the dialog should be open"
        show_whole(app, dialog)
        save(dialog, output_dir, "polarisation-dialog")
        next(
            b for b in dialog.findChildren(QAbstractButton) if b.text() == "Send the light back"
        ).click()

    QTimer.singleShot(500, accept)
    window.return_pass.ask()  # returns when the dialog is closed
    window.statusBar().clearMessage()
    side_view.fit_to_design()
    settle(app, window)
    save(side_view, output_dir, "polarisation-bench")

    # 7: a lens at the cube's side, in focus
    model.add_lens("AC254-150-A")
    model.set_gap(6, 40.0)
    model.autofocus()
    redraw_design(app, window)
    side_view.fit_to_design()
    settle(app, window)
    assert "Polarisation 94.5% left" in window.glass_readout.text()
    window.folded.show_folded()
    settle(app, window)
    save(window, output_dir, "polarisation")
    window.folded.show_straight()
    settle(app, window)

    # The table, and the share when the plate is turned
    window.glass_readout.show_dialog()
    settle(app, window)
    save(window.glass_readout.dialog, output_dir, "polarisation-table")
    window.glass_readout.dialog.hide()
    side_view.set_selected_element(1)
    window.context_bar.polarisation_settings.axis_box.setValue(30.0)
    settle(app, window)
    assert "Polarisation 72.1% left" in window.glass_readout.text()
    save(window, output_dir, "polarisation-turned")

    # A share with its range: light at 45 degrees, the plate at 22.5
    row.angle_box.setValue(45.0)
    window.context_bar.polarisation_settings.axis_box.setValue(22.5)
    side_view.set_selected_element(None)
    settle(app, window)
    assert "Polarisation 24.9% (21.7 to 28.2%) left" in window.glass_readout.text()
    save_status(window, output_dir, "polarisation-range", width=495, right=True)


def remote_focusing_pictures(app: QApplication, output_dir: Path) -> None:
    """The page on remote focusing: the example with Lock focus on, and the focus behind the
    second lens before and after the gap in front of the mirror is typed."""
    window = new_window(app)
    window.files.new_from_example("Remote focusing")
    settle(app, window)
    side_view = window.side_view
    window.lock_focus_button.setChecked(True)
    settle(app, window)
    save(window, output_dir, "remote-focusing")

    def picture_focus(name: str) -> None:
        """The focus behind the last lens's window, enlarged. The window stands at the same place in
        each picture: z runs along the light, so in the drawing it moves as the mirror does."""
        window_z = window.model.state.elements[-1].z
        side_view.zoom._show((window_z - 1.0, window_z + 2.6), (-1.0, 1.0))
        settle(app, window)
        save(side_view, output_dir, name)

    def type_gap(gap_mm: float) -> None:
        mirror = next(i for i, e in enumerate(window.model.state.elements) if hasattr(e, "incidence_deg"))
        side_view.set_gap(mirror - 1, gap_mm)
        settle(app, window)

    picture_focus("remote-focusing-before")
    type_gap(0.60)
    state = window.model.state
    assert round(state.image_z - state.elements[-1].back_z, 2) == 0.89
    picture_focus("remote-focusing-after")


def press(app: QApplication, window: MainWindow, widget, *keys) -> None:
    """Keys pressed one after another in a widget: texts are typed, the rest are keys of Qt."""
    for key in keys:
        if isinstance(key, str):
            QTest.keyClicks(widget, key)
        else:
            QTest.keyClick(widget, key)
    settle(app, window)


def choose_part(app: QApplication, window: MainWindow, entry: str, part_number: str) -> None:
    """Choose a tool in the menu of the wave plates' button, and a part in the drawer it opens."""
    menu = window.tool_palette.polarisation_family_menu
    next(each for each in menu.actions() if each.text() == entry).trigger()
    settle(app, window)
    browser = window.polarisation_browser
    browser.search_box.setText(part_number)
    browser.choose(part_number)
    settle(app, window)


def light_on_detector_pictures(app: QApplication, output_dir: Path) -> None:
    """Example 1, "Dim a laser": a catalogue half-wave plate, a polarising cube and a detector, then a
    Glan-Taylor polariser in place of the cube."""
    window = new_window(app)
    side_view, model = window.side_view, window.model
    footer = window.collection_readout
    model.state.fields[0].wavelength_nm = 633.0
    model.state.fields[0].diameter_mm = 5.0
    redraw_design(app, window)

    # The light: linear, 90 degrees
    press(app, window, window, Qt.Key.Key_R)
    choose_text(window.field_editor.polarisation_row.kind_box, "Linear")
    settle(app, window)
    save(window.field_editor, output_dir, "polarisation-source")
    press(app, window, window, Qt.Key.Key_Escape)

    # The button's menu, and the drawer
    picture, area = family_menu(
        app,
        window,
        window.tool_palette.polarisation_family_menu,
        Tool.ADD_QUARTER_WAVE_PLATE,
        "Add half-wave plate",
    )
    save_detail(picture, area.adjusted(-6, -30, 40, 30), output_dir, "polarisation-menu")
    window.activateWindow()  # the menu took the focus, and shortcuts need it
    choose_part(app, window, "Add half-wave plate", "WPH10M-633")
    save(window, output_dir, "polarisation-drawer")
    click_bench(app, window, 40.0)

    # The polarising cube
    choose_part(app, window, "Add beam splitter cube", "PBS252")
    browser = window.polarisation_browser
    save_detail(window.grab(), area_of(window, browser, margin=0), output_dir, "polarisation-drawer-cube")
    click_bench(app, window, 80.0)

    # The detector
    press(app, window, window, Qt.Key.Key_Escape)
    press(app, window, window, Qt.Key.Key_D)
    click_bench(app, window, 140.0)
    side_view.set_selected_element(None)
    side_view.fit_to_design()
    settle(app, window)
    print("placed:", [(e.name, e.z) for e in model.state.elements], model.state.image_z)

    show_plots(window, Mode.FIELD, window.alignment_card_panel)
    settle(app, window)

    # Turn the plate: click it, then type in the angle's box
    def turn_plate(axis: str) -> None:
        click_bench(app, window, model.state.elements[0].z + 1.0)
        box = window.context_bar.polarisation_settings.axis_box
        box.setFocus()
        box.selectAll()
        press(app, window, box, axis, Qt.Key.Key_Return)
        print(axis, "|", footer.text(), "|", window.glass_readout.text(), "|",
              [label.text for label in side_view.cube_ways.labels])

    for axis in ("0", "10", "22.5", "35", "45"):
        turn_plate(axis)
        if axis in ("0", "22.5", "45"):
            save(window, output_dir, f"polarisation-dim-{axis.replace('.', '')}")
    turn_plate("22.5")
    footer.show_dialog()
    settle(app, window)
    footer.dialog.resize(560, 560)
    settle(app, window)
    save(footer.dialog, output_dir, "polarisation-detector-table")
    footer.dialog.hide()

    # What unpolarised light gives, whatever the plate does
    row = window.field_editor.polarisation_row
    choose_text(row.kind_box, "Unpolarised")
    for axis in ("0", "22.5", "45"):
        print("unpolarised", end=" ")
        turn_plate(axis)
    choose_text(row.kind_box, "Linear")
    settle(app, window)

    # A Glan-Taylor polariser in place of the cube
    side_view.set_selected_element(None)
    model.delete_element(1)
    redraw_design(app, window)
    choose_part(app, window, "Add linear polariser", "GT10-A")
    click_bench(app, window, 80.0)
    press(app, window, window, Qt.Key.Key_Escape)
    click_bench(app, window, model.state.elements[1].z + 5.0)
    window.context_bar.polarisation_settings.axis_box.setValue(90.0)
    settle(app, window)
    print("glan:", [(e.name, e.z) for e in model.state.elements])
    for axis in ("0", "22.5", "45"):
        turn_plate(axis)
        if axis == "22.5":
            save(window, output_dir, "polarisation-glan")


def far_field_pictures(app: QApplication, output_dir: Path) -> None:
    """The PSF of parallel light: the beam expander example with a 4 mm beam, as it is and with the
    lenses 0.5 mm too far apart."""
    window = new_window(app)
    model = window.model
    model.new_design_from_example("Galilean beam expander")
    model.set_field_value(0, "diameter_mm", 4.0)
    redraw_design(app, window)
    show_plots(window, Mode.WAVEFRONT, window.psf_panel)
    settle(app, window)
    title = window.psf_panel.plot_widget.getPlotItem().titleLabel
    assert "Strehl 0.972" in title.text, title.text
    assert "mtf" in window.unavailable, "no MTF of parallel light"
    save_detail(window.grab(), pane_of(window, window.psf_panel), output_dir, "psf-parallel")

    gap_mm = model.state.elements[1].z - model.state.elements[0].back_z
    model.set_gap_locked(0, False)
    model.set_gap(0, gap_mm + 0.5)
    redraw_design(app, window)
    assert "Strehl 0.110 (0.994 refocused)" in title.text, title.text
    save_detail(window.grab(), pane_of(window, window.psf_panel), output_dir, "psf-parallel-spacing")


def two_photon_pictures(app: QApplication, output_dir: Path) -> None:
    """The two-photon spot of the Cousa black box behind a scan engine of achromats, through a cover
    glass into water, at 920 nm."""
    window = new_window(app)
    model = window.model
    model.add_lens("AC508-100-B")
    model.flip_lens(0)
    model.add_lens("AC508-100-B")
    model.add_lens("ACT508-200-B")
    model.flip_lens(2)
    model.add_lens("Pacific Optica Cousa", "Whitebox")
    for index, gap_mm in enumerate((1.0, 234.17, 199.42)):
        model.set_gap(index, gap_mm)
    model.set_source_gap_locked(False)
    model.set_source_gap(40.92)
    model.set_beam_profile("gaussian")
    model.set_field_value(0, "diameter_mm", 5.0)
    model.set_field_wavelengths([920.0])
    # 0.17 mm of cover glass, then water as far as the focus
    glass_z = model.state.elements[3].back_z + 19.97
    model.insert_element(model.make_window(thickness_mm=0.17, material="N-BK7", z=glass_z))
    model.set_gap_medium(4, "water")
    model.autofocus(criterion="wavefront")
    redraw_design(app, window)
    show_plots(window, Mode.WAVEFRONT, window.two_photon_panel)
    settle(app, window)
    window.two_photon_panel.wait()
    app.processEvents()
    spot = window.two_photon_panel.results["Spot"]
    print("two-photon", spot.width_um, spot.best_width_um, spot.filled_width_um, spot.notes)
    print("water (mm)", model.state.image_z - model.state.elements[4].back_z)
    save_detail(window.grab(), pane_of(window, window.two_photon_panel), output_dir, "two-photon")


def parts_list_picture(app: QApplication, output_dir: Path) -> None:
    """View > Parts list of the "Galvo pair, scan and tube lens" example with a window behind it."""
    window = new_window(app)
    model = window.model
    model.new_design_from_example("Galvo pair, scan and tube lens")
    # A window, to have something in the list's second part
    model.insert_element(model.make_window(z=model.state.elements[-1].back_z + 40.0))
    redraw_design(app, window)
    window.show_parts_window()
    window.parts_window.resize(900, 300)
    settle(app, window)
    save(window.parts_window, output_dir, "parts-list")


def section_pictures(app: QApplication, output_dir: Path) -> None:
    """A galvo pair seen from the side and from above."""
    window = new_window(app)
    model = window.model
    model.new_design_from_example("Galvo pair, scan and tube lens")
    redraw_design(app, window)
    window.side_view.fit_to_design()
    settle(app, window)
    save(window.side_view, output_dir, "bench-from-the-side")
    window.side_view.section_switch.toggle()
    settle(app, window)
    save(window.side_view, output_dir, "bench-from-above")


def telescope_pictures(app: QApplication, output_dir: Path) -> None:
    """A Schmidt-Cassegrain with an eyepiece, folded, and a double star in the eyepiece."""
    window = new_window(app)
    model = window.model
    model.add_instrument("sct", {"eyepiece": "plossl", "eyepiece_view": "eye"})
    redraw_design(app, window)
    window.folded.show_folded()
    show_plots(window, Mode.WAVEFRONT, window.wavefront_map_panel, window.psf_panel, window.eyepiece_view_panel)
    settle(app, window)
    wait_for(app, window.eyepiece_view_panel.job)
    save(window, output_dir, "telescope")


def org_page_picture(app: QApplication, output_dir: Path) -> None:
    """The picture on the organisation's GitHub page (``.github`` repository,
    ``images/Keplerian_telescope_example.jpg``): a Keplerian telescope looked through by an
    eye (a paraxial lens of 17 mm), with beams at 0, 0.8 and 1.6 degrees.

    Made only when named (``org-page``), as it does not belong among this site's pictures.
    """
    window = new_window(app)
    window.resize(1400, 740)  # about the shape of the picture it replaces, 1800 x 950
    model = window.model
    model.add_lens("ACT508-300-A")  # the objective, 2 inch, 300 mm
    model.add_lens("AC254-030-A")  # the eyepiece, 1 inch, 30 mm
    model.state.elements[0].z = 60.0
    model.state.elements[1].z = model.state.elements[0].back_z + 320.10
    add_paraxial_lens(model, 17.0, z=model.state.elements[1].back_z + 25.18)
    model.state.image_z = model.state.elements[2].z + 17.0
    model.set_source_z(60.0)  # the objective at once behind the source
    model.state.fields[0].diameter_mm = 50.0
    for angle_deg in (0.8, 1.6):
        model.add_field()
        model.state.fields[-1].diameter_mm = 50.0
        model.state.fields[-1].angle_deg = angle_deg
    model.set_colour_rule("angle")
    model.select_field(1)  # the beam at 0.8 degrees
    redraw_design(app, window)
    show_plots(window, Mode.SUMMARY, window.spot_panel, window.footprint_panel, window.opd_fan_panel)
    window.side_view.fit_to_design()
    settle(app, window)
    picture = window.grab().scaledToWidth(2000, Qt.TransformationMode.SmoothTransformation)
    picture.save(str(output_dir / "Keplerian_telescope_example.jpg"), "JPG", 90)
    print("wrote Keplerian_telescope_example")
    window.hide()  # not closed: closing a changed design asks whether to save it


# Isolates the Seidel card of a report, shows it in waves and fits the page to it, for a
# headless browser's screenshot.
CARD_ONLY_SCRIPT = """
<script>
window.addEventListener("load", () => {
  const card = document.getElementById("card-seidel");
  card.querySelector('.seidel-units button[data-units="waves"]').click();
  document.body.replaceChildren(card);
  document.body.style.cssText = "margin: 0; padding: 12px; background: white";
  card.style.margin = "0";
});
</script>
"""


def seidel_lens_pictures(app: QApplication, output_dir: Path) -> None:
    """For seidel-lens.html: the window with the aberrations panel open, on a teaching bench: a
    50.8 mm, f = 100 mm lens with a wave of spherical, half of coma and a quarter of
    astigmatism, filled by beams on the axis and at its 5 degree full field ("Fill this lens"),
    the image plane at the focus, and the spot diagram and ray fan of the field at 5 degrees.
    Also the report's Seidel card of the same bench, in waves, as a page for a headless
    browser: it reads the terms back as they were set."""
    window = new_window(app)
    window.resize(1450, 900)
    terms = dict(w040_waves=1.0, w131_waves=0.5, w222_waves=0.25)
    bench = Bench(empty=True)
    bench.add_field(angle_deg=5.0)
    bench.add_aberrated_lens(100.0, full_field_deg=5.0, **terms, fill=True)
    bench.autofocus()
    page = Path(tempfile.gettempdir()) / "seidel_card.html"
    bench.write_report(page)
    page.write_text(page.read_text(encoding="utf-8") + CARD_ONLY_SCRIPT, encoding="utf-8")
    print("wrote", page)

    window.model.state = bench.state()
    window.model.select_field(1)  # the field at 5 degrees: coma and astigmatism show
    redraw_design(app, window)
    show_plots(window, Mode.RAYS, window.spot_panel, window.ray_fan_panel)
    window.side_view.fit_to_design()
    window.side_view.set_selected_element(0)
    window.aberrations.open()  # as the context bar's "Aberrations" button does
    settle(app, window)
    save(window, output_dir, "seidel-panel")


def walkthrough_pictures(app: QApplication, output_dir: Path) -> None:
    """The guide's walkthroughs: the finished beam expander of "Your first design", and the
    scan path example with its aperture closed to an 18 mm back aperture."""
    window = new_window(app)
    model = window.model
    model.state.fields[0].diameter_mm = 5.0
    model.add_lens("AC254-050-A")
    model.add_lens("AC254-150-A")
    model.flip_lens(1)
    model.set_gap(0, 189.490)  # what "Collimate output…" finds with the second lens turned round
    model.set_gap_locked(0, True)
    model.autofocus()
    redraw_design(app, window)
    show_plots(window, Mode.SUMMARY, window.spot_panel, window.footprint_panel, window.opd_fan_panel)
    window.side_view.fit_to_design()
    settle(app, window)
    save(window, output_dir, "first-design")

    window = new_window(app)
    model = window.model
    model.new_design_from_example("Galvo pair, scan and tube lens")
    model.set_aperture_diameter(4, 18.0)
    redraw_design(app, window)
    show_plots(
        window, Mode.FIELD, window.footprint_panel, window.curvature_panel, window.back_aperture_panel
    )
    window.side_view.fit_to_design()
    settle(app, window)
    save(window, output_dir, "example-scan")


def first_design_step_pictures(app: QApplication, output_dir: Path) -> None:
    """Details of the window for steps 1 to 3 of "Your first design", made by following them."""
    window = new_window(app)
    model, side_view = window.model, window.side_view

    # 1: the beam's settings in the context bar.
    model.state.fields[0].diameter_mm = 5.0
    redraw_design(app, window)
    save_detail(window.grab(), QRect(0, 22, 686, 110), output_dir, "first-design-width")

    # 2: the lens tool and its catalogue, then both lenses on the axis.
    window.tools.choose_tool(Tool.ADD_CATALOGUE_LENS)
    window.lens_browser.search_box.setText("AC254-050-A")
    settle(app, window)
    window.lens_browser.select_part_number("AC254-050-A")
    settle(app, window)
    QTest.qWait(1000)  # the catalogue slides in
    save_detail(window.grab(), QRect(0, 150, 600, 510), output_dir, "first-design-catalogue")
    window.tools.choose_tool(Tool.MOVE)
    model.add_lens("AC254-050-A")
    model.add_lens("AC254-150-A")
    model.set_gap(0, 150.0)
    model.state.image_z = 300.0  # the light comes to no focus yet, so autofocus would refuse
    redraw_design(app, window)
    side_view.fit_to_design()
    settle(app, window)

    def label_position() -> QPoint:
        """The middle of the gap label between the lenses, in the window."""
        centre = side_view.gap_dimensions.label_scene_centre(0)
        return side_view.viewport().mapTo(window, side_view.mapFromScene(centre))

    def around_label(height_above: int, height_below: int) -> QRect:
        """A strip of the window, wide enough for both lenses, about the gap label."""
        label = label_position()
        return QRect(label.x() - 320, label.y() - height_above, 640, height_above + height_below)

    save_detail(window.grab(), around_label(230, 30), output_dir, "first-design-lenses")

    # 3: the gap's menu, the result dialog, and the locked gap.
    menu = window.build_gap_menu(0)
    collimate = next(a for a in menu.actions() if a.text() == "Collimate output…")
    pointer = label_position() + QPoint(6, 8)  # low on the label, so that the menu leaves it in sight
    menu.popup(window.mapToGlobal(pointer))
    menu.setActiveAction(collimate)
    app.processEvents()
    picture = window.grab()
    painter = QPainter(picture)
    painter.drawPixmap(pointer, menu.grab())
    painter.end()
    save_detail(picture, around_label(170, menu.height() + 16), output_dir, "first-design-gap-menu")
    menu.close()

    def picture_dialog_and_flip() -> None:
        box = app.activeModalWidget()
        assert isinstance(box, QMessageBox), "the collimate dialog should be open"
        save(box, output_dir, "first-design-collimate")
        next(b for b in box.buttons() if b.text() == "Flip and apply").click()

    QTimer.singleShot(500, picture_dialog_and_flip)
    collimate.trigger()  # returns when the dialog is closed
    settle(app, window)
    save_detail(window.grab(), around_label(170, 30), output_dir, "first-design-locked")


def example_scan_pictures(app: QApplication, output_dir: Path) -> None:
    """Details of the window for the steps of "A scan path"."""
    window = new_window(app)
    settle(app, window)
    example = "Galvo pair, scan and tube lens"
    save_examples_menu(app, window, example, output_dir, "example-scan-menu")
    model = window.model
    model.new_design_from_example(example)
    redraw_design(app, window)
    panel = window.back_aperture_panel
    show_plots(window, Mode.FIELD, window.footprint_panel, window.curvature_panel, panel)
    window.side_view.fit_to_design()
    settle(app, window)
    save(window.side_view, output_dir, "example-scan-bench")
    save_status(window, output_dir, "example-scan-status", 580)
    save_detail(
        window.grab(), area_of(window, window.mode_buttons).adjusted(-84, 0, 118, 0), output_dir, "example-scan-field"
    )

    def save_view(text: str, name: str) -> None:
        """One of the Back aperture plot's three views."""
        next(b for b in panel.heading_controls.findChildren(QAbstractButton) if b.text() == text).click()
        settle(app, window)
        save_detail(window.grab(), pane_of(window, panel), output_dir, name)

    save_view("Footprint", "example-scan-footprint")
    save_view("Beam centre", "example-scan-beam-centre")

    model.set_aperture_diameter(4, 18.0)
    redraw_design(app, window)
    window.side_view.set_selected_element(4)
    settle(app, window)
    save_detail(window.grab(), QRect(70, 22, 540, 50), output_dir, "example-scan-aperture")
    save_view("Power", "example-scan-power")

    model.add_named_design("5.7 mm beam", "")
    for index in range(len(model.state.fields)):
        model.state.fields[index].diameter_mm = 5.0
    model.add_named_design("5 mm beam", "")
    window.resize(1600, 840)  # room for the design buttons, which a narrow window collapses to one
    window.design_bar.refresh()
    window.side_view.set_selected_element(None)
    redraw_design(app, window)
    save_detail(window.grab(), QRect(window.width() - 420, 22, 420, 52), output_dir, "example-scan-designs")


def example_imaging_pictures(app: QApplication, output_dir: Path) -> None:
    """Details of the window for the steps of "An imaging path"."""
    window = new_window(app)
    settle(app, window)
    save_examples_menu(app, window, "Basic microscope", output_dir, "example-imaging-menu")
    model = window.model
    model.new_design_from_example("Basic microscope")
    redraw_design(app, window)
    window.side_view.fit_to_design()
    settle(app, window)
    save_status(window, output_dir, "example-imaging-status", 562)
    save_status(window, output_dir, "example-imaging-delivered", 270, right=True)

    save_replace_menu(app, window, 1, output_dir, "example-imaging-replace")
    window.replacer.replace_with_catalogue_lens(1, True)
    window.lens_browser.search_box.setText("ACT508-200-A")
    settle(app, window)
    window.lens_browser.select_part_number("ACT508-200-A")
    QTest.qWait(1000)  # the catalogue slides in
    save_detail(window.grab(), area_of(window, window.lens_browser), output_dir, "example-imaging-catalogue")
    window.tools.choose_tool(Tool.MOVE)
    replace_lens(app, window, 1, "ACT508-200-A")
    model.select_field(1)  # the point at the edge of the field
    redraw_design(app, window)
    show_plots(window, Mode.SUMMARY, window.spot_panel, window.distortion_panel, window.mtf_panel)
    settle(app, window)
    save(window, output_dir, "example-imaging-tube")
    model.select_field(0)

    model.set_detector(shape="rectangle", width_mm=13.3, height_mm=13.3)
    redraw_design(app, window)
    show_plots(window, Mode.RAYS, window.detector_panel)
    window.side_view.fit_to_design()
    window.side_view.detector.set_selected(True)
    window.tools.on_detector_selected(True)
    settle(app, window)
    save_detail(window.grab(), QRect(60, 22, 598, 52), output_dir, "example-imaging-detector")
    save_detail(window.grab(), pane_of(window, window.detector_panel), output_dir, "example-imaging-missed")
    window.collection_readout.show_dialog()
    settle(app, window)
    losses = window.collection_readout.dialog
    save_detail(losses.grab(), QRect(0, 0, losses.width(), 305), output_dir, "example-imaging-losses")
    window.collection_readout.dialog.close()

    replace_lens(app, window, 1, "AC508-100-A")
    settle(app, window)
    save_detail(window.grab(), pane_of(window, window.detector_panel), output_dir, "example-imaging-fits")

    window.show_image_simulation()
    simulation = window.image_window
    app.processEvents()
    simulation.render_image()
    simulation.wait_until_rendered()
    settle(app, window)
    save(simulation, output_dir, "example-imaging-picture")
    simulation.close()


def example_real_pictures(app: QApplication, output_dir: Path) -> None:
    """Details of the window for the steps of "From ideal to real", and its comparison page (for
    a headless browser, 1100 px wide; ``example-real-compare`` is the summary alone, 182 to 690 px
    down the page)."""
    window = new_window(app)
    model = window.model
    model.state.fields[0].diameter_mm = 20.0
    add_paraxial_lens(model, 100.0, z=100.0)
    model.autofocus()
    show_plots(window, Mode.WAVEFRONT, window.psf_panel)
    redraw_design(app, window)
    window.side_view.fit_to_design()
    window.side_view.set_selected_element(0)
    settle(app, window)
    save_detail(window.grab(), QRect(0, 22, 436, 180), output_dir, "example-real-ideal")
    save_status(window, output_dir, "example-real-focus", 460)
    save_detail(window.grab(), pane_of(window, window.psf_panel), output_dir, "example-real-psf-ideal")
    model.add_named_design("Ideal", "")
    window.design_bar.refresh()

    window.side_view.set_selected_element(None)
    save_replace_menu(app, window, 0, output_dir, "example-real-replace")
    replace_lens(app, window, 0, "LA1509-A")
    settle(app, window)
    save_detail(window.grab(), pane_of(window, window.psf_panel), output_dir, "example-real-psf-singlet")
    model.add_named_design("Singlet", "LA1509-A")

    replace_lens(app, window, 0, "AC254-100-A")
    menu = window.tool_palette.focus_criteria_menu
    corner = window.focus_button.mapTo(window, QPoint(0, 0))
    menu.ensurePolished()
    picture, area = with_menus(
        app,
        window,
        corner - QPoint(0, menu.sizeHint().height()),
        (menu, "Smallest wavefront error (RMS)"),
    )
    area = area.united(area_of(window, window.focus_button)).adjusted(-10, -30, 200, 4)
    save_detail(picture, area.intersected(window.rect()), output_dir, "example-real-criterion")
    model.autofocus(criterion="wavefront")
    redraw_design(app, window)
    model.add_named_design("Achromat", "AC254-100-A")
    designs = [ComparedDesign(d.name, d.note, d.state) for d in model.named_designs]
    page = Path(tempfile.gettempdir()) / "example_real_comparison.html"
    page.write_text(build_comparison_html(designs), encoding="utf-8")
    print("wrote", page)


def carousel_pictures(app: QApplication, output_dir: Path) -> None:
    """The home page's carousel: a Newtonian with Jupiter in the eyepiece, a galvo scan path, a
    lens with Seidel aberrations and its rays coloured by height, and a scan system built of
    black-box lenses (``black_box_scan_system.raycrafter``, beside this script)."""
    # An 18 inch f/4 Newtonian with a 9 mm Plossl: about 200x.
    window = new_window(app)
    inputs = {
        "primary_diameter_mm": 457.2,
        "focal_ratio": 4.0,
        "eyepiece": "plossl",
        "eyepiece_focal_length_mm": 9.0,
        "eyepiece_view": "eye",
    }
    window.model.add_instrument("newtonian", inputs)
    redraw_design(app, window)
    window.folded.show_folded()
    eyepiece = window.eyepiece_view_panel
    show_plots(window, Mode.WAVEFRONT, window.wavefront_map_panel, window.psf_panel, eyepiece)
    eyepiece.target_box.setCurrentIndex(eyepiece.target_box.findData("jupiter"))
    eyepiece.zoom_box.setCurrentIndex(eyepiece.zoom_box.findData(8.0))  # near enough to see the belts
    settle(app, window)
    wait_for(app, eyepiece.job)
    settle(app, window)
    save(window, output_dir, "carousel-newtonian")
    window.hide()  # not closed: closing a changed design asks whether to save it

    window = new_window(app)
    model = window.model
    model.new_design_from_example("Galvo pair, scan and tube lens")
    redraw_design(app, window)
    show_plots(window, Mode.FIELD, window.alignment_card_panel, window.curvature_panel, window.back_aperture_panel)
    window.side_view.fit_to_design()
    settle(app, window)
    save(window, output_dir, "carousel-scan")
    window.hide()  # not closed: closing a changed design asks whether to save it

    # One field, so that its rays can be coloured by their height on the lens.
    window = new_window(app)
    bench = Bench(empty=True)
    bench.add_aberrated_lens(100.0, full_field_deg=5.0, w040_waves=1.0, w131_waves=0.5, w222_waves=0.25, fill=True)
    window.model.state = bench.state()
    window.model.set_field_value(0, "angle_deg", 5.0)  # off the axis, so coma and astigmatism show
    window.model.autofocus()
    redraw_design(app, window)
    show_plots(window, Mode.RAYS, window.spot_panel, window.ray_fan_panel, window.focal_rays_panel)
    window.side_view.fit_to_design()
    window.side_view.set_selected_element(0)
    window.aberrations.open()
    settle(app, window)
    window.aberrations.panel.colour_by_height_box.setChecked(True)
    settle(app, window)
    save(window, output_dir, "carousel-seidel")
    window.hide()  # not closed: closing a changed design asks whether to save it

    window = new_window(app)
    window.model.load_project(str(Path(__file__).with_name("black_box_scan_system.raycrafter")))
    redraw_design(app, window)
    window.side_view.fit_to_design()
    settle(app, window)
    save(window, output_dir, "carousel-blackbox")
    window.hide()  # not closed: closing a changed design asks whether to save it


def black_box_pictures(app: QApplication, output_dir: Path) -> None:
    """A galvo and one black box, Thorlabs' LSM54-850 scan lens, at the distance it is made for."""
    window = new_window(app)
    bench = Bench(empty=True)
    galvo_z = 120.0  # puts the lens in the middle of the bench shown
    galvo = bench.add_scanner("GVS001", z_mm=galvo_z, light_to="+y")[0]
    bench.set_mirror_scan(galvo.index, max_angle_deg=7.5)
    bench.set_field_wavelengths([850.0])  # first: the box is known only from 750 to 1070 nm
    for index in range(len(bench.fields)):
        bench.set_field(index, diameter_mm=4.0)
    bench.add_lens("Thorlabs LSM54-850", galvo_z + 17.8)  # the maker's scan distance
    bench.autofocus()
    window.model.state = bench.state()
    redraw_design(app, window)
    show_plots(window, Mode.RAYS, window.spot_panel, window.ray_fan_panel, window.through_focus_panel)
    # 320 mm of bench draws the lens in its true shape, as a mm is then as long along it as across
    side_view_module = sys.modules[type(window.side_view).__module__]
    usual_ranges = side_view_module.axis_ranges
    side_view_module.axis_ranges = lambda *args, **kwargs: ((0.0, 320.0), usual_ranges(*args, **kwargs)[1])
    window.side_view.fit_to_design()
    settle(app, window)
    save(window, output_dir, "black-box-bench")
    # The home page's card: the lens and its beams alone
    save_detail(window.grab(), QRect(486, 104, 340, 212), output_dir, "tile-black-box")
    window.hide()  # not closed: closing a changed design asks whether to save it
    side_view_module.axis_ranges = usual_ranges


def tile_pictures(app: QApplication, output_dir: Path) -> None:
    """Close-ups for the home page's tiles, which are too small for a whole window: two plots
    (the wavefront map and the PSF of a singlet), and a galvo scanning three beams through a
    Plossl scan lens made of two 100 mm achromats."""
    window = new_window(app)
    model = window.model
    model.add_lens("LA1509-A")
    model.state.fields[0].diameter_mm = 12.0
    model.autofocus()
    redraw_design(app, window)
    show_plots(window, Mode.WAVEFRONT, window.wavefront_map_panel, window.psf_panel)
    settle(app, window)
    panes = area_of(window, window.tabs_holding(window.wavefront_map_panel), window.tabs_holding(window.psf_panel), margin=0)
    save_detail(window.grab(), panes, output_dir, "tile-analysis")
    window.hide()  # not closed: closing a changed design asks whether to save it

    window = new_window(app)
    bench = Bench(empty=True)
    bench.set_field(0, diameter_mm=4.0)
    bench.add_mirror(z_mm=100.0)
    bench.set_mirror_scan(0, max_angle_deg=10.0, angle_count=3)
    bench.add_lens("AC254-100-A", front_z_mm=150.8)  # the pair's front focal point is then on the mirror
    bench.make_plossl(1)
    bench.autofocus()
    window.model.state = bench.state()
    window.model.set_colour_rule("angle")
    redraw_design(app, window)
    window.side_view.fit_to_design()
    settle(app, window)
    # Only the stretch from just before the mirror to just behind the focus.
    view = window.side_view
    box = view.getPlotItem().vb
    left, right = (view.mapFromScene(box.mapViewToScene(QPointF(z, 0.0))).x() for z in (72.0, 222.0))
    save_detail(view.grab(), QRect(left, 0, right - left, view.height()), output_dir, "tile-scan")
    window.hide()


PICTURES = {
    "black-boxes": black_box_pictures,
    "tiles": tile_pictures,
    "carousel": carousel_pictures,
    "main-window": main_window_pictures,
    "walkthroughs": walkthrough_pictures,
    "first-design-steps": first_design_step_pictures,
    "example-scan-steps": example_scan_pictures,
    "example-imaging-steps": example_imaging_pictures,
    "example-real-steps": example_real_pictures,
    "gaps": gap_pictures,
    "gaps-window": gaps_window_pictures,
    "focal-points": focal_point_pictures,
    "stop": stop_pictures,
    "detector": detector_pictures,
    "detector-pmt": named_detector_pictures,
    "microscope": microscope_pictures,
    "analysis-tabs": analysis_tab_pictures,
    "scan-system": scan_system_pictures,
    "light-guide": light_guide_pictures,
    "phantom": phantom_pictures,
    "objective": objective_pictures,
    "cousa": cousa_pictures,
    "teaching": teaching_pictures,
    "vignetting": vignetting_pictures,
    "focus-notice": focus_notice_pictures,
    "glass": glass_pictures,
    "image-simulation": image_simulation_pictures,
    "image-simulation-blur": image_simulation_blur_pictures,
    "designs": design_pictures,
    "drawers": drawer_pictures,
    "scan-engine": scanner_pictures,
    "double-pass": double_pass_pictures,
    "tolerancing": tolerancing_pictures,
    "tolerancing-runs": tolerancing_run_pictures,
    "finding-lenses": finding_lenses_pictures,
    "finding-lenses-search": finding_lenses_search,
    "polarisation": polarisation_pictures,
    "remote-focusing": remote_focusing_pictures,
    "light-on-detector": light_on_detector_pictures,
    "far-field": far_field_pictures,
    "two-photon": two_photon_pictures,
    "parts-list": parts_list_picture,
    "sections": section_pictures,
    "telescope": telescope_pictures,
    "seidel": seidel_lens_pictures,
    "org-page": org_page_picture,
}
# Made only when named: pictures for elsewhere than this site, and those that take many minutes.
ONLY_WHEN_NAMED = {"org-page", "tolerancing-runs", "finding-lenses-search"}


def main(output_dir: Path, names: list[str]) -> None:
    # Settings of its own, so that the pictures neither follow nor change your window's.
    settings = str(Path(tempfile.mkdtemp()) / "window_settings.ini")
    analysis_modes.window_settings = lambda: QSettings(settings, QSettings.Format.IniFormat)
    # And a parts folder of its own, so that your saved parts are not in the pictures.
    parts = Path(tempfile.mkdtemp())
    user_parts.default_parts_folder = lambda: parts
    app = QApplication(sys.argv)
    force_light_colour_scheme(app)
    app.setPalette(app_palette())
    for name in names or [n for n in PICTURES if n not in ONLY_WHEN_NAMED]:
        PICTURES[name](app, output_dir)


if __name__ == "__main__":
    main(Path(sys.argv[1]), sys.argv[2:])
