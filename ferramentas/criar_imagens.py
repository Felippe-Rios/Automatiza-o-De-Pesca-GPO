"""Fotografa as telas do programa para o README, com dados de exemplo.

Uso: python ferramentas/criar_imagens.py

Nao mexe no mouse, no teclado nem na sua configuracao.
"""

from __future__ import annotations

import ctypes
import json
import sys
import tempfile
import time
from pathlib import Path

import customtkinter as ctk
from PIL import Image

PROJECT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(PROJECT))

import gpo_app
import gpo_fishing_macro as engine

OUTPUT = PROJECT / "imagens"


class NoHotkeys:
    def __init__(self, *_args) -> None:
        pass

    def start(self) -> None:
        pass

    def stop(self) -> None:
        pass


class NoMouse:
    position = (0, 0)

    def press(self, _button) -> None:
        pass

    def release(self, _button) -> None:
        pass


def wait(root: ctk.CTk, seconds: float) -> None:
    end = time.monotonic() + seconds
    while time.monotonic() < end:
        root.update()
        time.sleep(0.01)


def photo(root: ctk.CTk, name: str) -> None:
    """Ask Windows to draw the window, so it can stay behind the others."""
    wait(root, 0.5)
    user, gdi = ctypes.windll.user32, ctypes.windll.gdi32
    for function in (user.GetDC, gdi.CreateCompatibleDC, gdi.CreateCompatibleBitmap,
                     gdi.SelectObject):
        function.restype = ctypes.c_void_p
    handle = ctypes.c_void_p(user.GetParent(root.winfo_id()))
    width, height = root.winfo_width(), root.winfo_height()
    screen = ctypes.c_void_p(user.GetDC(handle))
    memory = ctypes.c_void_p(gdi.CreateCompatibleDC(screen))
    bitmap = ctypes.c_void_p(gdi.CreateCompatibleBitmap(screen, width, height))
    old = ctypes.c_void_p(gdi.SelectObject(memory, bitmap))
    user.PrintWindow(handle, memory, 3)  # only the inside of the window
    gdi.SelectObject(memory, old)
    header = (ctypes.c_int32 * 10)(40, width, -height, 1 | (32 << 16))
    data = ctypes.create_string_buffer(width * height * 4)
    gdi.GetDIBits(memory, bitmap, 0, height, data, header, 0)
    gdi.DeleteObject(bitmap)
    gdi.DeleteDC(memory)
    user.ReleaseDC(handle, screen)
    image = Image.frombuffer("RGB", (width, height), data, "raw", "BGRX", 0, 1)
    image.save(OUTPUT / f"{name}.png", optimize=True)


def main() -> None:
    ctypes.windll.shcore.SetProcessDpiAwareness(2)
    OUTPUT.mkdir(exist_ok=True)
    config = json.loads((PROJECT / engine.CONFIG_NAME).read_text(encoding="utf-8"))
    names = (*engine.BAIT_POINTS, engine.FRUIT_POINT, *engine.SELL_POINTS)
    config.update(
        setup_done=True, area_calibrated=True, bait_enabled=True, fruit_enabled=True,
        best_bait_enabled=True, fruits_total=15, merchant_enabled=True,
        merchant_items={"Mythical Fruit Chest": 0, "SP Reset Essence": 2},
        sell_enabled=True, bait_points={name: [0.5, 0.5] for name in names},
    )
    with tempfile.TemporaryDirectory() as folder:
        engine.CONFIG_PATH = Path(folder) / engine.CONFIG_NAME
        engine.CONFIG_PATH.write_text(json.dumps(config), encoding="utf-8")
        gpo_app.keyboard.GlobalHotKeys = NoHotkeys
        engine.FishingMacro.tick = lambda _self, _screen: time.sleep(0.05)
        output = sys.stdout, sys.stderr
        ctk.set_appearance_mode("dark")
        root = ctk.CTk()
        app = gpo_app.App(root)
        app.macro.mouse_controller = NoMouse()
        root.lower()
        wait(root, 0.5)
        for name in gpo_app.PAGES:
            if name not in ("inicio", "loja"):
                app.show(name)
                photo(root, name)

        # Home as it looks while fishing, with example numbers.
        app.show("inicio")
        app.macro.minigames, app.macro.fruits_dropped = 42, 2
        app.running_total = 37 * 60
        app.macro.enabled.set()
        for text in ("Fruta guardada. Voltando a pescar.",
                     "Venda encerrada (4 tipos de peixe). Voltando a pescar."):
            app.add_message(text)
        photo(root, "inicio")
        app.macro.shops_visited, app.macro.items_bought = 3, 3
        app.macro.bought_names = {"Mythical Fruit Chest": 1, "SP Reset Essence": 2}
        for text in ("Visitando o mercante...", "Comprei SP Reset Essence por 2.532 Peli.",
                     "Itens que reconheci na loja: Dark Root, SP Reset Essence."):
            app.add_message(text, "mercante")
        app.show("loja")
        wait(root, 0.3)
        # A fixed hour, so the clocks show the merchant on the server.
        real, gpo_app.time.time = time.time, lambda: 1_800_000_000 + 135
        photo(root, "loja")
        gpo_app.time.time = real
        app.macro.enabled.clear()

        app.open_guide()
        root.attributes("-topmost", False)
        root.lower()
        photo(root, "guia")
        app.close_guide()
        app.close()
        sys.stdout, sys.stderr = output
    print("Imagens salvas em", OUTPUT)


if __name__ == "__main__":
    main()
