"""Janela do GPO Fishing Macro."""

from __future__ import annotations

import os
import queue
import subprocess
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
import gpo_merchant as merchant
import gpo_sale as sale

VERSION = "2.0.1"
ASSETS = Path(getattr(sys, "_MEIPASS", Path(__file__).resolve().parent)) / "assets"
START_DELAY = 3
WINDOW_SIZE, GUIDE_SIZE = "760x670", "430x530"

# Cores do tema.
BACK, SIDE, CARD, LINE = "#0d1b2a", "#0a1521", "#14273a", "#27425a"
TEXT, MUTED, SELECTED = "#e6f1f8", "#a3bccd", "#17384c"
CYAN, CYAN_DARK, ON_CYAN = "#5cdcfa", "#3cbcdb", "#06212c"
GREEN, AMBER = "#7be0a4", "#ffc96b"

PAGES = {
    "inicio": "Início",
    "pesca": "Minigame",
    "iscas": "Iscas",
    "frutas": "Frutas",
    "vender": "Vender",
    "ajustes": "Ajustes",
    "loja": "Painel",
    "mercante": "Opções",
}
# The two sides of the window, chosen in the bar at the top.
SECTIONS = {
    "pesca": ("Pesca", ("inicio", "pesca", "iscas", "frutas", "vender", "ajustes")),
    "mercante": ("Mercante", ("loja", "mercante")),
}
PAGE_ICONS = {"loja": "mercante", "mercante": "ajustes"}  # The others use their name.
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
# How to make each place show up in the game, for the first use guide.
POINT_HELP = {
    "sim": "Fique ao lado da isca e aperte E no jogo. O botão Sim aparece embaixo.",
    "quantidade": "Clique em Sim no jogo. O campo para digitar a quantidade "
    "aparece no meio, embaixo.",
    "comprar": "Na mesma janela, o botão Comprar fica à esquerda.",
    "cancelar": "Na mesma janela, o botão Cancelar fica à direita. Depois de "
    "marcar, clique nele para fechar a compra.",
    engine.FRUIT_POINT: "Segure uma fruta no jogo. O botão verde aparece embaixo. "
    "Se não tiver uma fruta agora, pule este passo e marque depois.",
    engine.MONEY_POINT: "Fica no canto inferior esquerdo do jogo. Aponte para o "
    "meio do número.",
    "claro": "Fique perto do Comprador de Peixes e aperte T. O botão Claro "
    "aparece embaixo.",
    "vender_tudo": "Clique em Claro no jogo. Na lista, aponte para o Vender Tudo "
    "do primeiro peixe. Tenha pelo menos 2 tipos de peixe.",
    "aceitar": "Clique no Vender Tudo do primeiro peixe. Aponte para o Aceitar "
    "verde. Depois de marcar, clique em Rejeitar para não vender.",
    "fechar": "É o X vermelho no canto da lista de peixes.",
    "continuar": "Clique no X vermelho. O botão com três pontos aparece embaixo, "
    "no meio. Depois de marcar, clique nele para sair.",
}


RARITY_LABELS = {
    "comum": ("Comum", "#ffffff"),
    "rara": ("Rara", "#4fe3ff"),
    "roxa": ("Roxa", "#a79bff"),
    "lendaria": ("Lendária", "#ffc96b"),
}
OTHER_MACRO = "ZenithMacro.exe"


def is_running(program: str) -> bool:
    """Look for a program in the Windows task list."""
    try:
        found = subprocess.run(
            ["tasklist", "/FI", f"IMAGENAME eq {program}", "/FO", "CSV", "/NH"],
            capture_output=True, timeout=5, creationflags=subprocess.CREATE_NO_WINDOW,
        )
    except (OSError, subprocess.SubprocessError):
        return False
    return program.lower().encode() in found.stdout.lower()


def clock(seconds: int) -> str:
    """Seconds as minutes:seconds, like 12:05."""
    return f"{seconds // 60:02}:{seconds % 60:02}"


class QueueWriter:
    def __init__(self, events: queue.Queue) -> None:
        self.events = events

    def write(self, text: str) -> None:
        # Frame-by-frame status lines start with "[" and stay out of the window.
        if text.strip() and not text.startswith(("[READY", "[WAIT", "[REEL", "[START")):
            self.events.put((engine.current_section(), text.strip()))

    def flush(self) -> None:
        pass


class Guide:
    """Step by step of the first use, in a small window beside the game."""

    CHOICES = (
        (
            "iscas", "Comprar iscas",
            "Fique ao lado da compra de iscas: o aviso da\n"
            "tecla E precisa aparecer no jogo.\n"
            "Tenha dinheiro para as iscas.",
        ),
        (
            "frutas", "Guardar frutas",
            "Deixe só a vara na hotbar, no espaço 1.\n"
            "O espaço 2 fica vazio: é onde a fruta aparece.",
        ),
        (
            "vender", "Vender peixes",
            "Fique perto do Comprador de Peixes: o aviso\n"
            "da tecla T precisa aparecer no jogo.\n"
            "Vende comuns e raros e guarda o resto (tela Vender).",
        ),
    )

    def __init__(self, app: App) -> None:
        self.app = app
        self.index = 0
        self.steps: list[str] = []
        self.frame = ctk.CTkFrame(app.root, fg_color=BACK, corner_radius=0)
        self.frame.place(x=0, y=0, relwidth=1, relheight=1)
        self.frame.lift()
        app.root.geometry(GUIDE_SIZE)
        app.root.geometry("+0+100")
        app.root.attributes("-topmost", True)
        self.plan()
        self.draw()

    def plan(self) -> None:
        """List the steps; only the chosen features ask for their points."""
        self.steps = ["bem-vindo", "area", "escolha"]
        for _name, (on, needed) in self.app.needed_points().items():
            if on:
                self.steps.extend(needed)
        self.steps.append("fim")

    def done(self, step: str) -> bool:
        if step == "area":
            return bool(self.app.config["area_calibrated"])
        return step in self.app.config["bait_points"]

    # ---- Desenho ----

    def text(self, words: str, font: ctk.CTkFont, color: str, space: int = 8) -> ctk.CTkLabel:
        label = ctk.CTkLabel(
            self.body, text=words, font=font, text_color=color,
            justify="left", anchor="w", wraplength=380,
        )
        label.pack(fill="x", pady=(0, space))
        return label

    def draw(self) -> None:
        app = self.app
        step = self.steps[self.index]
        app.marking = step if step in POINT_LABELS else None
        for child in self.frame.winfo_children():
            child.destroy()
        bar = ctk.CTkProgressBar(
            self.frame, height=6, corner_radius=3, fg_color=CARD, progress_color=CYAN
        )
        bar.set(self.index / (len(self.steps) - 1))
        bar.pack(fill="x", padx=24, pady=(18, 4))
        ctk.CTkLabel(
            self.frame, text=f"Passo {self.index + 1} de {len(self.steps)}",
            font=app.small, text_color=MUTED,
        ).pack(anchor="w", padx=24)

        buttons = ctk.CTkFrame(self.frame, fg_color="transparent")
        buttons.pack(side="bottom", fill="x", padx=24, pady=18)
        self.next = app.button(buttons, "", self.forward, main=True, width=140)
        self.next.pack(side="right")
        if self.index == 0:
            app.button(buttons, "Pular guia", self.finish, width=100).pack(side="left")
        else:
            app.button(buttons, "Voltar", self.back).pack(side="left")
        self.note = ctk.CTkLabel(
            self.frame, text="", font=app.small, text_color=AMBER, height=34,
            justify="left", anchor="w", wraplength=380,
        )
        self.note.pack(side="bottom", fill="x", padx=24)
        self.body = ctk.CTkFrame(self.frame, fg_color="transparent")
        self.body.pack(fill="both", expand=True, padx=24, pady=(6, 0))

        if step == "bem-vindo":
            self.draw_welcome()
        elif step == "area":
            self.draw_area()
        elif step == "escolha":
            self.draw_choices()
        elif step == "fim":
            self.draw_end()
        else:
            self.draw_point(step)

    def draw_welcome(self) -> None:
        app = self.app
        self.text("Vamos preparar o macro", app.title, TEXT)
        self.text(
            "Você vai mostrar ao macro onde ficam as coisas na tela. "
            "É só na primeira vez e leva poucos minutos.", app.font, TEXT, 12)
        self.text("Antes de começar:", app.strong, TEXT, 4)
        self.text(
            "1. Abra o Roblox no monitor principal, em tela cheia.\n"
            "2. Fique ao lado da água, com a vara na mão e a isca selecionada.\n"
            "3. Escolha um lugar com a compra de iscas à sua esquerda e o "
            "Comprador de Peixes à sua direita. Assim o macro compra e vende "
            "sem sair do lugar.\n"
            "4. Se esta janela atrapalhar, arraste para outro canto.", app.font, TEXT, 12)
        self.text(
            "Macros podem ir contra as regras do jogo. O uso é por sua conta.",
            app.small, AMBER)
        self.next.configure(text="Começar")

    def draw_status(self, done: str, missing: str) -> None:
        ok = self.done(self.steps[self.index])
        self.text(done if ok else missing, self.app.strong, GREEN if ok else AMBER)
        self.next.configure(text="Próximo" if ok else "Pular este passo")

    def draw_area(self) -> None:
        app = self.app
        self.text("Onde fica o minigame", app.title, TEXT)
        self.text(
            "1. Lance a vara no jogo e espere o peixe morder.\n"
            "2. Quando o tubo azul aparecer, aperte F8.\n"
            "3. Arraste a caixa azul até cobrir o tubo azul e a barra "
            "verde ao lado, com uma folga em volta.\n"
            "4. Aperte F8 de novo para salvar.", app.font, TEXT, 8)
        self.text(
            "O minigame é rápido. Se ele acabar antes, ajuste mesmo assim ou "
            "aperte Esc e tente no próximo peixe.", app.small, MUTED, 12)
        self.draw_status("Área marcada", "Falta marcar a área")

    def draw_choices(self) -> None:
        app = self.app
        self.text("O que o macro deve fazer?", app.title, TEXT)
        self.text(
            "Ele sempre pesca sozinho. Ligue só os extras que quiser e veja o "
            "que cada um precisa para funcionar.", app.font, TEXT)
        variables = {"iscas": app.enabled, "frutas": app.store_fruits, "vender": app.sell}
        card = app.card(self.body)
        for name, title, hint in self.CHOICES:
            app.switch(app.row(card, title, hint), variables[name])
        self.next.configure(text="Próximo")

    def draw_point(self, step: str) -> None:
        app = self.app
        group = next(
            name for name, (_on, needed) in app.needed_points().items() if step in needed
        )
        needed = app.needed_points()[group][1]
        self.text(
            f"{PAGES[group]}: ponto {needed.index(step) + 1} de {len(needed)}",
            app.small, CYAN, 0)
        self.text(POINT_LABELS[step], app.title, TEXT)
        self.text(POINT_HELP[step], app.font, TEXT, 12)
        self.text("Passe o mouse em cima, sem clicar, e aperte F9.", app.strong, TEXT, 12)
        self.draw_status("Marcado. F9 marca de novo.", "Esperando o F9")

    def draw_end(self) -> None:
        app = self.app
        missing = [step for step in self.steps[1:-1] if step != "escolha" and not self.done(step)]
        if missing:
            self.text("Quase pronto", app.title, TEXT)
            names = [POINT_LABELS.get(step, "Área do minigame") for step in missing]
            self.text("Ainda falta marcar:\n" + "\n".join(f"- {name}" for name in names[:6]),
                      app.font, AMBER)
            self.text("Volte agora ou marque depois, no menu ao lado.", app.font, TEXT)
        else:
            self.text("Tudo pronto!", app.title, GREEN)
            self.text(
                "1. Fique ao lado da água, com a vara na mão e a isca selecionada.\n"
                "2. Coloque o mouse sobre a água.\n"
                "3. Aperte F6 para começar. F6 também pausa.", app.font, TEXT, 12)
            self.text(
                "Fique por perto na primeira vez, para ver se tudo funciona.",
                app.font, TEXT)
        self.text("Para rever este guia: tela Ajustes.", app.small, MUTED)
        self.next.configure(text="Concluir")

    # ---- Ações ----

    def forward(self) -> None:
        step = self.steps[self.index]
        if step == "fim":
            self.finish()
            return
        self.index += 1
        if step == "escolha":
            self.plan()
            # After closing in the middle, go on from the first missing point.
            for index in range(self.index, len(self.steps) - 1):
                if not self.done(self.steps[index]):
                    self.index = index
                    break
        self.draw()

    def back(self) -> None:
        self.index -= 1
        self.draw()

    def point_saved(self, name: str) -> None:
        """F9 worked: go to the next step without needing the mouse."""
        if self.steps[self.index] == name:
            self.forward()

    def finish(self) -> None:
        self.app.close_guide()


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
        self.section = "pesca"
        self.last_page = {name: pages[0] for name, (_text, pages) in SECTIONS.items()}
        self.last_message = dict.fromkeys(SECTIONS, "")
        self.logs: dict[str, ctk.CTkTextbox] = {}
        self.shop_here = merchant.shop_times(time.time())[1] is not None
        self.guide: Guide | None = None
        self.point_status: dict[str, ctk.CTkLabel] = {}
        self.point_buttons: dict[str, ctk.CTkButton] = {}

        root.title(f"GPO Fishing Macro {VERSION}")
        root.geometry(WINDOW_SIZE)
        root.resizable(False, False)
        root.configure(fg_color=BACK)
        if (ASSETS / "icone.ico").exists():
            root.iconbitmap(str(ASSETS / "icone.ico"))
        self.font = ctk.CTkFont("Segoe UI", 13)
        self.small = ctk.CTkFont("Segoe UI", 12)
        self.strong = ctk.CTkFont("Segoe UI Semibold", 14)
        self.title = ctk.CTkFont("Segoe UI Semibold", 20)

        self.counters: dict[str, ctk.CTkLabel] = {}
        self.ready: dict[str, ctk.CTkButton] = {}
        self.build_bar()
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
        self.build_merchant()
        self.build_shop()
        self.build_settings()
        self.build_home()
        for variable in (self.enabled, self.store_fruits, self.sell):
            variable.trace_add("write", lambda *_: self.refresh_ready())
        for variable in (self.merchant_on, self.merchant_test, self.sell_any, self.merchant_others, *self.merchant_chosen.values()):
            variable.trace_add("write", lambda *_: self.refresh_ready())
        self.refresh_points()
        self.show("inicio")
        if not self.config["setup_done"]:
            self.open_guide()

        self.confirm = threading.Event()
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
        self.switch(self.row(card, text, hint), variable)
        return variable

    def switch(self, row: ctk.CTkFrame, variable: tk.BooleanVar) -> None:
        ctk.CTkSwitch(
            row, text="", variable=variable, width=36,
            progress_color=CYAN, fg_color="#3a5b75", button_color="#ffffff",
            button_hover_color="#ffffff",
        ).pack(side="right")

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

    def build_bar(self) -> None:
        """The bar at the top: which side to show, and the start button."""
        bar = ctk.CTkFrame(self.root, fg_color=SIDE, corner_radius=0, height=60)
        bar.pack(side="top", fill="x")
        bar.pack_propagate(False)
        ctk.CTkLabel(
            bar, text="  GPO Fishing", image=self.icon("icone", 30), compound="left",
            font=self.strong, text_color=TEXT, width=146, anchor="w",
        ).pack(side="left", padx=(14, 20))
        self.tabs: dict[str, ctk.CTkButton] = {}
        for name, (text, _pages) in SECTIONS.items():
            self.tabs[name] = ctk.CTkButton(
                bar, text=f"  {text}", image=self.icon(name, 20), width=140, height=40,
                corner_radius=8, font=self.strong, fg_color="transparent",
                hover_color=SELECTED, text_color=MUTED,
                command=lambda n=name: self.show(self.last_page[n]),
            )
            self.tabs[name].pack(side="left", padx=(0, 8))
        self.start = self.button(bar, "Iniciar (F6)", self.press_start, main=True, width=130)
        self.start.pack(side="right", padx=20)
        ctk.CTkFrame(self.root, fg_color=LINE, corner_radius=0, height=1).pack(
            side="top", fill="x")

    def console(self, page: ctk.CTkFrame, section: str, title: str) -> None:
        """The messages of one side; it takes the rest of the page."""
        card = self.card(page, title)
        card.master.pack_configure(fill="both", expand=True, pady=(0, 0))
        self.logs[section] = ctk.CTkTextbox(
            card, height=80, font=self.small, fg_color=CARD, text_color=MUTED,
            wrap="word", state="disabled",
        )
        self.logs[section].pack(fill="both", expand=True, padx=10)

    def boxes(self, page: ctk.CTkFrame, names: tuple[tuple[str, str], ...]) -> None:
        """Counters side by side."""
        line = ctk.CTkFrame(page, fg_color="transparent")
        line.pack(fill="x", pady=(0, 10))
        for column, (name, text) in enumerate(names):
            line.grid_columnconfigure(column, weight=1, uniform="counter")
            box = ctk.CTkFrame(line, fg_color=CARD, corner_radius=12)
            box.grid(row=0, column=column, sticky="we",
                     padx=(5 if column else 0, 5 if column < len(names) - 1 else 0))
            ctk.CTkLabel(box, text=text, font=self.small, text_color=MUTED, height=18).pack(
                anchor="w", padx=16, pady=(10, 0)
            )
            self.counters[name] = ctk.CTkLabel(box, text="0", font=self.title, text_color=TEXT)
            self.counters[name].pack(anchor="w", padx=16, pady=(0, 8))

    def ready_row(self, card: ctk.CTkFrame, name: str, text: str) -> None:
        """A feature and its situation; a click opens the page of the feature."""
        self.ready[name] = ctk.CTkButton(
            self.row(card, text), text="", font=self.small, height=26, width=150,
            anchor="e", fg_color="transparent", hover_color=SELECTED,
            command=lambda: self.show(name),
        )
        self.ready[name].pack(side="right")

    def build_sidebar(self) -> None:
        side = ctk.CTkFrame(self.root, fg_color=SIDE, corner_radius=0, width=160)
        side.pack(side="left", fill="y")
        side.pack_propagate(False)
        ctk.CTkFrame(side, fg_color="transparent", height=14).pack()
        self.menu: dict[str, ctk.CTkButton] = {}
        for name, text in PAGES.items():
            self.menu[name] = ctk.CTkButton(
                side, text=f"  {text}", image=self.icon(PAGE_ICONS.get(name, name)),
                anchor="w", height=36,
                corner_radius=8, font=self.font, fg_color="transparent",
                hover_color=SELECTED, text_color=MUTED,
                command=lambda n=name: self.show(n),
            )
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
        self.boxes(page, (("minigames", "Minigames"), ("fruits", "Frutas dropadas"),
                          ("time", "Tempo ligado")))
        ready = self.card(page)
        self.ready_row(ready, "iscas", "Comprar iscas")
        self.ready_row(ready, "frutas", "Guardar frutas")
        self.ready_row(ready, "vender", "Vender peixes")
        self.console(page, "pesca", "Console da pesca")

    def build_fishing(self) -> None:
        page = self.pages["pesca"]
        card = self.card(page, "Área do minigame")
        self.button(
            self.row(
                card, "Mostrar ao macro onde fica o minigame",
                "Com o minigame na tela, aperte F8, ajuste a caixa azul e aperte F8 de novo.",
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
        self.best_bait = self.check(
            self.card(page), "Usar sempre a melhor isca", "best_bait_enabled",
            "Escolhe a lendária, depois a rara e por último a comum.",
        )
        card = self.card(page)
        self.enabled = self.check(
            card, "Comprar iscas automaticamente", "bait_enabled",
            "Fique ao lado da compra de iscas, com o aviso da tecla E aparecendo.",
        )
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
            "Deixe só a vara na hotbar, no espaço 1. Se o jogo não aceitar guardar\n"
            "depois de 3 tentativas, a fruta vai para o inventário.",
        )
        card = self.card(page, "Contagem")
        for name, text in (
            ("dropped", "Dropadas desde que o programa abriu"),
            ("stored", "Guardadas desde que o programa abriu"),
            ("bagged", "Levadas para o inventário"),
            ("total", "Total dropado (não zera ao fechar)"),
        ):
            self.counters[name] = ctk.CTkLabel(
                self.row(card, text), text="0", font=self.title, text_color=TEXT
            )
            self.counters[name].pack(side="right")
        self.fruits_saved = self.config["fruits_total"]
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
            "Fique perto do Comprador, com o aviso da tecla T aparecendo.\n"
            "Para com 1 milhão de dinheiro.",
        )
        self.sell_start = self.check(card, "Vender também ao iniciar", "sell_on_start")
        self.sell_every = self.number(card, "Vender a cada (lançamentos)", "sell_every_casts")
        card = self.card(page, "Quais peixes vender (os desmarcados ficam guardados)")
        line = ctk.CTkFrame(card, fg_color="transparent")
        line.pack(fill="x", padx=16, pady=4)
        self.rarities: dict[str, tk.BooleanVar] = {}
        for column, name in enumerate(sale.RARITIES):
            label, color = RARITY_LABELS[name]
            line.grid_columnconfigure(column, weight=1, uniform="rarity")
            self.rarities[name] = tk.BooleanVar(value=name in self.config["sell_rarities"])
            ctk.CTkCheckBox(
                line, text=label, variable=self.rarities[name], font=self.font,
                text_color=color, fg_color=CYAN, hover_color=CYAN_DARK,
                checkmark_color=ON_CYAN, border_color="#3a5b75", border_width=2,
                checkbox_width=20, checkbox_height=20,
            ).grid(row=0, column=column, sticky="w")
        self.points(
            page, engine.SELL_POINTS,
            "Fique perto do Comprador de Peixes (tecla T). Abra cada tela no jogo,\n"
            "clique em Marcar, passe o mouse sobre o lugar e aperte F9.",
        )

    def build_merchant(self) -> None:
        page = self.pages["mercante"]
        card = self.card(page)
        self.merchant_on = self.check(
            card, "Comprar no mercante automaticamente", "merchant_enabled",
            "A cada meia hora, entre dois lançamentos, abre a loja e volta a pescar.\n"
            "Hotbar: vara no 1, Snail Phone no 2 e o 3 vazio. Jogo em inglês.",
        )
        self.merchant_test = self.check(
            card, "Modo teste", "merchant_test",
            "Faz tudo, mas recusa a compra no final. Não gasta dinheiro.",
        )
        self.sell_any = self.check(
            card, "Vender qualquer peixe pelo baú mítico", "merchant_sell_any",
            "Se o Mythical Fruit Chest marcado estiver na loja e faltar dinheiro, vende\n"
            "até os peixes guardados e volta. Precisa da venda automática ligada.",
        )
        card = self.card(page, "Itens e quantidade por visita (0 = todo o estoque)")
        grid = ctk.CTkFrame(card, fg_color="transparent")
        grid.pack(fill="x", padx=16, pady=(4, 6))
        saved = self.config["merchant_items"]
        self.merchant_chosen: dict[str, tk.BooleanVar] = {}
        self.merchant_limits: dict[str, tk.StringVar] = {}
        for index, name in enumerate(merchant.ITEMS):
            column = index % 2
            grid.grid_columnconfigure(column, weight=1, uniform="item")
            cell = ctk.CTkFrame(grid, fg_color="transparent")
            cell.grid(row=index // 2, column=column, sticky="we", pady=3,
                      padx=(0, 12) if column == 0 else (12, 0))
            self.merchant_chosen[name] = tk.BooleanVar(value=name in saved)
            ctk.CTkCheckBox(
                cell, text=name, variable=self.merchant_chosen[name], font=self.font,
                text_color=TEXT, fg_color=CYAN, hover_color=CYAN_DARK,
                checkmark_color=ON_CYAN, border_color="#3a5b75", border_width=2,
                checkbox_width=20, checkbox_height=20,
            ).pack(side="left")
            self.merchant_limits[name] = tk.StringVar(value=str(saved.get(name, 1)))
            ctk.CTkEntry(
                cell, textvariable=self.merchant_limits[name], width=44, height=26,
                justify="center", font=self.font, fg_color=BACK, border_color="#3a5b75",
                border_width=1, text_color=TEXT,
            ).pack(side="right")
        self.merchant_others = tk.StringVar(
            value=", ".join(name for name in saved if name not in merchant.ITEMS)
        )
        ctk.CTkEntry(
            self.row(card, "Outros itens", "Nome em inglês, separado por vírgula. 1 de cada."),
            textvariable=self.merchant_others, width=250, height=28, font=self.font,
            fg_color=BACK, border_color="#3a5b75", border_width=1, text_color=TEXT,
        ).pack(side="right")

    def build_shop(self) -> None:
        page = self.pages["loja"]
        self.boxes(page, (("next_shop", "Próxima loja em"), ("shop_left", "Loja atual some em")))
        self.boxes(page, (("shops", "Lojas visitadas"), ("bought", "Itens comprados")))
        card = self.card(page)
        self.ready_row(card, "mercante", "Compra automática")
        self.counters["names"] = ctk.CTkLabel(
            self.row(card, "Comprados"), text="", font=self.small, text_color=TEXT,
            justify="right", anchor="e", wraplength=400,
        )
        self.counters["names"].pack(side="right")
        self.button(
            self.row(card, "Fotos das lojas"), "Abrir pasta", self.open_shop_folder,
        ).pack(side="right")
        self.console(page, "mercante", "Console do mercante")

    def build_settings(self) -> None:
        page = self.pages["ajustes"]
        self.button(
            self.row(
                self.card(page), "Passo a passo",
                "Mostra de novo o guia da primeira vez. Nada é apagado.",
            ),
            "Abrir guia", self.open_guide, width=110,
        ).pack(side="right")
        card = self.card(page, "Diagnóstico")
        self.diagnostics = self.check(
            card, "Salvar imagens do minigame", "save_diagnostics",
            "Guarda também fotos da tela quando cai uma fruta ou quando nada morde.\n"
            "Fica só no seu computador.",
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
        self.section = next(key for key, (_text, pages) in SECTIONS.items() if name in pages)
        self.last_page[self.section] = name
        self.refresh_message()
        for key, tab in self.tabs.items():
            chosen = key == self.section
            tab.configure(
                fg_color=SELECTED if chosen else "transparent",
                text_color=CYAN if chosen else MUTED,
            )
        for button in self.menu.values():
            button.pack_forget()
        for key in SECTIONS[self.section][1]:
            button, chosen = self.menu[key], key == name
            button.pack(fill="x", padx=10, pady=2)
            button.configure(
                fg_color=SELECTED if chosen else "transparent",
                text_color=CYAN if chosen else MUTED,
            )

    # ---- Ações ----

    def wanted_items(self) -> dict[str, int]:
        """The items chosen for the merchant and the limit of each one."""
        items = {
            name: int(self.merchant_limits[name].get())
            for name, chosen in self.merchant_chosen.items() if chosen.get()
        }
        for name in self.merchant_others.get().split(","):
            if merchant.words(name):
                items.setdefault(name.strip(), 1)
        if any(limit < 0 for limit in items.values()):
            raise ValueError
        return items

    def merchant_problem(self) -> str | None:
        """What keeps the merchant from working together with the fishing."""
        try:
            if not self.wanted_items():
                return "Escolha pelo menos um item em Mercante, Opções."
        except ValueError:
            return "Confira as quantidades em Mercante, Opções: use números inteiros."
        if not self.macro.reader.ready():
            return ("O leitor de texto do Windows não está disponível neste computador. "
                    "Desligue a compra no mercante para pescar.")
        return None

    def apply(self) -> bool:
        """Copy the window fields into the settings and save them."""
        try:
            amount, every = int(self.amount.get()), int(self.every.get())
            sell_every = int(self.sell_every.get())
            lead = float(self.lead.get().replace(",", "."))
            if min(amount, every, sell_every) < 1 or not 0 <= lead <= 0.3:
                raise ValueError
            items = self.wanted_items()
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
            best_bait_enabled=self.best_bait.get(),
            fruit_enabled=self.store_fruits.get(),
            sell_enabled=self.sell.get(),
            sell_on_start=self.sell_start.get(),
            sell_every_casts=sell_every,
            sell_rarities=[name for name, on in self.rarities.items() if on.get()],
            merchant_enabled=self.merchant_on.get(),
            merchant_test=self.merchant_test.get(),
            merchant_sell_any=self.sell_any.get(),
            merchant_items=items,
        )
        engine.save_config(self.config)
        return True

    def needed_points(self) -> dict[str, tuple[bool, tuple[str, ...]]]:
        """For each optional feature: is it on, and which points it uses."""
        return {
            "iscas": (self.enabled.get(), engine.BAIT_POINTS),
            "frutas": (self.store_fruits.get(), (engine.FRUIT_POINT,)),
            "vender": (self.sell.get(), engine.SELL_POINTS),
        }

    def features(self) -> dict[str, tuple[bool, list[str]]]:
        """For each optional feature: is it on, and which points are missing."""
        done = self.config["bait_points"]
        return {
            name: (on, [point for point in needed if point not in done])
            for name, (on, needed) in self.needed_points().items()
        }

    def open_guide(self) -> None:
        if self.guide is None:
            self.cancel_countdown()
            if self.macro.enabled.is_set():
                self.macro.toggle()
            self.guide = Guide(self)

    def close_guide(self) -> None:
        """Back to the normal window; the guide does not open by itself again."""
        guide, self.guide = self.guide, None
        self.marking = None
        self.config["setup_done"] = True
        engine.save_config(self.config)
        self.apply()
        guide.frame.destroy()
        self.root.attributes("-topmost", False)
        self.root.geometry(WINDOW_SIZE)
        self.refresh_points()
        self.show("inicio")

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
        if not self.merchant_on.get():
            text, color = "Desligado", MUTED
        elif self.merchant_problem():
            text, color = "Falta configurar", AMBER
        elif self.merchant_test.get():
            text, color = "Modo teste", AMBER
        else:
            text, color = "Pronto", GREEN
        self.ready["mercante"].configure(text=text, text_color=color)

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
        if self.sell.get() and not any(on.get() for on in self.rarities.values()):
            print("Escolha na tela Vender pelo menos uma raridade, ou desligue a venda.")
            self.show("vender")
            return False
        if self.merchant_on.get():
            problem = self.merchant_problem()
            if problem is None and is_running(OTHER_MACRO):
                problem = ("Feche o ZenithMacro: ele usa o mesmo mouse e a mesma tecla F6. "
                           "Ou desligue a compra no mercante aqui.")
            if problem is not None:
                with engine.talking_about("mercante"):
                    print(problem)
                self.show("mercante")
                return False
        return self.apply()

    def toggle(self) -> None:
        self.cancel_countdown()
        if self.guide is not None:
            self.guide.note.configure(text="Termine ou pule o guia antes de ligar o macro.")
            return
        if self.macro.enabled.is_set() or self.can_start():
            self.macro.toggle()

    def mark(self, name: str) -> None:
        self.marking = name
        print(f"Passe o mouse sobre '{POINT_LABELS[name]}' no jogo e aperte F9.")

    def save_point(self) -> None:
        if self.marking is None:
            return
        x, y = self.macro.mouse_controller.position
        left, top = self.root.winfo_rootx(), self.root.winfo_rooty()
        if (0 <= x - left < self.root.winfo_width()
                and 0 <= y - top < self.root.winfo_height()):
            warning = "O mouse está em cima do macro. Aponte para o lugar no jogo."
            print(warning)
            if self.guide is not None:
                self.guide.note.configure(text=warning)
            return
        width, height = self.root.winfo_screenwidth(), self.root.winfo_screenheight()
        points = dict(self.config["bait_points"])
        points[self.marking] = [x / width, y / height]
        self.config["bait_points"] = points
        engine.save_config(self.config)
        name, self.marking = self.marking, None
        print(f"'{POINT_LABELS[name]}' marcado.")
        self.refresh_points()
        if self.guide is not None:
            self.guide.point_saved(name)

    def calibrate(self) -> None:
        if self.macro.calibrating.is_set():
            self.confirm.set()  # Second F8: save the box.
            return
        self.confirm.clear()
        self.cancel_countdown()
        self.macro.enabled.clear()
        self.macro.release_mouse()
        self.macro.calibrating.set()
        try:
            updated = engine.calibrate_area(self.config, self.root, self.confirm)
            if updated is not None:
                self.config = self.macro.config = updated
                print("Área do minigame salva.")
        finally:
            self.macro.calibrating.clear()
        if self.guide is not None:
            self.guide.draw()

    def open_folder(self) -> None:
        os.startfile(engine.ROOT)

    def open_shop_folder(self) -> None:
        folder = engine.ROOT / engine.SHOP_FOLDER
        folder.mkdir(exist_ok=True)
        os.startfile(folder)

    # ---- Atualização da tela ----

    def refresh_message(self) -> None:
        """The footer repeats the last message, except next to the console."""
        beside = self.page in ("inicio", "loja")
        self.message.configure(text="" if beside else self.last_message[self.section])

    def add_message(self, text: str, section: str = "pesca") -> None:
        self.last_message[section] = text
        self.refresh_message()
        log = self.logs[section]
        log.configure(state="normal")
        log.insert("end", f"{time.strftime('%H:%M')}  {text}\n")
        log.delete("1.0", "end-200l")
        log.see("end")
        log.configure(state="disabled")

    def refresh_shop(self) -> None:
        """The clocks of the merchant and what was bought."""
        next_shop, left = merchant.shop_times(time.time())
        self.set_text(self.counters["next_shop"], clock(next_shop))
        self.set_text(self.counters["shop_left"], "Sem loja agora" if left is None else clock(left))
        color = MUTED if left is None else AMBER if left <= 60 else GREEN
        if self.counters["shop_left"].cget("text_color") != color:
            self.counters["shop_left"].configure(text_color=color)
        here = left is not None
        if here != self.shop_here:
            self.shop_here = here
            self.add_message("Hora do mercante: ele fica 10 minutos." if here
                             else "O mercante foi embora.", "mercante")
        self.set_text(self.counters["shops"], str(self.macro.shops_visited))
        self.set_text(self.counters["bought"], str(self.macro.items_bought))
        names = ", ".join(f"{count}x {name}"
                          for name, count in self.macro.bought_names.copy().items())
        self.set_text(self.counters["names"], names or "Nada ainda")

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
        for name in ("fruits", "dropped"):
            self.set_text(self.counters[name], str(self.macro.fruits_dropped))
        self.set_text(self.counters["stored"], str(self.macro.fruits_stored))
        self.set_text(self.counters["bagged"], str(self.macro.fruits_bagged))
        self.refresh_shop()
        total = self.config["fruits_total"]
        self.set_text(self.counters["total"], str(total))
        if total != self.fruits_saved:
            self.fruits_saved = total
            engine.save_config(self.config)
        self.set_text(self.counters["time"], f"{minutes // 60}h {minutes % 60:02d}min")
        if self.countdown is not None:
            self.set_text(self.status, "Preparando")
            self.set_text(self.status_hint, "Coloque o mouse sobre a água do jogo.")
            return
        self.set_text(self.status, "Pescando" if running else "Pausado")
        hint = "Coloque o mouse sobre a água e aperte F6."
        no_bite = running and self.macro.no_bites >= engine.NO_BITE_WARNING
        if no_bite:
            hint = f"{self.macro.no_bites} lançamentos sem mordida. Confira a câmera."
        elif running:
            hint = "Aperte F6 para pausar."
        self.set_text(self.status_hint, hint)
        self.set_text(self.start, "Pausar (F6)" if running else "Iniciar (F6)")
        color = AMBER if no_bite else GREEN if running else TEXT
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
            if kind in SECTIONS:
                self.add_message(text, kind)
            elif kind == "toggle":
                self.toggle()
            elif kind == "calibrate":
                # Apart from this loop, which must go on to see the second F8.
                self.root.after(1, self.calibrate)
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


def already_open() -> bool:
    """True when another window of the macro is running.

    Two of them would answer the same keys and fight for the mouse. Windows
    keeps the name reserved until the program closes; the installer uses the
    same name to ask to close the macro before an update.
    """
    import ctypes

    kernel = ctypes.WinDLL("kernel32", use_last_error=True)
    kernel.CreateMutexW(None, False, "GPOFishingMacro")
    return ctypes.get_last_error() == 183  # ERROR_ALREADY_EXISTS


def main() -> None:
    if sys.platform == "win32":
        import ctypes

        if already_open():
            ctypes.windll.user32.MessageBoxW(
                None, "O macro já está aberto.", "GPO Fishing Macro", 0x40
            )
            return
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
