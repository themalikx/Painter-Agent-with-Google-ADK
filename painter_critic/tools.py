"""Drawing tools for the Painter agent.

Every tool draws many pixels in one call (shapes, lines, gradients), so the
picture changes visibly every round. Coordinates are integers on the 200x200
canvas: (0, 0) is the top-left corner and (199, 199) is the bottom-right.
Colours can be hex strings such as "#FF8800" or CSS colour names such as
"orange".

ADK builds each tool's schema from its signature and docstring, so the
docstrings below are written for the model.
"""

from __future__ import annotations

from typing import Any, Optional

from google.adk.tools.tool_context import ToolContext
from PIL import ImageColor

from .canvas import CANVAS_SIZE, Canvas, get_canvas

MAX_LINE_WIDTH = 20
MIN_POLYGON_POINTS = 3


def _parse_color(color: str) -> tuple[int, int, int]:
    """Turn a colour string into an RGB tuple. Raises ValueError if it is invalid.

    The model sometimes wraps the value in extra quotes (e.g. '"#FFA500"'),
    so surrounding quotes and spaces are removed first.
    """
    return ImageColor.getrgb(color.strip().strip("\"'").strip())[:3]


def _error(message: str) -> dict[str, Any]:
    return {"status": "error", "error": message}


def _ok(canvas: Canvas, description: str) -> dict[str, Any]:
    """Record a successful drawing step in the canvas history. Call it while holding the lock."""
    canvas.history.append(description)
    return {"status": "success", "result": f"Done: {description}."}


def _ordered_box(x1: int, y1: int, x2: int, y2: int) -> tuple[int, int, int, int]:
    """Return the box with corners in (left, top, right, bottom) order."""
    return min(x1, x2), min(y1, y2), max(x1, x2), max(y1, y2)


def draw_rectangle(
    x1: int,
    y1: int,
    x2: int,
    y2: int,
    color: str,
    filled: bool,
    tool_context: ToolContext,
) -> dict[str, Any]:
    """Draws an axis-aligned rectangle between two corner points.

    Use it for blocks of colour: ground, water, buildings, tree trunks,
    or large background areas.

    Args:
        x1: X of the first corner (0-199).
        y1: Y of the first corner (0-199).
        x2: X of the opposite corner (0-199).
        y2: Y of the opposite corner (0-199).
        color: Fill/outline colour, e.g. "#1E3A8A" or "darkgreen".
        filled: True to fill the rectangle, False to draw only its outline.

    Returns:
        A dict with "status" and a short description of what was drawn.
    """
    try:
        rgb = _parse_color(color)
    except ValueError:
        return _error(f"Unknown colour '{color}'. Use a hex code like '#FF8800'.")
    box = _ordered_box(x1, y1, x2, y2)
    canvas = get_canvas(tool_context.session.id)
    with canvas.lock:
        if filled:
            canvas.draw().rectangle(box, fill=rgb)
        else:
            canvas.draw().rectangle(box, outline=rgb, width=1)
        return _ok(canvas, f"{'filled' if filled else 'outlined'} rectangle {box} in {color}")


def draw_circle(
    center_x: int,
    center_y: int,
    radius: int,
    color: str,
    filled: bool,
    tool_context: ToolContext,
) -> dict[str, Any]:
    """Draws a circle around a centre point.

    Use it for round shapes: the sun, tree crowns, clouds (several overlapping
    circles), or round highlights.

    Args:
        center_x: X of the centre (0-199).
        center_y: Y of the centre (0-199).
        radius: Radius in pixels (1-150).
        color: Fill/outline colour, e.g. "#FFB703" or "gold".
        filled: True to fill the circle, False to draw only its outline.

    Returns:
        A dict with "status" and a short description of what was drawn.
    """
    if not 1 <= radius <= 150:
        return _error("radius must be between 1 and 150 pixels.")
    try:
        rgb = _parse_color(color)
    except ValueError:
        return _error(f"Unknown colour '{color}'. Use a hex code like '#FF8800'.")
    box = (center_x - radius, center_y - radius, center_x + radius, center_y + radius)
    canvas = get_canvas(tool_context.session.id)
    with canvas.lock:
        if filled:
            canvas.draw().ellipse(box, fill=rgb)
        else:
            canvas.draw().ellipse(box, outline=rgb, width=2)
        return _ok(
            canvas,
            f"{'filled' if filled else 'outlined'} circle centre ({center_x}, {center_y}) "
            f"r={radius} in {color}",
        )


def draw_line(
    x1: int,
    y1: int,
    x2: int,
    color: str,
    width: int,
    tool_context: ToolContext,
    y2: Optional[int] = None,
) -> dict[str, Any]:
    """Draws a straight line between two points.

    Use it for thin details: branches, sun rays, water ripples, reflections,
    horizon lines.

    Args:
        x1: X of the start point (0-199).
        y1: Y of the start point (0-199).
        x2: X of the end point (0-199).
        color: Line colour, e.g. "#FFD166" or "white".
        width: Line thickness in pixels (1-20).
        y2: Y of the end point (0-199). If left out, y2 = y1, which gives a
            horizontal line (useful for water reflections).

    Returns:
        A dict with "status" and a short description of what was drawn.
    """
    if not 1 <= width <= MAX_LINE_WIDTH:
        return _error(f"width must be between 1 and {MAX_LINE_WIDTH}.")
    try:
        rgb = _parse_color(color)
    except ValueError:
        return _error(f"Unknown colour '{color}'. Use a hex code like '#FF8800'.")
    if y2 is None:
        y2 = y1
    canvas = get_canvas(tool_context.session.id)
    with canvas.lock:
        canvas.draw().line((x1, y1, x2, y2), fill=rgb, width=width)
        return _ok(canvas, f"line ({x1}, {y1})->({x2}, {y2}) width={width} in {color}")


def draw_polygon(
    points: list[int],
    color: str,
    tool_context: ToolContext,
) -> dict[str, Any]:
    """Draws a filled polygon through a list of points.

    Use it for irregular shapes: mountains, hills, roofs, shorelines, leaves.

    Args:
        points: Flat list of coordinates [x1, y1, x2, y2, x3, y3, ...] with at
            least 3 points (6 numbers). Example triangle mountain:
            [20, 140, 70, 60, 120, 140].
        color: Fill colour, e.g. "#3B1F4A" or "purple".

    Returns:
        A dict with "status" and a short description of what was drawn.
    """
    if len(points) % 2 != 0:
        # The model often forgets the very last y value. A polygon closes
        # itself, so the unpaired trailing number is dropped instead of failing.
        points = points[:-1]
    if len(points) < 2 * MIN_POLYGON_POINTS:
        return _error(
            "points must be a flat list of x,y pairs with at least 3 points, "
            "e.g. [20, 140, 70, 60, 120, 140]."
        )
    try:
        rgb = _parse_color(color)
    except ValueError:
        return _error(f"Unknown colour '{color}'. Use a hex code like '#FF8800'.")
    xy = [(int(points[i]), int(points[i + 1])) for i in range(0, len(points), 2)]
    canvas = get_canvas(tool_context.session.id)
    with canvas.lock:
        canvas.draw().polygon(xy, fill=rgb)
        return _ok(canvas, f"polygon {xy} in {color}")


def fill_gradient(
    x1: int,
    y1: int,
    x2: int,
    y2: int,
    start_color: str,
    end_color: str,
    vertical: bool,
    tool_context: ToolContext,
) -> dict[str, Any]:
    """Fills a rectangular area with a smooth two-colour gradient.

    Use it for skies, sunset glows, and water that changes colour with depth.

    Args:
        x1: X of the first corner (0-199).
        y1: Y of the first corner (0-199).
        x2: X of the opposite corner (0-199).
        y2: Y of the opposite corner (0-199).
        start_color: Colour at the top (vertical) or left (horizontal) edge.
        end_color: Colour at the bottom (vertical) or right (horizontal) edge.
        vertical: True for top-to-bottom, False for left-to-right.

    Returns:
        A dict with "status" and a short description of what was drawn.
    """
    try:
        start, end = _parse_color(start_color), _parse_color(end_color)
    except ValueError:
        return _error("Unknown colour. Use hex codes like '#FF8800'.")
    left, top, right, bottom = _ordered_box(x1, y1, x2, y2)
    steps = (bottom - top) if vertical else (right - left)
    canvas = get_canvas(tool_context.session.id)
    with canvas.lock:
        draw = canvas.draw()
        for i in range(steps + 1):
            t = i / steps if steps else 0.0
            rgb = tuple(round(s + (e - s) * t) for s, e in zip(start, end))
            if vertical:
                draw.line((left, top + i, right, top + i), fill=rgb)
            else:
                draw.line((left + i, top, left + i, bottom), fill=rgb)
        direction = "vertical" if vertical else "horizontal"
        return _ok(
            canvas,
            f"{direction} gradient {start_color}->{end_color} over "
            f"({left}, {top})-({right}, {bottom})",
        )


def clear_canvas(color: str, tool_context: ToolContext) -> dict[str, Any]:
    """Erases the whole canvas and fills it with one colour.

    Only use it when the drawing has to start over from scratch. Everything
    drawn so far is lost.

    Args:
        color: Background colour for the fresh canvas, e.g. "white".

    Returns:
        A dict with "status" and a short description of what was done.
    """
    try:
        _parse_color(color)
    except ValueError:
        return _error(f"Unknown colour '{color}'. Use a hex code like '#FF8800'.")
    canvas = get_canvas(tool_context.session.id)
    with canvas.lock:
        canvas.reset(color)
        return _ok(canvas, f"cleared the {CANVAS_SIZE}x{CANVAS_SIZE} canvas to {color}")


PAINTER_TOOLS = [
    draw_rectangle,
    draw_circle,
    draw_line,
    draw_polygon,
    fill_gradient,
    clear_canvas,
]
