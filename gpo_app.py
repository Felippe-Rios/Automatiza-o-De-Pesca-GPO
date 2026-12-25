"""Janela do GPO Fishing Macro."""

from __future__ import annotations

import os
import queue
import sys
import threading
import time
import tkinter as tk
from pathlib import Path
from typing import Callable

import customtkinter as ctk
from PIL import Image
from pynput import keyboard

import gpo_fishing_macro as engine

VERSION = "1.6"
ASSETS = Path(getattr(sys, "_MEIPASS", Path(__file__).resolve().parent)) / "assets"
START_DELAY = 3

# Cores do tema.
BACK, SIDE, CARD, LINE = "#0d1b2a", "#0a1521", "#14273a", "#27425a"
TEXT, MUTED, SELECTED = "#e6f1f8", "#a3bccd", "#17384c"
CYAN, CYAN_DARK, ON_CYAN = "#5cdcfa", "#3cbcdb", "#06212c"
GREEN, AMBER = "#7be0a4", "#ffc96b"

PAGES = {
    "inicio": "Início",
    "pesca": "Pesca",
    "iscas": "Iscas",
    "frutas": "Frutas",
    "vender": "Vender",
    "ajustes": "Ajustes",
}
POINT_LABELS = {
    "sim": "Botão Sim",
    "quantidade": "Campo da quantidade (centro)",
    "comprar": "Botão Comprar",
    "cancelar": "Botão Cancelar",
    engine.FRUIT_POINT: "Botão Armazenar Frutas",
    engine.MONEY_POINT: "Dinheiro (em cima do número)",
    "claro": "Botão Claro",
    "vender_tudo": "Vender Tudo (primeiro peixe)",
    "aceitar": "Botão Aceitar (confirmação)",
    "fechar": "X vermelho",
    "continuar": "Botão ...",
}


class QueueWriter:
    def __init__(self, events: queue.Queue) -> None:
        self.events = events

    def write(self, text: str) -> None:
        # Frame-by-frame status lines start with "[" and stay out of the window.
        if text.strip() and not text.startswith(("[READY", "[WAIT", "[REEL", "[START")):
            self.events.put(("log", text.strip()))

    def flush(self) -> None:
        pass


class App:
    def __init__(self, root: ctk.CTk) -> None:
        self.root = root
        self.events: queue.Queue = queue.Queue()
        sys.stdout = sys.stderr = QueueWriter(self.events)
        self.config = engine.load_config()
        self.macro = engine.FishingMacro(self.config)
        self.marking: str | None = None
        self.countdown: str | None = None
        self.running_since: float | None = None
        self.running_total = 0.0
        self.page = "inicio"
        self.last_message = ""
        self.point_status: dict[str, ctk.CTkLabel] = {}
        self.point_buttons: dict[str, ctk.CTkButton] = {}

        root.title(f"GPO Fishing Macro {VERSION}")
        root.geometry("760x560")
        root.resizable(False, False)
        root.configure(fg_color=BACK)
        if (ASSETS / "icone.ico").exists():
            root.iconbitmap(str(ASSETS / "icone.ico"))
        self.font = ctk.CTkFont("Segoe UI", 13)
        self.small = ctk.CTkFont("Segoe UI", 12)
        self.strong = ctk.CTkFont("Segoe UI Semibold", 14)
        self.title = ctk.CTkFont("Segoe UI Semibold", 20)

        self.build_sidebar()
        self.message = ctk.CTkLabel(
            root, text="", font=self.small, text_color=MUTED, anchor="w",
            justify="left", wraplength=560, height=40,
        )
        self.message.pack(side="bottom", fill="x", padx=20, pady=(0, 8))
        self.area = ctk.CTkFrame(root, fg_color=BACK, corner_radius=0)
        self.area.pack(side="top", fill="both", expand=True, padx=20, pady=(16, 4))
        self.pages = {
            name: ctk.CTkFrame(self.area, fg_color=BACK, corner_radius=0) for name in PAGES
        }
        self.build_fishing()
        self.build_bait()
        self.build_fruit()
        self.build_sell()
        self.build_settings()
        self.build_home()
        for variable in (self.enabled, self.store_fruits, self.sell):
            variable.trace_add("write", lambda *_: self.refresh_ready())
        self.refresh_points()
        self.show("inicio")

        self.hotkeys = keyboard.GlobalHotKeys(
            {
                self.config["toggle_key"]: lambda: self.events.put(("toggle", None)),
                self.config["calibrate_key"]: lambda: self.events.put(("calibrate", None)),
                "<f9>": lambda: self.events.put(("point", None)),
            }
        )
        self.hotkeys.start()
        self.worker = threading.Thread(target=self.macro.run, daemon=True)
        self.worker.start()
        root.protocol("WM_DELETE_WINDOW", self.close)
        root.after(50, self.poll)

    # ---- Peças usadas em todas as telas ----

    def icon(self, name: str, size: int = 18) -> ctk.CTkImage | None:
        path = ASSETS / f"{name}.png"
        return ctk.CTkImage(Image.open(path), size=(size, size)) if path.exists() else None

    def card(self, page: ctk.CTkFrame, title: str = "") -> ctk.CTkFrame:
        frame = ctk.CTkFrame(page, fg_color=CARD, corner_radius=12)
        frame.pack(fill="x", pady=(0, 10))
        inside = ctk.CTkFrame(frame, fg_color="transparent")
        inside.pack(fill="both", expand=True, pady=8)
        if title:
            ctk.CTkLabel(inside, text=title, font=self.strong, text_color=TEXT).pack(
                anchor="w", padx=16, pady=(2, 2)
            )
        return inside

    def row(self, card: ctk.CTkFrame, text: str, hint: str = "") -> ctk.CTkFrame:
        """A line with the text on the left; the caller packs the control."""
        frame = ctk.CTkFrame(card, fg_color="transparent")
        frame.pack(fill="x", padx=16, pady=5)
        words = ctk.CTkFrame(frame, fg_color="transparent")
        words.pack(side="left")
        ctk.CTkLabel(words, text=text, font=self.font, text_color=TEXT, height=22).pack(anchor="w")
        if hint:
            ctk.CTkLabel(
                words, text=hint, font=self.small, text_color=MUTED, height=18, justify="left"
            ).pack(anchor="w")
        return frame

    def button(
        self, parent: ctk.CTkFrame, text: str, command: Callable[[], None],
        main: bool = False, width: int = 90,
    ) -> ctk.CTkButton:
        return ctk.CTkButton(
            parent, text=text, command=command, width=width,
            height=38 if main else 28, corner_radius=8,
            font=self.strong if main else self.small,
            fg_color=CYAN if main else "transparent",
            hover_color=CYAN_DARK if main else SELECTED,
            text_color=ON_CYAN if main else TEXT,
            border_width=0 if main else 1, border_color="#3a5b75",
        )

    def check(self, card: ctk.CTkFrame, text: str, key: str, hint: str = "") -> tk.BooleanVar:
        variable = tk.BooleanVar(value=bool(self.config[key]))
        ctk.CTkSwitch(
            self.row(card, text, hint), text="", variable=variable, width=36,
            progress_color=CYAN, fg_color="#3a5b75", button_color="#ffffff",
            button_hover_color="#ffffff",
        ).pack(side="right")
        return variable

    def number(self, card: ctk.CTkFrame, text: str, key: str, hint: str = "") -> tk.StringVar:
        variable = tk.StringVar(value=str(self.config[key]))
        ctk.CTkEntry(
            self.row(card, text, hint), textvariable=variable, width=70, height=28,
            justify="center", font=self.font, fg_color=BACK, border_color="#3a5b75",
            border_width=1, text_color=TEXT,
        ).pack(side="right")
        return variable

    def points(self, page: ctk.CTkFrame, names: tuple[str, ...], hint: str) -> None:
        card = self.card(page, "Calibração")
        ctk.CTkLabel(
            card, text=hint, font=self.small, text_color=MUTED, justify="left"
        ).pack(anchor="w", padx=16, pady=(0, 4))
        for name in names:
            frame = ctk.CTkFrame(card, fg_color="transparent")
            frame.pack(fill="x", padx=16, pady=2)
            ctk.CTkLabel(
                frame, text=POINT_LABELS[name], font=self.font, text_color=TEXT, height=26
            ).pack(side="left")
            self.point_buttons[name] = self.button(
                frame, "Marcar", lambda n=name: self.mark(n), width=80
            )
            self.point_buttons[name].pack(side="right")
            self.point_status[name] = ctk.CTkLabel(frame, text="", font=self.small, width=80)
            self.point_status[name].pack(side="right", padx=8)

    # ---- Telas ----

    def build_sidebar(self) -> None:
        side = ctk.CTkFrame(self.root, fg_color=SIDE, corner_radius=0, width=160)
        side.pack(side="left", fill="y")
        side.pack_propagate(False)
        ctk.CTkLabel(
            side, text="  GPO Fishing", image=self.icon("icone", 30), compound="left",
            font=self.strong, text_color=TEXT,
        ).pack(anchor="w", padx=14, pady=(18, 16))
        self.menu: dict[str, ctk.CTkButton] = {}
        for name, text in PAGES.items():
            self.menu[name] = ctk.CTkButton(
                side, text=f"  {text}", image=self.icon(name), anchor="w", height=36,
                corner_radius=8, font=self.font, fg_color="transparent",
                hover_color=SELECTED, text_color=MUTED,
                command=lambda n=name: self.show(n),
            )
            self.menu[name].pack(fill="x", padx=10, pady=2)
        ctk.CTkLabel(
            side, text=f"Versão {VERSION}", font=self.small, text_color=MUTED
        ).pack(side="bottom", pady=12)

    def build_home(self) -> None:
        page = self.pages["inicio"]
        top = self.card(page)
        words = ctk.CTkFrame(top, fg_color="transparent")
        words.pack(side="left", padx=16, pady=14)
        self.status = ctk.CTkLabel(words, text="Pausado", font=self.title, text_color=TEXT)
        self.status.pack(anchor="w")
        self.status_hint = ctk.CTkLabel(
            words, text="", font=self.small, text_color=MUTED, height=18
        )
        self.status_hint.pack(anchor="w")
        self.start = self.button(top, "Iniciar (F6)", self.press_start, main=True, width=140)
        self.start.pack(side="right", padx=16)

        counters = ctk.CTkFrame(page, fg_color="transparent")
        counters.pack(fill="x", pady=(0, 10))
        self.counters: dict[str, ctk.CTkLabel] = {}
        for column, (name, text) in enumerate(
            (("minigames", "Minigames"), ("fruits", "Frutas guardadas"), ("time", "Tempo ligado"))
        ):
            counters.grid_columnconfigure(column, weight=1, uniform="counter")
            box = ctk.CTkFrame(counters, fg_color=CARD, corner_radius=12)
            box.grid(row=0, column=column, sticky="we", padx=(0 if column == 0 else 5, 0 if column == 2 else 5))
            ctk.CTkLabel(box, text=text, font=self.small, text_color=MUTED, height=18).pack(
                anchor="w", padx=16, pady=(10, 0)
            )
            self.counters[name] = ctk.CTkLabel(box, text="0", font=self.title, text_color=TEXT)
            self.counters[name].pack(anchor="w", padx=16, pady=(0, 8))

        ready = self.card(page)
        self.ready: dict[str, ctk.CTkButton] = {}
        for name, text in (
            ("iscas", "Comprar iscas"), ("frutas", "Guardar frutas"), ("vender", "Vender peixes")
        ):
            self.ready[name] = ctk.CTkButton(
                self.row(ready, text), text="", font=self.small, height=26, width=150,
                anchor="e", fg_color="transparent", hover_color=SELECTED,
                command=lambda n=name: self.show(n),
            )
            self.ready[name].pack(side="right")

        history = self.card(page, "Histórico")
        history.master.pack_configure(fill="both", expand=True, pady=(0, 0))
        self.log = ctk.CTkTextbox(
            history, height=80, font=self.small, fg_color=CARD, text_color=MUTED,
            wrap="word", state="disabled",
        )
        self.log.pack(fill="both", expand=True, padx=10)

    def build_fishing(self) -> None:
        page = self.pages["pesca"]
        card = self.card(page, "Área do minigame")
        self.button(
            self.row(
                card, "Mostrar ao macro onde fica o minigame",
                "Com o minigame na tela, aperte F8, ajuste a caixa azul e dê Enter.",
            ),
            "Calibrar (F8)", self.calibrate, width=110,
        ).pack(side="right")
        card = self.card(page, "Controle da barra preta")
        self.reference = tk.StringVar(value=self.config["bar_reference"])
        self.reference_button = ctk.CTkSegmentedButton(
            self.row(card, "Seguir a barra pelo", "Use centro, a não ser que a barra fique sempre no fundo."),
            values=["centro", "topo"], variable=self.reference, font=self.small, height=28,
            fg_color=BACK, selected_color="#1f6a83", selected_hover_color="#1f6a83",
            unselected_color=BACK, unselected_hover_color=SELECTED, text_color=TEXT,
        )
        self.reference_button.pack(side="right")
        self.lead = self.number(
            card, "Antecipação (segundos)", "control_prediction_seconds",
            "De 0 a 0,3. Aumente se a barra passar do ponto.",
        )

    def build_bait(self) -> None:
        page = self.pages["iscas"]
        card = self.card(page)
        self.enabled = self.check(card, "Comprar iscas automaticamente", "bait_enabled")
        self.on_start = self.check(card, "Comprar também ao iniciar", "bait_on_start")
        self.amount = self.number(card, "Quantidade por compra", "bait_amount")
        self.every = self.number(card, "Comprar a cada (lançamentos)", "bait_every_casts")
        self.points(
            page, engine.BAIT_POINTS,
            "Abra a compra no jogo (tecla E), clique em Marcar, passe o mouse\n"
            "sobre o lugar certo e aperte F9.",
        )

    def build_fruit(self) -> None:
        page = self.pages["frutas"]
        self.store_fruits = self.check(
            self.card(page), "Guardar frutas automaticamente", "fruit_enabled",
            "Deixe só a vara na hotbar, no espaço 1. A fruta cai no espaço 2.",
        )
        self.points(
            page, (engine.FRUIT_POINT,),
            "Segure uma fruta para o botão aparecer, clique em Marcar, passe\n"
            "o mouse sobre ele no jogo e aperte F9.",
        )

    def build_sell(self) -> None:
        page = self.pages["vender"]
        card = self.card(page)
        self.sell = self.check(
            card, "Vender peixes automaticamente", "sell_enabled",
            "Vende todos, inclusive os raros. Para com 1 milhão de dinheiro.",
        )
        self.sell_start = self.check(card, "Vender também ao iniciar", "sell_on_start")
        self.sell_every = self.number(card, "Vender a cada (lançamentos)", "sell_every_casts")
        self.points(
            page, engine.SELL_POINTS,
            "Fique perto do Comprador de Peixes (tecla T). Abra cada tela no jogo,\n"
            "clique em Marcar, passe o mouse sobre o lugar e aperte F9.",
        )

    def build_settings(self) -> None:
        page = self.pages["ajustes"]
        card = self.card(page, "Diagnóstico")
        self.diagnostics = self.check(
            card, "Salvar imagens do minigame", "save_diagnostics",
            "Guarda as 20 últimas, só no seu computador. Ajuda a achar erros.",
        )
        self.button(
            self.row(card, "Imagens e registros"), "Abrir pasta", self.open_folder, width=110
        ).pack(side="right")
        card = self.card(page, "Atalhos")
        for text, key in (
            ("Iniciar ou pausar", "F6"), ("Calibrar o minigame", "F8"), ("Marcar um ponto", "F9")
        ):
            ctk.CTkLabel(
                self.row(card, text), text=key, font=self.small, text_color=CYAN
            ).pack(side="right")

    def show(self, name: str) -> None:
        for page in self.pages.values():
            page.pack_forget()
        self.pages[name].pack(fill="both", expand=True)
        self.page = name
        self.refresh_message()
        for key, button in self.menu.items():
            chosen = key == name
            button.configure(
                fg_color=SELECTED if chosen else "transparent",
                text_color=CYAN if chosen else MUTED,
            )

    # ---- Ações ----

    def apply(self) -> bool:
        """Copy the window fields into the settings and save them."""
        try:
            amount, every = int(self.amount.get()), int(self.every.get())
            sell_every = int(self.sell_every.get())
            lead = float(self.lead.get().replace(",", "."))
            if min(amount, every, sell_every) < 1 or not 0 <= lead <= 0.3:
                raise ValueError
        except ValueError:
            print("Confira os números: quantidade e intervalos inteiros, antecipação de 0 a 0,3.")
            return False
        self.config.update(
            bait_amount=amount,
            bait_every_casts=every,
            control_prediction_seconds=lead,
            bar_reference=self.reference.get(),
            save_diagnostics=self.diagnostics.get(),
            bait_enabled=self.enabled.get(),
            bait_on_start=self.on_start.get(),
            fruit_enabled=self.store_fruits.get(),
            sell_enabled=self.sell.get(),
            sell_on_start=self.sell_start.get(),
            sell_every_casts=sell_every,
        )
        engine.save_config(self.config)
        return True

    def features(self) -> dict[str, tuple[bool, list[str]]]:
        """For each optional feature: is it on, and which points are missing."""
        done = self.config["bait_points"]
        return {
            name: (variable.get(), [point for point in needed if point not in done])
            for name, variable, needed in (
                ("iscas", self.enabled, engine.BAIT_POINTS),
                ("frutas", self.store_fruits, (engine.FRUIT_POINT,)),
                ("vender", self.sell, engine.SELL_POINTS),
            )
        }

    def refresh_ready(self) -> None:
        for name, (on, missing) in self.features().items():
            if not on:
                text, color = "Desligado", MUTED
            elif missing:
                text = f"Falta marcar {len(missing)} ponto{'s' if len(missing) > 1 else ''}"
                color = AMBER
            else:
                text, color = "Pronto", GREEN
            self.ready[name].configure(text=text, text_color=color)

    def refresh_points(self) -> None:
        for name, label in self.point_status.items():
            done = name in self.config["bait_points"]
            label.configure(text="marcado" if done else "falta", text_color=GREEN if done else AMBER)
            self.point_buttons[name].configure(text="Refazer" if done else "Marcar")
        self.refresh_ready()

    def press_start(self) -> None:
        """The cast goes where the mouse is, so give time to leave the button."""
        if self.macro.enabled.is_set():
            self.toggle()
        elif self.countdown is not None:
            self.cancel_countdown()
        elif self.can_start():
            self.count(START_DELAY)

    def count(self, seconds: int) -> None:
        if seconds == 0:
            self.countdown = None
            self.toggle()
            return
        self.start.configure(text=f"Cancelar ({seconds})")
        self.countdown = self.root.after(1000, self.count, seconds - 1)

    def cancel_countdown(self) -> None:
        if self.countdown is not None:
            self.root.after_cancel(self.countdown)
            self.countdown = None

    def can_start(self) -> bool:
        """Check the calibration and the numbers; explain what is missing."""
        for name, (on, missing) in self.features().items():
            if on and missing:
                labels = ", ".join(POINT_LABELS[point] for point in missing)
                print(f"Antes de iniciar, marque na tela {PAGES[name]}: {labels}.")
                self.show(name)
                return False
        return self.apply()

    def toggle(self) -> None:
        self.cancel_countdown()
        if self.macro.enabled.is_set() or self.can_start():
            self.macro.toggle()

    def mark(self, name: str) -> None:
        self.marking = name
        print(f"Passe o mouse sobre '{POINT_LABELS[name]}' no jogo e aperte F9.")

    def save_point(self) -> None:
        if self.marking is None:
            return
        x, y = self.macro.mouse_controller.position
        width, height = self.root.winfo_screenwidth(), self.root.winfo_screenheight()
        points = dict(self.config["bait_points"])
        points[self.marking] = [x / width, y / height]
        self.config["bait_points"] = points
        engine.save_config(self.config)
        print(f"'{POINT_LABELS[self.marking]}' marcado.")
        self.marking = None
        self.refresh_points()

    def calibrate(self) -> None:
        if self.macro.calibrating.is_set():
            return
        self.cancel_countdown()
        self.macro.enabled.clear()
        self.macro.release_mouse()
        self.macro.calibrating.set()
        try:
            updated = engine.calibrate_area(self.config, self.root)
            if updated is not None:
                self.config = self.macro.config = updated
                print("Área do minigame salva.")
        finally:
            self.macro.calibrating.clear()

    def open_folder(self) -> None:
        folder = engine.ROOT / "diagnostico"
        folder.mkdir(exist_ok=True)
        os.startfile(folder)

    # ---- Atualização da tela ----

    def refresh_message(self) -> None:
        """The footer repeats the last message, except next to the history."""
        self.message.configure(text="" if self.page == "inicio" else self.last_message)

    def add_message(self, text: str) -> None:
        self.last_message = text
        self.refresh_message()
        self.log.configure(state="normal")
        self.log.insert("end", f"{time.strftime('%H:%M')}  {text}\n")
        self.log.delete("1.0", "end-200l")
        self.log.see("end")
        self.log.configure(state="disabled")

    def refresh_status(self) -> None:
        running = self.macro.enabled.is_set()
        now = time.monotonic()
        if running and self.running_since is None:
            self.running_since = now
        elif not running and self.running_since is not None:
            self.running_total += now - self.running_since
            self.running_since = None
        elapsed = self.running_total + (now - self.running_since if running else 0)
        minutes = int(elapsed // 60)
        self.set_text(self.counters["minigames"], str(self.macro.minigames))
        self.set_text(self.counters["fruits"], str(self.macro.fruits_stored))
        self.set_text(self.counters["time"], f"{minutes // 60}h {minutes % 60:02d}min")
        if self.countdown is not None:
            self.set_text(self.status, "Preparando")
            self.set_text(self.status_hint, "Coloque o mouse sobre a água do jogo.")
            return
        self.set_text(self.status, "Pescando" if running else "Pausado")
        self.set_text(
            self.status_hint,
            "Aperte F6 para pausar." if running else "Coloque o mouse sobre a água e aperte F6.",
        )
        self.set_text(self.start, "Pausar (F6)" if running else "Iniciar (F6)")
        color = GREEN if running else TEXT
        if self.status.cget("text_color") != color:
            self.status.configure(text_color=color)

    @staticmethod
    def set_text(widget: ctk.CTkBaseClass, text: str) -> None:
        """Only redraw when the text really changed (this runs 20x a second)."""
        if widget.cget("text") != text:
            widget.configure(text=text)

    def poll(self) -> None:
        while not self.events.empty():
            kind, text = self.events.get()
            if kind == "log":
                self.add_message(text)
            elif kind == "toggle":
                self.toggle()
            elif kind == "calibrate":
                self.calibrate()
            elif kind == "point":
                self.save_point()
        self.refresh_status()
        self.root.after(50, self.poll)

    def close(self) -> None:
        self.cancel_countdown()
        self.apply()
        self.macro.closing.set()
        self.macro.enabled.clear()
        self.worker.join(timeout=2)
        self.macro.release_mouse()
        self.hotkeys.stop()
        self.root.destroy()


def main() -> None:
    if sys.platform == "win32":
        import ctypes

        # Same pixel coordinates for the window, the capture and the mouse.
        ctypes.windll.shcore.SetProcessDpiAwareness(2)
        ctypes.windll.winmm.timeBeginPeriod(1)
        # Own icon on the taskbar instead of the Python one.
        ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID("gpo.fishing.macro")
    ctk.set_appearance_mode("dark")
    root = ctk.CTk()
    App(root)
    root.mainloop()


if __name__ == "__main__":
    main()
