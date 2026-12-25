"""Muitos lancamentos sem mordida: o macro avisa, tira foto e nao se pausa?"""

import unittest
from unittest import mock

import numpy as np

import gpo_fishing_macro as engine
from testes.apoio import MouseFalso, TelaFalsa, TesteDoMacro


class TesteSemMordida(TesteDoMacro):
    def setUp(self) -> None:
        super().setUp()
        self.lancamentos = 0
        self.tela = TelaFalsa(1000, 1080, lambda: np.full((1080, 1000, 3), 40, np.uint8))

    def lancou(self, _posicao) -> None:
        self.lancamentos += 1

    def pescar(self, **ajustes):
        macro = self.criar_macro(
            MouseFalso(self.lancou), **{"save_diagnostics": True} | ajustes
        )
        macro.cast_point = (700, 100)
        macro.tick(self.tela)  # Primeiro lancamento.
        return macro

    def sem_mordida(self, macro, vezes) -> None:
        for _ in range(vezes):
            self.relogio.sleep(macro.config["bite_wait_seconds"])
            macro.tick(self.tela)

    def fisgar(self, macro) -> None:
        with mock.patch.object(macro, "minigame_visible", return_value=True):
            macro.tick(self.tela)
        self.assertEqual(macro.state, "REELING")
        macro.recast(self.tela)

    def avisos(self) -> int:
        return sum("sem mordida" in texto for texto in self.mensagens)

    def fotos(self) -> int:
        return len(list(engine.ROOT.glob("diagnostico/sem_mordida_*.png")))

    def test_avisa_na_decima_vez_e_continua_lancando(self):
        macro = self.pescar()
        self.sem_mordida(macro, 9)
        self.assertEqual((self.avisos(), self.fotos()), (0, 0))
        self.sem_mordida(macro, 1)
        self.assertEqual((self.avisos(), self.fotos()), (1, 1), self.mensagens)
        self.sem_mordida(macro, 25)
        self.assertEqual((self.avisos(), self.fotos()), (1, 1), "repetiu o aviso")
        self.assertTrue(macro.enabled.is_set(), "nao pode se pausar")
        self.assertEqual(self.lancamentos, 36)

    def test_peixe_fisgado_zera_a_conta(self):
        macro = self.pescar()
        self.sem_mordida(macro, 9)
        self.fisgar(macro)
        self.sem_mordida(macro, 9)
        self.assertEqual(self.avisos(), 0)
        self.sem_mordida(macro, 1)
        self.assertEqual(self.avisos(), 1)

    def test_ligar_de_novo_zera_a_conta(self):
        macro = self.pescar()
        self.sem_mordida(macro, 9)
        macro.state = "START"
        macro.tick(self.tela)
        self.sem_mordida(macro, 9)
        self.assertEqual(self.avisos(), 0)

    def test_imagens_desligadas_so_avisa(self):
        macro = self.pescar(save_diagnostics=False)
        self.sem_mordida(macro, 10)
        self.assertEqual((self.avisos(), self.fotos()), (1, 0))


if __name__ == "__main__":
    unittest.main()
