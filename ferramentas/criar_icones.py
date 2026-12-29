"""Desenha o icone do programa e os icones do menu na pasta assets.

So precisa rodar de novo se quiser mudar os desenhos:
    py ferramentas/criar_icones.py
"""

from math import cos, pi, sin
from pathlib import Path

from PIL import Image, ImageDraw

ASSETS = Path(__file__).resolve().parent.parent / "assets"
NAVY, CYAN, WHITE = "#0d1b2a", "#5cdcfa", "#ffffff"
SIZE = 1024


def canvas() -> tuple[Image.Image, ImageDraw.ImageDraw]:
    image = Image.new("RGBA", (SIZE, SIZE), (0, 0, 0, 0))
    return image, ImageDraw.Draw(image)


def fish(draw: ImageDraw.ImageDraw, color: str, eye: str, x: int, y: int, s: float) -> None:
    """Fish facing right, centered on (x, y); s = 1 is about 600 px wide."""
    top = [(x + s * (300 - 470 * t), y - s * 165 * sin(pi * t) ** 0.8) for t in
           [n / 40 for n in range(41)]]
    bottom = [(px, 2 * y - py) for px, py in reversed(top)]
    draw.polygon(top + bottom, fill=color)
    draw.polygon(
        [(x - s * 120, y), (x - s * 310, y - s * 160), (x - s * 250, y),
         (x - s * 310, y + s * 160)], fill=color)
    r = s * 26
    draw.ellipse((x + s * 165 - r, y - s * 45 - r, x + s * 165 + r, y - s * 45 + r), fill=eye)


def app_icon() -> Image.Image:
    image, draw = canvas()
    draw.rounded_rectangle((32, 32, 992, 992), 210, fill=NAVY)
    # The minigame tube with its black bar and the white fish line.
    draw.rounded_rectangle((150, 170, 290, 854), 50, fill="#2b3f52")
    draw.rounded_rectangle((180, 200, 260, 824), 26, fill=CYAN)
    draw.rectangle((180, 400, 260, 624), fill="#1a2733")
    draw.rounded_rectangle((120, 494, 330, 530), 16, fill=WHITE)
    fish(draw, CYAN, NAVY, 635, 512, 0.93)
    return image


def menu_icons() -> dict[str, Image.Image]:
    icons = {}
    image, draw = canvas()
    draw.polygon([(512, 130), (930, 500), (94, 500)], fill=WHITE)
    draw.rounded_rectangle((210, 440, 814, 880), 40, fill=WHITE)
    draw.rectangle((430, 620, 594, 890), fill=(0, 0, 0, 0))
    icons["inicio"] = image

    image, draw = canvas()
    fish(draw, WHITE, "#00000000", 520, 512, 1.4)
    icons["pesca"] = image

    image, draw = canvas()  # hook
    draw.ellipse((560, 90, 720, 250), outline=WHITE, width=56)
    draw.line((640, 230, 640, 650), fill=WHITE, width=80)
    draw.arc((280, 480, 680, 920), 0, 180, fill=WHITE, width=80)
    draw.polygon([(230, 720), (320, 520), (420, 720)], fill=WHITE)
    icons["iscas"] = image

    image, draw = canvas()  # fruit
    draw.ellipse((150, 320, 590, 900), fill=WHITE)
    draw.ellipse((434, 320, 874, 900), fill=WHITE)
    draw.line((512, 380, 560, 150), fill=WHITE, width=64)
    draw.ellipse((570, 130, 800, 260), fill=WHITE)
    icons["frutas"] = image

    image, draw = canvas()  # coin
    draw.ellipse((110, 110, 914, 914), fill=WHITE)
    draw.ellipse((200, 200, 824, 824), outline=(0, 0, 0, 0), width=44)
    draw.rounded_rectangle((464, 330, 560, 694), 40, fill=(0, 0, 0, 0))
    icons["vender"] = image

    image, draw = canvas()  # shopping bag
    draw.arc((342, 90, 682, 520), 180, 360, fill=WHITE, width=72)
    draw.rounded_rectangle((170, 330, 854, 910), 80, fill=WHITE)
    draw.arc((362, 330, 662, 640), 0, 180, fill=(0, 0, 0, 0), width=60)
    icons["mercante"] = image

    image, draw = canvas()  # gear
    for n in range(8):
        a = n * pi / 4
        draw.line((512, 512, 512 + 410 * cos(a), 512 + 410 * sin(a)), fill=WHITE, width=170)
    draw.ellipse((212, 212, 812, 812), fill=WHITE)
    draw.ellipse((382, 382, 642, 642), fill=(0, 0, 0, 0))
    icons["ajustes"] = image
    return icons


def main() -> None:
    ASSETS.mkdir(exist_ok=True)
    icon = app_icon()
    icon.resize((256, 256), Image.LANCZOS).save(ASSETS / "icone.png")
    icon.save(ASSETS / "icone.ico", sizes=[(n, n) for n in (16, 24, 32, 48, 64, 128, 256)])
    for name, image in menu_icons().items():
        image.resize((64, 64), Image.LANCZOS).save(ASSETS / f"{name}.png")


if __name__ == "__main__":
    main()
