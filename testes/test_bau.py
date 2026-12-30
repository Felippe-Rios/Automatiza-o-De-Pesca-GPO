"""Bau mitico: o macro chega na loja com dinheiro e nunca perde o bau?"""

import unittest
from unittest import mock

import cv2

import gpo_fishing_macro as engine
import gpo_merchant as merchant
from testes.apoio import MouseFalso, TecladoFalso, TelaFalsa, TesteDoMacro
from testes.test_compra_e_frutas import em_pontos
from testes.test_mercante import AGUA, LARGURA, LEITOR, JogoComMercante
from testes.test_raridades import AMARELO, LUGARES, ListaDePeixes, lista

PRECO = 2_532
# Nas fotos nao ha bau mitico: o SP Reset Essence faz o papel dele.
BAU = "SP Reset Essence"


class JogoCompleto:
    """O mercante e o comprador de peixes juntos, com o mesmo dinheiro."""

    def __init__(self, peixes, dinheiro, sem_comprador=False, trava=False, **loja) -> None:
        self.loja = JogoComMercante(**loja)
        self.peixes = ListaDePeixes(peixes, dinheiro=dinheiro, quantidade=5)
        self.sem_comprador, self.trava = sem_comprador, trava
        self.ordem: list[str] = []
        self.preco = PRECO

    def tecla(self, tecla) -> None:
        if tecla == "t":
            assert self.loja.janela is None, "falou com o comprador com a loja aberta"
            self.ordem.append("vender")
            if not self.sem_comprador:
                self.peixes.tecla(tecla)
        else:
            self.loja.tecla(tecla)

    def rolar(self, dy) -> None:
        (self.loja if self.peixes.passo == "normal" else self.peixes).rolar(dy)

    def clique(self, posicao) -> None:
        if self.peixes.passo != "normal":
            if not (self.trava and self.peixes.passo == "confirmacao"):
                self.peixes.clique(posicao)
            return
        antes, comprados = self.loja.janela, self.loja.comprados
        self.loja.aceita = self.peixes.dinheiro >= self.preco
        self.loja.clique(posicao)
        if antes is None and self.loja.janela == "loja":
            self.ordem.append("loja")
        if self.loja.comprados > comprados:
            self.ordem.append("comprou")
            self.peixes.dinheiro -= self.preco

    def desenhar(self):
        if self.peixes.passo != "normal":
            return self.peixes.desenhar()
        tela = self.loja.desenhar()
        texto = "1,000,000 [MAX]" if self.peixes.cheio() else f"{self.peixes.dinheiro:,}"
        cv2.putText(tela, texto, (72, 852), cv2.FONT_HERSHEY_DUPLEX, 0.65, AMARELO, 1,
                    cv2.LINE_AA)
        return tela


@unittest.skipUnless(LEITOR.ready(), "este Windows nao tem leitor de texto")
class TesteBau(TesteDoMacro):
    def setUp(self) -> None:
        super().setUp()
        troca = mock.patch.object(merchant, "CHEST", BAU)
        troca.start()
        self.addCleanup(troca.stop)

    def pescar(self, jogo, **ajustes):
        macro = self.criar_macro(
            MouseFalso(jogo.clique), TecladoFalso(jogo.tecla),
            **({"merchant_enabled": True, "merchant_items": {BAU: 1}, "sell_enabled": True,
                "sell_rarities": ["comum"], "bait_points": em_pontos(LUGARES, LARGURA, 1080)}
               | ajustes),
        )
        macro.mouse_controller.ao_rolar = jogo.rolar
        macro.reader = LEITOR
        macro.cast_point = AGUA
        self.tela = TelaFalsa(LARGURA, 1080, jogo.desenhar)
        macro.recast(self.tela)
        self.assertTrue(macro.enabled.is_set(), self.mensagens)
        return macro

    def sobrou(self, jogo):
        return {raridade: jogo.peixes.quantos[raridade, preco]
                for raridade, preco in jogo.peixes.peixes}

    def test_bau_sem_dinheiro_vende_guardado_e_volta(self):
        """Vai ate 1 milhao com o minimo de peixes e guarda os mais valiosos."""
        jogo = JogoCompleto(lista(lendaria=1, roxa=1, rara=1), 995_000)
        jogo.preco = 999_000
        macro = self.pescar(jogo)
        self.assertEqual(jogo.ordem, ["vender", "loja", "vender", "loja", "comprou"], self.mensagens)
        self.assertEqual(self.sobrou(jogo), {"lendaria": 5, "roxa": 5, "rara": 3})
        self.assertEqual(jogo.peixes.dinheiro, 1_000)
        self.assertEqual((macro.items_bought, macro.shops_visited), (1, 1))
        self.assertEqual(jogo.loja.lancou_com, ["vara"])

    def test_vende_ate_os_lendarios_se_for_preciso(self):
        jogo = JogoCompleto(lista(lendaria=3, roxa=1, rara=1), 1_000)
        self.pescar(jogo)
        self.assertEqual(jogo.ordem[-1], "comprou", self.mensagens)
        self.assertEqual(jogo.peixes.peixes, [])

    def test_escolhidos_bastam_e_guardados_ficam(self):
        jogo = JogoCompleto(lista(lendaria=1, comum=2), 1_000)  # Ja da para o bau.
        self.pescar(jogo)
        self.assertEqual(jogo.ordem, ["vender", "loja", "comprou"], self.mensagens)
        self.assertEqual(self.sobrou(jogo), {"lendaria": 5})

    def test_guardados_so_saem_quando_pode(self):
        for nome, ajustes in (
            ("opcao desligada", {"merchant_sell_any": False}),
            ("modo teste", {"merchant_test": True}),
            ("bau nao marcado", {"merchant_items": {"Dark Root": 1}}),
        ):
            with self.subTest(nome):
                jogo = JogoCompleto(lista(lendaria=1, rara=1), 1_000)
                self.pescar(jogo, **ajustes)
                self.assertEqual(self.sobrou(jogo), {"lendaria": 5, "rara": 5}, self.mensagens)
                self.assertEqual(jogo.ordem, ["vender", "loja"])

    def test_bau_esgotado_nao_gasta_os_guardados(self):
        jogo = JogoCompleto(lista(rara=1), 1_000, estoque=0)
        with mock.patch.object(merchant, "sold_out", return_value=True):
            self.pescar(jogo)
        self.assertEqual(self.sobrou(jogo), {"rara": 5}, self.mensagens)

    def test_sem_peixe_nao_fica_preso(self):
        jogo = JogoCompleto([], 1_000)
        self.pescar(jogo)
        self.assertEqual(jogo.ordem, ["vender", "loja", "vender", "loja"], self.mensagens)
        self.assertEqual(jogo.loja.lancou_com, ["vara"])

    def test_enche_antes_da_loja_e_segura_a_isca(self):
        self.relogio.data += 1800 - 200  # Faltam 100 segundos para o mercante.
        jogo = JogoCompleto(lista(lendaria=1, comum=2), 990_000)
        with mock.patch.object(engine.FishingMacro, "buy_bait",
                               lambda _macro, _tela: jogo.ordem.append("isca")):
            macro = self.pescar(jogo, bait_enabled=True, bait_every_casts=1)
            self.assertEqual(jogo.ordem, ["vender"], self.mensagens)
            macro.recast(self.tela)
            self.assertEqual(jogo.ordem, ["vender"], "vendeu ou comprou isca antes da loja")
            self.relogio.agora += 140
            macro.recast(self.tela)
        self.assertEqual(jogo.ordem[1:], ["vender", "loja", "comprou", "isca"], self.mensagens)

    def test_dinheiro_cheio_vai_direto_para_a_loja(self):
        jogo = JogoCompleto(lista(lendaria=1, comum=1), 1_000_000)
        self.pescar(jogo)
        self.assertEqual(jogo.ordem, ["loja", "comprou"], self.mensagens)

    def test_problema_na_venda_nao_perde_a_loja(self):
        for problema in ({"sem_comprador": True}, {"trava": True}):
            with self.subTest(**problema):
                jogo = JogoCompleto(lista(comum=1), 5_000, **problema)
                original = jogo.peixes.clique
                if "trava" in problema:  # Fechar a lista tambem fecha a confirmacao.
                    fecha = lambda p: setattr(jogo.peixes, "passo", "normal") or original
                    with mock.patch.object(engine.FishingMacro, "leave_buyer",
                                           lambda _m, _t: fecha(None)):
                        self.pescar(jogo)
                else:
                    self.pescar(jogo)
                self.assertEqual(jogo.ordem, ["vender", "loja", "comprou"], self.mensagens)

    def test_bau_vem_antes_dos_outros_itens(self):
        jogo = JogoCompleto([], 1_000_000)
        passadas = []
        original = engine.FishingMacro.buy_from_list

        def anota(macro, tela, limites, nomes, photos):
            passadas.append(list(limites))
            return original(macro, tela, limites, nomes, photos)

        with mock.patch.object(engine.FishingMacro, "buy_from_list", anota):
            self.pescar(jogo, merchant_items={"Dark Root": 1, BAU: 1})
        self.assertEqual(passadas, [[BAU], ["Dark Root"]])


if __name__ == "__main__":
    unittest.main()
