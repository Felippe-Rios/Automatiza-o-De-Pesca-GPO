"""External computer-vision fishing helper for GPO.

This script reads pixels from the desktop and sends ordinary mouse input. It
does not inspect, modify, or inject into the Roblox process.
"""

from __future__ import annotations

import json
import sys
import threading
import time
from collections import deque
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import cv2
import mss
import numpy as np
from pynput import keyboard, mouse
from pynput.mouse import Button


ROOT = (
    Path(sys.executable).resolve().parent
    if getattr(sys, "frozen", False)
    else Path(__file__).resolve().parent
)
CONFIG_PATH = ROOT / "gpo_fishing_config.json"

DEFAULT_CONFIG: dict[str, Any] = {
    "toggle_key": "<f6>",
    "calibrate_key": "<f8>",
    "minigame_area": [0.53, 0.19, 0.145, 0.44],
    "play_area": [0.53, 0.19, 0.09, 0.44],
    "control_area": [0.57, 0.22, 0.045, 0.40],
    "progress_area": [0.62, 0.24, 0.055, 0.34],
    "hold_rises": True,
    "line_brightness": 205,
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
    "bar_reference": "topo",
    "save_diagnostics": True,
    "bait_enabled": False,
    "bait_on_start": False,
    "bait_amount": 50,
    "bait_every_casts": 50,
    "bait_points": {},
    "bait_step_seconds": 1.2,
    "fruit_enabled": False,
    "config_version": 3,
    "bite_wait_seconds": 12.0,
    "recast_delay_seconds": 0.3,
    "minigame_lost_seconds": 0.8,
    "max_empty_casts": 4,
    "loop_delay_seconds": 0.005,
    "cast_click_seconds": 0.07,
    "debug_log_seconds": 0.1,
}


# Settings from older versions that no longer exist.
REMOVED_SETTINGS = ("cursor_x", "follow_cursor", "dry_run")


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
        print(f"Created settings file: {CONFIG_PATH.name}")
        print("The default screen regions are estimates from the supplied capture.")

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
    return config


def save_config(config: dict[str, Any]) -> None:
    CONFIG_PATH.write_text(json.dumps(config, indent=2), encoding="utf-8")


def calibrate_area(config: dict[str, Any], parent: Any) -> dict[str, Any] | None:
    """Show a temporary transparent overlay for selecting the full minigame."""
    try:
        import tkinter as tk
    except ImportError as error:
        print(f"Tkinter is unavailable; calibration was not opened: {error}")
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

    def draw() -> None:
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
            text="Arraste a caixa para mover; arraste um canto para redimensionar. Enter salva · Esc cancela",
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

    def on_save(_event: Any = None) -> None:
        nonlocal result
        if x2 - x1 < 60 or y2 - y1 < 80:
            return
        calibrated = config.copy()
        area = [x1 / screen_w, y1 / screen_h, (x2 - x1) / screen_w, (y2 - y1) / screen_h]
        calibrated["minigame_area"] = area
        calibrated.update(detector_areas(area))
        save_config(calibrated)
        result = calibrated
        root.destroy()

    def on_cancel(_event: Any = None) -> None:
        root.destroy()

    canvas.bind("<ButtonPress-1>", on_press)
    canvas.bind("<B1-Motion>", on_motion)
    canvas.bind("<ButtonRelease-1>", on_release)
    root.bind("<Return>", on_save)
    root.bind("<Escape>", on_cancel)
    draw()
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
        "control_area": [left + width * 0.17, top + height * 0.13, width * 0.34, height * 0.74],
        "progress_area": [left + width * 0.52, top + height * 0.16, width * 0.28, height * 0.72],
    }


def horizontal_bright_line(image: np.ndarray, brightness: int) -> tuple[int | None, int]:
    """Find the white fish line, ignoring the green line of the progress bar."""
    hsv = cv2.cvtColor(image, cv2.COLOR_BGR2HSV)
    gray = cv2.cvtColor(image, cv2.COLOR_BGR2GRAY)

    white = (gray >= brightness) & (hsv[:, :, 1] <= 115)
    mask = np.where(white, 255, 0).astype(np.uint8)

    kernel_width = max(5, min(image.shape[1], round(image.shape[1] * 0.16)))
    kernel = cv2.getStructuringElement(cv2.MORPH_RECT, (kernel_width, 1))
    line_mask = cv2.morphologyEx(mask, cv2.MORPH_OPEN, kernel)
    row_scores = np.count_nonzero(line_mask, axis=1)
    edge_margin = max(4, round(image.shape[0] * 0.04))
    if image.shape[0] > edge_margin * 2:
        # The fish reaches the very top of the bar: skip only the border there.
        row_scores[:2] = 0
        row_scores[-edge_margin:] = 0
    best_y = int(np.argmax(row_scores))
    score = int(row_scores[best_y])
    # At night the faded ends of the line get darker, so it looks shorter.
    minimum = max(16, round(image.shape[1] * 0.25))
    if score < minimum:
        return None, score
    return best_y, score


def ui_black_mask(image: np.ndarray) -> np.ndarray:
    """Pixels with the flat neutral black of the game's bar (about 37,37,37)."""
    pixels = image.astype(np.int16)
    spread = pixels.max(axis=2) - pixels.min(axis=2)
    match = (spread <= 2) & (np.abs(pixels[:, :, 1] - 37) <= 6)
    return np.where(match, 255, 0).astype(np.uint8)


def dark_control_band(
    image: np.ndarray, target_y: int | None = None, reference: str = "centro"
) -> int | None:
    """Locate the control bar: exact UI color first, any dark pixel as fallback."""
    found = band_position(
        ui_black_mask(image), target_y, reference, max_fraction=1.0
    )
    if found is not None:
        return found
    gray = cv2.cvtColor(image, cv2.COLOR_BGR2GRAY)
    dark = np.where(gray <= 78, 255, 0).astype(np.uint8)
    return band_position(dark, target_y, reference)


def band_position(
    dark: np.ndarray,
    target_y: int | None,
    reference: str,
    max_fraction: float = 0.75,
) -> int | None:
    """Return the top or the center of the best band in a binary mask."""
    image = dark
    kernel_width = max(5, min(image.shape[1], round(image.shape[1] * 0.25)))
    kernel = cv2.getStructuringElement(cv2.MORPH_RECT, (kernel_width, 1))
    band_mask = cv2.morphologyEx(dark, cv2.MORPH_OPEN, kernel)
    row_scores = np.count_nonzero(band_mask, axis=1)
    edge_margin = max(4, round(image.shape[0] * 0.08))
    row_scores[:edge_margin] = 0
    row_scores[-edge_margin:] = 0

    minimum = max(7, round(image.shape[1] * 0.20))
    active_rows = np.flatnonzero(row_scores >= minimum)
    if active_rows.size == 0:
        return None

    split_points = np.where(np.diff(active_rows) > 5)[0] + 1
    pieces = np.split(active_rows, split_points)
    # The fish line drawn over the bar can cut it in two: join those halves.
    max_line_gap = max(12, round(image.shape[0] * 0.06))
    merged = [pieces[0]]
    for piece in pieces[1:]:
        upper_end, lower_start = int(merged[-1][-1]), int(piece[0])
        if (
            target_y is not None
            and lower_start - upper_end <= max_line_gap
            and upper_end - 3 <= target_y <= lower_start + 3
        ):
            merged[-1] = np.concatenate((merged[-1], piece))
        else:
            merged.append(piece)

    min_height = max(8, round(image.shape[0] * 0.08))
    max_height = round(image.shape[0] * max_fraction)
    runs = [
        run
        for run in merged
        if min_height <= int(run[-1]) - int(run[0]) + 1 <= max_height
    ]
    if not runs:
        return None

    def rank(run: np.ndarray) -> tuple[int, int, int]:
        top, bottom = int(run[0]), int(run[-1])
        distance = (
            0 if target_y is None else max(top - target_y, target_y - bottom, 0)
        )
        return (distance, -int(np.max(row_scores[run])), -len(run))

    best = min(runs, key=rank)
    if reference == "topo":
        return int(best[0])
    return (int(best[0]) + int(best[-1])) // 2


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
ROD_SLOT = "1"
FRUIT_SLOT = "2"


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
        self.empty_casts = 0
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
        self.fruit_blocked = False
        self.keys = keyboard.Controller()
        self.closing = threading.Event()

    def reset_minigame_candidates(self) -> None:
        self.target_candidate_since = None
        self.target_candidate_last_seen = None
        self.control_candidate_since = None
        self.control_candidate_last_seen = None

    def toggle(self) -> None:
        if self.calibrating.is_set():
            print("Termine a calibracao primeiro (Enter ou Esc).")
            return
        with self.input_lock:
            if self.enabled.is_set():
                self.enabled.clear()
                self.release_mouse()
                print("Macro pausado.")
                return
            self.cast_point = tuple(self.mouse_controller.position)
            self.empty_casts = 0
            self.fruit_blocked = False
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
            if self.cast_point is not None:
                self.mouse_controller.position = self.cast_point
            self.set_holding(False)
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
        play_rect = normalized_rect(self.config["play_area"], screen_w, screen_h)
        control_rect = normalized_rect(self.config["control_area"], screen_w, screen_h)
        progress_rect = normalized_rect(self.config["progress_area"], screen_w, screen_h)

        roi_left = min(play_rect["left"], control_rect["left"], progress_rect["left"])
        roi_top = min(play_rect["top"], control_rect["top"], progress_rect["top"])
        roi_right = max(
            play_rect["left"] + play_rect["width"],
            control_rect["left"] + control_rect["width"],
            progress_rect["left"] + progress_rect["width"],
        )
        roi_bottom = max(
            play_rect["top"] + play_rect["height"],
            control_rect["top"] + control_rect["height"],
            progress_rect["top"] + progress_rect["height"],
        )
        roi = np.asarray(
            sct.grab(
                {
                    "left": int(monitor.get("left", 0)) + roi_left,
                    "top": int(monitor.get("top", 0)) + roi_top,
                    "width": roi_right - roi_left,
                    "height": roi_bottom - roi_top,
                }
            )
        )[:, :, :3]

        def crop(rect: dict[str, int]) -> np.ndarray:
            left = rect["left"] - roi_left
            top = rect["top"] - roi_top
            return roi[
                top : top + rect["height"],
                left : left + rect["width"],
            ]

        play = crop(play_rect)
        control = crop(control_rect)
        progress_crop = crop(progress_rect)
        target_y, score = horizontal_bright_line(
            play, int(self.config["line_brightness"])
        )
        screen_target_y = (
            target_y + play_rect["top"] if target_y is not None else None
        )
        control_target_y = (
            screen_target_y - control_rect["top"]
            if screen_target_y is not None
            else None
        )
        control_y = dark_control_band(
            control, control_target_y, str(self.config["bar_reference"])
        )
        progress = green_progress(progress_crop)

        if control_y is not None:
            control_y += control_rect["top"]
        return Vision(screen_target_y, control_y, progress, score)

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
        return self.target_history[-1][1] <= limit

    def log_frame(
        self, now: float, vision: Vision, target_y: int, control_y: int
    ) -> None:
        """Append one REELING frame to a CSV for later diagnosis."""
        if not bool(self.config["frame_log"]):
            return
        if self.log_file is None:
            path = ROOT / "gpo_reeling_log.csv"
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

    def click_at(self, sct: mss.mss, name: str) -> None:
        if not self.enabled.is_set():
            raise BuyAborted
        x, y = point_to_screen(self.config["bait_points"][name], sct.monitors[1])
        self.mouse_controller.position = (x, y)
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
            print(f"Compra nao configurada. Marque: {', '.join(missing)}.")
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
            print("A janela de quantidade nao abriu. Macro pausado; confira os pontos.")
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
            print("A compra nao foi aceita (inventario cheio?). Cancelando.")
            self.click_at(sct, "cancelar")
            self.wait(step)
        self.click_at(sct, "quantidade")  # center bubble: continue
        self.wait(step)
        self.casts_since_buy = 0
        print("Compra encerrada; voltando a pescar.")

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

    def store_fruit(self, sct: mss.mss) -> None:
        """Hold slot 2 and, if it is a fruit, store it and take the rod back."""
        if FRUIT_POINT not in self.config["bait_points"]:
            self.enabled.clear()
            print("Marque o botao Armazenar Frutas na aba Frutas. Macro pausado.")
            return
        self.release_mouse()
        if not self.store_button_visible(sct):
            self.tap(FRUIT_SLOT)
            if not self.wait_store_button(sct, True, 0.8):
                # An empty slot ignores the key. Any other item is put away by
                # the second press, so the macro never clicks while holding it.
                self.tap(FRUIT_SLOT)
                self.wait(0.2)
                return
        print("Fruta encontrada; armazenando...")
        self.wait(0.2)
        self.click_at(sct, FRUIT_POINT)
        stored = self.wait_store_button(sct, False, 2.5)
        self.tap(ROD_SLOT)
        self.wait(0.6)
        if stored:
            print("Fruta armazenada; voltando a pescar.")
        else:
            self.fruit_blocked = True
            print("A fruta nao foi armazenada (armazenamento cheio?). "
                  "Nao vou tentar de novo ate voce reiniciar com F6.")

    def recast(self, sct: mss.mss, starting: bool = False) -> None:
        if bool(self.config["fruit_enabled"]) and not self.fruit_blocked:
            try:
                self.store_fruit(sct)
            except BuyAborted:
                print("Armazenamento interrompido; confira se a vara esta na mao.")
            if not self.enabled.is_set():
                return
        if bool(self.config["bait_enabled"]):
            due = self.casts_since_buy >= int(self.config["bait_every_casts"])
            if due or (starting and bool(self.config["bait_on_start"])):
                try:
                    self.buy_bait(sct)
                except BuyAborted:
                    print("Compra interrompida.")
        self.click_cast()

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
                self.empty_casts = 0
            elif not minigame_active and now - self.state_time >= float(
                self.config["bite_wait_seconds"]
            ):
                self.empty_casts += 1
                if self.empty_casts >= int(self.config["max_empty_casts"]):
                    self.enabled.clear()
                    self.release_mouse()
                    print("No fishing minigame detected after repeated casts; paused.")
                    return
                print("Sem mordida; lancando de novo.")
                self.recast(sct)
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
                    print("Progress reset after a near-complete catch; waiting before the next cast.")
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
                        print("Control bar disappeared; waiting before the next cast.")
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
                print("Fish line disappeared; waiting before the next cast.")
            return

        if self.state == "WAIT_END":
            if now - self.state_time >= float(self.config["recast_delay_seconds"]):
                print("Minigame encerrado; lancando de novo.")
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
