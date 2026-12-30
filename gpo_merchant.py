"""Reading of the Traveling Merchant shop: what is open and which items it has.

Nothing here moves the mouse. Every function receives a picture and answers
what is in it; the clicks live in FishingMacro.visit_merchant.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from difflib import SequenceMatcher

import cv2
import numpy as np

# The merchant comes at every hour and half hour and stays for 10 minutes.
WINDOW_SECONDS = 1800
FIRST_SECOND = 20  # Time for him to really arrive.
LAST_SECOND = 9 * 60  # Later than this he could leave during the purchase.

# Places measured from the middle of a 1080 px high screen: left, top, width, height.
SHOP_BOX = (-420, 225, 840, 660)
LIST_BOX = (-300, 375, 620, 414)
TITLE_BOX = (-416, 240, 296, 48)  # "Traveling Merchant", in yellow.
MONEY_BOX = (225, 272, 165, 32)
QUESTION_BOX = (-280, 502, 560, 36)

# Middle of each button, in the same measure.
CLOSE_SHOP = (-95, 855)
CLOSE_ALERTS = (0, 855)
ACCEPT = (-112, 558)
DECLINE = (112, 558)
LIST_MIDDLE = (0, 580)  # Where the mouse wheel scrolls the list.

HEADER_BOX = (-150, 318, 300, 36)  # "Merchant Items"
# Inside LIST_BOX: where the pictures of the two columns start.
CARD_COLUMNS = (24, 333)
CARD_PICTURE = 108  # Height of the gray part of the picture.
NAME_BOX = (120, -16, 154, 39)  # From the corner of the gray part.
CARD_MIDDLE = (140, 55)

ITEMS = (
    "Mythical Fruit Chest",
    "Legendary Fruit Chest",
    "All Seeing Shamrock",
    "SP Reset Essence",
    "Race Reroll",
    "Dark Root",
    "Golden Hook",
    "Rare Fish Bait",
)
CHEST = "Mythical Fruit Chest"  # So rare that it comes before everything else.
STOCK_BOX = (0, 84, 108, 28)  # From the corner of the gray part, like NAME_BOX.
MIN_SIMILARITY = 0.7


@dataclass
class Card:
    name: str
    x: int  # Place to click, inside LIST_BOX.
    y: int


# ---- When ----


STAY_SECONDS = 600  # The merchant stays 10 minutes on the server.


def seconds_left(epoch: float) -> float:
    """Time that is left to buy in this visit; negative when it is over."""
    return LAST_SECOND - epoch % WINDOW_SECONDS


def arriving(epoch: float, before: int) -> int | None:
    """Number of the visit that starts in a moment, or None when it is far."""
    number, second = divmod(epoch, WINDOW_SECONDS)
    if second >= WINDOW_SECONDS - before:
        return int(number) + 1
    return int(number) if second < FIRST_SECOND else None


def visit_window(epoch: float) -> int | None:
    """Number of the current visit, or None while the merchant is away."""
    number, second = divmod(epoch, WINDOW_SECONDS)
    return int(number) if FIRST_SECOND <= second <= LAST_SECOND else None


def shop_times(epoch: float) -> tuple[int, int | None]:
    """Seconds until the next shop, and until this one leaves (None if away)."""
    second = int(epoch % WINDOW_SECONDS)
    left = STAY_SECONDS - second
    return WINDOW_SECONDS - second, left if left > 0 else None


# ---- What is open ----


def is_button(image: np.ndarray, place: tuple[int, int], color: str) -> bool:
    """True when the button of that color is at that place of SHOP_BOX."""
    x, y = place[0] - SHOP_BOX[0], place[1] - SHOP_BOX[1]
    # Only the sides of the button: the letters are in the middle.
    sides = np.hstack((image[y - 11 : y + 12, x - 72 : x - 50],
                       image[y - 11 : y + 12, x + 50 : x + 72]))
    hsv = cv2.cvtColor(np.ascontiguousarray(sides), cv2.COLOR_BGR2HSV)
    hue, sat, val = hsv[:, :, 0], hsv[:, :, 1], hsv[:, :, 2]
    if color == "red":
        match = ((hue <= 4) | (hue >= 176)) & (sat >= 225) & (val >= 120) & (val <= 225)
    else:
        match = (hue >= 54) & (hue <= 66) & (sat >= 225) & (val >= 120)
    return float(match.mean()) >= 0.6


def has_title(image: np.ndarray) -> bool:
    """True when the yellow title of the shop is in a SHOP_BOX picture.

    Without it, a red carpet of the scenery could look like a red button.
    """
    left, top = TITLE_BOX[0] - SHOP_BOX[0], TITLE_BOX[1] - SHOP_BOX[1]
    title = image[top : top + TITLE_BOX[3], left : left + TITLE_BOX[2]]
    hsv = cv2.cvtColor(np.ascontiguousarray(title), cv2.COLOR_BGR2HSV)
    hue, sat, val = hsv[:, :, 0], hsv[:, :, 1], hsv[:, :, 2]
    yellow = (hue >= 27) & (hue <= 33) & (sat >= 230) & (val >= 200)
    return float(yellow.mean()) >= 0.015


def open_window(image: np.ndarray) -> str | None:
    """Which window of the Snail Phone is open in a SHOP_BOX picture."""
    if is_button(image, ACCEPT, "green") and is_button(image, DECLINE, "red"):
        return "question"
    if not has_title(image):
        return None
    if is_button(image, CLOSE_SHOP, "red"):
        return "shop"
    if is_button(image, CLOSE_ALERTS, "red"):
        return "alerts"  # The merchant is not on the server.
    return None


def money_mask(image: np.ndarray) -> np.ndarray:
    """The money written at the top of the shop, as black and white."""
    hsv = cv2.cvtColor(np.ascontiguousarray(image), cv2.COLOR_BGR2HSV)
    hue, sat, val = hsv[:, :, 0], hsv[:, :, 1], hsv[:, :, 2]
    return (hue >= 20) & (hue <= 38) & (sat >= 35) & (sat <= 175) & (val >= 190)


def money_changed(before: np.ndarray, after: np.ndarray) -> bool:
    old, new = money_mask(before), money_mask(after)
    if min(np.count_nonzero(old), np.count_nonzero(new)) < 60:
        return False  # The number is not on screen.
    return int(np.count_nonzero(old != new)) >= 0.25 * np.count_nonzero(old)


# ---- The items ----


def find_cards(image: np.ndarray) -> list[tuple[int, int]]:
    """Corner of the picture of every item that shows whole in LIST_BOX."""
    values = image.astype(np.int16)
    gray = (np.ptp(values, axis=2) <= 14) & (abs(values.mean(axis=2) - 107) <= 12)
    cards = []
    for left in CARD_COLUMNS:
        # The item covers part of the gray, but never both sides of a line.
        inside = gray[:, left : left + 104]
        lines = np.flatnonzero(np.count_nonzero(inside, axis=1) >= 5)
        for run in np.split(lines, np.where(np.diff(lines) > 6)[0] + 1):
            if run.size and CARD_PICTURE - 12 <= run[-1] - run[0] + 1 <= CARD_PICTURE + 8:
                cards.append((left, int(run[0])))
    return cards


def list_moved(
    before: np.ndarray, after: np.ndarray, places: list[tuple[int, int]]
) -> bool:
    """True when the scroll showed something else in the list."""
    now = find_cards(after)
    if len(now) != len(places) or any(
        abs(old[1] - new[1]) > 4 for old, new in zip(places, now)
    ):
        return True
    # A whole line of items may have moved to the place of another.
    x, y, width, height = NAME_BOX
    for left, top in places:
        area = (slice(max(0, top + y), top + y + height), slice(left + x, left + x + width))
        old = before[area].max(axis=2) >= 170
        new = after[area].max(axis=2) >= 170
        if np.count_nonzero(old != new) >= 0.3 * max(1, np.count_nonzero(old)):
            return True
    return False


def words(text: str) -> list[str]:
    return re.findall(r"[a-z0-9]+", text.lower())


def coverage(wanted: list[str], found: list[str]) -> float:
    """How well each wanted word appears in the found ones (0 to 1)."""
    if not wanted or not found:
        return 0.0
    total = 0.0
    for word in wanted:
        best = max(SequenceMatcher(None, word, other).ratio() for other in found)
        if len(word) >= 5 and best < 0.55:
            return 0.0  # "Mythical" and "Legendary" are never the same chest.
        total += best * len(word)
    return total / sum(map(len, wanted))


def similarity(name: str, text: str) -> float:
    """Compare a name with what was read, which may have wrong letters."""
    wanted, found = words(name), words(text)
    return min(coverage(wanted, found), coverage(found, wanted))


def match_item(text: str, names: list[str]) -> str | None:
    """The name that best fits the text, or None when none is close enough."""
    best = max(names, key=lambda name: similarity(name, text), default=None)
    if best is None or similarity(best, text) < MIN_SIMILARITY:
        return None
    return best


def in_english(header: str) -> bool:
    """The names of the items are only known in English."""
    return coverage(["merchant", "items"], words(header)) >= MIN_SIMILARITY


def question_is_about(name: str, text: str) -> bool:
    """Check the item in "Purchase <item> for <price> Peli?"."""
    return coverage(words(name), words(text)) >= MIN_SIMILARITY


def question_price(text: str) -> int | None:
    found = re.search(r"(\d[\d.,]*)\s*pe", text.lower())
    return int(re.sub(r"\D", "", found[1])) if found else None


# ---- Reading of letters ----


class Reader:
    """The text reader that comes with Windows; everything stays on the computer."""

    def __init__(self) -> None:
        self.engine = None

    def ready(self) -> bool:
        if self.engine is None:
            try:
                from winrt.windows.media.ocr import OcrEngine

                self.engine = OcrEngine.try_create_from_user_profile_languages()
            except (ImportError, OSError):
                self.engine = None
        return self.engine is not None

    def read(self, image: np.ndarray, zoom: int = 2) -> str:
        if not self.ready():
            return ""
        from winrt.windows.graphics.imaging import BitmapPixelFormat, SoftwareBitmap
        from winrt.windows.storage.streams import DataWriter

        big = cv2.resize(
            np.ascontiguousarray(image), None, fx=zoom, fy=zoom,
            interpolation=cv2.INTER_CUBIC,
        )
        # Letters too close to the edge are not read.
        big = cv2.copyMakeBorder(big, 30, 30, 30, 30, cv2.BORDER_REPLICATE)
        pixels = cv2.cvtColor(big, cv2.COLOR_BGR2BGRA)
        writer = DataWriter()
        writer.write_bytes(pixels.tobytes())
        bitmap = SoftwareBitmap.create_copy_from_buffer(
            writer.detach_buffer(), BitmapPixelFormat.BGRA8,
            pixels.shape[1], pixels.shape[0],
        )
        result = self.engine.recognize_async(bitmap).get()
        return " ".join(line.text for line in result.lines)


def part_of_card(image: np.ndarray, card: Card, box: tuple[int, int, int, int]) -> np.ndarray:
    x = card.x - CARD_MIDDLE[0] + box[0]
    y = card.y - CARD_MIDDLE[1] + box[1]
    return image[max(0, y) : y + box[3], x : x + box[2]]


def sold_out(image: np.ndarray, card: Card, reader: Reader) -> bool:
    """True only when "Stock: 0/..." is clear."""
    crop = part_of_card(image, card, STOCK_BOX)
    reads = [reader.read(crop, zoom).lower() for zoom in (2, 3, 4)]
    return sum(bool(re.search(r"stock\W*[0o]\s?[/1l|]", text)) for text in reads) >= 2


def read_cards(image: np.ndarray, names: list[str], reader: Reader) -> list[Card]:
    """The wanted items among the ones that show in LIST_BOX."""
    cards = []
    for left, top in find_cards(image):
        x, y, width, height = NAME_BOX
        crop = image[max(0, top + y) : top + y + height, left + x : left + x + width]
        for zoom in (2, 3):  # A second look when the first was not clear.
            name = match_item(reader.read(crop, zoom), names)
            if name is not None:
                cards.append(Card(name, left + CARD_MIDDLE[0], top + CARD_MIDDLE[1]))
                break
    return cards
