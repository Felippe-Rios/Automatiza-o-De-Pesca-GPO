"""Venda por raridade: os peixes protegidos ficam mesmo guardados?"""

import unittest
from unittest import mock

import cv2
import numpy as np

import gpo_fishing_macro as engine
import gpo_sale as sale
from gpo_merchant import Reader
from testes.apoio import MouseFalso, TecladoFalso, TelaFalsa, TesteDoMacro, foto
from testes.test_compra_e_frutas import em_pontos

AMARELO = (187, 252, 255)
LUGARES = {
    "dinheiro": (106, 845), "claro": (787, 981), "vender_tudo": (911, 434),
    "aceitar": (833, 558), "fechar": (1147, 305), "continuar": (960, 981),
}
TOPO, FUNDO, LINHA = 350, 756, 111  # A parte da lista que aparece.
CAIXA = sale.LIST_BOX


class ListaDePeixes:
    """O Comprador, com cartoes reais, rolagem e a ordem do jogo."""

    def __init__(self, peixes, cabem=None, passo_da_roda=100, comeca_em=0, recusa=(),
                 conversa_fecha=True, dinheiro=100_000, quantidade=5) -> None:
        # Cada peixe: (raridade, preco). O jogo poe os mais raros primeiro.
        self.peixes = list(peixes)
        self.cabem, self.recusa = cabem, set(recusa)
        self.dinheiro, self.perdido = dinheiro, 0  # Perdido: o que passou de 1 milhao.
        self.quantos = {peixe: quantidade for peixe in self.peixes}
        self.cliques = {"um": 0, "tudo": 0}
        self.vende_um = False
        self.passo_da_roda, self.rolagem = passo_da_roda, comeca_em
        self.camera = 0  # Roda do mouse que a lista nao usou.
        self.vendidos: list[tuple[str, int]] = []
        self.escolhido = None
        self.passo = "normal"
        self.lancou = 0
        self.conversando = False  # O botao "..." junto com a lista.
        self.conversa_fecha = conversa_fecha
        self.recortes = {n: foto(f"botoes/{n}") for n in ("claro", "fechar", "pontos", "aceitar")}
        self.cartoes = {n: foto(f"peixes/{n}") for n in sale.RARITIES}

    def limite(self) -> int:
        linhas = (len(self.peixes) + 1) // 2
        return max(0, linhas * LINHA - (FUNDO - TOPO))

    def cantos(self):
        """Canto da foto de cada peixe, com a rolagem atual."""
        if len(self.peixes) == 1:
            return [(891, 366)]
        self.rolagem = min(self.rolagem, self.limite())
        return [(803 + 176 * (n % 2), 366 + LINHA * (n // 2) - self.rolagem)
                for n in range(len(self.peixes))]

    def rolar(self, dy) -> None:
        nova = min(max(0, self.rolagem - dy * self.passo_da_roda), self.limite())
        if nova == self.rolagem:
            self.camera += dy
        self.rolagem = nova

    def tecla(self, tecla) -> None:
        if tecla == "t":
            self.passo = "conversa"

    def clique(self, posicao) -> None:
        perto = lambda lugar: abs(posicao[0] - lugar[0]) <= 28 and abs(posicao[1] - lugar[1]) <= 10
        if self.passo == "normal":
            self.lancou += 1
        elif self.passo == "conversa" and perto(LUGARES["claro"]):
            self.passo, self.conversando = "lista", True
        elif self.passo == "confirmacao" and perto(LUGARES["aceitar"]):
            self.passo = "lista"
            peixe = self.peixes[self.escolhido]
            if peixe not in self.recusa and not self.cheio():
                quantos = 1 if self.vende_um else self.quantos[peixe]
                self.cliques["um" if self.vende_um else "tudo"] += 1
                total = self.dinheiro + quantos * peixe[1]
                self.dinheiro = min(sale.MAX_MONEY, total)
                self.perdido += total - self.dinheiro
                self.quantos[peixe] -= quantos
                if self.quantos[peixe] == 0:
                    self.vendidos.append(self.peixes.pop(self.escolhido))
        elif self.passo == "lista" and perto(LUGARES["fechar"]):
            self.passo = "pontos" if self.conversando else "normal"
        elif self.passo == "lista" and self.conversando and perto(LUGARES["continuar"]):
            self.conversando = not self.conversa_fecha
        elif self.passo == "lista":
            for n, (x, y) in enumerate(self.cantos()):
                for vende_um, botao in ((False, y + 68), (True, y + 38)):
                    if perto((x + 108, botao)) and TOPO < botao < FUNDO:
                        self.escolhido, self.passo = n, "confirmacao"
                        self.vende_um = vende_um
        elif self.passo == "pontos" and perto(LUGARES["continuar"]):
            self.passo = "normal"

    def cheio(self) -> bool:
        return self.dinheiro >= sale.MAX_MONEY or (
            self.cabem is not None and len(self.vendidos) >= self.cabem)

    @staticmethod
    def colar(tela, recorte, centro) -> None:
        altura, largura = recorte.shape[:2]
        x, y = centro[0] - largura // 2, centro[1] - altura // 2
        tela[y : y + altura, x : x + largura] = recorte

    def desenhar(self) -> np.ndarray:
        tela = np.full((1080, 1920, 3), 45, np.uint8)
        if self.passo in ("lista", "confirmacao"):
            for (raridade, preco), (x, y) in zip(self.peixes, self.cantos()):
                cartao = self.cartoes[raridade].copy()
                cartao[8:32, 92:160] = (90, 60, 40)
                cv2.putText(cartao, str(preco), (96, 28), cv2.FONT_HERSHEY_SIMPLEX,
                            0.5, AMARELO, 2)
                x1, y1, x2, y2 = (n + d for n, d in zip(engine.AMOUNT_BOX, (122, 84) * 2))
                cartao[y1:y2, x1:x2] = 60
                cv2.putText(cartao, f"x{self.quantos[raridade, preco]}", (x1 + 2, y2 - 4),
                            cv2.FONT_HERSHEY_SIMPLEX, 0.45, (255, 255, 255), 2)
                alto, baixo = max(TOPO, y - 16), min(FUNDO, y - 16 + len(cartao))
                if alto < baixo:
                    tela[alto:baixo, x - 14 : x - 14 + cartao.shape[1]] = (
                        cartao[alto - y + 16 : baixo - y + 16])
            self.colar(tela, self.recortes["fechar"], LUGARES["fechar"])
            if self.passo == "confirmacao":
                self.colar(tela, self.recortes["aceitar"], LUGARES["aceitar"])
            if self.conversando:  # A conversa esconde o dinheiro.
                self.colar(tela, self.recortes["pontos"], LUGARES["continuar"])
                return tela
        if self.passo == "conversa":
            self.colar(tela, self.recortes["claro"], LUGARES["claro"])
        elif self.passo == "pontos":
            self.colar(tela, self.recortes["pontos"], LUGARES["continuar"])
        # 1,000,000 [MAX] e o mais largo.
        texto = "1,000,000 [MAX]" if self.cheio() else f"{self.dinheiro:,}"
        cv2.putText(tela, texto, (72, 852), cv2.FONT_HERSHEY_DUPLEX, 0.65, AMARELO, 1,
                    cv2.LINE_AA)
        return tela


def lista(**quantos):
    """Peixes na ordem do jogo, cada um com um preco diferente."""
    base = {"lendaria": 14000, "roxa": 10900, "rara": 2700, "comum": 200}
    return [(r, base[r] - 7 * n) for r in base for n in range(quantos.get(r, 0))]


class TesteRaridades(TesteDoMacro):
    def vender(self, jogo, escolhidas):
        macro = self.criar_macro(
            MouseFalso(jogo.clique), TecladoFalso(jogo.tecla), sell_enabled=True,
            sell_rarities=escolhidas, bait_points=em_pontos(LUGARES, 1920, 1080),
        )
        macro.mouse_controller.ao_rolar = jogo.rolar
        macro.cast_point = (1500, 200)
        macro.casts_since_sell = 50
        macro.recast(TelaFalsa(1920, 1080, jogo.desenhar))
        self.assertEqual({r for r, _ in jogo.vendidos} - set(escolhidas), set(), "vendeu protegido")
        self.assertEqual((jogo.passo, jogo.lancou), ("normal", 1), self.mensagens)
        self.assertTrue(macro.enabled.is_set())
        self.assertEqual(jogo.camera, 0, "a roda do mouse mudou a camera")
        return macro

    def test_guarda_lendarios_e_roxos(self):
        for quantos in (
            dict(lendaria=1, rara=1), dict(lendaria=2, roxa=1, rara=2, comum=2),
            dict(lendaria=9, roxa=1, rara=6, comum=3), dict(rara=3, comum=2), dict(comum=1),
        ):
            with self.subTest(**quantos):
                jogo = ListaDePeixes(lista(**quantos))
                self.vender(jogo, ["comum", "rara"])
                sobrou = [r for r, _ in jogo.peixes]
                self.assertEqual(sobrou.count("rara") + sobrou.count("comum"), 0, self.mensagens)
                self.assertEqual(sobrou.count("lendaria"), quantos.get("lendaria", 0))
                self.assertEqual(sobrou.count("roxa"), quantos.get("roxa", 0))

    def test_lista_que_abre_rolada(self):
        jogo = ListaDePeixes(lista(lendaria=2, rara=10), comeca_em=200, passo_da_roda=60)
        self.vender(jogo, ["rara"])
        self.assertEqual([r for r, _ in jogo.peixes], ["lendaria"] * 2)

    def test_vende_so_uma_raridade(self):
        for raridade in sale.RARITIES:
            with self.subTest(raridade=raridade):
                jogo = ListaDePeixes(lista(lendaria=2, roxa=2, rara=2, comum=2))
                self.vender(jogo, [raridade])
                self.assertEqual(len(jogo.vendidos), 2)

    def test_para_quando_o_dinheiro_enche(self):
        """Com a conversa fechada, o dinheiro aparece durante a venda."""
        jogo = ListaDePeixes(lista(lendaria=2, rara=6), cabem=2)
        self.vender(jogo, ["rara"])
        self.assertEqual(len(jogo.vendidos), 2)
        self.assertIn("O dinheiro chegou a 1 milhão. Parando a venda.", self.mensagens)

    def test_perto_do_limite_vende_so_o_necessario(self):
        """O caso do usuario: faltam 10 mil e a lista tem 40 de cada peixe."""
        for dinheiro in (990_000, 960_300, 870_000):
            with self.subTest(dinheiro=dinheiro):
                jogo = ListaDePeixes(lista(lendaria=1, rara=3), dinheiro=dinheiro, quantidade=40)
                self.vender(jogo, ["rara"])
                self.assertEqual(jogo.dinheiro, sale.MAX_MONEY, self.mensagens)
                self.assertLess(jogo.perdido, 2700)  # Menos que um peixe.

    def test_longe_do_limite_vende_tudo(self):
        jogo = ListaDePeixes(lista(rara=3), quantidade=40)
        self.vender(jogo, ["rara"])
        self.assertEqual((jogo.peixes, jogo.cliques), ([], {"um": 0, "tudo": 3}))

    def test_aprende_o_preco_e_volta_a_vender_tudo(self):
        """Com 850 mil, vende 1 raro, ve quanto ele vale e percebe que cabem 40."""
        jogo = ListaDePeixes(lista(rara=1), dinheiro=850_000, quantidade=30)
        with mock.patch.object(sale, "fish_price", return_value=None):  # Preco ilegivel.
            self.vender(jogo, ["rara"])
        self.assertEqual((jogo.peixes, jogo.cliques), ([], {"um": 1, "tudo": 1}))

    def test_995_mil_com_peixes_de_99_vende_tudo_de_uma_vez(self):
        """O caso do usuario: 40 x 99 nao chega ao maximo."""
        jogo = ListaDePeixes([("comum", 99)], dinheiro=995_000, quantidade=40)
        self.vender(jogo, ["comum"])
        self.assertEqual((jogo.dinheiro, jogo.cliques), (998_960, {"um": 0, "tudo": 1}))

    def test_le_o_preco_das_fotos(self):
        ler = Reader().read
        x1, y1, x2, y2 = sale.PRICE_BOX
        precos = {}
        for numero in (19, 20, 21):
            tela = foto(f"peixes/lista_ingles_{numero}")
            cortes = [(p.rarity, tela[max(0, p.y + y1) : p.y + y2, p.x + x1 : p.x + x2])
                      for p in sale.find_fish(tela)]
            precos[numero] = [sale.fish_price(corte, r, ler) for r, corte in cortes]
            if numero > 19:
                precos[numero, "cortes"] = [corte for _r, corte in cortes]
        # None: ilegivel ou tapado na foto. O que importa e nunca ler errado.
        self.assertEqual(precos[19], [12397, None, None, None, 1272])
        self.assertEqual(precos[20], [None, 1971, 1822, 168, 231])
        self.assertEqual(precos[21], precos[20])
        # O fundo mudou entre as duas fotos. Na duvida, precos iguais podem
        # parecer diferentes (o de 1822), mas o contrario nunca pode acontecer.
        antes, depois = precos[20, "cortes"][1:], precos[21, "cortes"][1:]
        for i, um in enumerate(antes):
            for j, outro in enumerate(depois):
                self.assertEqual(sale.same_price(um, outro), i == j != 1, (i, j))

    def test_dinheiro_ilegivel_vende_de_um_em_um(self):
        jogo = ListaDePeixes(lista(rara=2), conversa_fecha=False, dinheiro=990_000, quantidade=40)
        self.vender(jogo, ["rara"])
        self.assertEqual(jogo.cliques["tudo"], 0)
        self.assertLess(jogo.perdido, 2700)

    def test_le_o_dinheiro_das_fotos(self):
        leitor = Reader()
        for nome, valor in (("703270_print", 703270), ("703270_areia", 703270),
                            ("703270_areia_verde", 703270), ("995500_madeira", 995500),
                            ("maximo", None), ("escondido", None)):
            with self.subTest(foto=nome):
                self.assertEqual(sale.money_value(foto(f"dinheiro/{nome}"), leitor.read), valor)

    def test_conversa_que_nao_fecha_nao_atrapalha(self):
        jogo = ListaDePeixes(lista(lendaria=1, rara=2), conversa_fecha=False)
        self.vender(jogo, ["rara"])
        self.assertEqual([r for r, _ in jogo.peixes], ["lendaria"])

    def test_le_a_lista_em_ingles(self):
        rolada = ["rara", "rara", "rara", "comum", "comum"]
        certo = {19: ["lendaria"] * 4 + ["rara"], 20: rolada, 21: rolada}
        for numero, raridades in certo.items():
            with self.subTest(foto=numero):
                peixes = sale.find_fish(foto(f"peixes/lista_ingles_{numero}"))
                self.assertEqual([peixe.rarity for peixe in peixes], raridades)

    def test_so_peixes_protegidos_nao_vende_nada(self):
        jogo = ListaDePeixes(lista(lendaria=4))
        self.vender(jogo, ["comum", "rara"])
        self.assertEqual(jogo.vendidos, [])

    def test_peixe_recusado_nao_prende_o_macro(self):
        peixes = lista(lendaria=1, rara=3)
        jogo = ListaDePeixes(peixes, recusa=[peixes[1]])
        self.vender(jogo, ["rara"])
        self.assertIn(peixes[1], jogo.peixes)

    def test_moldura_duvidosa_nunca_e_vendida(self):
        fundo = foto("peixes/lendaria")
        for nome, cor in (("verde", (60, 255, 60)), ("escura", (70, 70, 70)),
                          ("amarela", (60, 255, 255)), ("vermelha", (60, 60, 255))):
            with self.subTest(moldura=nome):
                cartao = fundo.copy()
                cartao[:, 4:14] = cartao[:, 85:98] [:, :10] = cor
                tela = np.full((CAIXA[3], CAIXA[2], 3), 45, np.uint8)
                tela[5 : 5 + len(cartao), 9 : 9 + cartao.shape[1]] = cartao
                self.assertEqual([p.rarity for p in sale.find_fish(tela)], [None])


if __name__ == "__main__":
    unittest.main()
