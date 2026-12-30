"""External computer-vision fishing helper for GPO.

This script reads pixels from the desktop and sends ordinary mouse input. It
does not inspect, modify, or inject into the Roblox process.
"""

from __future__ import annotations

import json
import os
import sys
import threading
import time
from collections import deque
from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import cv2
import mss
import numpy as np
from pynput import keyboard, mouse
from pynput.mouse import Button

import gpo_merchant as merchant
import gpo_sale as sale


CONFIG_NAME = "gpo_fishing_config.json"


def data_folder(program: Path, frozen: bool) -> Path:
    """Where the settings, the pictures and the log are kept.

    The installed program uses a folder of its own in AppData, so an update
    never erases the settings. With a settings file beside the program, as in
    older versions, everything stays there.
    """
    if not frozen or (program / CONFIG_NAME).exists():
        return program
    base = Path(os.environ.get("LOCALAPPDATA") or Path.home())
    folder = base / "GPO Fishing Macro"
    folder.mkdir(parents=True, exist_ok=True)
    return folder


FROZEN = bool(getattr(sys, "frozen", False))
ROOT = data_folder(Path(sys.executable if FROZEN else __file__).resolve().parent, FROZEN)
CONFIG_PATH = ROOT / CONFIG_NAME
MAX_LOG_BYTES = 5_000_000

DEFAULT_CONFIG: dict[str, Any] = {
    "toggle_key": "<f6>",
    "calibrate_key": "<f8>",
    "minigame_area": [0.5333, 0.3278, 0.0807, 0.4407],
    "play_area": [0.5430, 0.3851, 0.0339, 0.3261],
    "progress_area": [0.5753, 0.3983, 0.0226, 0.3173],
    "hold_rises": True,
    "green_progress_threshold": 0.98,
    "progress_reset_peak_threshold": 0.75,
    "progress_reset_low_threshold": 0.05,
    "progress_reset_confirm_seconds": 0.25,
    "minigame_confirm_seconds": 0.08,
    "minigame_confirm_gap_seconds": 0.04,
    "minigame_end_confirm_seconds": 0.65,
    "target_prediction_seconds": 0.05,
    "alignment_deadband_px": 0,
    "control_prediction_seconds": 0.06,
    "frame_log": True,
    "dropout_grace_seconds": 0.1,
    "top_hidden_zone": 0.10,
    "top_hidden_seconds": 2.0,
    "bar_reference": "centro",
    "save_diagnostics": True,
    "bait_enabled": False,
    "bait_on_start": False,
    "bait_amount": 50,
    "bait_every_casts": 50,
    "bait_points": {},
    "bait_step_seconds": 1.2,
    "best_bait_enabled": False,
    "fruit_enabled": False,
    "fruits_total": 0,
    "sell_enabled": False,
    "sell_on_start": False,
    "sell_every_casts": 50,
    "sell_rarities": ["comum", "rara"],
    "sell_step_seconds": 0.6,
    "money_full_width": 0.086,
    "merchant_enabled": False,
    "merchant_items": {},
    "merchant_test": False,
    # Sells even the kept fish when the mythical chest is there and money lacks.
    "merchant_sell_any": True,
    "config_version": 3,
    "area_calibrated": False,
    "setup_done": False,
    "bite_wait_seconds": 12.0,
    "recast_delay_seconds": 0.3,
    "minigame_lost_seconds": 0.8,
    "loop_delay_seconds": 0.005,
    "cast_click_seconds": 0.07,
    "debug_log_seconds": 0.1,
}


# Settings from older versions that no longer exist.
REMOVED_SETTINGS = (
    "cursor_x", "follow_cursor", "dry_run", "control_area", "line_brightness",
    "max_empty_casts",
)


@dataclass
class Vision:
    target_y: int | None
    control_y: int | None
    progress: float
    target_score: int


def load_config() -> dict[str, Any]:
    if not CONFIG_PATH.exists():
        CONFIG_PATH.write_text(
            json.dumps(DEFAULT_CONFIG, indent=2), encoding="utf-8"
        )

    user_config = json.loads(CONFIG_PATH.read_text(encoding="utf-8"))
    config = DEFAULT_CONFIG.copy()
    config.update(user_config)
    if int(user_config.get("config_version", 1)) < 2:
        config["alignment_deadband_px"] = 0
        config["config_version"] = 2
    if int(user_config.get("config_version", 1)) < 3:
        config["bar_reference"] = "topo"
        config["config_version"] = 3
    for name in REMOVED_SETTINGS:
        config.pop(name, None)
    if "setup_done" not in user_config:
        # Whoever already marked points in an older version knows the program.
        config["setup_done"] = config["area_calibrated"] = bool(config["bait_points"])
    return config


def save_config(config: dict[str, Any]) -> None:
    CONFIG_PATH.write_text(json.dumps(config, indent=2), encoding="utf-8")


def calibrate_area(
    config: dict[str, Any], parent: Any, confirm: threading.Event
) -> dict[str, Any] | None:
    """Show a temporary transparent overlay for selecting the full minigame.

    The game usually keeps the keyboard, so the window cannot wait for a key of
    its own: F8 (which works everywhere) sets `confirm`, and the box is saved.
    """
    try:
        import tkinter as tk
    except ImportError as error:
        print(f"Não consegui abrir a calibração: {error}")
        return None

    with mss.mss() as sct:
        monitor = sct.monitors[1]
        screen_w = int(monitor["width"])
        screen_h = int(monitor["height"])

    left, top, width, height = config.get(
        "minigame_area", DEFAULT_CONFIG["minigame_area"]
    )
    x1 = max(0, round(left * screen_w))
    y1 = max(0, round(top * screen_h))
    x2 = min(screen_w - 1, x1 + max(80, round(width * screen_w)))
    y2 = min(screen_h - 1, y1 + max(100, round(height * screen_h)))

    root = tk.Toplevel(parent)
    root.title("GPO - calibrar área do minigame")
    root.attributes("-fullscreen", True)
    root.attributes("-topmost", True)
    transparent_key = "#ff00ff"
    root.configure(bg=transparent_key)
    try:
        root.wm_attributes("-transparentcolor", transparent_key)
    except tk.TclError:
        root.attributes("-alpha", 0.22)

    canvas = tk.Canvas(
        root,
        bg=transparent_key,
        highlightthickness=0,
        cursor="crosshair",
    )
    canvas.pack(fill="both", expand=True)

    rect_id: int | None = None
    handle_ids: list[int] = []
    hint_id: int | None = None
    mode: str | None = None
    corner: str | None = None
    start_x = 0
    start_y = 0
    start_rect = (x1, y1, x2, y2)
    result: dict[str, Any] | None = None

    def draw(
        hint: str = "Arraste a caixa para mover; arraste um canto para redimensionar. "
        "F8 salva · Esc cancela",
    ) -> None:
        nonlocal rect_id, handle_ids, hint_id
        if rect_id is not None:
            canvas.delete(rect_id)
        for item in handle_ids:
            canvas.delete(item)
        if hint_id is not None:
            canvas.delete(hint_id)

        rect_id = canvas.create_rectangle(
            x1,
            y1,
            x2,
            y2,
            outline="#16a8ff",
            width=4,
            fill="#087fff",
            stipple="gray25",
        )
        handle_ids = []
        size = 9
        for hx, hy in ((x1, y1), (x2, y1), (x1, y2), (x2, y2)):
            handle_ids.append(
                canvas.create_rectangle(
                    hx - size,
                    hy - size,
                    hx + size,
                    hy + size,
                    fill="#16a8ff",
                    outline="white",
                    width=2,
                )
            )
        hint_id = canvas.create_text(
            screen_w // 2,
            28,
            text=hint,
            fill="white",
            font=("Segoe UI", 14, "bold"),
        )

    def nearby_corner(x: int, y: int) -> str | None:
        corners = {"nw": (x1, y1), "ne": (x2, y1), "sw": (x1, y2), "se": (x2, y2)}
        for name, (cx, cy) in corners.items():
            if abs(x - cx) <= 18 and abs(y - cy) <= 18:
                return name
        return None

    def on_press(event: Any) -> None:
        nonlocal mode, corner, start_x, start_y, start_rect, x1, y1, x2, y2
        start_x, start_y = int(event.x), int(event.y)
        start_rect = (x1, y1, x2, y2)
        corner = nearby_corner(start_x, start_y)
        if corner is not None:
            mode = "resize"
        elif x1 <= start_x <= x2 and y1 <= start_y <= y2:
            mode = "move"
        else:
            mode = "draw"
            x1 = x2 = start_x
            y1 = y2 = start_y
        draw()

    def on_motion(event: Any) -> None:
        nonlocal x1, y1, x2, y2
        x, y = int(event.x), int(event.y)
        if mode == "move":
            old_x1, old_y1, old_x2, old_y2 = start_rect
            dx, dy = x - start_x, y - start_y
            rect_w, rect_h = old_x2 - old_x1, old_y2 - old_y1
            x1 = max(0, min(screen_w - rect_w, old_x1 + dx))
            y1 = max(0, min(screen_h - rect_h, old_y1 + dy))
            x2, y2 = x1 + rect_w, y1 + rect_h
        elif mode == "draw":
            x1, x2 = sorted((start_x, max(0, min(screen_w - 1, x))))
            y1, y2 = sorted((start_y, max(0, min(screen_h - 1, y))))
        elif mode == "resize" and corner is not None:
            x = max(0, min(screen_w - 1, x))
            y = max(0, min(screen_h - 1, y))
            if "w" in corner:
                x1 = min(x, x2 - 50)
            else:
                x2 = max(x, x1 + 50)
            if "n" in corner:
                y1 = min(y, y2 - 70)
            else:
                y2 = max(y, y1 + 70)
        else:
            return
        draw()

    def on_release(_event: Any) -> None:
        nonlocal mode, corner
        mode = None
        corner = None

    def save() -> None:
        nonlocal result
        if x2 - x1 < 60 or y2 - y1 < 80:
            draw("A caixa está pequena demais. Aumente e aperte F8 de novo · Esc cancela")
            return
        calibrated = config.copy()
        area = [x1 / screen_w, y1 / screen_h, (x2 - x1) / screen_w, (y2 - y1) / screen_h]
        calibrated["minigame_area"] = area
        calibrated["area_calibrated"] = True
        calibrated.update(detector_areas(area))
        save_config(calibrated)
        result = calibrated
        root.destroy()

    def on_cancel(_event: Any = None) -> None:
        root.destroy()

    def check_confirm() -> None:
        if not root.winfo_exists():
            return  # Canceled.
        if confirm.is_set():
            confirm.clear()
            save()
        if result is None:
            root.after(50, check_confirm)

    canvas.bind("<ButtonPress-1>", on_press)
    canvas.bind("<B1-Motion>", on_motion)
    canvas.bind("<ButtonRelease-1>", on_release)
    root.bind("<Escape>", on_cancel)
    draw()
    root.after(50, check_confirm)
    root.focus_force()
    parent.wait_window(root)
    return result


def normalized_rect(rect: list[float], screen_w: int, screen_h: int) -> dict[str, int]:
    left, top, width, height = rect
    x = max(0, min(screen_w - 1, round(left * screen_w)))
    y = max(0, min(screen_h - 1, round(top * screen_h)))
    w = max(1, min(screen_w - x, round(width * screen_w)))
    h = max(1, min(screen_h - y, round(height * screen_h)))
    return {"left": x, "top": y, "width": w, "height": h}


def detector_areas(area: list[float]) -> dict[str, Any]:
    """Split the selected full-minigame box into focused detector regions."""
    left, top, width, height = area
    return {
        "play_area": [left + width * 0.12, top + height * 0.13, width * 0.42, height * 0.74],
        "progress_area": [left + width * 0.52, top + height * 0.16, width * 0.28, height * 0.72],
    }


def find_key_hint(image: np.ndarray, screen_h: int) -> tuple[int, int, int, int] | None:
    """Box (left, top, right, bottom) of a key hint, like the T of the buyer.

    The key is drawn as a hollow pure white square, a little taller than wide.
    """
    white = cv2.inRange(np.ascontiguousarray(image), (240, 240, 240), (255, 255, 255))
    _count, _labels, stats, _centers = cv2.connectedComponentsWithStats(white)
    for left, top, width, height, pixels in stats[1:].tolist():
        if (
            0.028 <= width / screen_h <= 0.055
            and 0.030 <= height / screen_h <= 0.060
            and 0.75 <= width / height <= 1.05
            and 0.12 <= pixels / (width * height) <= 0.50
        ):
            # A key has two straight sides and is empty next to them.
            box = white[top : top + height, left : left + width] > 0
            edge = max(3, round(width * 0.12))
            sides = box[:, :edge].any(axis=1).mean(), box[:, -edge:].any(axis=1).mean()
            middle = box[height // 3 : height * 2 // 3]
            empty = middle[:, edge + 2 : width // 4 + 1].mean()
            if min(sides) >= 0.6 and empty <= 0.2:
                return left, top, left + width - 1, top + height - 1
    return None


def hint_rows(hint: tuple[int, int, int, int] | None, rows: int) -> np.ndarray:
    """Rows shaded by the round background of the key hint."""
    shaded = np.zeros(rows, dtype=bool)
    if hint is not None:
        _left, top, _right, bottom = hint
        reach = round((bottom - top + 1) * 1.15)
        middle = (top + bottom) // 2
        shaded[max(0, middle - reach) : middle + reach + 1] = True
    return shaded


def find_tube(
    image: np.ndarray,
    min_rows: int,
    shaded: np.ndarray | None = None,
    near: int | None = None,
) -> int | None:
    """Center column of the light blue minigame tube, or None without minigame.

    The blue changes with the time of day, so look for the shape: a narrow
    blue column with the dark outline on both sides. With more than one match,
    keep the one closest to where the tube was (near).
    """
    if shaded is None:
        shaded = np.zeros(image.shape[0], dtype=bool)
    blue = tube_blue_mask(image, shaded)
    counts = np.count_nonzero(blue, axis=0)
    columns = np.flatnonzero(counts >= min_rows)
    if columns.size == 0:
        return None
    centers = []
    for group in np.split(columns, np.where(np.diff(columns) > 2)[0] + 1):
        left, right = int(group[0]), int(group[-1])
        if not 4 <= right - left + 1 <= 24 or left < 8 or right + 8 >= image.shape[1]:
            continue
        center = (left + right) // 2
        # The hint also changes the outline, so check it on the other rows.
        rows = blue[:, center] & ~shaded
        if not rows.any():
            continue
        outline_left = dark_mask(image[:, left - 8 : left])[rows].any(axis=1)
        outline_right = dark_mask(image[:, right + 1 : right + 9])[rows].any(axis=1)
        if float(np.mean(outline_left & outline_right)) >= 0.70:
            centers.append(center)
    if not centers:
        return None
    return centers[0] if near is None else min(centers, key=lambda x: abs(x - near))


# With the screen brightness low, the captured picture gets more contrast. The
# blue of the tube was measured from 155 to 218 and the gray of the bar from 37
# to 48; the limits leave some room above that.
TUBE_MAX_SATURATION = 235
BAR_MAX_GRAY = 56


def tube_blue_mask(image: np.ndarray, shaded: np.ndarray | None = None) -> np.ndarray:
    hsv = cv2.cvtColor(np.ascontiguousarray(image), cv2.COLOR_BGR2HSV)
    blue = cv2.inRange(hsv, (84, 90, 225), (104, TUBE_MAX_SATURATION, 255)) > 0
    if shaded is not None and shaded.any():
        # Under a key hint the same blue looks darker and grayer.
        dim = cv2.inRange(hsv, (92, 55, 160), (116, TUBE_MAX_SATURATION, 255)) > 0
        blue |= dim & shaded[:, None]
    return blue


def dark_mask(image: np.ndarray) -> np.ndarray:
    """Neutral near-black of the bar and of the tube outline."""
    high, low = image.max(axis=2), image.min(axis=2)
    return (high <= 75) & (high - low <= 16)


def find_fish_line(
    image: np.ndarray,
    center: int,
    extent: tuple[int, int] | None = None,
    hint: tuple[int, int, int, int] | None = None,
) -> tuple[int | None, int]:
    """Row of the white line that crosses the whole tube, and its width there.

    extent limits the search to the tube, because boxes below it have white
    borders too. The borders of the key hint are skipped.
    """
    inside = image[:, max(0, center - 8) : center + 9]
    light = inside.min(axis=2)
    white = np.count_nonzero(light >= 200, axis=1)
    if hint is not None:
        left, top, right, bottom = hint
        shaded = hint_rows(hint, image.shape[0])
        white[shaded] = np.count_nonzero(light[shaded] >= 170, axis=1)
        if left <= center + 8 and right >= center - 8:
            border = max(4, round((bottom - top + 1) * 0.2))
            white[max(0, top - 1) : top + border] = 0
            white[bottom - border + 1 : bottom + 2] = 0
    if extent is not None:
        white[: max(0, extent[0])] = 0
        white[max(0, extent[1] + 1) :] = 0
    rows = np.flatnonzero(white >= inside.shape[1] * 0.85)
    if rows.size == 0:
        return None, int(white.max())
    runs = np.split(rows, np.where(np.diff(rows) > 1)[0] + 1)
    best = max(runs, key=lambda run: (len(run) <= 8, int(white[run].sum())))
    return (int(best[0]) + int(best[-1])) // 2, int(white[best].max())


def find_bar_rows(
    image: np.ndarray, center: int, shaded: np.ndarray | None = None
) -> tuple[int, int] | None:
    """First and last row of the black bar inside the tube."""
    inside = slice(max(0, center - 3), center + 4)
    # The bar is a flat neutral gray; wood and boxes are not.
    strip = image[:, inside].astype(np.int16)
    high, low = strip.max(axis=2), strip.min(axis=2)
    match = (high <= BAR_MAX_GRAY) & (low >= 30) & (high - low <= 4)
    if shaded is not None:
        # Under a key hint the gray goes from about 26 to about 130.
        match |= (high <= 142) & (low >= 18) & (high - low <= 12) & shaded[:, None]
    dark = np.mean(match, axis=1) >= 0.8
    if shaded is not None:
        # The white side of the key may cover part of the bar: skip its pixels.
        seen = np.count_nonzero(low < 200, axis=1)
        dark |= shaded & (seen >= 2) & (np.count_nonzero(match, axis=1) >= seen * 0.6)
    blue = np.mean(tube_blue_mask(image[:, inside], shaded), axis=1) >= 0.3
    rows = np.flatnonzero(dark)
    if rows.size == 0:
        return None
    # The fish line or a text drawn over the bar splits it. Pieces with no blue
    # between them are the same bar.
    pieces = [[int(rows[0]), int(rows[0])]]
    for row in rows[1:]:
        previous = pieces[-1][1]
        if row - previous <= 24 and not blue[previous + 1 : row].any():
            pieces[-1][1] = int(row)
        else:
            pieces.append([int(row), int(row)])
    top, bottom = max(pieces, key=lambda piece: piece[1] - piece[0])
    if bottom - top + 1 < max(12, image.shape[0] * 0.04):
        return None
    return top, bottom


def find_control_bar(
    image: np.ndarray, center: int, reference: str, shaded: np.ndarray | None = None
) -> int | None:
    """Top or center of the black bar inside the tube."""
    bar = find_bar_rows(image, center, shaded)
    if bar is None:
        return None
    return bar[0] if reference == "topo" else (bar[0] + bar[1]) // 2


def tube_extent(
    image: np.ndarray, center: int, shaded: np.ndarray | None = None
) -> tuple[int, int] | None:
    """First and last row of the tube: its blue plus the black bar."""
    inside = slice(max(0, center - 3), center + 4)
    blue = np.mean(tube_blue_mask(image[:, inside], shaded), axis=1) >= 0.3
    rows = np.flatnonzero(blue).tolist() + list(find_bar_rows(image, center, shaded) or ())
    return (min(rows) - 12, max(rows) + 12) if rows else None


# The minigame grows and shrinks with the camera zoom, and the limits above were
# measured with a tube of about 300 pixels. Other sizes are resized to that.
TUBE_ROWS = 300
TUBE_MIN_ROWS = 119
ZOOM_SCALES = (1.0, 1.5, 2.2, 3.0, 0.6)


@dataclass
class Minigame:
    """What was found in the picture, in rows and columns of that picture."""

    tube_x: int
    top: int
    bottom: int
    line_y: int | None
    bar_y: int | None
    score: int
    shaded: np.ndarray | None  # Rows under a key hint.


def read_minigame(
    image: np.ndarray,
    screen_h: int,
    reference: str = "centro",
    scale: float = 1.0,
    near: int | None = None,
) -> Minigame | None:
    """Find the tube, the fish line and the bar, resizing the picture first."""
    if scale != 1:
        method = cv2.INTER_CUBIC if scale > 1 else cv2.INTER_AREA
        view = cv2.resize(image, None, fx=scale, fy=scale, interpolation=method)
    else:
        view = image
    hint = find_key_hint(view, round(screen_h * scale))
    shaded = hint_rows(hint, view.shape[0])
    if near is not None:
        near = round(near * scale)
    center = find_tube(view, TUBE_MIN_ROWS, shaded, near)
    if center is None:
        return None
    extent = tube_extent(view, center, shaded)
    line_y, score = find_fish_line(view, center, extent, hint)
    bar_y = find_control_bar(view, center, reference, shaded)
    if extent is None:
        extent = (0, view.shape[0])

    def back(value: int) -> int:
        return min(image.shape[0] - 1, max(0, round(value / scale)))

    if hint is None:
        shaded = None
    elif scale != 1:
        shaded = shaded[[min(len(shaded) - 1, int(y * scale)) for y in range(image.shape[0])]]
    return Minigame(
        round(center / scale), back(extent[0] + 12), back(extent[1] - 12),
        None if line_y is None else back(line_y),
        None if bar_y is None else back(bar_y),
        score, shaded,
    )


def fit_zoom(
    image: np.ndarray, screen_h: int, reference: str, scale: float
) -> float | None:
    """Scale that gives the tube its usual size, if it is visible with `scale`."""
    found = read_minigame(image, screen_h, reference, scale)
    if found is None or found.line_y is None or found.bar_y is None:
        return None
    best = TUBE_ROWS / max(1, found.bottom - found.top)
    if 0.8 <= best <= 1.25:
        best = 1.0  # The usual size needs no resizing.
    if best != 1 and 0.8 <= best / scale <= 1.25:
        return scale
    better = read_minigame(image, screen_h, reference, best)
    if better is not None and better.line_y is not None and better.bar_y is not None:
        return best
    return scale


def green_progress(image: np.ndarray) -> float:
    """Estimate filled height from the strongest vertical green run."""
    hsv = cv2.cvtColor(image, cv2.COLOR_BGR2HSV)
    green = (
        (hsv[:, :, 0] >= 28)
        & (hsv[:, :, 0] <= 85)
        & (hsv[:, :, 1] >= 75)
        & (hsv[:, :, 2] >= 90)
    )
    column_scores = np.count_nonzero(green, axis=0)
    if column_scores.size == 0:
        return 0.0
    best_x = int(np.argmax(column_scores))
    column = green[:, best_x]
    return float(np.count_nonzero(column)) / max(1, column.size)


def predict_position(history: deque[tuple[float, int]], lead: float) -> int:
    """Extrapolate the latest position using the velocity of the last 100 ms."""
    now, latest = history[-1]
    recent = [(t - now, y) for t, y in history if now - t <= 0.1]
    if len(recent) < 3 or recent[-1][0] - recent[0][0] < 0.02:
        return latest
    times, positions = zip(*recent)
    velocity = float(np.polyfit(times, positions, 1)[0])
    velocity = max(-1200.0, min(1200.0, velocity))
    offset = max(-35.0, min(35.0, velocity * lead))
    return round(latest + offset)


def alignment_hold_action(
    target_y: int,
    control_y: int,
    deadband_px: int,
    hold_rises: bool,
) -> bool | None:
    """Return True to hold, False to release, or None while aligned."""
    delta = target_y - control_y
    if hold_rises:
        if delta < -deadband_px:
            return True
        if delta > deadband_px:
            return False
    else:
        if delta > deadband_px:
            return True
        if delta < -deadband_px:
            return False
    return None


BAIT_POINTS = ("sim", "quantidade", "comprar", "cancelar")
FRUIT_POINT = "armazenar"
MONEY_POINT = "dinheiro"
SELL_POINTS = (
    MONEY_POINT, "claro", "vender_tudo", "aceitar", "fechar", "continuar"
)
MAX_SELL_CLICKS = 40
# Parts of a fish card, in pixels from the center of its Vender Tudo button:
# left, top, right, bottom.
CARD_BOX = (-125, -75, 40, 12)
PRICE_BOX = (-27, -72, 40, -48)
AMOUNT_BOX = (-62, -12, -36, 5)
# A single remaining fish is centered: its button moves 88 px right at 1080p.
LAST_FISH = "ultimo_peixe"
LAST_FISH_SHIFT = 88 / 1080
ROD_SLOT = "1"
FRUIT_SLOT = "2"
PHONE_SLOT = "2"  # Only with the merchant on; then the fruit falls in the 3.
FRUIT_SLOT_WITH_PHONE = "3"
SLOT_KEYS = "1234567890"
STORE_TRIES = 3
FRUIT_RETRY_CASTS = 10
NO_BITE_WARNING = 10
FILL_SECONDS = 180  # The money is filled this long before the merchant comes.
CHEST_SALES = 2  # Times to go back to the fish for the chest, in one visit.
MERCHANT_TRIES = 4  # In each visit of the merchant (he stays for 10 minutes).
MERCHANT_RETRY_SECONDS = 60.0
SHOP_FOLDER = "lojas"  # Pictures of each visit to the merchant.
SHOP_VISITS_KEPT = 50
MERCHANT_MAX_BUYS = 30  # Of one item in one visit, even with no limit set.
# Hotbar and inventory, measured like the bait list (see BAIT_LIST_BOX).
HOTBAR_BOX = (-400, 995, 800, 75)
SLOT_STEP = 78.3
SLOT_Y = 1040
MONEY_LEFT, MONEY_RIGHT = -46, 194  # Around the calibrated money point.
MAX_BLIND_SALES = 40  # One by one, when the money cannot be read.
BAG_BOX = (-350, 455, 710, 106)
BAG_ITEM_X, BAG_ITEM_STEP, BAG_ITEM_Y, BAG_ITEMS = -313, 85, 508, 8


def bag_key() -> Any:
    """The key under Esc: (') on Brazilian keyboards and (`) on American ones."""
    if sys.platform == "win32":
        import ctypes

        code = ctypes.windll.user32.MapVirtualKeyW(0x29, 1)
        if code:
            return keyboard.KeyCode.from_vk(code)
    return "'"


BAG_KEY = bag_key()


def slot_offset(index: int, count: int) -> float:
    """Middle of a hotbar place, from the middle of the screen."""
    return (index - (count - 1) / 2) * SLOT_STEP


def hotbar_slots(image: np.ndarray) -> list[bool]:
    """One item per place on the hotbar: True where there is a fruit.

    Places are found by the white number above them. Closed, the hotbar only
    shows the used ones; with the inventory open it shows all 10.
    """
    hsv = cv2.cvtColor(np.ascontiguousarray(image), cv2.COLOR_BGR2HSV)
    sat, val = hsv[:, :, 1], hsv[:, :, 2]
    white, black = (val >= 200) & (sat <= 50), val <= 20
    for count in range(len(SLOT_KEYS), 0, -1):
        middles = [
            round(image.shape[1] / 2 + slot_offset(index, count))
            for index in range(count)
        ]
        if all(
            12 <= np.count_nonzero(white[4:19, x - 8 : x + 8]) <= 110 for x in middles
        ):
            # A fruit is a black ball with a white "?" in the middle.
            return [
                bool(black[30:65, x - 17 : x + 17].mean() >= 0.3
                     and white[30:60, x - 10 : x + 10].mean() >= 0.08)
                for x in middles
            ]
    return []


def slots_in_hand(image: np.ndarray, count: int) -> list[int]:
    """Which places of the hotbar look chosen (0 is the first one shown).

    Its frame is pure white; the frames of the others are see-through.
    """
    light = image.min(axis=2)
    chosen = []
    for index in range(count):
        x = round(image.shape[1] / 2 + slot_offset(index, count))
        sides = [
            light[25:62, x + first : x + first + 12].max(axis=1) for first in (-34, 22)
        ]
        if np.median(np.concatenate(sides)) >= 225:
            chosen.append(index)
    return chosen


def is_phone(image: np.ndarray, index: int, count: int) -> bool:
    """True when that place of the hotbar has the brown Snail Phone.

    Clicking with a fruit in the hand would eat it, so this is checked first.
    """
    x = round(image.shape[1] / 2 + slot_offset(index, count))
    picture = np.ascontiguousarray(image[18:62, x - 18 : x + 18])
    hsv = cv2.cvtColor(picture, cv2.COLOR_BGR2HSV)
    hue, sat, val = hsv[:, :, 0], hsv[:, :, 1], hsv[:, :, 2]
    brown = (hue >= 4) & (hue <= 13) & (sat >= 90) & (sat <= 165) & (val >= 70) & (val <= 170)
    white = (sat <= 40) & (val >= 220)
    return bool(brown.mean() >= 0.17 and white.mean() >= 0.03)


def free_bag_places(image: np.ndarray) -> list[tuple[int, int]]:
    """Where to drop a fruit: the empty places after the last item."""
    val = cv2.cvtColor(np.ascontiguousarray(image), cv2.COLOR_BGR2HSV)[:, :, 2]
    middle_y = BAG_ITEM_Y - BAG_BOX[1]
    first_free = 0
    for index in range(BAG_ITEMS):
        x = BAG_ITEM_X + BAG_ITEM_STEP * index - BAG_BOX[0]
        darker = 0
        for side in (-26, 26):
            columns = slice(x + side - 3, x + side + 4)
            for inner, outer in ((-26, -43), (26, 43)):
                inside = np.median(val[middle_y + inner - 2 : middle_y + inner + 3, columns])
                outside = np.median(val[middle_y + outer - 2 : middle_y + outer + 3, columns])
                darker += bool(inside < 0.8 * outside)
        if darker >= 3:  # The box of an item is darker than the inventory.
            first_free = index + 1
    places = [
        (BAG_ITEM_X + BAG_ITEM_STEP * index, BAG_ITEM_Y)
        for index in range(first_free, BAG_ITEMS)
    ]
    return places + [(170, 690)]  # Empty corner, if the line of items is full.


# The bait list, measured from the middle of a 1080 px high screen. It is always
# at the same place and grows downwards.
BAIT_LIST_BOX = (-130, 765, 260, 170)
BAIT_WARNING_BOX = (-130, 118, 260, 60)
BAIT_KINDS = ("lendaria", "rara", "comum")  # From the best to the worst.
BAIT_NAMES = {"lendaria": "lendária", "rara": "rara", "comum": "comum"}


@dataclass
class Bait:
    kind: str
    y: int  # Middle of its line inside BAIT_LIST_BOX.
    selected: bool


def bait_kind(text: np.ndarray) -> str:
    """Tell the bait by the colors of its name (HSV crop)."""
    colored = (text[:, :, 1] >= 90) & (text[:, :, 2] >= 120)
    if np.count_nonzero(colored) < 40:
        return "comum"  # Only white letters.
    # The rare name has a single color; the legendary one is a rainbow.
    amounts = np.histogram(text[:, :, 0][colored], bins=6, range=(0, 180))[0]
    colors = np.count_nonzero(amounts >= 0.06 * amounts.sum())
    return "lendaria" if colors >= 3 else "rara"


def find_baits(image: np.ndarray) -> list[Bait]:
    """Read the lines of the bait list, from top to bottom."""
    hsv = cv2.cvtColor(np.ascontiguousarray(image), cv2.COLOR_BGR2HSV)
    hue, sat, val = hsv[:, :, 0], hsv[:, :, 1], hsv[:, :, 2]
    gray = ((sat <= 45) & (val >= 25) & (val <= 120))[:, 15:245].mean(axis=1)
    yellow = (hue >= 8) & (hue <= 38) & (sat >= 130) & (val >= 120)
    frame = yellow[:, 15:245].mean(axis=1)
    baits = []
    rows = np.flatnonzero(gray >= 0.15)
    for group in np.split(rows, np.where(np.diff(rows) > 1)[0] + 1):
        # Above and below the letters, the line is gray from side to side.
        solid = group[gray[group] >= 0.8]
        if solid.size < 8 or not 24 <= solid[-1] - solid[0] + 1 <= 42:
            continue
        top, bottom = int(solid[0]), int(solid[-1])
        above = frame[max(0, top - 6) : top + 2].max()
        below = frame[bottom - 1 : bottom + 7].max()
        baits.append(Bait(
            kind=bait_kind(hsv[top + 3 : bottom - 2, 25:200]),
            y=(top + bottom) // 2,
            selected=bool(min(above, below) >= 0.35),
        ))
    return baits


def is_bait_warning(image: np.ndarray) -> bool:
    """True when the red "Please select a bait!" is written in the crop."""
    hsv = cv2.cvtColor(np.ascontiguousarray(image), cv2.COLOR_BGR2HSV)
    hue, sat, val = hsv[:, :, 0], hsv[:, :, 1], hsv[:, :, 2]
    red = ((hue >= 172) | (hue <= 6)) & (sat >= 80) & (val >= 170)
    columns = np.flatnonzero(np.count_nonzero(red, axis=0) >= 2)
    if columns.size == 0:
        return False
    first, last = int(columns[0]), int(columns[-1])
    width = last - first + 1
    centered = abs((first + last) / 2 - image.shape[1] / 2) <= 15
    return 170 <= width <= 235 and centered and columns.size >= 0.55 * width


_talk = threading.local()


@contextmanager
def talking_about(section: str) -> Iterator[None]:
    """Mark what is printed inside the "with" as part of that section."""
    before = current_section()
    _talk.section = section
    try:
        yield
    finally:
        _talk.section = before


def current_section() -> str:
    """Section of the messages of this thread: "pesca" or "mercante"."""
    return getattr(_talk, "section", "pesca")


class BuyAborted(Exception):
    pass


def point_to_screen(point: list[float], monitor: dict[str, int]) -> tuple[int, int]:
    return (
        monitor.get("left", 0) + round(point[0] * monitor["width"]),
        monitor.get("top", 0) + round(point[1] * monitor["height"]),
    )


def nudge_mouse() -> None:
    """Roblox may ignore a click after a teleport without a relative move."""
    if sys.platform == "win32":
        import ctypes

        ctypes.windll.user32.mouse_event(1, 1, 0, 0, 0)
        ctypes.windll.user32.mouse_event(1, -1, 0, 0, 0)


def has_color(image: np.ndarray, color: str) -> bool:
    hsv = cv2.cvtColor(np.ascontiguousarray(image), cv2.COLOR_BGR2HSV)
    hue, sat, val = hsv[:, :, 0], hsv[:, :, 1], hsv[:, :, 2]
    if color == "verde":
        match = (hue >= 25) & (hue <= 50) & (sat >= 150) & (val >= 180)
    else:
        match = ((hue <= 6) | (hue >= 172)) & (sat >= 170) & (val >= 150)
    return int(np.count_nonzero(match)) >= 40


def has_letters(image: np.ndarray, minimum: int) -> bool:
    """True when rows of the crop alternate white/background like letters do.

    Counting the changes works by day and by night, because it does not depend
    on how dark the see-through button looks.
    """
    white = image.min(axis=2) >= 215
    changes = np.count_nonzero(white[:, 1:] != white[:, :-1], axis=1)
    return int(np.sort(changes)[-3]) >= minimum


def has_dots(image: np.ndarray) -> bool:
    """True when the crop shows only the three aligned dots of "..."."""
    white = (image.min(axis=2) >= 215).astype(np.uint8)
    _count, _labels, stats, centers = cv2.connectedComponentsWithStats(white)
    dots = [n for n in range(1, len(stats)) if stats[n, cv2.CC_STAT_AREA] >= 8]
    if len(dots) != 3:
        return False
    heights = [int(stats[n, cv2.CC_STAT_HEIGHT]) for n in dots]
    rows = [float(centers[n][1]) for n in dots]
    areas = [int(stats[n, cv2.CC_STAT_AREA]) for n in dots]
    same_size = max(areas) <= 1.5 * min(areas)
    return same_size and max(heights) <= 10 and max(rows) - min(rows) <= 3


def is_accept_button(image: np.ndarray) -> bool:
    """True when the crop has the pure green of the Aceitar button."""
    hsv = cv2.cvtColor(np.ascontiguousarray(image), cv2.COLOR_BGR2HSV)
    hue, sat, val = hsv[:, :, 0], hsv[:, :, 1], hsv[:, :, 2]
    green = (hue >= 52) & (hue <= 68) & (sat >= 200) & (val >= 90)
    return float(np.mean(green)) >= 0.25


def money_text(image: np.ndarray, mark_x: int) -> np.ndarray | None:
    """Cut out the money number (pale yellow) found at the calibrated column.

    Its digits touch each other, so they cannot be counted one by one: the
    width of the whole text is what tells "1,000,000 [MAX]" from the rest.
    """
    hsv = cv2.cvtColor(np.ascontiguousarray(image), cv2.COLOR_BGR2HSV)
    hue, sat, val = hsv[:, :, 0], hsv[:, :, 1], hsv[:, :, 2]
    mask = (hue >= 24) & (hue <= 36) & (sat >= 40) & (sat <= 130) & (val >= 215)
    columns = np.flatnonzero(np.count_nonzero(mask, axis=0) >= 2)
    if columns.size == 0:
        return None
    # The ":" before the number is 8 px away; digits are never that far apart.
    groups = np.split(columns, np.where(np.diff(columns) > 6)[0] + 1)
    for index, group in enumerate(groups):
        first, last = int(group[0]), int(group[-1])
        if first - 8 <= mark_x <= last + 8:
            # "[MAX]" comes about 10 px after the number: measure it too.
            for extra in groups[index + 1 :]:
                if int(extra[0]) - last > 16:
                    break
                last = int(extra[-1])
            number = mask[:, first : last + 1]
            rows = np.flatnonzero(number.any(axis=1))
            if rows[-1] - rows[0] + 1 < 12:
                return None
            return number
    return None


def card_text(card: np.ndarray) -> np.ndarray:
    """Brightness of only the price and the amount written on a fish card.

    Everything else moves: rare fish have an animated rainbow border and the
    water shows through the card.
    """
    left, top, _right, _bottom = CARD_BOX
    light = np.minimum(card[:, :, 1], card[:, :, 2])
    parts = [
        light[y1 - top : y2 - top, x1 - left : x2 - left].ravel()
        for x1, y1, x2, y2 in (PRICE_BOX, AMOUNT_BOX)
    ]
    return np.concatenate(parts)


def card_changed(before: np.ndarray, after: np.ndarray) -> bool:
    """True when the card shows another price or another amount."""
    if before.shape != after.shape:
        return True
    old, new = card_text(before), card_text(after)
    # The letters never move, so a new digit turns some points from letter to
    # background and the other way around. Small changes are just the water.
    lost = (old >= 215) & (new <= 160)
    added = (new >= 215) & (old <= 160)
    return int(np.count_nonzero(lost | added)) >= 6


def is_store_button(image: np.ndarray) -> bool:
    """True when the crop has the green of the Armazenar Frutas button."""
    hsv = cv2.cvtColor(np.ascontiguousarray(image), cv2.COLOR_BGR2HSV)
    hue, sat, val = hsv[:, :, 0], hsv[:, :, 1], hsv[:, :, 2]
    green = (hue >= 42) & (hue <= 58) & (sat >= 190) & (val >= 140)
    return float(np.mean(green)) >= 0.15


class FishingMacro:
    def __init__(self, config: dict[str, Any]) -> None:
        self.config = config
        self.enabled = threading.Event()
        self.calibration_requested = threading.Event()
        self.calibrating = threading.Event()
        self.mouse_controller = mouse.Controller()
        self.input_lock = threading.RLock()
        self.is_holding = False
        self.state = "READY"
        self.state_time = time.monotonic()
        self.cast_point: tuple[int, int] | None = None
        self.last_log = 0.0
        self.log_file = None
        self.target_history: deque[tuple[float, int]] = deque(maxlen=64)
        self.control_history: deque[tuple[float, int]] = deque(maxlen=64)
        self.last_target_seen: float | None = None
        self.control_missing_since: float | None = None
        self.progress_peak = 0.0
        self.progress_reset_since: float | None = None
        self.target_candidate_since: float | None = None
        self.target_candidate_last_seen: float | None = None
        self.control_candidate_since: float | None = None
        self.control_candidate_last_seen: float | None = None
        self.casts_since_buy = 0
        self.fruit_pause = 0
        self.casts_since_sell = 0
        self.sell_blocked = False
        self.sale_limit: float | None = None  # When the sale has to stop.
        self.sale_enough = False  # The last sale filled the money.
        self.sale_ceiling: int | None = None  # The money is never above this.
        self.filled_for: int | None = None  # Visit that already has the money.
        self.money_now: int | None = None  # Before opening the shop.
        self.chest_missed = False  # It was in the shop, but money lacked.
        self.chest_sales = 0
        self.counted_visit: int | None = None
        self.list_at_end = False
        self.minigames = 0
        self.no_bites = 0
        self.tube_x: int | None = None
        self.tube_rows: tuple[int, int] | None = None
        self.zoom_scale = 1.0
        self.zoom_seen: float | None = None
        self.zoom_turn = 0
        self.line_seen: tuple[float, int] | None = None
        self.fruits_dropped = 0
        self.fruits_stored = 0
        self.fruits_bagged = 0
        self.fruit_waiting = False
        self.bait_in_use: str | None = None
        self.bought_for_empty = False
        self.empty_told = False
        self.warning_checked = 0.0
        self.reader = merchant.Reader()
        self.shop_stamp, self.shop_photos = "", 0
        self.shop_seen: set[str] = set()
        self.items_bought = 0
        self.bought_names: dict[str, int] = {}
        self.shops_visited = 0
        self.merchant_visit: int | None = None
        self.merchant_done = False
        self.merchant_tries = 0
        self.merchant_next = 0.0
        self.merchant_counts: dict[str, int] = {}
        self.keys = keyboard.Controller()
        self.closing = threading.Event()

    def reset_minigame_candidates(self) -> None:
        self.target_candidate_since = None
        self.target_candidate_last_seen = None
        self.control_candidate_since = None
        self.control_candidate_last_seen = None

    def toggle(self) -> None:
        if self.calibrating.is_set():
            print("Termine a calibração primeiro (F8 ou Esc).")
            return
        with self.input_lock:
            if self.enabled.is_set():
                self.enabled.clear()
                self.release_mouse()
                print("Macro pausado.")
                return
            self.cast_point = tuple(self.mouse_controller.position)
            self.fruit_pause = 0
            self.sell_blocked = False
            self.bait_in_use = None
            self.bought_for_empty = False
            self.empty_told = False
            self.merchant_done = False  # The choices may have changed.
            self.merchant_tries = 0
            self.merchant_next = 0.0
            self.reset_minigame_candidates()
            self.target_history.clear()
            self.control_history.clear()
            self.state = "START"
            self.enabled.set()
            print("Macro ligado.")

    def release_mouse(self) -> None:
        with self.input_lock:
            if self.is_holding:
                self.mouse_controller.release(Button.left)
                self.is_holding = False

    def set_holding(self, hold: bool) -> None:
        with self.input_lock:
            if hold:
                if not self.enabled.is_set() or self.is_holding:
                    return
                self.mouse_controller.press(Button.left)
                self.is_holding = True
            else:
                self.release_mouse()

    def click_cast(self) -> None:
        if self.log_file is not None:
            self.log_file.flush()
        with self.input_lock:
            if not self.enabled.is_set():
                return
            self.set_holding(False)
            if self.cast_point is not None:
                # Without the nudge and the pause, the game still sees the mouse
                # on the last button and the click lands there, not on the water.
                self.mouse_controller.position = self.cast_point
                nudge_mouse()
                time.sleep(0.15)
            self.mouse_controller.press(Button.left)
            time.sleep(float(self.config["cast_click_seconds"]))
            self.mouse_controller.release(Button.left)
            self.reset_minigame_candidates()
            self.target_history.clear()
            self.control_history.clear()
            self.last_target_seen = None
            self.progress_peak = 0.0
            self.progress_reset_since = None
            self.control_missing_since = None
            self.state = "WAIT_BITE"
            self.state_time = time.monotonic()
            self.casts_since_buy += 1
            self.casts_since_sell += 1

    def minigame_visible(self, vision: Vision, now: float) -> bool:
        """Require a persistent fish line and control band before reeling."""
        gap = float(self.config.get("minigame_confirm_gap_seconds", 0.04))
        confirm_seconds = float(self.config["minigame_confirm_seconds"])

        if vision.target_y is None:
            if (
                self.target_candidate_last_seen is None
                or now - self.target_candidate_last_seen > gap
            ):
                self.target_candidate_since = None
        else:
            if (
                self.target_candidate_since is None
                or self.target_candidate_last_seen is None
                or now - self.target_candidate_last_seen > gap
            ):
                self.target_candidate_since = now
            self.target_candidate_last_seen = now

        if vision.control_y is None:
            if (
                self.control_candidate_last_seen is None
                or now - self.control_candidate_last_seen > gap
            ):
                self.control_candidate_since = None
        else:
            if (
                self.control_candidate_since is None
                or self.control_candidate_last_seen is None
                or now - self.control_candidate_last_seen > gap
            ):
                self.control_candidate_since = now
            self.control_candidate_last_seen = now

        if (
            self.target_candidate_since is None
            or self.target_candidate_last_seen is None
            or now - self.target_candidate_last_seen > gap
            or self.control_candidate_since is None
            or self.control_candidate_last_seen is None
            or now - self.control_candidate_last_seen > gap
        ):
            return False

        evidence_since = max(
            self.target_candidate_since, self.control_candidate_since
        )
        return now - evidence_since >= confirm_seconds

    def capture_vision(self, sct: mss.mss) -> Vision:
        monitor = sct.monitors[1]
        screen_w = int(monitor["width"])
        screen_h = int(monitor["height"])
        area = normalized_rect(self.config["minigame_area"], screen_w, screen_h)
        progress_rect = normalized_rect(self.config["progress_area"], screen_w, screen_h)
        if self.state == "REELING":
            # The tube slides sideways during the minigame and may leave the area.
            extra = round(screen_w * 0.025)
            right = min(screen_w, area["left"] + area["width"] + extra)
            area["left"] = max(0, area["left"] - extra)
            area["width"] = right - area["left"]
        image = np.asarray(
            sct.grab(
                {
                    "left": int(monitor.get("left", 0)) + area["left"],
                    "top": int(monitor.get("top", 0)) + area["top"],
                    "width": area["width"],
                    "height": area["height"],
                }
            )
        )[:, :, :3]
        left = max(0, progress_rect["left"] - area["left"])
        top = max(0, progress_rect["top"] - area["top"])
        progress = green_progress(
            image[
                top : top + progress_rect["height"],
                left : left + progress_rect["width"],
            ]
        )

        # Everything else on screen (people, names, key hints) is ignored: the
        # line and the bar only count inside the blue tube.
        reference = str(self.config["bar_reference"])
        near = None
        now = time.monotonic()
        if self.state != "REELING" and (
            self.zoom_seen is None or now - self.zoom_seen > 0.3
        ):
            # The zoom does not change during the minigame, only between them.
            self.tube_rows = None
            if not self.search_zoom(image, screen_h, reference):
                return Vision(None, None, progress, 0)
        elif self.tube_x is not None:
            near = self.tube_x - area["left"]
        if near is not None and self.tube_rows is not None and self.zoom_scale > 1.25:
            # Enlarging is slow, so only do it around the tube.
            side, rows = round(130 / self.zoom_scale), round(100 / self.zoom_scale)
            cut_left = max(0, near - side)
            cut_top = max(0, self.tube_rows[0] - area["top"] - rows)
            cut_bottom = self.tube_rows[1] - area["top"] + rows
            image = image[cut_top:cut_bottom, cut_left : near + side]
            near -= cut_left
            area["left"] += cut_left
            area["top"] += cut_top
        found = read_minigame(image, screen_h, reference, self.zoom_scale, near)
        if found is None:
            return Vision(None, None, progress, 0)
        self.tube_x = found.tube_x + area["left"]
        top, bottom = found.top + area["top"], found.bottom + area["top"]
        if self.tube_rows is not None:
            # A text may cover an end of the tube: keep the largest size seen.
            top, bottom = min(top, self.tube_rows[0]), max(bottom, self.tube_rows[1])
        self.tube_rows = top, bottom
        target_y, control_y, score = found.line_y, found.bar_y, found.score
        shaded = found.shaded
        now = time.monotonic()
        if target_y is not None and control_y is not None:
            self.zoom_seen = now
        if target_y is not None:
            self.line_seen = (now, target_y + area["top"])
        elif self.state == "REELING" and shaded is not None and self.line_seen is not None:
            # The line is behind the hint: use the last place it was seen.
            seen_at, row = self.line_seen
            row -= area["top"]
            if (
                now - seen_at <= float(self.config["top_hidden_seconds"])
                and 0 <= row < len(shaded)
                and shaded[row]
            ):
                target_y = row
        if target_y is not None:
            target_y += area["top"]
        if control_y is not None:
            control_y += area["top"]
        return Vision(target_y, control_y, progress, score)

    def search_zoom(self, image: np.ndarray, screen_h: int, reference: str) -> bool:
        """Try one size per picture: trying all of them would take too long."""
        scales = (self.zoom_scale, *ZOOM_SCALES)
        self.zoom_turn = (self.zoom_turn + 1) % len(scales)
        scale = fit_zoom(image, screen_h, reference, scales[self.zoom_turn])
        if scale is None:
            return False
        self.zoom_scale, self.zoom_seen = scale, time.monotonic()
        return True

    def line_hidden_at_top(
        self, vision: Vision, now: float, screen_h: int
    ) -> bool:
        """True when the line vanished near the top, under "Segure o clique"."""
        if (
            vision.target_y is not None
            or vision.control_y is None
            or self.last_target_seen is None
            or not self.target_history
            or now - self.last_target_seen > float(self.config["top_hidden_seconds"])
        ):
            return False
        _left, top, _width, height = self.config["play_area"]
        limit = (top + height * float(self.config["top_hidden_zone"])) * screen_h
        if self.tube_rows is not None:
            # Better than the marked area, which may have a large margin.
            tube_top, tube_bottom = self.tube_rows
            limit = tube_top + (tube_bottom - tube_top) * 0.14
        return self.target_history[-1][1] <= limit

    def log_frame(
        self, now: float, vision: Vision, target_y: int, control_y: int
    ) -> None:
        """Append one REELING frame to a CSV for later diagnosis."""
        if not bool(self.config["frame_log"]):
            return
        if self.log_file is None:
            path = ROOT / "gpo_reeling_log.csv"
            if path.exists() and path.stat().st_size > MAX_LOG_BYTES:
                # Start over, keeping only the previous file.
                path.replace(ROOT / "gpo_reeling_log_antigo.csv")
            is_new = not path.exists()
            self.log_file = path.open("a", encoding="utf-8")
            if is_new:
                self.log_file.write(
                    "time,target_y,control_y,target_pred,control_pred,click\n"
                )
        self.log_file.write(
            f"{now:.4f},{vision.target_y},{vision.control_y},"
            f"{target_y},{control_y},{int(self.is_holding)}\n"
        )

    def wait(self, seconds: float) -> None:
        end = time.monotonic() + seconds
        while time.monotonic() < end:
            if not self.enabled.is_set():
                raise BuyAborted
            time.sleep(0.02)

    def screen_point(
        self, sct: mss.mss, name: str | tuple[int, int]
    ) -> tuple[int, int]:
        """Pixel position of a calibrated point (or of the last fish button)."""
        monitor = sct.monitors[1]
        if isinstance(name, tuple):
            return name  # Already a place on the screen.
        if name == LAST_FISH:
            x, y = self.screen_point(sct, "vender_tudo")
            return x + round(LAST_FISH_SHIFT * monitor["height"]), y
        return point_to_screen(self.config["bait_points"][name], monitor)

    def click_at(self, sct: mss.mss, name: str | tuple[int, int]) -> None:
        if not self.enabled.is_set():
            raise BuyAborted
        self.click_pixel(self.screen_point(sct, name))

    def click_pixel(self, position: tuple[int, int]) -> None:
        if not self.enabled.is_set():
            raise BuyAborted
        self.mouse_controller.position = position
        nudge_mouse()
        time.sleep(0.15)
        self.mouse_controller.press(Button.left)
        time.sleep(0.08)
        self.mouse_controller.release(Button.left)

    def tap(self, key: Any) -> None:
        if not self.enabled.is_set():
            raise BuyAborted
        self.keys.press(key)
        time.sleep(0.08)
        self.keys.release(key)
        time.sleep(0.05)

    def quantity_window_open(self, sct: mss.mss) -> bool:
        """True when both the Comprar and the Cancelar texts are on screen."""
        monitor = sct.monitors[1]
        for name, color in (("comprar", "verde"), ("cancelar", "vermelho")):
            x, y = point_to_screen(self.config["bait_points"][name], monitor)
            box = {"left": x - 40, "top": y - 14, "width": 80, "height": 28}
            if not has_color(np.asarray(sct.grab(box))[:, :, :3], color):
                return False
        return True

    def buy_bait(self, sct: mss.mss) -> None:
        points = self.config["bait_points"]
        missing = [name for name in BAIT_POINTS if name not in points]
        if missing:
            self.enabled.clear()
            print(f"Compra não configurada. Marque: {', '.join(missing)}.")
            return
        step = float(self.config["bait_step_seconds"])
        amount = max(1, int(self.config["bait_amount"]))
        self.release_mouse()
        print(f"Comprando {amount} iscas...")
        self.wait(step)
        self.tap("e")
        self.wait(step)
        self.click_at(sct, "sim")
        self.wait(step)
        # Never type unless the quantity window is really there: digits
        # typed into the game would switch hotbar items.
        if not self.quantity_window_open(sct):
            self.enabled.clear()
            print("A janela de quantidade não abriu. Macro pausado; confira os pontos.")
            return
        self.click_at(sct, "quantidade")
        self.wait(0.4)
        with self.keys.pressed(keyboard.Key.ctrl):
            self.tap("a")
        for digit in str(amount):
            self.tap(digit)
        self.wait(0.4)
        self.click_at(sct, "comprar")
        self.wait(step)
        if self.quantity_window_open(sct):
            print("A compra não foi aceita (inventário cheio?). Cancelando.")
            self.click_at(sct, "cancelar")
            self.wait(step)
        self.click_at(sct, "quantidade")  # center bubble: continue
        self.wait(step)
        self.casts_since_buy = 0
        print("Compra encerrada. Voltando a pescar.")

    def grab_centered(
        self, sct: mss.mss, box: tuple[int, int, int, int]
    ) -> np.ndarray:
        """Crop measured from the top middle, as if the screen had 1080 rows."""
        monitor = sct.monitors[1]
        scale = monitor["height"] / 1080
        left, top, width, height = box
        area = {
            "left": monitor.get("left", 0) + monitor["width"] // 2 + round(left * scale),
            "top": monitor.get("top", 0) + round(top * scale),
            "width": round(width * scale),
            "height": round(height * scale),
        }
        image = np.asarray(sct.grab(area))[:, :, :3]
        if image.shape[:2] != (height, width):
            image = cv2.resize(image, (width, height))
        return image

    def read_baits(self, sct: mss.mss, seconds: float = 1.5) -> list[Bait]:
        """Bait list after it stops changing; it fades in after a talk."""
        end = time.monotonic() + seconds
        before: list[Bait] = []
        while True:
            baits = find_baits(self.grab_centered(sct, BAIT_LIST_BOX))
            if baits and baits == before:
                return baits
            if time.monotonic() >= end:
                return []
            before = baits
            self.wait(0.1)

    def choose_best_bait(self, sct: mss.mss) -> None:
        """Select the best bait of the list, unless it is already selected."""
        for _ in range(3):
            baits = self.read_baits(sct)
            if not baits:
                return  # The red warning tells when there is really no bait.
            best = min(baits, key=lambda bait: BAIT_KINDS.index(bait.kind))
            if best.selected:
                if self.bait_in_use != best.kind:
                    self.bait_in_use = best.kind
                    print(f"Usando a isca {BAIT_NAMES[best.kind]}.")
                return
            # A click on the selected bait could turn it off, so the macro
            # only clicks when the yellow frame is not there.
            self.release_mouse()
            monitor = sct.monitors[1]
            y = (BAIT_LIST_BOX[1] + best.y) * monitor["height"] / 1080
            self.click_pixel((
                monitor.get("left", 0) + monitor["width"] // 2,
                monitor.get("top", 0) + round(y),
            ))
            self.wait(0.5)
        baits = self.read_baits(sct)
        if not any(bait.selected for bait in baits):
            print("Não consegui escolher a isca. Tento de novo no próximo lançamento.")

    def check_bait_warning(self, sct: mss.mss) -> None:
        """React to "Please select a bait!" instead of waiting for a bite."""
        if not is_bait_warning(self.grab_centered(sct, BAIT_WARNING_BOX)):
            return
        try:
            baits = self.read_baits(sct, 0.8)
        except BuyAborted:
            return
        if any(bait.selected for bait in baits):
            return  # The warning of the last cast is still fading away.
        if baits:
            print("O jogo pediu uma isca. Escolhendo a melhor.")
        elif bool(self.config["bait_enabled"]) and not self.bought_for_empty:
            print("As iscas acabaram.")
            self.bought_for_empty = True
            self.casts_since_buy = int(self.config["bait_every_casts"])
        else:
            # Keep casting every few seconds: a new bait may show up.
            if not self.empty_told:
                self.empty_told = True
                print("As iscas acabaram. Continuo tentando.")
            return
        self.recast(sct)

    def store_button_visible(self, sct: mss.mss) -> bool:
        x, y = point_to_screen(
            self.config["bait_points"][FRUIT_POINT], sct.monitors[1]
        )
        box = {"left": x - 60, "top": y - 15, "width": 120, "height": 30}
        return is_store_button(np.asarray(sct.grab(box))[:, :, :3])

    def wait_store_button(self, sct: mss.mss, visible: bool, seconds: float) -> bool:
        """Wait until the button appears (or disappears); False on timeout."""
        end = time.monotonic() + seconds
        while time.monotonic() < end:
            if self.store_button_visible(sct) == visible:
                return True
            self.wait(0.05)
        return False

    def read_hotbar(self, sct: mss.mss) -> list[bool]:
        return hotbar_slots(self.grab_centered(sct, HOTBAR_BOX))

    def wait_bag(self, sct: mss.mss, opened: bool) -> bool:
        """The hotbar shows its 10 places only while the inventory is open."""
        end = time.monotonic() + 2.0
        while time.monotonic() < end:
            slots = self.read_hotbar(sct)
            if slots and (len(slots) == len(SLOT_KEYS)) == opened:
                return True
            self.wait(0.05)
        return False

    def hold_fruit(self, sct: mss.mss) -> bool:
        """Put the fruit in the hand; its green button tells it is there."""
        if self.store_button_visible(sct):
            return True
        phone = PHONE_SLOT if bool(self.config["merchant_enabled"]) else ""
        keys = FRUIT_SLOT_WITH_PHONE if phone else FRUIT_SLOT
        if any(self.read_hotbar(sct)):
            # There is a fruit, but the closed hotbar does not tell its key.
            keys = SLOT_KEYS[1:].replace(phone, "")
        for key in keys:
            self.tap(key)
            if self.wait_store_button(sct, True, 0.8):
                return True
            # An empty slot ignores the key. Any other item is put away by
            # the second press, so the macro never clicks while holding it.
            self.tap(key)
            self.wait(0.2)
        return False

    def drag(self, start: tuple[int, int], end: tuple[int, int]) -> None:
        """Hold the click on one place and let it go on another."""
        if not self.enabled.is_set():
            raise BuyAborted
        self.mouse_controller.position = start
        nudge_mouse()
        self.wait(0.2)
        self.mouse_controller.press(Button.left)
        try:
            self.wait(0.2)
            for step in range(1, 16):
                self.mouse_controller.position = (
                    start[0] + round((end[0] - start[0]) * step / 15),
                    start[1] + round((end[1] - start[1]) * step / 15),
                )
                nudge_mouse()
                self.wait(0.02)
            self.wait(0.25)
        finally:
            self.mouse_controller.release(Button.left)

    def centered_pixel(self, sct: mss.mss, x: float, y: float) -> tuple[int, int]:
        """Screen pixel of a place measured like in grab_centered."""
        monitor = sct.monitors[1]
        scale = monitor["height"] / 1080
        return (
            monitor.get("left", 0) + monitor["width"] // 2 + round(x * scale),
            monitor.get("top", 0) + round(y * scale),
        )

    def move_fruit_to_bag(self, sct: mss.mss) -> bool:
        """Drag the fruit from the hotbar to an empty place of the inventory."""
        self.tap(BAG_KEY)
        if not self.wait_bag(sct, True):
            print("O inventário não abriu.")
            return False
        self.wait(0.4)
        moved = False
        for attempt in range(3):
            slots = self.read_hotbar(sct)
            if True not in slots:
                break
            index = slots.index(True)
            places = free_bag_places(self.grab_centered(sct, BAG_BOX))
            self.drag(
                self.centered_pixel(sct, slot_offset(index, len(slots)), SLOT_Y),
                self.centered_pixel(sct, *places[attempt % len(places)]),
            )
            self.wait(0.6)
            slots = self.read_hotbar(sct)
            if len(slots) == len(SLOT_KEYS) and not slots[index]:
                moved = True
                break
        if not moved:
            self.save_screen(sct, "fruta")
        for _ in range(2):
            self.tap(BAG_KEY)
            if self.wait_bag(sct, False):
                break
        return moved

    def store_fruit(self, sct: mss.mss, starting: bool = False) -> None:
        """Store a dropped fruit, or keep it in the inventory if it is refused."""
        if FRUIT_POINT not in self.config["bait_points"]:
            self.enabled.clear()
            print("Marque o botão Armazenar Frutas na tela Frutas. Macro pausado.")
            return
        self.release_mouse()
        if len(self.read_hotbar(sct)) == len(SLOT_KEYS):
            self.tap(BAG_KEY)  # The inventory was left open.
            self.wait_bag(sct, False)
        if not self.hold_fruit(sct):
            self.fruit_waiting = False
            return
        if starting and not self.fruit_waiting:
            # It was there before the first cast, so it is not a new drop.
            self.fruit_waiting = True
            print("Já havia uma fruta na hotbar (não entra na contagem).")
        elif not self.fruit_waiting:
            # A fruit that could not be stored stays there: count it only once.
            self.fruit_waiting = True
            self.fruits_dropped += 1
            self.config["fruits_total"] += 1
            print(f"Dropou uma fruta! Frutas até agora: {self.fruits_dropped}.")
            if bool(self.config["save_diagnostics"]):
                self.save_screen(sct, "dropou")
        stored = False
        for attempt in range(1, STORE_TRIES + 1):
            print(f"Guardando a fruta (tentativa {attempt} de {STORE_TRIES})...")
            self.wait(0.2)
            self.click_at(sct, FRUIT_POINT)
            stored = self.wait_store_button(sct, False, 2.0)
            if stored:
                break
        self.tap(ROD_SLOT)
        self.wait(0.6)
        if stored:
            self.fruits_stored += 1
            self.fruit_waiting = False
            print("Fruta guardada. Voltando a pescar.")
            return
        print("A fruta não foi guardada. Levando para o inventário...")
        if self.move_fruit_to_bag(sct):
            self.fruits_bagged += 1
            self.fruit_waiting = False
            print("Fruta no inventário. Voltando a pescar.")
        else:
            self.fruit_pause = FRUIT_RETRY_CASTS
            print("Não consegui mover a fruta. Tento de novo daqui a "
                  f"{FRUIT_RETRY_CASTS} lançamentos.")

    def grab_near(
        self, sct: mss.mss, name: str | tuple[int, int],
        left: int, top: int, right: int, bottom: int,
    ) -> np.ndarray:
        """Screenshot of a box around a calibrated point (offsets in pixels)."""
        x, y = self.screen_point(sct, name)
        box = {
            "left": max(0, x + left),
            "top": max(0, y + top),
            "width": right - left,
            "height": bottom - top,
        }
        return np.asarray(sct.grab(box))[:, :, :3]

    def sell_step_visible(self, sct: mss.mss, name: str) -> bool:
        if name == "fechar":
            return has_color(self.grab_near(sct, name, -20, -15, 20, 15), "vermelho")
        if name == "aceitar":
            return is_accept_button(self.grab_near(sct, name, -40, -12, 40, 12))
        image = self.grab_near(sct, name, -30, -10, 30, 10)
        if name == "continuar":
            return has_dots(image)
        # The fish picture has white parts too, but no letters.
        return has_letters(image, 7 if name == "claro" else 11)

    def wait_sell_step(
        self, sct: mss.mss, name: str, visible: bool, seconds: float
    ) -> bool:
        end = time.monotonic() + seconds
        while time.monotonic() < end:
            if self.sell_step_visible(sct, name) == visible:
                return True
            self.wait(0.05)
        return False

    def read_money(self, sct: mss.mss) -> np.ndarray | None:
        x, _y = point_to_screen(
            self.config["bait_points"][MONEY_POINT], sct.monitors[1]
        )
        image = self.grab_near(sct, MONEY_POINT, -160, -18, 160, 18)
        return money_text(image, min(x, 160))

    def money_full(self, sct: mss.mss, number: np.ndarray) -> bool:
        limit = float(self.config["money_full_width"]) * sct.monitors[1]["height"]
        return number.shape[1] >= limit

    def read_money_value(self, sct: mss.mss) -> int | None:
        """The money as a number; None when it is hidden or not clear."""
        for _ in range(3):
            image = self.grab_near(sct, MONEY_POINT, MONEY_LEFT, -18, MONEY_RIGHT, 18)
            value = sale.money_value(image, self.reader.read)
            if value is not None:
                return value
            self.wait(0.15)
        return None

    def find_sell_button(self, sct: mss.mss, seconds: float) -> str | None:
        """Which Vender Tudo is on screen: first of the list, centered or none."""
        end = time.monotonic() + seconds
        while time.monotonic() < end:
            for name in ("vender_tudo", LAST_FISH):
                if self.sell_step_visible(sct, name):
                    return name
            self.wait(0.05)
        return None

    def accept_sale(self, sct: mss.mss) -> None:
        """Click Aceitar if the confirmation opened, until it closes."""
        if not self.wait_sell_step(sct, "aceitar", True, 1.5):
            return
        for _ in range(3):
            self.wait(0.15)
            self.click_at(sct, "aceitar")
            if self.wait_sell_step(sct, "aceitar", False, 1.5):
                return
        self.sale_failed(sct, "A confirmação não fechou.", "confira o ponto Aceitar.")
        raise BuyAborted

    def sale_done(
        self, sct: mss.mss, button: str | tuple[int, int], before: np.ndarray
    ) -> bool:
        """Wait until the fish card changes; False if the game refused the sale."""
        end = time.monotonic() + 1.5
        while time.monotonic() < end:
            if card_changed(before, self.grab_near(sct, button, *CARD_BOX)):
                return True
            money = self.read_money(sct)
            if money is not None and self.money_full(sct, money):
                return True  # It was not full before the click, so it sold.
            self.wait(0.05)
        return False

    def sell_listed_fish(self, sct: mss.mss) -> tuple[int, bool]:
        """Click the first Vender Tudo until the list is empty.

        Returns how many were sold and if the game refused the last ones.
        """
        step = float(self.config["sell_step_seconds"])
        sold = refused = same_money = 0
        done = False
        last_money = None
        clicked: list[np.ndarray] = []
        for _ in range(MAX_SELL_CLICKS):
            # Check before every click: one sale may be enough to fill the money.
            # The game may hide it here; then the refusals below stop the sale.
            money = self.read_money(sct)
            if money is not None:
                if self.money_full(sct, money):
                    print("O dinheiro chegou a 1 milhão. Parando a venda.")
                    return sold, False
                same = last_money is not None and np.array_equal(last_money, money)
                same_money = same_money + 1 if same else 0
                last_money = money
                if same_money >= 3:
                    print("O dinheiro parou de subir. Parando a venda.")
                    return sold, False
            button = self.find_sell_button(sct, 0.8)
            if button is None:
                return sold, False
            card = self.grab_near(sct, button, *CARD_BOX)
            if any(not card_changed(old, card) for old in clicked):
                # A sold fish leaves the list, so seeing its card again means
                # the game refused. If it looked sold, it was only a warning
                # drawn over the card.
                sold -= int(done)
                refused += 1
                if refused >= 2:
                    return sold, True
            else:
                clicked.append(card)
            self.click_at(sct, button)
            self.accept_sale(sct)
            self.wait(step)
            done = self.sale_done(sct, button, card)
            sold += int(done)
        return sold, True

    def show_money(self, sct: mss.mss) -> None:
        """Close only the talk: the list stays open and the money comes back.

        Then the sale can stop as soon as the money reaches the maximum.
        """
        for _ in range(2):
            if not self.wait_sell_step(sct, "continuar", True, 1.0):
                return
            self.click_at(sct, "continuar")
            if self.wait_sell_step(sct, "continuar", False, 1.5):
                self.wait(0.4)
                return

    def look_at_fish(self, sct: mss.mss) -> list[tuple[str | None, tuple[int, int]]]:
        """Rarity and button place of the fish on screen, after two equal looks."""
        before = None
        for _ in range(10):
            fish = sale.find_fish(self.grab_centered(sct, sale.LIST_BOX))
            if fish == before:
                break
            before = fish
            self.wait(0.1)
        else:
            return []
        left, top = sale.LIST_BOX[:2]
        return [
            (one.rarity, self.centered_pixel(sct, left + one.x, top + one.y))
            for one in fish
        ]

    def turn_wheel(self, sct: mss.mss, place: tuple[int, int], step: int) -> None:
        """One step of the mouse wheel over a list (1 goes up, -1 goes down)."""
        self.mouse_controller.position = self.centered_pixel(sct, *place)
        nudge_mouse()
        self.wait(0.15)
        self.mouse_controller.scroll(0, step)
        self.wait(0.5)

    def scroll_fish(self, sct: mss.mss, step: int) -> bool:
        """Scroll the fish list; False when it was already at the end."""
        def cards() -> list[tuple[tuple[int, int], np.ndarray]]:
            return [
                (place, self.grab_near(sct, place, *CARD_BOX))
                for _rarity, place in self.look_at_fish(sct)
            ]

        before = cards()
        self.turn_wheel(sct, sale.LIST_MIDDLE, step)
        after = cards()
        return len(before) != len(after) or any(
            abs(old[0][1] - new[0][1]) > 4 or card_changed(old[1], new[1])
            for old, new in zip(before, after)
        )

    def sell_chosen_fish(self, sct: mss.mss, chosen: set[str]) -> tuple[int, bool]:
        """Sell only the chosen rarities; the others stay in the list.

        A fish with an unclear frame counts as not chosen. Returns the same
        as sell_listed_fish.
        """
        result = self.sell_from_list(sct, chosen)
        # At the end of the list the wheel may move the camera. The search
        # gives one extra step up, so it also has to give one extra down.
        for _ in range(20):
            if self.list_at_end or not self.scroll_fish(sct, -1):
                break
        return result

    def sell_from_list(self, sct: mss.mss, chosen: set[str]) -> tuple[int, bool]:
        sold = refused = blind = highest = 0
        clicked: list[np.ndarray] = []
        # Prices learned from the money: rarity, picture of the price, value.
        learned: list[tuple[str | None, np.ndarray, int]] = []
        can_read = self.reader.ready()
        for _ in range(4):  # Sales move the list, so look at it all again.
            sold_before = sold
            self.list_at_end = False
            for _ in range(20):
                if not self.scroll_fish(sct, 1):
                    break
            for _ in range(MAX_SELL_CLICKS * 5):
                number = self.read_money(sct)
                if number is not None and self.money_full(sct, number):
                    print("O dinheiro chegou a 1 milhão. Parando a venda.")
                    self.sale_enough = True
                    return sold, False
                if self.sale_limit is not None and time.monotonic() >= self.sale_limit:
                    print("Parei de vender para dar tempo de ir ao mercante.")
                    return sold, False
                rarity, place = next(
                    ((kind, spot) for kind, spot in self.look_at_fish(sct)
                     if kind in chosen or chosen >= set(sale.RARITIES)),
                    (None, None),
                )
                if place is None:
                    if not self.scroll_fish(sct, -1):
                        self.list_at_end = True
                        break
                    continue
                money = self.read_money_value(sct) if can_read else None
                if money is not None:
                    # Selling never lowers the money: a lower value is a bad read.
                    highest = money = max(money, highest)
                    self.sale_ceiling = money
                card = self.grab_near(sct, place, *CARD_BOX)
                price_card = self.grab_near(sct, place, *sale.PRICE_BOX)
                price = next(
                    (value for kind, picture, value in learned
                     if kind == rarity and sale.same_price(picture, price_card)),
                    None,
                )
                for _ in range(3 if price is None and can_read else 0):
                    # The scenery moves behind the letters: look again if unclear.
                    look = self.grab_near(sct, place, *sale.PRICE_BOX)
                    price = sale.fish_price(look, rarity, self.reader.read)
                    if price is not None:
                        break
                    self.wait(0.15)
                if self.sale_ceiling is not None and can_read:
                    sell_all = sale.fits_all(rarity, price, self.sale_ceiling)
                else:
                    sell_all = not can_read
                if money is None and not sell_all:
                    blind += 1
                    if blind > MAX_BLIND_SALES:
                        print("Não consegui ler o dinheiro. Vendi só alguns "
                              "peixes, um por vez, e continuo na próxima.")
                        return sold, False
                if money is None:
                    # Without the money, only the card tells if it was sold.
                    if any(not card_changed(old, card) for old in clicked):
                        refused += 1
                        if refused >= 2:
                            return max(0, sold - 1), True
                    else:
                        clicked.append(card)
                done, now = self.sell_at(sct, place, card, sell_all)
                if money is not None and now is not None:
                    done = now > money
                    if done and not sell_all:
                        learned.append((rarity, price_card, now - money))
                        print(f"Vendi 1 peixe por {now - money:,} Peli "
                              "para não passar de 1 milhão.".replace(",", "."))
                if now is not None:
                    self.sale_ceiling = max(now, highest)
                elif self.sale_ceiling is not None:
                    amount = sale.MAX_OF_EACH if sell_all else 1
                    self.sale_ceiling += amount * sale.price_limit(rarity, price)
                if done:
                    sold += 1
                    refused = 0 if money is not None else refused
                elif money is not None:
                    refused += 1
                    if refused >= 2:
                        return sold, True
            if sold == sold_before:
                break
        return sold, False

    def sell_at(
        self, sct: mss.mss, place: tuple[int, int], card: np.ndarray, sell_all: bool
    ) -> tuple[bool, int | None]:
        """Click Sell All or Sell [1]; tell if it sold and the money after it."""
        x, y = place
        if not sell_all:
            y -= round(sale.SELL_ONE_ABOVE * sct.monitors[1]["height"] / 1080)
        self.click_at(sct, (x, y))
        self.accept_sale(sct)
        self.wait(float(self.config["sell_step_seconds"]))
        done = self.sale_done(sct, place, card)
        number = self.read_money(sct)
        if number is not None and self.money_full(sct, number):
            return True, None
        return done, self.read_money_value(sct) if self.reader.ready() else None

    def save_sale_error(self, sct: mss.mss) -> None:
        self.save_screen(sct, "venda")

    def save_screen(self, sct: mss.mss, name: str) -> None:
        """Keep a picture of the screen to find out why a step failed."""
        folder = ROOT / "diagnostico"
        folder.mkdir(exist_ok=True)
        image = np.asarray(sct.grab(sct.monitors[1]))[:, :, :3]
        cv2.imencode(".png", image)[1].tofile(
            str(folder / f"{name}_{time.strftime('%Y%m%d_%H%M%S')}.png")
        )
        for old in sorted(folder.glob(f"{name}_*.png"))[:-5]:
            old.unlink()

    def sale_failed(self, sct: mss.mss, problem: str, advice: str) -> None:
        """Stop a sale that went wrong.

        With the merchant on, pausing would lose the next shops, so it closes
        the windows and keeps fishing.
        """
        self.save_sale_error(sct)
        if bool(self.config["merchant_enabled"]):
            print(f"{problem} Continuo pescando para não perder o mercante; {advice}")
            self.casts_since_sell = 0
            self.leave_buyer(sct)
        else:
            self.enabled.clear()
            print(f"{problem} Macro pausado; {advice}")

    def leave_buyer(self, sct: mss.mss) -> None:
        """Close what a sale may have left open."""
        for _ in range(5):
            self.wait(0.5)
            for name in ("fechar", "continuar"):
                if self.sell_step_visible(sct, name):
                    self.click_at(sct, name)
                    break
            else:
                return

    def can_sell(self) -> bool:
        points = self.config["bait_points"]
        return bool(self.config["sell_enabled"]) and all(n in points for n in SELL_POINTS)

    def sell_fish(self, sct: mss.mss, anything: bool = False) -> None:
        """Sell the chosen fish until the money is full.

        With anything, if they are not enough, the others are sold too.
        """
        points = self.config["bait_points"]
        missing = [name for name in SELL_POINTS if name not in points]
        if missing:
            self.enabled.clear()
            print(f"Venda não configurada. Marque: {', '.join(missing)}.")
            return
        self.sale_enough = False
        money = self.read_money(sct)
        if money is None and bool(self.config["merchant_enabled"]):
            self.wait(1.0)  # Something may be passing in front of it.
            money = self.read_money(sct)
        if money is None and not anything:
            if bool(self.config["merchant_enabled"]):
                self.casts_since_sell = 0
                print("Não consegui ler o dinheiro. Tento vender na próxima vez.")
                return
            self.sell_blocked = True
            print("Não consegui ler o dinheiro, então não vou vender. Confira o "
                  "ponto Dinheiro e reinicie com F6.")
            return
        if money is not None and self.money_full(sct, money):
            self.casts_since_sell = 0
            self.sale_enough = True
            print("Dinheiro no máximo (1 milhão). Continuando sem vender.")
            return
        self.release_mouse()
        print("Vendendo os peixes...")
        # The list may hide the money, so remember how much there was.
        self.sale_ceiling = self.read_money_value(sct) if self.reader.ready() else None
        self.wait(0.8)
        self.tap("t")
        if not self.wait_sell_step(sct, "claro", True, 3.0):
            self.sale_failed(sct, "A conversa com o comprador não abriu.",
                             "fique perto dele e confira o ponto Claro.")
            return
        for _ in range(3):
            self.wait(0.4)
            self.click_at(sct, "claro")
            opened = self.wait_sell_step(sct, "fechar", True, 2.5)
            if opened or not self.sell_step_visible(sct, "claro"):
                break
        if not opened and not self.wait_sell_step(sct, "fechar", True, 1.5):
            self.sale_failed(sct, "A lista de peixes não abriu.", "confira os pontos.")
            return
        self.wait(0.5)
        self.show_money(sct)
        chosen = set(self.config["sell_rarities"])
        if chosen >= set(sale.RARITIES) and not self.reader.ready():
            sold, refused = self.sell_listed_fish(sct)
        else:
            sold, refused = self.sell_chosen_fish(sct, chosen)
            if anything:
                # From the least valuable; the last one takes any unclear frame.
                steps = [{name} for name in sale.RARITIES if name not in chosen]
                for others in (*steps, set(sale.RARITIES)):
                    late = self.sale_limit is not None and time.monotonic() >= self.sale_limit
                    if self.sale_enough or late:
                        break
                    more, refused = self.sell_chosen_fish(sct, others)
                    sold += more
        if refused:
            self.save_sale_error(sct)
        self.click_at(sct, "fechar")
        if not self.wait_sell_step(sct, "fechar", False, 2.0):
            self.sale_failed(sct, "A lista de peixes não fechou.", "confira o ponto X.")
            return
        for _ in range(3):
            if not self.wait_sell_step(sct, "continuar", True, 1.5):
                break
            self.click_at(sct, "continuar")
            self.wait(0.6)
        else:
            if self.sell_step_visible(sct, "continuar"):
                self.sale_failed(sct, "A conversa não fechou.", "confira o ponto '...'.")
                return
        self.casts_since_sell = 0
        self.wait(0.5)
        if refused:
            # With the shop closed the money is visible again.
            money = self.read_money(sct)
            if money is not None and self.money_full(sct, money):
                print("O dinheiro chegou a 1 milhão durante a venda.")
            else:
                print("O jogo recusou a venda. Vou tentar de novo na próxima vez.")
        print(f"Venda encerrada ({sold} vendas). Voltando a pescar.")

    def try_to_sell(self, sct: mss.mss, seconds: float | None = None, anything: bool = False) -> None:
        """sell_fish for the merchant: a problem in the sale never stops the visit."""
        if seconds is not None:
            self.sale_limit = time.monotonic() + max(0.0, seconds)
        try:
            self.sell_fish(sct, anything)
        except BuyAborted:
            print("Venda interrompida.")
            if self.enabled.is_set():
                self.leave_buyer(sct)
        finally:
            self.sale_limit = None

    # ---- Traveling Merchant ----

    def shop_window(self, sct: mss.mss) -> str | None:
        return merchant.open_window(self.grab_centered(sct, merchant.SHOP_BOX))

    def wait_shop(
        self, sct: mss.mss, wanted: tuple[str | None, ...], seconds: float
    ) -> str | None:
        """Wait until one of the windows shows up; answer the one that is open."""
        end = time.monotonic() + seconds
        while True:
            window = self.shop_window(sct)
            if window in wanted or time.monotonic() >= end:
                return window
            self.wait(0.1)

    def click_shop(self, sct: mss.mss, place: tuple[int, int]) -> None:
        self.click_pixel(self.centered_pixel(sct, *place))

    def hold_slot(self, sct: mss.mss, index: int) -> bool:
        """Put one of the first hotbar places in the hand and check it.

        The key of an item that is already in the hand puts it away, so the
        hotbar is read before every press.
        """
        for _ in range(3):
            end = time.monotonic() + 1.0
            while time.monotonic() < end:
                image = self.grab_centered(sct, HOTBAR_BOX)
                count = len(hotbar_slots(image))
                if index in slots_in_hand(image, count):
                    return True
                self.wait(0.1)
            if count > index:
                self.tap(SLOT_KEYS[index])
        return False

    def close_shop(self, sct: mss.mss) -> bool:
        """Close whatever window of the phone is open, without buying."""
        places = {
            "question": merchant.DECLINE,
            "shop": merchant.CLOSE_SHOP,
            "alerts": merchant.CLOSE_ALERTS,
        }
        for _ in range(6):
            window = self.shop_window(sct)
            if window is None:
                # After a refused purchase the shop takes a moment to return.
                if self.wait_shop(sct, tuple(places), 0.8) is None:
                    return True
                continue
            self.click_shop(sct, places[window])
            self.wait(0.6)
        return False

    def merchant_due(self) -> bool:
        """True when the merchant should be there and was not visited yet."""
        visit = merchant.visit_window(time.time())
        if visit is None:
            return False
        if visit != self.merchant_visit:
            self.merchant_visit = visit
            self.merchant_done = False
            self.merchant_tries = 0
            self.merchant_next = 0.0
            self.merchant_counts = {}
        return (
            not self.merchant_done
            and self.merchant_tries < MERCHANT_TRIES
            and time.monotonic() >= self.merchant_next
        )

    def merchant_near(self) -> bool:
        """True while the money is being kept for a visit that did not happen yet."""
        if not bool(self.config["merchant_enabled"]) or not self.can_sell():
            return False
        now = time.time()
        if merchant.arriving(now, FILL_SECONDS) is not None:
            return True
        visit = merchant.visit_window(now)
        return visit is not None and (visit != self.merchant_visit or (
            not self.merchant_done and self.merchant_tries < MERCHANT_TRIES))

    def fill_money(self, sct: mss.mss) -> None:
        """Before the merchant comes, sell the chosen fish to have the most money."""
        visit = merchant.arriving(time.time(), FILL_SECONDS)
        if visit is None or visit == self.filled_for or not self.can_sell():
            return
        self.filled_for = visit
        with talking_about("mercante"):
            print("O mercante está chegando. Enchendo o dinheiro antes.")
        self.try_to_sell(sct)

    def merchant_round(self, sct: mss.mss) -> None:
        """Fill the money, visit the shop and go back to the fish for the chest."""
        if self.merchant_tries == 0:
            self.chest_sales = 0
            if self.can_sell():
                left = merchant.seconds_left(time.time()) - 180
                if left > 30:
                    self.try_to_sell(sct, left)
                if not self.enabled.is_set():
                    return
        while True:
            with talking_about("mercante"):
                self.visit_merchant(sct)
            if not self.chest_missed or not self.enabled.is_set():
                return
            self.chest_sales += 1
            with talking_about("mercante"):
                print(f"O {merchant.CHEST} está na loja e falta dinheiro! "
                      "Vou vender qualquer peixe e volto para comprar.")
            left = merchant.seconds_left(time.time()) - 45
            self.try_to_sell(sct, left, anything=True)
            if not self.sale_enough:
                self.chest_sales = CHEST_SALES  # There is nothing else to sell.
            if not self.enabled.is_set():
                return

    def chest_lacks_money(self, picture: np.ndarray, card: merchant.Card) -> bool:
        """After a chest that was not bought: is it worth selling more fish?"""
        if (
            bool(self.config["merchant_test"])
            or not bool(self.config["merchant_sell_any"])
            or not self.can_sell()
            or self.chest_sales >= CHEST_SALES
            or merchant.seconds_left(time.time()) < 90
            or (self.money_now or 0) >= sale.MAX_MONEY
            or merchant.sold_out(picture, card, self.reader)
        ):
            return False
        return True

    def open_shop(self, sct: mss.mss) -> str | None:
        """Use the Snail Phone; answer the window that opened."""
        phone = SLOT_KEYS.index(PHONE_SLOT)
        image = self.grab_centered(sct, HOTBAR_BOX)
        count = len(hotbar_slots(image))
        if count <= phone or not is_phone(image, phone, count):
            print(f"Não achei o Snail Phone no espaço {PHONE_SLOT} da hotbar.")
            return None
        if not self.hold_slot(sct, phone):
            print("Não consegui pegar o Snail Phone.")
            return None
        window = None
        for _ in range(3):
            window = self.shop_window(sct)
            if window is None:
                self.click_pixel(self.cast_point or self.mouse_controller.position)
                window = self.wait_shop(sct, ("shop", "alerts", "question"), 3.0)
            if window == "question":  # A second click reached an item.
                self.click_shop(sct, merchant.DECLINE)
                window = self.wait_shop(sct, ("shop", "alerts"), 3.0)
            if window is not None:
                break
        return window

    def save_shop(self, sct: mss.mss, name: str) -> None:
        """Keep a picture of the shop window, to check the visit later.

        The files of one visit start with the same date and time. A problem
        with the disk never stops the purchase.
        """
        folder = ROOT / SHOP_FOLDER
        self.shop_photos += 1
        file = folder / f"{self.shop_stamp}_{self.shop_photos:02}_{name}.jpg"
        try:
            folder.mkdir(exist_ok=True)
            image = self.grab_centered(sct, merchant.SHOP_BOX)
            quality = [cv2.IMWRITE_JPEG_QUALITY, 90]
            cv2.imencode(".jpg", image, quality)[1].tofile(str(file))
        except OSError as error:
            print(f"Não consegui salvar a foto da loja: {error}.")

    def note_visit(self, result: str) -> None:
        """Write the result of the visit in a text file; drop old pictures."""
        folder = ROOT / SHOP_FOLDER
        try:
            folder.mkdir(exist_ok=True)
            with (folder / "visitas.txt").open("a", encoding="utf-8") as notes:
                notes.write(f"{time.strftime('%d/%m/%Y %H:%M:%S')}  {result}\n")
            photos = sorted(folder.glob("????????_??????_??_*.jpg"))
            visits = sorted({photo.name[:15] for photo in photos})
            for photo in photos:
                if photo.name[:15] in visits[:-SHOP_VISITS_KEPT]:
                    photo.unlink()
        except OSError as error:
            print(f"Não consegui anotar a visita: {error}.")

    def buy_item(self, sct: mss.mss, card: merchant.Card) -> bool:
        """Buy one unit; False when the game does not sell it (anymore)."""
        left, top = merchant.LIST_BOX[:2]
        before = self.grab_centered(sct, merchant.MONEY_BOX)
        for _ in range(2):  # The game sometimes misses a click.
            self.click_shop(sct, (left + card.x, top + card.y))
            window = self.wait_shop(sct, ("question",), 2.0)
            if window != "shop":
                break
        if window != "question":
            print(f"{card.name}: sem estoque.")
            return False
        self.wait(0.3)
        self.save_shop(sct, "confirmacao")
        text = self.reader.read(self.grab_centered(sct, merchant.QUESTION_BOX))
        right = merchant.question_is_about(card.name, text)
        if not right or bool(self.config["merchant_test"]):
            self.click_shop(sct, merchant.DECLINE)
            self.wait_shop(sct, ("shop",), 3.0)
            print(f"{card.name}: encontrado. Modo teste, não comprei." if right
                  else f"{card.name}: a confirmação era de outro item. Recusei.")
            return False
        self.click_shop(sct, merchant.ACCEPT)
        self.wait_shop(sct, ("shop",), 4.0)
        # Only the money going down proves that the purchase was accepted.
        end = time.monotonic() + 3.0
        while time.monotonic() < end:
            if merchant.money_changed(before, self.grab_centered(sct, merchant.MONEY_BOX)):
                self.items_bought += 1
                self.bought_names[card.name] = self.bought_names.get(card.name, 0) + 1
                price = merchant.question_price(text)
                cost = f" por {price:,} Peli".replace(",", ".") if price else ""
                print(f"Comprei {card.name}{cost}.")
                self.save_shop(sct, "comprado")
                return True
            self.wait(0.1)
        self.save_shop(sct, "nao_comprou")
        print(f"{card.name}: a compra não foi aceita (dinheiro ou estoque).")
        return False

    def scroll_shop(self, sct: mss.mss, step: int) -> bool:
        """Scroll the items; False when the list was already at the end.

        At the end the wheel could move the camera instead of the list, so
        it always goes one step at a time.
        """
        before = self.grab_centered(sct, merchant.LIST_BOX)
        self.turn_wheel(sct, merchant.LIST_MIDDLE, step)
        after = self.grab_centered(sct, merchant.LIST_BOX)
        return merchant.list_moved(before, after, merchant.find_cards(before))

    def buy_wanted(self, sct: mss.mss) -> None:
        """Buy the chosen items; the chest first, so nothing takes its money."""
        limits = {
            name: min(int(limit) or MERCHANT_MAX_BUYS, MERCHANT_MAX_BUYS)
            for name, limit in self.config["merchant_items"].items()
        }
        # The unwanted names also compete, so a similar one is not confused.
        names = list(dict.fromkeys([*limits, *merchant.ITEMS]))
        seen: set[str] = set()
        self.shop_seen = seen
        chest = {name: limit for name, limit in limits.items() if name == merchant.CHEST}
        others = {name: limit for name, limit in limits.items() if name != merchant.CHEST}
        if chest:
            self.buy_from_list(sct, chest, names, photos=True)
            if self.chest_missed:
                return  # The other items wait until the chest is bought.
        if others and (not chest or seen & set(others)):
            if chest:
                for _ in range(20):
                    if not self.scroll_shop(sct, 1):
                        break
            self.buy_from_list(sct, others, names, photos=not chest)
        if not seen & set(limits):
            print("Nenhum dos itens escolhidos está na loja desta vez.")

    def buy_from_list(
        self, sct: mss.mss, limits: dict[str, int], names: list[str], photos: bool
    ) -> None:
        """Go down the list once buying these items up to their limits."""
        closed: set[str] = set()  # Out of stock or refused by the game.
        seen = self.shop_seen
        new_page = photos
        for _ in range(80):
            self.wait(0.3)
            if self.wait_shop(sct, ("shop",), 3.0) != "shop":
                raise RuntimeError("a loja fechou no meio da compra")
            if new_page:
                self.save_shop(sct, "loja")
                new_page = False
            picture = self.grab_centered(sct, merchant.LIST_BOX)
            cards = merchant.read_cards(picture, names, self.reader)
            seen.update(card.name for card in cards)
            wanted = [
                card for card in cards
                if card.name in limits and card.name not in closed
                and self.merchant_counts.get(card.name, 0) < limits[card.name]
            ]
            if wanted:
                name = wanted[0].name
                if self.buy_item(sct, wanted[0]):
                    self.merchant_counts[name] = self.merchant_counts.get(name, 0) + 1
                    self.money_now = None  # It went down.
                    continue
                closed.add(name)
                if name == merchant.CHEST:
                    self.chest_missed = self.chest_lacks_money(picture, wanted[0])
                    if self.chest_missed:
                        return
                continue
            # Nothing else here: scroll, and stop when the list does not move.
            if not self.scroll_shop(sct, -1):
                break
            new_page = photos

    def look_at_money(self, sct: mss.mss) -> int | None:
        if MONEY_POINT not in self.config["bait_points"]:
            return None
        number = self.read_money(sct)
        if number is None:
            return None
        if self.money_full(sct, number):
            return sale.MAX_MONEY
        return self.read_money_value(sct)

    def visit_merchant(self, sct: mss.mss) -> None:
        """Open the shop with the Snail Phone, buy and go back to the rod."""
        if not self.reader.ready():
            self.merchant_done = True
            print("O leitor de texto do Windows não está disponível. "
                  "Sigo pescando sem a compra do mercante.")
            return
        self.release_mouse()
        self.merchant_tries += 1
        self.merchant_next = time.monotonic() + MERCHANT_RETRY_SECONDS
        print("Visitando o mercante...")
        self.shop_stamp, self.shop_photos = time.strftime("%Y%m%d_%H%M%S"), 0
        self.shop_seen = set()
        self.merchant_done = self.chest_missed = False
        self.money_now = self.look_at_money(sct)
        bought = self.items_bought
        result = "A visita foi interrompida."
        try:
            window = self.open_shop(sct)
            if window == "shop":
                if self.counted_visit != self.merchant_visit:
                    self.counted_visit = self.merchant_visit
                    self.shops_visited += 1
                self.wait(0.6)
                for _ in range(20):  # The list may be where it was left.
                    if not self.scroll_shop(sct, 1):
                        break
                header = self.reader.read(self.grab_centered(sct, merchant.HEADER_BOX))
                if merchant.in_english(header):
                    self.buy_wanted(sct)
                    items = ", ".join(sorted(self.shop_seen)) or "nenhum conhecido"
                    print(f"Itens que reconheci na loja: {items}.")
                    result = (f"Loja aberta. Itens: {items}. "
                              f"Comprados: {self.items_bought - bought}.")
                    if self.chest_missed:
                        result += f" Faltou dinheiro para o {merchant.CHEST}."
                else:
                    self.save_shop(sct, "loja")
                    result = "Loja aberta, mas não reconheci o idioma."
                    print("Não reconheci a loja. Deixe o jogo em inglês.")
                self.merchant_done = True
            elif window == "alerts":
                result = "O mercante ainda não estava no servidor."
                print("O mercante ainda não está no servidor.")
            else:
                result = "A loja não abriu."
                print("A loja do mercante não abriu.")
                if bool(self.config["save_diagnostics"]):
                    self.save_screen(sct, "mercante")
        except (RuntimeError, OSError) as error:
            print(f"Visita ao mercante interrompida: {error}.")
        finally:
            self.note_visit(result)
        if not self.close_shop(sct):
            print("Não consegui fechar a loja do mercante.")
        self.hold_rod(sct)
        if not self.merchant_done and self.merchant_tries >= MERCHANT_TRIES:
            print("Desisto do mercante desta vez. Tento de novo na próxima visita.")

    def hold_rod(self, sct: mss.mss) -> None:
        if self.hold_slot(sct, SLOT_KEYS.index(ROD_SLOT)):
            self.wait(0.4)
        else:
            print("Não consegui confirmar a vara na mão. Confira o espaço 1.")

    def recast(self, sct: mss.mss, starting: bool = False) -> None:
        if starting and bool(self.config["merchant_enabled"]):
            # F6 may have stopped the last visit with the shop still open.
            try:
                self.close_shop(sct)
                self.hold_rod(sct)
            except BuyAborted:
                return  # Paused again.
        if self.fruit_pause > 0:
            self.fruit_pause -= 1
        elif bool(self.config["fruit_enabled"]):
            try:
                self.store_fruit(sct, starting)
            except BuyAborted:
                print("Armazenamento interrompido. Confira se a vara está na mão.")
            if not self.enabled.is_set():
                return
        if bool(self.config["merchant_enabled"]):
            self.fill_money(sct)
            if not self.enabled.is_set():
                return
        if bool(self.config["merchant_enabled"]) and self.merchant_due():
            bought = self.items_bought
            try:
                self.merchant_round(sct)
                if self.items_bought > bought and bool(self.config["fruit_enabled"]):
                    # A bought fruit also goes to the hotbar, but is not a drop.
                    self.store_fruit(sct, starting=True)
            except BuyAborted:
                with talking_about("mercante"):
                    print("Visita ao mercante interrompida.")
            if not self.enabled.is_set():
                return
        if bool(self.config["sell_enabled"]) and not self.sell_blocked:
            due = self.casts_since_sell >= int(self.config["sell_every_casts"])
            if due or (starting and bool(self.config["sell_on_start"])):
                try:
                    self.sell_fish(sct)
                except BuyAborted:
                    print("Venda interrompida. Feche a janela do comprador.")
                if not self.enabled.is_set():
                    return
        if bool(self.config["bait_enabled"]):
            due = self.casts_since_buy >= int(self.config["bait_every_casts"])
            due = due or (starting and bool(self.config["bait_on_start"]))
            if due and self.merchant_near():
                # Buying bait now could leave too little money for the chest.
                self.casts_since_buy = int(self.config["bait_every_casts"])
            elif due:
                try:
                    self.buy_bait(sct)
                except BuyAborted:
                    print("Compra interrompida.")
        if bool(self.config["best_bait_enabled"]):
            try:
                self.choose_best_bait(sct)
            except BuyAborted:
                print("Escolha da isca interrompida.")
        self.click_cast()

    def count_no_bite(self, sct: mss.mss) -> None:
        """Warn once when nothing bites for a long time, but keep fishing."""
        self.no_bites += 1
        if self.no_bites != NO_BITE_WARNING:
            return
        print(
            f"ATENÇÃO: {self.no_bites} lançamentos seguidos sem mordida. "
            "Confira a câmera e a água. Continuo tentando."
        )
        if bool(self.config["save_diagnostics"]):
            self.save_screen(sct, "sem_mordida")

    def save_frame(self, sct: mss.mss) -> None:
        """Keep the last 20 minigame images to diagnose lighting problems."""
        if not bool(self.config["save_diagnostics"]):
            return
        monitor = sct.monitors[1]
        rect = normalized_rect(
            self.config["minigame_area"], monitor["width"], monitor["height"]
        )
        rect["left"] += monitor.get("left", 0)
        rect["top"] += monitor.get("top", 0)
        folder = ROOT / "diagnostico"
        folder.mkdir(exist_ok=True)
        image = np.asarray(sct.grab(rect))[:, :, :3]
        cv2.imencode(".png", image)[1].tofile(
            str(folder / f"minigame_{time.strftime('%Y%m%d_%H%M%S')}.png")
        )
        for old in sorted(folder.glob("minigame_*.png"))[:-20]:
            old.unlink()

    def tick(self, sct: mss.mss) -> None:
        if self.state == "START":
            self.no_bites = 0
            self.recast(sct, starting=True)
            return
        now = time.monotonic()
        vision = self.capture_vision(sct)
        visible = vision.target_y is not None
        minigame_active = self.minigame_visible(vision, now)

        if now - self.last_log >= float(self.config["debug_log_seconds"]):
            error = (
                vision.target_y - vision.control_y
                if vision.target_y is not None and vision.control_y is not None
                else None
            )
            error_text = f"{error:+d}px" if error is not None else "n/a"
            print(
                f"[{self.state}] target={vision.target_y} control={vision.control_y} "
                f"error={error_text} progress={vision.progress:.0%} "
                f"score={vision.target_score} "
                f"click={'down' if self.is_holding else 'up'}"
            )
            self.last_log = now

        if self.state == "READY":
            if minigame_active:
                self.save_frame(sct)
                self.minigames += 1
                self.no_bites = 0
                self.state = "REELING"
                self.state_time = now
                self.progress_peak = vision.progress
                self.progress_reset_since = None
                self.reset_minigame_candidates()
                self.last_target_seen = now if visible else None
                self.target_history.clear()
                self.control_history.clear()
                if visible:
                    self.target_history.append((now, vision.target_y))
                self.control_missing_since = (
                    None if vision.control_y is not None else now
                )
            elif not visible:
                self.recast(sct)
            return

        if self.state == "WAIT_BITE":
            if minigame_active:
                self.save_frame(sct)
                self.minigames += 1
                self.no_bites = 0
                self.state = "REELING"
                self.state_time = now
                self.progress_peak = vision.progress
                self.progress_reset_since = None
                self.reset_minigame_candidates()
                self.last_target_seen = now if visible else None
                self.target_history.clear()
                self.control_history.clear()
                if visible:
                    self.target_history.append((now, vision.target_y))
                self.control_missing_since = (
                    None if vision.control_y is not None else now
                )
                self.bought_for_empty = False
                self.empty_told = False
            elif not minigame_active and now - self.state_time >= float(
                self.config["bite_wait_seconds"]
            ):
                print("Sem mordida. Lançando de novo.")
                self.count_no_bite(sct)
                self.recast(sct)
            elif (
                bool(self.config["best_bait_enabled"])
                and not visible
                and now - self.state_time >= 0.4
                and now - self.warning_checked >= 0.3
            ):
                self.warning_checked = now
                self.check_bait_warning(sct)
            return

        if self.state == "REELING":
            self.progress_peak = max(self.progress_peak, vision.progress)
            if vision.progress >= float(self.config["green_progress_threshold"]):
                self.release_mouse()
                self.state = "WAIT_END"
                self.state_time = now
                self.control_missing_since = None
                self.progress_peak = 0.0
                self.progress_reset_since = None
                return

            reset_confirmed = (
                self.progress_peak >= float(self.config["progress_reset_peak_threshold"])
                and vision.progress <= float(self.config["progress_reset_low_threshold"])
                and not visible
            )
            if reset_confirmed:
                if self.progress_reset_since is None:
                    self.progress_reset_since = now
                elif now - self.progress_reset_since >= float(
                    self.config["progress_reset_confirm_seconds"]
                ):
                    self.release_mouse()
                    self.state = "WAIT_END"
                    self.state_time = now
                    self.control_missing_since = None
                    self.progress_peak = 0.0
                    self.progress_reset_since = None
                    return
            else:
                self.progress_reset_since = None

            if self.line_hidden_at_top(vision, now, int(sct.monitors[1]["height"])):
                # The fish is at its highest point, so keep the bar going up.
                self.set_holding(bool(self.config["hold_rises"]))
                return

            if visible:
                self.last_target_seen = now
                if vision.control_y is None:
                    if self.control_missing_since is None:
                        self.control_missing_since = now
                    if now - self.control_missing_since >= float(
                        self.config["dropout_grace_seconds"]
                    ):
                        self.release_mouse()
                        self.control_history.clear()
                    if now - self.control_missing_since >= float(
                        self.config.get(
                            "minigame_end_confirm_seconds",
                            self.config["minigame_lost_seconds"],
                        )
                    ):
                        self.state = "WAIT_END"
                        self.state_time = now
                        self.control_missing_since = None
                        self.release_mouse()
                    return

                self.control_missing_since = None
                self.target_history.append((now, vision.target_y))
                self.control_history.append((now, vision.control_y))
                target_y = predict_position(
                    self.target_history,
                    float(self.config["target_prediction_seconds"]),
                )
                control_y = predict_position(
                    self.control_history,
                    float(self.config["control_prediction_seconds"]),
                )

                deadband = int(self.config["alignment_deadband_px"])
                hold_action = alignment_hold_action(
                    target_y,
                    control_y,
                    deadband,
                    bool(self.config["hold_rises"]),
                )
                if hold_action is not None:
                    self.set_holding(hold_action)
                self.log_frame(now, vision, target_y, control_y)
            elif (
                self.last_target_seen is not None
                and now - self.last_target_seen
                >= float(self.config["dropout_grace_seconds"])
            ):
                self.release_mouse()
            if not visible and self.last_target_seen is not None and now - self.last_target_seen >= float(
                self.config.get(
                    "minigame_end_confirm_seconds",
                    self.config["minigame_lost_seconds"],
                )
            ):
                self.release_mouse()
                self.state = "WAIT_END"
                self.state_time = now
                self.control_missing_since = None
                self.progress_peak = 0.0
                self.progress_reset_since = None
                self.target_history.clear()
                self.control_history.clear()
            return

        if self.state == "WAIT_END":
            if now - self.state_time >= float(self.config["recast_delay_seconds"]):
                print("Minigame encerrado. Lançando de novo.")
                self.recast(sct)

    def run(self) -> None:
        """Worker loop; the window and hotkeys live in gpo_app.py."""
        try:
            with mss.mss() as sct:
                while not self.closing.is_set():
                    if self.enabled.is_set():
                        try:
                            self.tick(sct)
                        except Exception as error:  # Never leave the click held.
                            self.enabled.clear()
                            self.release_mouse()
                            print(f"Macro pausado por erro: {error}")
                        time.sleep(float(self.config["loop_delay_seconds"]))
                    else:
                        time.sleep(0.05)
        finally:
            self.enabled.clear()
            self.release_mouse()
            if self.log_file is not None:
                self.log_file.close()
