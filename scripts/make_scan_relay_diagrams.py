"""Draw the two cartoons of the parabolic relay usage example: a close-coupled pair of scan mirrors,
and the same with the first mirror relayed onto the second.

    python3 scripts/make_scan_relay_diagrams.py

It writes ``img/scan-close-coupled.svg`` and ``img/scan-relayed.svg``. The light path is drawn straight
(unfolded) and both scans in one plane, except in the end view. The beams are traced through ideal lenses, so where they
cross is real; the gap between the close-coupled mirrors and the heights are exaggerated.
"""

from __future__ import annotations

from pathlib import Path

IMG = Path(__file__).resolve().parent.parent / "img"
WIDTH, HEIGHT, AXIS_Y = 1000, 330, 165
FIRST, SECOND = "#35688f", "#b8521c"  # the colours of the beams moved by mirror 1 and by mirror 2
INK, SOFT, PAPER = "#3b2f22", "#66553f", "#fbf4e4"
HALF_WIDTH = 9.0  # of the beam, in drawing units
STYLE = 'font-family="EB Garamond, Palatino, Georgia, serif" font-size="18"'


def trace(mirror_z: float, angle: float, edge: float, lenses: list[tuple[float, float]], end_z: float):
    """Points (z, height) of a ray that leaves the mirror's centre line at ``edge`` with ``angle``."""
    points, z, y, slope = [(mirror_z, edge)], mirror_z, edge, angle
    for lens_z, focal_length in lenses:
        if lens_z <= mirror_z:
            continue
        y += slope * (lens_z - z)
        points.append((lens_z, y))
        slope -= y / focal_length
        z = lens_z
    points.append((end_z, y + slope * (end_z - z)))
    return points


def path(points) -> str:
    return " ".join(f"{z:.1f},{AXIS_Y - y:.1f}" for z, y in points)


def beam(mirror_z: float, angle: float, lenses, end_z: float, colour: str) -> str:
    top, bottom, middle = (trace(mirror_z, angle, e, lenses, end_z) for e in (HALF_WIDTH, -HALF_WIDTH, 0.0))
    # One piece for each space, so that a beam that crosses itself at a focus is still filled.
    pieces = "".join(
        f'<polygon points="{path([top[i], top[i + 1], bottom[i + 1], bottom[i]])}" fill="{colour}" fill-opacity="0.20"/>'
        for i in range(len(top) - 1)
    )
    return pieces + f'<polyline points="{path(middle)}" fill="none" stroke="{colour}" stroke-width="2"/>'


def text(z: float, y: float, words: str, colour: str = INK, anchor: str = "middle") -> str:
    return f'<text x="{z}" y="{y}" fill="{colour}" text-anchor="{anchor}">{words}</text>'


def lens(z: float, half: float, name: str) -> str:
    bulge = 11
    return (
        f'<path d="M{z} {AXIS_Y - half} Q{z + bulge * 2} {AXIS_Y} {z} {AXIS_Y + half} Q{z - bulge * 2} {AXIS_Y} {z} {AXIS_Y - half}Z" '
        f'fill="#a9c0cf" fill-opacity="0.55" stroke="#47718f" stroke-width="1.5"/>' + text(z, AXIS_Y + half + 24, name)
    )


def mirror(z: float, colour: str) -> str:
    return (
        f'<line x1="{z - 11}" y1="{AXIS_Y + 24}" x2="{z + 11}" y2="{AXIS_Y - 24}" stroke="{colour}" '
        'stroke-width="6" stroke-linecap="round"/>'
    )


def footprints(z: float, offsets: list[tuple[float, float, str]], words: str) -> str:
    """The back aperture seen along the light, with each beam's circle on it (across, up, colour)."""
    radius = 42
    circles = "".join(
        f'<circle cx="{z + across:.1f}" cy="{AXIS_Y - up:.1f}" r="27" fill="{colour}" fill-opacity="0.14" stroke="{colour}" stroke-width="2"/>'
        for across, up, colour in offsets
    )
    return (
        f'<circle cx="{z}" cy="{AXIS_Y}" r="{radius}" fill="none" stroke="{INK}" stroke-width="2"/>{circles}'
        + text(z, AXIS_Y + radius + 26, words)
    )


def draw(name: str, title: str, mirrors: tuple[float, float], lenses, labels, aperture_z: float, caption: str) -> None:
    beams, offsets = [], []
    for z, angle, colour in ((mirrors[0], 0.34, FIRST), (mirrors[1], 0.22, SECOND)):
        for sign in (1, -1):
            beams.append(beam(z, sign * angle, lenses, aperture_z, colour))
            walk = trace(z, sign * angle, 0.0, lenses, aperture_z)[-1][1]
            # The mirrors scan at right angles to each other, which only the end view can show.
            offsets.append((0.0, walk, colour) if colour == FIRST else (walk, 0.0, colour))
    body = [
        f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {WIDTH} {HEIGHT}" role="img" {STYLE}><title>{title}</title>',
        f'<rect width="{WIDTH}" height="{HEIGHT}" fill="{PAPER}"/>',
        f'<line x1="10" y1="{AXIS_Y}" x2="{aperture_z}" y2="{AXIS_Y}" stroke="#b09c7c" stroke-dasharray="5 5"/>',
        f'<rect x="10" y="{AXIS_Y - HALF_WIDTH}" width="{mirrors[1] - 10 if len(lenses) == 2 else mirrors[0] - 10}" '
        f'height="{2 * HALF_WIDTH}" fill="{SOFT}" fill-opacity="0.22"/>',
        text(10, AXIS_Y - 18, "laser", SOFT, "start"),
        *beams,
        *(lens(z, half, label) for (z, _), (half, label) in zip(lenses, labels, strict=True)),
        mirror(mirrors[0], FIRST),
        mirror(mirrors[1], SECOND),
        text(mirrors[0], AXIS_Y - 42, "mirror 1", FIRST, "end" if len(lenses) == 2 else "middle"),
        text(mirrors[1], AXIS_Y - 42, "mirror 2", SECOND, "start" if len(lenses) == 2 else "middle"),
        *(
            f'<line x1="{aperture_z}" y1="{AXIS_Y + s * 42}" x2="{aperture_z}" y2="{AXIS_Y + s * 84}" stroke="{INK}" stroke-width="5"/>'
            for s in (1, -1)
        ),
        text(aperture_z, AXIS_Y - 112, "objective’s"),
        text(aperture_z, AXIS_Y - 94, "back aperture"),
        footprints(930, offsets, "seen end-on"),
        text(WIDTH / 2, HEIGHT - 12, caption, SOFT),
        "</svg>",
    ]
    (IMG / name).write_text("\n".join(body) + "\n", encoding="utf-8")
    print("wrote", name, [(round(x, 1), round(y, 1)) for x, y, _ in offsets])


def main() -> None:
    scan, tube = 130.0, 200.0
    # The point midway between the mirrors is imaged onto the back aperture (a 4f system).
    middle = 150.0
    draw(
        "scan-close-coupled.svg", "Two close-coupled scan mirrors: both beams walk on the back aperture",
        (middle - 24, middle + 24), [(middle + scan, scan), (middle + 2 * scan + tube, tube)],
        [(74, "scan lens"), (74, "tube lens")], middle + 2 * scan + 2 * tube,
        "Only the point midway between the mirrors is imaged onto the back aperture, so both beams walk.",
    )
    relay, scan, tube, first = 75.0, 90.0, 120.0, 70.0
    second = first + 4 * relay
    draw(
        "scan-relayed.svg", "Mirror 1 relayed onto mirror 2: both beams stay still on the back aperture",
        (first, second),
        [(first + relay, relay), (first + 3 * relay, relay), (second + scan, scan), (second + 2 * scan + tube, tube)],
        [(56, "relay lens 1"), (56, "relay lens 2"), (60, "scan lens"), (60, "tube lens")], second + 2 * scan + 2 * tube,
        "A relay images mirror 1 onto mirror 2. Both are then imaged onto the back aperture, and the beams stay still.",
    )


if __name__ == "__main__":
    main()
