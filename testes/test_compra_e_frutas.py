"""Compra de iscas e frutas: o macro faz os passos na ordem certa?"""

import unittest

import numpy as np

from testes.apoio import MouseFalso, TecladoFalso, TelaFalsa, TesteDoMacro, foto

VERDE, VERMELHO = (0, 255, 170), (0, 0, 255)


def em_pontos(lugares, largura, altura):
    """Pixels para fracoes da tela, como a configuracao guarda."""
    return {nome: [x / largura, y / altura] for nome, (x, y) in lugares.items()}


class LojaDeIscas:
    LUGARES = {
        "sim": (400, 900), "quantidade": (500, 905),
        "comprar": (410, 950), "cancelar": (590, 950),
    }

    def __init__(self, cheio=False, abre=True) -> None:
        self.cheio, self.abre = cheio, abre
        self.passo = "normal"
        self.digitado = ""
        self.compradas = 0
        self.feito: list[str] = []

    def tecla(self, tecla) -> None:
        if tecla == "e" and self.abre:
            self.passo = "conversa"
        elif str(tecla).isdigit():
            self.digitado += tecla
            self.feito.append(f"digitou {tecla} em {self.passo}")

    def clique(self, posicao) -> None:
        nome = next((n for n, p in self.LUGARES.items() if p == posicao), "lancar")
        self.feito.append(nome)
        if nome == "sim" and self.passo == "conversa":
            self.passo = "janela"
        elif nome == "comprar" and self.passo == "janela" and not self.cheio:
            self.compradas, self.passo = int(self.digitado), "fim"
        elif nome == "cancelar" and self.passo == "janela":
            self.passo = "fim"
        elif nome == "quantidade" and self.passo == "fim":
            self.passo = "normal"

    def desenhar(self) -> np.ndarray:
        tela = np.full((1080, 1000, 3), 40, np.uint8)
        if self.passo == "janela":
            tela[945:955, 395:425] = VERDE
            tela[945:955, 575:605] = VERMELHO
        return tela


class TesteCompra(TesteDoMacro):
    def comprar(self, loja, quantidade=50):
        macro = self.criar_macro(
            MouseFalso(loja.clique), TecladoFalso(loja.tecla),
            bait_enabled=True, bait_amount=quantidade,
            bait_points=em_pontos(loja.LUGARES, 1000, 1080),
        )
        macro.cast_point = (700, 100)
        macro.casts_since_buy = 50
        macro.recast(TelaFalsa(1000, 1080, loja.desenhar))
        return macro

    def test_compra_a_quantidade_e_volta_a_pescar(self):
        loja = LojaDeIscas()
        macro = self.comprar(loja)
        self.assertEqual(loja.compradas, 50)
        self.assertEqual(loja.passo, "normal")
        self.assertEqual(loja.feito[-1], "lancar")
        self.assertEqual(macro.state, "WAIT_BITE")

    def test_inventario_cheio_cancela_e_volta_a_pescar(self):
        loja = LojaDeIscas(cheio=True)
        macro = self.comprar(loja)
        self.assertEqual(loja.compradas, 0)
        self.assertIn("cancelar", loja.feito)
        self.assertEqual(macro.state, "WAIT_BITE")

    def test_sem_a_janela_pausa_e_nao_digita(self):
        """Digitar fora da janela trocaria o item da mao."""
        loja = LojaDeIscas(abre=False)
        macro = self.comprar(loja)
        self.assertFalse(macro.enabled.is_set())
        self.assertEqual(loja.digitado, "")
        self.assertNotIn("lancar", loja.feito)


class Mochila:
    BOTAO = (500, 800)

    def __init__(self, espaco_2=None, cheio=False) -> None:
        self.itens = {"1": "vara", "2": espaco_2}
        self.mao, self.cheio = "vara", cheio
        self.lancou_com: list[str | None] = []
        self.verde = foto("botoes/guardar_fruta")

    def tecla(self, tecla) -> None:
        item = self.itens.get(tecla)
        if item:
            self.mao = None if self.mao == item else item

    def clique(self, posicao) -> None:
        if posicao != self.BOTAO:
            self.lancou_com.append(self.mao)
        elif self.mao == "fruta" and not self.cheio:
            self.mao = self.itens["2"] = None

    def desenhar(self) -> np.ndarray:
        tela = np.full((1080, 1000, 3), 40, np.uint8)
        if self.mao == "fruta":
            tela[785:815, 440:560] = self.verde
        return tela


class TesteFrutas(TesteDoMacro):
    def guardar(self, mochila):
        macro = self.criar_macro(
            MouseFalso(mochila.clique), TecladoFalso(mochila.tecla), fruit_enabled=True,
            bait_points=em_pontos({"armazenar": mochila.BOTAO}, 1000, 1080),
        )
        macro.cast_point = (700, 100)
        macro.recast(TelaFalsa(1000, 1080, mochila.desenhar))
        return macro

    def test_guarda_a_fruta_e_pega_a_vara(self):
        mochila = Mochila("fruta")
        macro = self.guardar(mochila)
        self.assertIsNone(mochila.itens["2"])
        self.assertEqual(mochila.lancou_com, ["vara"])
        self.assertEqual(macro.fruits_stored, 1)

    def test_espaco_vazio_continua_pescando(self):
        mochila = Mochila()
        macro = self.guardar(mochila)
        self.assertEqual(mochila.lancou_com, ["vara"])
        self.assertEqual(macro.fruits_stored, 0)

    def test_armazenamento_cheio_nao_fica_tentando(self):
        mochila = Mochila("fruta", cheio=True)
        macro = self.guardar(mochila)
        self.assertTrue(macro.fruit_blocked)
        self.assertEqual(mochila.lancou_com, ["vara"])


if __name__ == "__main__":
    unittest.main()
