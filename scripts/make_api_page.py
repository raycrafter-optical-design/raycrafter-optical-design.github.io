"""Build a page of worked examples by running every example on it in a real IPython session.

Two pages are built this way (``PAGES``): python-api.html, from ``api_page_source.html``, and
seidel-lens.html, from ``seidel_lens_source.html``. Each ``<ipython>`` block in the source is
run, in order, each from an empty namespace, and replaced by its code (without what it prints)
and its pictures. Figures, and screenshots of the window, are saved to ``img/``. Edit the source, never the page.

Directives, each on its own line inside a block:

    #figure NAME [ALT] show the matplotlib figure that the previous command saved with
                       .savefig(), with ALT as its alternative text if given
    #save NAME         save that figure to img/NAME.png but leave it out of the transcript (the
                       page shows it elsewhere, with its own <figure>)
    #screenshot NAME   save a picture of the window (NAME.png), with its Bench list if open
    #bench-viewer      open the window's "Bench" list and select the second lens, as a user would

User parts saved by the examples go to a demo folder, not to your own parts folder.

Run from the RayCrafter repository so that its environment (plus IPython) is used:

    cd path/to/raycrafter
    uv run --with ipython python path/to/raycrafter-docs/scripts/make_api_page.py [PAGE]

PAGE is ``python-api`` (the default) or ``seidel-lens``.

No display is needed: the window is drawn off screen.
"""

import html
import os
import re
import subprocess
import sys
import tempfile
import time
from pathlib import Path

from IPython.core.interactiveshell import InteractiveShell
from IPython.utils.capture import capture_output
from matplotlib.figure import Figure
from traitlets.config import Config

DOCS = Path(__file__).resolve().parent.parent
# Each page: its source, and the prefix of its pictures in img/ (all removed before a build).
PAGES = {
    "python-api": ("api_page_source.html", "api-"),
    "seidel-lens": ("seidel_lens_source.html", "seidel-ex-"),
}
WINDOW_TIMEOUT_S = 120
SAVEFIG = Figure.savefig
# A fixed, tidy working folder, because some outputs show full paths.
DEMO_DIR = Path("/tmp/raycrafter-demo")


def use_demo_parts_folder() -> None:
    """Keep user parts in the demo folder, so the examples never touch the real ones."""
    from raycrafter.core import user_parts

    user_parts.default_parts_folder = lambda: DEMO_DIR / "parts"


def run_window(work_dir: Path) -> None:
    """Child process: a RayCrafter window with the agent link on, taking requested pictures.

    A request is a file in ``work_dir`` called ``NAME.shot`` or ``NAME.viewer``; it is
    deleted once carried out.
    """
    from PyQt6.QtCore import QSettings, QTimer
    from PyQt6.QtWidgets import QApplication

    from raycrafter.gui import analysis_modes
    from raycrafter.gui.agent_link import AgentLink
    from raycrafter.gui.docked_views import DockedView
    from raycrafter.gui.main_window import MainWindow
    from raycrafter.gui.style import force_light_colour_scheme

    use_demo_parts_folder()
    # Settings of its own, so that the pictures neither follow nor change your window's.
    settings = str(work_dir / "window_settings.ini")
    analysis_modes.window_settings = lambda: QSettings(settings, QSettings.Format.IniFormat)
    app = QApplication(sys.argv)
    force_light_colour_scheme(app)
    window = MainWindow()
    window.resize(1280, 840)
    link = AgentLink(window)
    link.start()
    window.show()
    window.docked.show_view(DockedView.BENCH)  # the pictures show the elements and their places

    def serve_requests() -> None:
        for request in work_dir.glob("*.viewer"):
            window.docked.show_view(DockedView.BENCH)
            viewer = window.docked.bench_viewer
            viewer.tree.setCurrentItem(viewer.element_section.child(1))  # as if clicked
            request.unlink()
        for request in work_dir.glob("*.shot"):
            window.update_timer.stop()
            window.slow_timer.stop()
            window.recompute_and_redraw()
            window.update_slow_plots()
            for _ in range(5):
                app.processEvents()
            name = request.stem
            window.grab().save(str(DOCS / "img" / f"{name}.png"))
            request.unlink()

    timer = QTimer()
    timer.timeout.connect(serve_requests)
    timer.start(50)
    app.exec()


class Session:
    """One IPython session, plus the window it connects to."""

    def __init__(self, work_dir: Path) -> None:
        self.work_dir = work_dir
        config = Config()
        config.HistoryManager.enabled = False
        config.InteractiveShell.colors = "nocolor"
        config.InteractiveShell.xmode = "Minimal"
        self.shell = InteractiveShell.instance(config=config)
        self.saved_figure = None
        self.window_process = None

        def note_figure(figure, *args, **kwargs) -> None:
            self.saved_figure = figure
            SAVEFIG(figure, *args, **kwargs)  # RayCrafter's reports save figures too

        Figure.savefig = note_figure  # so that "#figure" knows which figure was saved

    def window_request(self, file_name: str) -> None:
        """Ask the window process for something and wait until it has done it."""
        request = self.work_dir / file_name
        request.touch()
        self.wait_until(lambda: not request.exists())

    def wait_until(self, condition) -> None:
        deadline = time.monotonic() + WINDOW_TIMEOUT_S
        while not condition():
            if self.window_process.poll() is not None or time.monotonic() > deadline:
                raise RuntimeError("The RayCrafter window process failed")
            time.sleep(0.05)

    def start_window(self) -> None:
        link_file = Path(os.environ["RAYCRAFTER_LINK_FILE"])
        self.window_process = subprocess.Popen(
            [sys.executable, __file__, "--window", str(self.work_dir)],
            env={**os.environ, "QT_QPA_PLATFORM": "offscreen"},
        )
        self.wait_until(link_file.exists)

    def run_block(self, block: str) -> str:
        """Run one <ipython> block and return the HTML that replaces it: its code, which a
        reader can copy, then any figures and screenshots it made.

        Each block starts from an empty namespace, so that it runs by itself when copied.
        """
        code, figures = [], []

        def picture(name: str, alt: str) -> None:
            figures.append(
                f'<figure><a href="img/{name}.png" title="Open full size">'
                f'<img src="img/{name}.png" alt="{alt}" loading="lazy"></a></figure>'
            )

        self.shell.reset(new_session=False)
        for cell in split_cells(block):
            if cell.startswith(("#figure ", "#save ")):
                directive, name, *alt = cell.split(maxsplit=2)
                assert self.saved_figure is not None, f"{name}: no figure to save"
                SAVEFIG(self.saved_figure, DOCS / "img" / f"{name}.png", dpi=130,
                        bbox_inches="tight")
                self.saved_figure = None
                if directive == "#figure":
                    picture(name, alt[0] if alt else name.split("-", 1)[1].replace("-", " "))
            elif cell.startswith("#screenshot "):
                name = cell.split()[1]
                self.window_request(f"{name}.shot")
                picture(name, "The RayCrafter window")
            elif cell == "#bench-viewer":
                self.window_request("open.viewer")
            else:
                self.run_cell(cell)
                code.append(cell.strip("\n"))
        text = html.escape("\n\n".join(code), quote=False)
        return "\n".join([f'<pre class="python"><code>{text}</code></pre>', *figures])

    def run_cell(self, code: str) -> None:
        """Run one command, and stop the build if it fails."""
        if "Bench.connect()" in code and self.window_process is None:
            self.start_window()
        with capture_output() as captured:
            result = self.shell.run_cell(code, store_history=True)
        if not result.success:
            raise RuntimeError(f"This failed:\n{code}\n{captured.stdout}")

    def close(self) -> None:
        if self.window_process is not None:
            self.window_process.terminate()
            self.window_process.wait()


def split_cells(block: str) -> list[str]:
    """Commands in a block are separated by blank lines; directives stand alone."""
    cells = []
    for chunk in re.split(r"\n\s*\n", block.strip("\n")):
        code = []
        for line in chunk.split("\n"):
            if line.startswith(("#figure ", "#save ", "#screenshot ", "#bench-viewer")):
                if code:
                    cells.append("\n".join(code))
                    code = []
                cells.append(line.strip())
            else:
                code.append(line)
        if code:
            cells.append("\n".join(code))
    return cells


def main(page_name: str) -> None:
    source_name, picture_prefix = PAGES[page_name]
    with tempfile.TemporaryDirectory() as temporary:
        work_dir = Path(temporary)
        os.environ["RAYCRAFTER_LINK_FILE"] = str(work_dir / "agent_link.json")
        DEMO_DIR.mkdir(exist_ok=True)
        os.chdir(DEMO_DIR)
        use_demo_parts_folder()
        for old in (DOCS / "img").glob(f"{picture_prefix}*.png"):
            old.unlink()
        session = Session(work_dir)
        try:
            page = re.sub(
                r"<ipython>\n(.*?)</ipython>",
                lambda match: session.run_block(match.group(1)),
                (DOCS / "scripts" / source_name).read_text(encoding="utf-8"),
                flags=re.S,
            )
        finally:
            session.close()
    (DOCS / f"{page_name}.html").write_text(page, encoding="utf-8")
    print(f"wrote {page_name}.html")


if __name__ == "__main__":
    if sys.argv[1:2] == ["--window"]:
        run_window(Path(sys.argv[2]))
    else:
        main(sys.argv[1] if len(sys.argv) > 1 else "python-api")
