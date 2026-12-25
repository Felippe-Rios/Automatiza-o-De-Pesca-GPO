"""O macro usa sempre a melhor isca e troca quando ela acaba?"""

import unittest

import numpy as np

import gpo_fishing_macro as engine
from testes.apoio import MouseFalso, TecladoFalso, TelaFalsa, TesteDoMacro, foto
from testes.test_compra_e_frutas import LojaDeIscas, em_pontos

ALTURA_DA_LINHA = 38
TOPOS = {"lendaria": 16, "rara": 55, "comum": 94}  # Dentro da foto das tres iscas.


class TesteLista(unittest.TestCase):
    def ler(self, nome):
        return [(b.kind, b.selected) for b in engine.find_baits(foto(f"iscas/{nome}"))]

    def test_le_as_tres_iscas(self):
        self.assertEqual(
            self.ler("tres_iscas"),
            [("lendaria", False), ("rara", False), ("comum", False)],
        )

    def test_ve_qual_esta_escolhida(self):
        for nome in ("comum_escolhida_dia", "comum_escolhida_noite"):
            with self.subTest(foto=nome):
                self.assertEqual(self.ler(nome), [("comum", True)])

    def test_sem_lista_na_tela(self):
        self.assertEqual(self.ler("conversa_aberta"), [])

    def test_aviso_vermelho(self):
        self.assertTrue(engine.is_bait_warning(foto("iscas/aviso_vermelho")))
        self.assertFalse(engine.is_bait_warning(foto("iscas/outro_aviso")))


class PescaFalsa(LojaDeIscas):
    """Cada lancamento gasta uma isca; sem isca escolhida aparece o aviso."""

    def __init__(self, ordem=engine.BAIT_KINDS, clique_funciona=True, **iscas) -> None:
        super().__init__()
        self.iscas, self.ordem = iscas, ordem
        self.clique_funciona = clique_funciona
        self.escolhida: str | None = None
        self.usadas: list[str | None] = []
        self.cliques_na_lista = 0
        self.lista = foto("iscas/tres_iscas")
        self.vermelho = foto("iscas/aviso_vermelho")

    def na_lista(self) -> list[str]:
        return [tipo for tipo in self.ordem if self.iscas.get(tipo)]

    def clique(self, posicao) -> None:
        x, y = posicao
        linha = (y - 781) // 39
        if self.passo == "normal" and x == 500 and 781 <= y < 781 + 39 * len(self.na_lista()):
            self.cliques_na_lista += 1
            tipo = self.na_lista()[linha]
            if self.clique_funciona:  # Clicar de novo desmarca.
                self.escolhida = None if self.escolhida == tipo else tipo
            return
        antes = self.compradas
        super().clique(posicao)
        if self.compradas != antes:
            self.iscas["comum"] = self.iscas.get("comum", 0) + self.compradas
        if self.feito[-1] == "lancar":
            self.usadas.append(self.escolhida)
            if self.escolhida:
                self.iscas[self.escolhida] -= 1
                if not self.iscas[self.escolhida]:
                    self.escolhida = None

    def desenhar(self) -> np.ndarray:
        tela = super().desenhar()
        if self.passo != "normal":
            return tela
        for posicao, tipo in enumerate(self.na_lista()):
            topo = 781 + 39 * posicao
            origem = TOPOS[tipo]
            tela[topo : topo + ALTURA_DA_LINHA, 370:630] = self.lista[
                origem : origem + ALTURA_DA_LINHA
            ]
            if tipo == self.escolhida:
                tela[topo + 1 : topo + 3, 375:625] = (0, 220, 255)
                tela[topo + 35 : topo + 37, 375:625] = (0, 220, 255)
        if self.usadas and self.usadas[-1] is None:
            tela[118:178, 370:630] = self.vermelho
        return tela


class TesteMelhorIsca(TesteDoMacro):
    def preparar(self, pesca, **ajustes):
        ajustes = {"best_bait_enabled": True, "bait_amount": 5} | ajustes
        macro = self.criar_macro(
            MouseFalso(pesca.clique), TecladoFalso(pesca.tecla),
            bait_points=em_pontos(pesca.LUGARES, 1000, 1080), **ajustes,
        )
        macro.cast_point = (700, 100)
        return macro, TelaFalsa(1000, 1080, pesca.desenhar)

    def esperar(self, macro, tela, segundos):
        fim = self.relogio.agora + segundos
        while self.relogio.agora < fim and macro.enabled.is_set():
            macro.tick(tela)
            self.relogio.sleep(0.05)

    def test_desce_da_melhor_para_a_pior(self):
        for ordem in (engine.BAIT_KINDS, engine.BAIT_KINDS[::-1]):
            with self.subTest(ordem=ordem):
                pesca = PescaFalsa(ordem, lendaria=2, rara=3, comum=2)
                macro, tela = self.preparar(pesca)
                for _ in range(7):
                    macro.recast(tela)
                self.assertEqual(
                    pesca.usadas, ["lendaria"] * 2 + ["rara"] * 3 + ["comum"] * 2
                )
                self.assertEqual(pesca.cliques_na_lista, 3, "so clica para trocar")

    def test_troca_a_comum_escolhida_pela_melhor(self):
        pesca = PescaFalsa(rara=1, comum=9)
        pesca.escolhida = "comum"
        macro, tela = self.preparar(pesca)
        macro.recast(tela)
        self.assertEqual(pesca.usadas, ["rara"])

    def test_opcao_desligada_nao_mexe_na_lista(self):
        pesca = PescaFalsa(lendaria=1, comum=9)
        pesca.escolhida = "comum"
        macro, tela = self.preparar(pesca, best_bait_enabled=False)
        macro.recast(tela)
        self.assertEqual((pesca.usadas, pesca.cliques_na_lista), (["comum"], 0))

    def test_aviso_vermelho_escolhe_sem_esperar(self):
        pesca = PescaFalsa(rara=2)
        macro, tela = self.preparar(pesca)
        macro.click_cast()  # Lancou sem isca: o aviso aparece.
        self.esperar(macro, tela, 5)
        self.assertEqual(pesca.usadas, [None, "rara"])

    def test_acabaram_todas_compra_mais(self):
        pesca = PescaFalsa(comum=1)
        macro, tela = self.preparar(pesca, bait_enabled=True)
        macro.recast(tela)
        macro.recast(tela)
        self.esperar(macro, tela, 11)
        self.assertEqual(pesca.compradas, 5)
        self.assertEqual(pesca.usadas, ["comum", None, "comum"], self.mensagens)
        self.assertTrue(macro.enabled.is_set())

    def test_acabaram_todas_continua_tentando(self):
        pesca = PescaFalsa()
        macro, tela = self.preparar(pesca)
        macro.recast(tela)
        self.esperar(macro, tela, 5)
        self.assertTrue(macro.enabled.is_set())
        self.assertEqual(self.mensagens.count("As iscas acabaram. Continuo tentando."), 1)
        pesca.iscas["rara"] = 1  # Voce conseguiu uma isca: volta sozinho.
        self.esperar(macro, tela, 20)
        self.assertIn("rara", pesca.usadas)

    def test_clique_que_nao_funciona_nao_pausa(self):
        pesca = PescaFalsa(rara=2, clique_funciona=False)
        macro, tela = self.preparar(pesca)
        macro.recast(tela)
        self.esperar(macro, tela, 30)
        self.assertTrue(macro.enabled.is_set())
        pesca.clique_funciona = True
        self.esperar(macro, tela, 30)
        self.assertIn("rara", pesca.usadas)


if __name__ == "__main__":
    unittest.main()
