"""Reading of the Fish Buyer list: where each fish is and how rare it is.

Nothing here moves the mouse; the clicks live in FishingMacro.sell_fish.
"""

from __future__ import annotations

import re
from collections import Counter
from collections.abc import Callable
from dataclasses import dataclass

import cv2
import numpy as np

# From the least to the most valuable; the frame of the picture tells which.
RARITIES = ("comum", "rara", "roxa", "lendaria")

# Measured from the middle of a 1080 px high screen: left, top, width, height.
LIST_BOX = (-180, 345, 370, 415)
LIST_MIDDLE = (0, 550)  # Where the mouse wheel scrolls the list.
# Inside LIST_BOX: the gray of the two columns and of a fish that is alone.
COLUMNS = (23, 199)
ALONE_COLUMN = 111
PICTURE_WIDTH, PICTURE_HEIGHT = 71, 75
SELL_ALL = (108, 68)  # From the corner of the gray part to the button.
SELL_ONE_ABOVE = 30  # "Sell [1]" is this far above "Sell All".

MAX_MONEY = 1_000_000
MAX_OF_EACH = 40  # The game keeps at most 40 of each fish.
# More than any fish of that rarity costs, used until its price is known.
PRICE_LIMITS = {"comum": 1_000, "rara": 5_000, "roxa": 20_000, "lendaria": 25_000}
# Less than any fish of that rarity costs: a lower number is a bad read.
LOWEST_PRICES = {"comum": 30, "rara": 500, "roxa": 3_000, "lendaria": 5_000}
MONEY_COLOR = (187, 252, 255)
PRICE_BOX = (-36, -72, 38, -46)  # From the middle of "Sell All".


@dataclass
class Fish:
    rarity: str | None  # None when the frame was not clear.
    x: int  # Middle of its "Sell All", inside LIST_BOX.
    y: int


def frame_rarity(image: np.ndarray, left: int, top: int) -> str | None:
    """Tell the rarity by the colors around the picture of the fish.

    White is common, light blue is rare, purple comes next and a rainbow is
    legendary. Anything else gets None, and such a fish is never sold.
    """
    sides = np.vstack((
        image[top + 4 : top + 70, left - 7 : left - 2],
        image[top + 4 : top + 50, left + 74 : left + 79],
    ))
    hsv = cv2.cvtColor(np.ascontiguousarray(sides), cv2.COLOR_BGR2HSV).reshape(-1, 3)
    bright = hsv[hsv[:, 2] >= 235]
    if len(bright) < 0.5 * len(hsv):
        # Some colors of the rainbow are darker; no other frame has so many.
        strong = hsv[(hsv[:, 2] >= 150) & (hsv[:, 1] >= 120)][:, 0]
        groups = np.histogram(strong, bins=9, range=(0, 180))[0]
        if np.count_nonzero(groups >= 0.05 * len(hsv)) >= 4:
            return "lendaria"
        return None
    hues = bright[bright[:, 1] >= 50][:, 0]
    amount = len(hues) / len(bright)
    if amount <= 0.05:
        return "comum"
    groups = np.histogram(hues, bins=9, range=(0, 180))[0] / len(hues)
    if amount >= 0.6 and np.count_nonzero(groups >= 0.05) >= 4:
        return "lendaria"
    if amount >= 0.25:
        if np.mean((hues >= 80) & (hues <= 104)) >= 0.9:
            return "rara"
        if np.mean((hues >= 110) & (hues <= 132)) >= 0.9:
            return "roxa"
    return None


def find_fish(image: np.ndarray) -> list[Fish]:
    """Every fish that shows whole in a LIST_BOX picture, in the list order."""
    values = image.astype(np.int16)
    gray = (np.ptp(values, axis=2) <= 14) & (abs(values.mean(axis=2) - 107) <= 14)
    found = []
    for left in (*COLUMNS, ALONE_COLUMN):
        if left == ALONE_COLUMN and found:
            break  # Only the last fish of all is in the middle.
        lines = np.flatnonzero(
            np.count_nonzero(gray[:, left : left + PICTURE_WIDTH], axis=1) >= 6
        )
        # A gray floor may show through just below the picture: keep it apart.
        for run in np.split(lines, np.where(np.diff(lines) > 3)[0] + 1):
            if not run.size or abs(run[-1] - run[0] + 1 - PICTURE_HEIGHT) > 4:
                continue  # Cut by the edge of the list.
            top = int(run[0])
            if top + SELL_ALL[1] + 12 > image.shape[0]:
                continue  # Its button is hidden.
            found.append(Fish(
                frame_rarity(image, left, top), left + SELL_ALL[0], top + SELL_ALL[1]
            ))
    return sorted(found, key=lambda fish: (round(fish.y / 20), fish.x))


def price_limit(rarity: str | None, price: int | None) -> int:
    """The price, or the most this fish can cost while it is not known."""
    return price or PRICE_LIMITS.get(rarity, max(PRICE_LIMITS.values()))


def fits_all(rarity: str | None, price: int | None, money: int) -> bool:
    """True when even 40 of this fish would not pass the maximum money.

    Selling all of them near the maximum would throw most of the value away.
    """
    return money + price_limit(rarity, price) * MAX_OF_EACH <= MAX_MONEY


def yellow_letters(image: np.ndarray) -> np.ndarray:
    """The points with the color of the money letters; the scenery is left out."""
    return np.abs(image.astype(np.int16) - np.array(MONEY_COLOR)).max(axis=2) < 70


def same_price(before: np.ndarray, after: np.ndarray) -> bool:
    """Compare only the letters of two price pictures, not what is behind them."""
    old, new = yellow_letters(before), yellow_letters(after)
    if old.shape != new.shape or min(old.sum(), new.sum()) < 30:
        return False
    return max(
        (old & moved).sum() / (old | moved).sum()
        for moved in (np.roll(new, step, axis=0) for step in (-1, 0, 1))
    ) >= 0.65


def fish_price(
    image: np.ndarray, rarity: str | None, read: Callable[[np.ndarray, int], str]
) -> int | None:
    """Read the price of a fish, or None when the readings do not agree."""
    distance = np.abs(image.astype(np.int16) - np.array(MONEY_COLOR)).max(axis=2)
    votes: Counter[int] = Counter()
    lowest = LOWEST_PRICES.get(rarity, max(LOWEST_PRICES.values()))
    for softness in (60, 110):
        letters = (np.clip(distance / softness, 0, 1) * 255).astype(np.uint8)
        letters = cv2.copyMakeBorder(letters, 12, 12, 20, 20, cv2.BORDER_CONSTANT, value=255)
        picture = cv2.cvtColor(letters, cv2.COLOR_GRAY2BGR)
        for zoom in (2, 3, 4):
            # Only whole numbers: "18n" and "1$35" are bad reads of others.
            votes.update({
                int(word) for word in read(picture, zoom).split()
                if re.fullmatch(r"[1-9]\d{1,4}", word)
                and lowest <= int(word) <= price_limit(rarity, None)
            })
    best = votes.most_common(2)
    if not best or best[0][1] < 3 or (len(best) > 1 and best[1][1] > 1):
        return None
    return best[0][0]


def money_value(image: np.ndarray, read: Callable[[np.ndarray, int], str]) -> int | None:
    """Read the money number, or None when the readings do not agree.

    The same number is read in six ways. A wrong digit rarely repeats, so
    only a value that wins by far is accepted.
    """
    distance = np.abs(image.astype(np.int16) - np.array(MONEY_COLOR)).max(axis=2)
    votes: Counter[int] = Counter()
    for softness in (60, 110):
        letters = (np.clip(distance / softness, 0, 1) * 255).astype(np.uint8)
        picture = cv2.cvtColor(letters, cv2.COLOR_GRAY2BGR)
        for zoom in (2, 3, 4):
            for number in re.findall(r"(?<![\d.,])\d[\d.,]*", read(picture, zoom)):
                digits = re.sub(r"\D", "", number)
                if re.fullmatch(r"\d{1,3}([.,]?\d{3})?[.,]?", number) and len(digits) <= 6 and digits[0] != "0":
                    votes[int(digits)] += 1
    best = votes.most_common(2)
    if not best or best[0][1] < 3 or (len(best) > 1 and best[1][1] > 1):
        return None
    return best[0][0]
