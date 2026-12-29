"""A venda termina certo, inclusive quando o dinheiro enche no meio?"""

import unittest
from unittest import mock

import cv2
import numpy as np

import gpo_fishing_macro as engine
import gpo_sale as sale
from testes.apoio import MouseFalso, TecladoFalso, TelaFalsa, TesteDoMacro, foto
from testes.test_compra_e_frutas import em_pontos

AMARELO = (187, 252, 255)
LUGARES = {
    "dinheiro": (100, 950), "claro": (155, 498), "vender_tudo": (297, 217),
    "aceitar": (350, 390), "fechar": (527, 90), "continuar": (341, 768),
}
ULTIMO_PEIXE = (385, 217)


class CompradorFalso:
    """A conversa com o comprador, feita com recortes das telas reais."""

    def __init__(self, peixes, cabem=None, dinheiro_cheio=False, longe=False,
                 confirmacao_trava=False, cliques_ignorados=0) -> None:
        self.peixes = peixes
        self.cabem = cabem  # Quantas vendas ate o dinheiro encher.
        self.dinheiro_cheio = dinheiro_cheio
        self.longe, self.trava = longe, confirmacao_trava
        self.ignorados = cliques_ignorados
        self.vendidos = 0
        self.passo = "normal"
        self.feito: list[str] = []
        self.sorteio = np.random.default_rng(1)
        self.recortes = {
            nome: foto(f"botoes/{nome}") for nome in
            ("claro", "cartao", "ultimo_cartao", "fechar", "pontos", "aceitar")
        }

    def tecla(self, tecla) -> None:
        if tecla == "t" and not self.longe:
            self.passo = "conversa"

    def clique(self, posicao) -> None:
        nome = next((n for n, p in LUGARES.items() if p == posicao), "lancar")
        if posicao == ULTIMO_PEIXE:
            nome = "ultimo_peixe"
        self.feito.append(nome)
        primeiro = "ultimo_peixe" if self.peixes == 1 else "vender_tudo"
        if nome == "claro" and self.passo == "conversa":
            if self.ignorados:
                self.ignorados -= 1
            else:
                self.passo = "lista"
        elif nome == primeiro and self.passo == "lista" and self.peixes:
            self.passo = "confirmacao"
        elif nome == "aceitar" and self.passo == "confirmacao" and not self.trava:
            self.passo = "lista"
            if self.cabem is None or self.vendidos < self.cabem:
                self.vendidos += 1
                self.peixes -= 1
                self.dinheiro_cheio = self.vendidos == self.cabem
        elif nome == "fechar" and self.passo == "lista":
            self.passo = "pontos"
        elif nome == "continuar" and self.passo == "pontos":
            self.passo = "normal"

    @staticmethod
    def colar(tela, recorte, centro, dentro=None) -> None:
        """Cola o recorte com o ponto "dentro" dele em cima do centro."""
        altura, largura = recorte.shape[:2]
        dx, dy = dentro or (largura // 2, altura // 2)
        x, y = centro[0] - dx, centro[1] - dy
        tela[y : y + altura, x : x + largura] = recorte

    def desenhar(self) -> np.ndarray:
        tela = np.full((1080, 1000, 3), 45, np.uint8)
        if self.passo in ("lista", "confirmacao"):
            self.colar(tela, self.recortes["fechar"], LUGARES["fechar"])
            if self.peixes > 1:
                cartao = self.recortes["cartao"].copy()
                cartao[3:27, 98:166] = (90, 60, 40)
                cv2.putText(cartao, str(1000 + 137 * self.peixes), (100, 21),
                            cv2.FONT_HERSHEY_SIMPLEX, 0.55, AMARELO, 2)
                # A borda dos peixes raros fica mudando de cor.
                cartao[:, :8] = self.sorteio.integers(0, 255, (len(cartao), 8, 3))
                self.colar(tela, cartao, LUGARES["vender_tudo"], (127, 81))
            elif self.peixes == 1:
                self.colar(tela, self.recortes["ultimo_cartao"], ULTIMO_PEIXE, (129, 81))
            if self.passo == "confirmacao":
                self.colar(tela, self.recortes["aceitar"], LUGARES["aceitar"])
            return tela  # Com a loja aberta, o jogo esconde o dinheiro.
        if self.passo == "conversa":
            self.colar(tela, self.recortes["claro"], LUGARES["claro"])
        elif self.passo == "pontos":
            self.colar(tela, self.recortes["pontos"], LUGARES["continuar"])
        # O macro mede a largura do numero: 1.000.000 [MAX] e o mais largo.
        for x in range(48, 178 if self.dinheiro_cheio else 123, 7):
            tela[942:958, x : x + 5] = AMARELO
        return tela


class TesteVenda(TesteDoMacro):
    def vender(self, comprador):
        macro = self.criar_macro(
            MouseFalso(comprador.clique), TecladoFalso(comprador.tecla),
            sell_enabled=True, sell_rarities=list(sale.RARITIES),
            bait_points=em_pontos(LUGARES, 1000, 1080),
        )
        macro.reader = mock.Mock(ready=lambda: False)  # Windows sem leitor de texto.
        macro.cast_point = (700, 100)
        macro.casts_since_sell = 50
        macro.recast(TelaFalsa(1000, 1080, comprador.desenhar))
        return macro

    def conferir_que_voltou_a_pescar(self, macro, comprador):
        self.assertEqual(comprador.passo, "normal", self.mensagens)
        self.assertEqual(comprador.feito[-1], "lancar")
        self.assertEqual(macro.state, "WAIT_BITE")
        self.assertTrue(macro.enabled.is_set())

    def test_vende_tudo(self):
        for quantos in (0, 1, 2, 4, 12):
            with self.subTest(peixes=quantos):
                comprador = CompradorFalso(quantos)
                macro = self.vender(comprador)
                self.assertEqual((comprador.vendidos, comprador.peixes), (quantos, 0))
                self.conferir_que_voltou_a_pescar(macro, comprador)

    def test_dinheiro_enche_no_meio_da_venda(self):
        """Uma versao antiga ficava presa clicando no mesmo peixe."""
        for cabem in (0, 1, 3):
            with self.subTest(cabem=cabem):
                comprador = CompradorFalso(6, cabem=cabem)
                macro = self.vender(comprador)
                self.assertEqual(comprador.vendidos, cabem)
                self.assertLessEqual(comprador.feito.count("aceitar"), cabem + 3)
                self.conferir_que_voltou_a_pescar(macro, comprador)

    def test_dinheiro_ja_no_maximo_nem_abre_a_loja(self):
        comprador = CompradorFalso(4, dinheiro_cheio=True)
        self.vender(comprador)
        self.assertEqual(comprador.feito, ["lancar"])

    def test_jogo_ignora_os_primeiros_cliques(self):
        comprador = CompradorFalso(2, cliques_ignorados=2)
        macro = self.vender(comprador)
        self.assertEqual(comprador.vendidos, 2)
        self.conferir_que_voltou_a_pescar(macro, comprador)

    def test_longe_do_comprador_pausa_sem_clicar(self):
        comprador = CompradorFalso(3, longe=True)
        macro = self.vender(comprador)
        self.assertFalse(macro.enabled.is_set())
        self.assertEqual(comprador.feito, [])

    def test_confirmacao_travada_pausa(self):
        comprador = CompradorFalso(3, confirmacao_trava=True)
        macro = self.vender(comprador)
        self.assertFalse(macro.enabled.is_set())
        self.assertNotIn("lancar", comprador.feito)


if __name__ == "__main__":
    unittest.main()
