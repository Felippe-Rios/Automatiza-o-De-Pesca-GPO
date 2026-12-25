"""Calibracao: o segundo F8 salva a caixa azul, sem depender do teclado do jogo?"""

import queue
import tempfile
import threading
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

import gpo_app
import gpo_fishing_macro as engine


class JanelaFalsa(mock.MagicMock):
    """Guarda o que a janela agendou com after(), sem abrir nada na tela."""

    def after(self, _espera, funcao, *_args):
        self.agendado = funcao

    def destroy(self):
        self.aberta = False

    def winfo_exists(self):
        return self.aberta


class TesteCaixaAzul(unittest.TestCase):
    def calibrar(self, area, voltas=5, apertar=True):
        janela = JanelaFalsa()
        janela.aberta, janela.agendado = True, None
        self.tela = mock.MagicMock()
        confirmar = threading.Event()

        def esperar(_janela):
            if apertar:
                confirmar.set()
            for _ in range(voltas):
                if janela.aberta and janela.agendado:
                    janela.agendado()

        pai = SimpleNamespace(wait_window=esperar)
        config = engine.DEFAULT_CONFIG | {"minigame_area": area}
        with tempfile.TemporaryDirectory() as pasta, \
                mock.patch.object(engine, "CONFIG_PATH", Path(pasta) / "c.json"), \
                mock.patch.object(engine.mss, "mss") as mss, \
                mock.patch("tkinter.Toplevel", return_value=janela), \
                mock.patch("tkinter.Canvas", return_value=self.tela):
            mss.return_value.__enter__.return_value.monitors = [
                None, {"width": 1920, "height": 1080}
            ]
            novo = engine.calibrate_area(config, pai, confirmar)
        return novo, janela

    def test_f8_salva(self):
        novo, janela = self.calibrar([0.5, 0.3, 0.08, 0.4])
        self.assertTrue(novo["area_calibrated"])
        self.assertFalse(janela.aberta)

    def test_sem_f8_continua_aberta(self):
        novo, janela = self.calibrar([0.5, 0.3, 0.08, 0.4], apertar=False)
        self.assertIsNone(novo)
        self.assertTrue(janela.aberta)

    def test_caixa_pequena_explica_e_continua_aberta(self):
        novo, janela = self.calibrar([0.995, 0.3, 0.08, 0.4])  # Quase fora da tela.
        self.assertIsNone(novo)
        self.assertTrue(janela.aberta)
        textos = [c.kwargs["text"] for c in self.tela.create_text.call_args_list]
        self.assertIn("pequena", textos[-1])


    def test_depois_do_esc_nao_rouba_o_proximo_f8(self):
        novo, janela = self.calibrar([0.5, 0.3, 0.08, 0.4], apertar=False)
        teclas = dict(chamada.args for chamada in janela.bind.call_args_list)
        teclas["<Escape>"]()
        self.assertFalse(janela.aberta)
        verificar, janela.agendado = janela.agendado, None
        verificar()
        self.assertIsNone(janela.agendado, "continuou verificando depois de fechar")


class TesteTeclaF8(unittest.TestCase):
    def test_segundo_f8_salva_e_nao_reabre(self):
        """Com a caixa aberta, a fila de teclas do macro precisa continuar andando."""
        agenda = []
        app = SimpleNamespace(
            events=queue.Queue(), confirm=threading.Event(), config={}, guide=None,
            macro=mock.MagicMock(calibrating=threading.Event()),
            root=SimpleNamespace(after=lambda _ms, funcao: agenda.append(funcao)),
            cancel_countdown=lambda: None, refresh_status=lambda: None,
        )
        app.poll = lambda: gpo_app.App.poll(app)
        app.calibrate = lambda: gpo_app.App.calibrate(app)
        aberturas = []

        def caixa(_config, _root, confirmar):
            aberturas.append(1)
            self.assertFalse(confirmar.is_set(), "abriu ja confirmada")
            app.events.put(("calibrate", None))  # O segundo F8.
            for _ in range(6):
                if agenda and not confirmar.is_set():
                    agenda.pop(0)()
            self.assertTrue(confirmar.is_set(), "o segundo F8 nao chegou")

        with mock.patch.object(engine, "calibrate_area", caixa):
            app.events.put(("calibrate", None))
            agenda.append(app.poll)
            for _ in range(6):
                agenda.pop(0)()
        self.assertEqual(len(aberturas), 1, "abriu a calibracao de novo")


if __name__ == "__main__":
    unittest.main()
