"""Compra de iscas e frutas: o macro faz os passos na ordem certa?"""

import unittest

import cv2
import numpy as np

import gpo_fishing_macro as engine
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
    """A hotbar, o botao de guardar e o inventario aberto com a tecla (')."""

    BOTAO = (500, 800)

    def __init__(self, fruta_em="", cheio=False, falhas=0, arrasta=True) -> None:
        self.itens = {"1": "vara"} | {tecla: "fruta" for tecla in fruta_em}
        self.mao: str | None = "1"
        self.cheio, self.falhas, self.arrasta = cheio, falhas, arrasta
        self.aberto = False
        self.no_inventario = 0
        self.cliques = 0
        self.pegou: str | None = None
        self.lancou_com: list[str | None] = []
        self.verde = foto("botoes/guardar_fruta")
        self.hotbar_aberta = foto("frutas/hotbar_aberta")
        self.hotbar_fechada = foto("frutas/hotbar_fruta")
        self.inventario = foto("frutas/inventario")

    def lugares(self) -> list[str]:
        """Fechada, a hotbar so mostra os espacos usados."""
        teclas = engine.SLOT_KEYS
        return list(teclas) if self.aberto else [t for t in teclas if t in self.itens]

    def tecla(self, tecla) -> None:
        if tecla == engine.BAG_KEY:
            self.aberto = not self.aberto
        elif tecla in self.itens:
            self.mao = None if self.mao == tecla else tecla

    def clique(self, posicao) -> None:
        self.pegou = None
        for indice, tecla in enumerate(self.lugares()):
            x = 500 + engine.slot_offset(indice, len(self.lugares()))
            if abs(posicao[0] - x) < 30 and abs(posicao[1] - 1040) < 30:
                self.pegou = tecla
                return
        if posicao != self.BOTAO:
            assert not self.aberto, "lancou com o inventario aberto"
            self.lancou_com.append(self.itens.get(self.mao))
        elif self.itens.get(self.mao) == "fruta":
            self.cliques += 1
            if self.falhas:
                self.falhas -= 1
            elif not self.cheio:
                del self.itens[self.mao]
                self.mao = None

    def soltar(self, posicao) -> None:
        x, y = posicao
        if self.pegou and self.aberto and self.arrasta and 660 < x < 850 and 460 < y < 700:
            assert self.itens.pop(self.pegou) == "fruta", "levou o item errado"
            self.no_inventario += 1
        self.pegou = None

    def desenhar(self) -> np.ndarray:
        tela = np.full((1080, 1000, 3), 60, np.uint8)
        lugares = self.lugares()
        for indice, tecla in enumerate(lugares):
            centro = round(500 + engine.slot_offset(indice, len(lugares)))
            item = self.itens.get(tecla)
            origem = {"vara": 361, "fruta": 439}.get(item)
            fonte = self.hotbar_fechada
            if origem is None:
                origem, fonte = 204, self.hotbar_aberta
            tela[995:1070, centro - 35 : centro + 35] = fonte[:, origem - 35 : origem + 35]
        if self.aberto:
            tela[455:561, 150:860] = self.inventario
        if self.itens.get(self.mao) == "fruta":
            tela[785:815, 440:560] = self.verde
        return tela


class TesteFrutas(TesteDoMacro):
    def guardar(self, mochila):
        macro = self.criar_macro(
            MouseFalso(mochila.clique, mochila.soltar), TecladoFalso(mochila.tecla),
            fruit_enabled=True,
            bait_points=em_pontos({"armazenar": mochila.BOTAO}, 1000, 1080),
        )
        macro.cast_point = (700, 100)
        self.tela = TelaFalsa(1000, 1080, mochila.desenhar)
        macro.recast(self.tela)
        return macro

    def test_le_a_hotbar_nas_fotos(self):
        certo = {
            "hotbar_so_vara": [False], "hotbar_so_vara_noite": [False],
            "hotbar_fruta": [False, True], "hotbar_aberta": [False, True] + [False] * 8,
        }
        for nome, espacos in certo.items():
            for escala in (1, 2 / 3, 4 / 3):  # 1080p, 720p e 1440p
                with self.subTest(foto=nome, escala=escala):
                    imagem = cv2.resize(
                        foto(f"frutas/{nome}"), None, fx=escala, fy=escala,
                        interpolation=cv2.INTER_AREA,
                    )
                    imagem = cv2.resize(imagem, (800, 75))
                    self.assertEqual(engine.hotbar_slots(imagem), espacos)

    def test_solta_depois_do_ultimo_item(self):
        lugar = engine.free_bag_places(foto("frutas/inventario"))[0]
        self.assertEqual(lugar, (197, 508))  # Os 6 primeiros estao ocupados.

    def test_guarda_a_fruta_e_pega_a_vara(self):
        for espaco in "23":
            with self.subTest(espaco=espaco):
                mochila = Mochila(espaco)
                macro = self.guardar(mochila)
                self.assertNotIn(espaco, mochila.itens)
                self.assertEqual(mochila.lancou_com, ["vara"])
                self.assertEqual((macro.fruits_dropped, macro.fruits_stored), (1, 1))
                mochila.itens["2"] = "fruta"  # Dropou outra.
                macro.recast(self.tela)
                self.assertEqual((macro.fruits_dropped, macro.fruits_stored), (2, 2))
                self.assertEqual(macro.config["fruits_total"], 2)

    def test_fruta_que_ja_estava_na_hotbar_nao_e_drop(self):
        mochila = Mochila()
        macro = self.guardar(mochila)
        mochila.itens["2"] = "fruta"  # Voce colocou antes de apertar F6.
        macro.recast(self.tela, starting=True)
        self.assertEqual((macro.fruits_dropped, macro.fruits_stored), (0, 1))
        self.assertEqual(macro.config["fruits_total"], 0)
        mochila.itens["2"] = "fruta"  # Esta dropou pescando.
        macro.recast(self.tela)
        self.assertEqual((macro.fruits_dropped, macro.fruits_stored), (1, 2))

    def test_guarda_uma_foto_de_cada_fruta_contada(self):
        mochila = Mochila("2")
        macro = self.guardar(mochila)
        self.assertEqual(list(engine.ROOT.glob("diagnostico/dropou_*.png")), [])
        macro.config["save_diagnostics"] = True
        mochila.itens["2"] = "fruta"
        macro.recast(self.tela)
        self.assertEqual(len(list(engine.ROOT.glob("diagnostico/dropou_*.png"))), 1)

    def test_espaco_vazio_continua_pescando(self):
        mochila = Mochila()
        macro = self.guardar(mochila)
        self.assertEqual(mochila.lancou_com, ["vara"])
        self.assertEqual((macro.fruits_dropped, macro.fruits_stored), (0, 0))

    def test_clique_que_falha_tenta_ate_3_vezes(self):
        mochila = Mochila("2", falhas=2)
        macro = self.guardar(mochila)
        self.assertEqual((mochila.cliques, macro.fruits_stored), (3, 1))
        self.assertEqual(mochila.no_inventario, 0)

    def test_fruta_recusada_vai_para_o_inventario(self):
        for espaco in "23":
            with self.subTest(espaco=espaco):
                mochila = Mochila(espaco, cheio=True)
                macro = self.guardar(mochila)
                self.assertEqual(mochila.cliques, 3)
                self.assertEqual(mochila.no_inventario, 1, self.mensagens)
                self.assertEqual(mochila.itens, {"1": "vara"})
                self.assertFalse(mochila.aberto, "deixou o inventario aberto")
                self.assertEqual(mochila.lancou_com, ["vara"])
                self.assertEqual((macro.fruits_dropped, macro.fruits_bagged), (1, 1))

    def test_arrasto_que_falha_nao_para_a_pesca(self):
        mochila = Mochila("2", cheio=True, arrasta=False)
        macro = self.guardar(mochila)
        self.assertFalse(mochila.aberto, "deixou o inventario aberto")
        for _ in range(engine.FRUIT_RETRY_CASTS):
            macro.recast(self.tela)
        self.assertEqual(mochila.cliques, 3, "insistiu antes da hora")
        mochila.arrasta = True
        macro.recast(self.tela)
        self.assertEqual(mochila.no_inventario, 1)
        self.assertEqual(macro.fruits_dropped, 1, "contou a mesma fruta duas vezes")
        self.assertEqual(set(mochila.lancou_com), {"vara"})

    def test_inventario_esquecido_aberto_e_fechado(self):
        mochila = Mochila()
        mochila.aberto = True
        self.guardar(mochila)
        self.assertFalse(mochila.aberto)
        self.assertEqual(mochila.lancou_com, ["vara"])


if __name__ == "__main__":
    unittest.main()
