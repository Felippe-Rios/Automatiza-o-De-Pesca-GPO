"""Janela do GPO Fishing Macro."""

from __future__ import annotations

import queue
import sys
import threading
import tkinter as tk
from tkinter import ttk

from pynput import keyboard

import gpo_fishing_macro as engine

VERSION = "1.5"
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
        if text.strip() and not text.startswith("[READY") and not text.startswith(
            ("[WAIT", "[REEL", "[START")
        ):
            self.events.put(("log", text.strip()))

    def flush(self) -> None:
        pass


class App:
    def __init__(self, root: tk.Tk) -> None:
        self.root = root
        self.events: queue.Queue = queue.Queue()
        sys.stdout = sys.stderr = QueueWriter(self.events)
        self.config = engine.load_config()
        self.macro = engine.FishingMacro(self.config)
        self.marking: str | None = None

        root.title(f"GPO Fishing Macro {VERSION}")
        root.resizable(False, False)
        outer = ttk.Frame(root, padding=12)
        outer.pack(fill="both", expand=True)

        self.status = ttk.Label(outer, text="Pausado", font=("Segoe UI", 16, "bold"))
        self.status.pack(anchor="w")
        ttk.Label(outer, text="Mouse sobre a água + F6 inicia ou pausa.").pack(anchor="w")

        tabs = ttk.Notebook(outer)
        tabs.pack(fill="x", pady=8)
        fishing = ttk.Frame(tabs, padding=10)
        bait = ttk.Frame(tabs, padding=10)
        tabs.add(fishing, text="Pesca")
        tabs.add(bait, text="Iscas")
        fruit = ttk.Frame(tabs, padding=10)
        tabs.add(fruit, text="Frutas")

        ttk.Button(fishing, text="Calibrar minigame (F8)", command=self.calibrate).grid(
            row=0, column=0, columnspan=2, sticky="we", pady=2
        )
        ttk.Label(fishing, text="Seguir a barra preta pelo:").grid(row=1, column=0, sticky="w")
        self.reference = tk.StringVar(value=self.config["bar_reference"])
        ttk.Combobox(
            fishing, textvariable=self.reference, values=("centro", "topo"),
            state="readonly", width=9,
        ).grid(row=1, column=1, sticky="w")
        self.lead = tk.StringVar(value=str(self.config["control_prediction_seconds"]))
        ttk.Label(fishing, text="Antecipação da barra (s):").grid(row=2, column=0, sticky="w")
        ttk.Spinbox(fishing, textvariable=self.lead, from_=0, to=0.2, increment=0.01, width=9).grid(
            row=2, column=1, sticky="w"
        )
        self.diagnostics = self.check(fishing, 3, "Salvar imagens do minigame", "save_diagnostics")

        self.enabled = self.check(bait, 0, "Comprar isca automaticamente", "bait_enabled")
        self.on_start = self.check(bait, 1, "Comprar também ao iniciar", "bait_on_start")
        self.amount = tk.StringVar(value=str(self.config["bait_amount"]))
        self.every = tk.StringVar(value=str(self.config["bait_every_casts"]))
        for row, (label, variable) in enumerate(
            (("Quantidade por compra:", self.amount), ("Comprar a cada (lançamentos):", self.every)), 2
        ):
            ttk.Label(bait, text=label).grid(row=row, column=0, sticky="w", pady=2)
            ttk.Spinbox(bait, textvariable=variable, from_=1, to=999, width=7).grid(
                row=row, column=1, sticky="w"
            )
        ttk.Label(
            bait, text="Clique em Marcar, passe o mouse sobre o local no jogo e aperte F9."
        ).grid(row=4, column=0, columnspan=3, sticky="w", pady=(10, 4))
        self.point_status: dict[str, ttk.Label] = {}
        for row, name in enumerate(engine.BAIT_POINTS, 5):
            self.point_row(bait, row, name)

        self.store_fruits = self.check(
            fruit, 0, "Guardar frutas automaticamente", "fruit_enabled"
        )
        ttk.Label(
            fruit,
            text=(
                "Deixe só a vara na hotbar, no espaço 1. A fruta cai no espaço 2.\n"
                "Segure uma fruta para o botão aparecer, clique em Marcar,\n"
                "passe o mouse sobre o botão no jogo e aperte F9."
            ),
        ).grid(row=1, column=0, columnspan=3, sticky="w", pady=(10, 4))
        self.point_row(fruit, 2, engine.FRUIT_POINT)

        sell = ttk.Frame(tabs, padding=10)
        tabs.add(sell, text="Vender")
        self.sell = self.check(sell, 0, "Vender peixes automaticamente", "sell_enabled")
        self.sell_start = self.check(sell, 1, "Vender também ao iniciar", "sell_on_start")
        self.sell_every = tk.StringVar(value=str(self.config["sell_every_casts"]))
        ttk.Label(sell, text="Vender a cada (lançamentos):").grid(row=2, column=0, sticky="w")
        ttk.Spinbox(sell, textvariable=self.sell_every, from_=1, to=999, width=7).grid(
            row=2, column=1, sticky="w"
        )
        ttk.Label(
            sell,
            text=(
                "Fique perto do Comprador de Peixes (tecla T).\n"
                "Abra cada tela no jogo, clique em Marcar e aperte F9 sobre o botão."
            ),
        ).grid(row=3, column=0, columnspan=3, sticky="w", pady=(10, 4))
        for row, name in enumerate(engine.SELL_POINTS, 4):
            self.point_row(sell, row, name)
        self.refresh_points()

        self.log = tk.Text(outer, width=62, height=9, state="disabled", font=("Consolas", 9))
        self.log.pack(fill="x")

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

    def point_row(self, frame: ttk.Frame, row: int, name: str) -> None:
        """One calibration line: label, marked/missing status and button."""
        ttk.Label(frame, text=POINT_LABELS[name]).grid(row=row, column=0, sticky="w")
        self.point_status[name] = ttk.Label(frame, width=10)
        self.point_status[name].grid(row=row, column=1, sticky="w")
        ttk.Button(frame, text="Marcar", command=lambda: self.mark(name)).grid(
            row=row, column=2
        )

    def check(self, frame: ttk.Frame, row: int, text: str, key: str) -> tk.BooleanVar:
        variable = tk.BooleanVar(value=bool(self.config[key]))
        ttk.Checkbutton(frame, text=text, variable=variable).grid(
            row=row, column=0, columnspan=3, sticky="w"
        )
        return variable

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

    def mark(self, name: str) -> None:
        self.marking = name
        print(f"Passe o mouse sobre '{POINT_LABELS[name]}' no jogo e aperte F9.")

    def refresh_points(self) -> None:
        for name, label in self.point_status.items():
            label.config(text="marcado" if name in self.config["bait_points"] else "falta")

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

    def poll(self) -> None:
        while not self.events.empty():
            kind, text = self.events.get()
            if kind == "log":
                self.log.config(state="normal")
                self.log.insert("end", text + "\n")
                self.log.delete("1.0", "end-200l")
                self.log.see("end")
                self.log.config(state="disabled")
            elif kind == "toggle":
                if self.macro.enabled.is_set() or self.apply():
                    self.macro.toggle()
            elif kind == "calibrate":
                self.calibrate()
            elif kind == "point":
                self.save_point()
        self.status.config(text="Pescando" if self.macro.enabled.is_set() else "Pausado")
        self.root.after(50, self.poll)

    def close(self) -> None:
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
    root = tk.Tk()
    App(root)
    root.mainloop()


if __name__ == "__main__":
    main()
