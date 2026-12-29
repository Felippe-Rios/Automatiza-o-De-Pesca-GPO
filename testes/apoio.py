"""Pecas falsas usadas pelos testes: relogio, mouse, teclado e tela.

Com elas o macro "joga" sem o jogo aberto e sem mexer no seu mouse.
"""

from __future__ import annotations

import contextlib
import tempfile
import time as real_time
import unittest
from pathlib import Path
from unittest import mock

import cv2
import numpy as np

import gpo_fishing_macro as engine

FOTOS = Path(__file__).resolve().parent / "fotos"


def foto(nome: str) -> np.ndarray:
    """Abre uma foto da pasta testes/fotos (funciona com acento no caminho)."""
    dados = np.fromfile(FOTOS / f"{nome}.png", np.uint8)
    return cv2.imdecode(dados, cv2.IMREAD_COLOR)


class RelogioFalso:
    """Esperar 10 segundos aqui so soma 10 em um numero."""

    strftime = staticmethod(real_time.strftime)

    def __init__(self) -> None:
        self.agora = 100.0
        self.data = 1_800_000.0  # Hora do computador quando agora = 0.

    def monotonic(self) -> float:
        # Cada consulta gasta um pouquinho, para nenhum laco ficar preso.
        self.agora += 0.0001
        return self.agora

    def time(self) -> float:
        return self.data + self.agora

    def sleep(self, segundos: float) -> None:
        self.agora += segundos


class MouseFalso:
    """Anota os cliques em vez de clicar.

    Imita o Roblox: depois de um salto do mouse, o jogo so percebe o lugar novo
    com um movimento pequeno (nudge_mouse). Sem ele, clica no lugar antigo.
    """

    def __init__(self, ao_clicar=None, ao_soltar=None) -> None:
        self.ao_soltar = ao_soltar
        self.ao_rolar = None
        self.position = (0, 0)
        self.visto_pelo_jogo: tuple[int, int] | None = None
        self.ao_clicar = ao_clicar

    def press(self, _botao) -> None:
        if self.ao_clicar is not None:
            self.ao_clicar(self.visto_pelo_jogo or self.position)

    def scroll(self, _dx, dy) -> None:
        if self.ao_rolar is not None:
            self.ao_rolar(dy)

    def mexer(self) -> None:
        self.visto_pelo_jogo = self.position

    def release(self, _botao) -> None:
        if self.ao_soltar is not None:
            self.ao_soltar(self.visto_pelo_jogo or self.position)


class TecladoFalso:
    """Anota as teclas em vez de digitar."""

    def __init__(self, ao_apertar=None) -> None:
        self.ao_apertar = ao_apertar

    def press(self, tecla) -> None:
        if self.ao_apertar is not None:
            self.ao_apertar(tecla)

    def release(self, _tecla) -> None:
        pass

    @contextlib.contextmanager
    def pressed(self, tecla):
        self.press(tecla)
        yield


class TelaFalsa:
    """Entrega ao macro o desenho que o teste quiser, como se fosse a tela."""

    def __init__(self, largura: int, altura: int, desenhar) -> None:
        tela = {"left": 0, "top": 0, "width": largura, "height": altura}
        self.monitors = [tela, tela]
        self.desenhar = desenhar

    def grab(self, caixa: dict) -> np.ndarray:
        topo, esquerda = caixa["top"], caixa["left"]
        return self.desenhar()[
            topo : topo + caixa["height"], esquerda : esquerda + caixa["width"]
        ]


class TesteDoMacro(unittest.TestCase):
    """Base dos testes que ligam o macro: troca o que e real pelo falso."""

    def setUp(self) -> None:
        self.relogio = RelogioFalso()
        self.mensagens: list[str] = []
        pasta = tempfile.TemporaryDirectory()
        self.addCleanup(pasta.cleanup)
        trocas = (
            ("time", self.relogio),
            ("nudge_mouse", lambda: self.mouse.mexer()),
            ("ROOT", Path(pasta.name)),
            ("print", lambda *partes: self.mensagens.append(" ".join(map(str, partes)))),
        )
        for nome, falso in trocas:
            troca = mock.patch.object(engine, nome, falso, create=True)
            troca.start()
            self.addCleanup(troca.stop)

    def criar_macro(self, mouse=None, teclado=None, **ajustes) -> engine.FishingMacro:
        config = engine.DEFAULT_CONFIG | {
            "frame_log": False, "save_diagnostics": False, "bait_points": {},
        } | ajustes
        macro = engine.FishingMacro(config)
        self.mouse = macro.mouse_controller = mouse or MouseFalso()
        macro.keys = teclado or TecladoFalso()
        macro.last_log = float("inf")  # Sem as linhas de cada quadro.
        macro.enabled.set()
        return macro
