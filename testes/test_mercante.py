"""Mercante: o macro compra na loja e volta a pescar sem se atrapalhar?"""

import unittest
from unittest import mock

import cv2
import numpy as np

import gpo_fishing_macro as engine
import gpo_merchant as merchant
from testes.apoio import MouseFalso, TecladoFalso, TelaFalsa, TesteDoMacro, foto

LARGURA, MEIO = 1920, 960
AGUA = (1500, 300)
GUARDAR = (1300, 800)
LEITOR = merchant.Reader()


def recorte(imagem, caixa):
    """Corta uma caixa de um painel salvo (que comeca em x=-425, y=225)."""
    x, y, largura, altura = caixa
    return imagem[y - 225 : y - 225 + altura, x + 425 : x + 425 + largura]


class JogoComMercante:
    """Hotbar, Snail Phone e a loja, desenhados com pedacos de fotos reais."""

    ESPACOS = {"1": "vara", "2": "fone"}

    def __init__(self, chegou=True, estoque=2, aceita=True, pagina=0, portugues=False,
                 vira_fruta=False, troca_item=False) -> None:
        self.itens = dict(self.ESPACOS)
        self.mao: str | None = "1"
        self.janela: str | None = None
        self.chegou, self.estoque, self.aceita = chegou, estoque, aceita
        self.pagina, self.rolagem = pagina, 0
        self.vira_fruta, self.troca_item = vira_fruta, troca_item
        self.comprados = self.recusados = self.guardadas = 0
        self.lancou_com: list[str | None] = []
        self.feito: list[str] = []
        self.antes = foto("mercante/loja_portugues" if portugues else "mercante/loja_antes")
        self.depois = foto("mercante/loja_depois")
        self.alertas = foto("mercante/alertas")
        self.confirmar = foto("mercante/confirmar")
        self.verde = foto("botoes/guardar_fruta")
        self.desenhos = {
            ("vara", True): foto("mercante/vara_na_mao"),
            ("vara", False): foto("mercante/vara_guardada"),
            ("fone", True): foto("mercante/fone_na_mao"),
            ("fone", False): foto("mercante/fone_guardado"),
            ("fruta", True): foto("mercante/fruta_na_mao"),
        }
        # Guardada, a moldura fica meio transparente.
        fruta = self.desenhos["fruta", True]
        self.desenhos["fruta", False] = (fruta * 0.8 + 12).astype(np.uint8)

    def tecla(self, tecla) -> None:
        self.feito.append(str(tecla))
        if tecla in self.itens:
            self.mao = None if self.mao == tecla else tecla

    def rolar(self, dy) -> None:
        assert self.janela == "loja", "rolou o mouse sem a loja aberta"
        self.rolagem = min(max(0, self.rolagem - dy), 1)

    def clique(self, posicao) -> None:
        def perto(lugar, folga=(75, 14)):
            return (abs(posicao[0] - MEIO - lugar[0]) <= folga[0]
                    and abs(posicao[1] - lugar[1]) <= folga[1])

        if self.janela == "confirmar":
            if perto(merchant.ACCEPT):
                self.janela = "loja"
                self.rolagem = 0  # A lista volta ao comeco.
                if self.aceita:
                    self.comprados += 1
                    self.estoque -= 1
                    if self.vira_fruta:
                        self.itens["3"] = "fruta"
            elif perto(merchant.DECLINE):
                self.janela = "loja"
                self.recusados += 1
        elif self.janela == "loja":
            if perto(merchant.CLOSE_SHOP):
                self.janela = None
            elif self.rolagem == self.pagina and perto((180, 460), (145, 70)) and self.estoque:
                self.janela = "confirmar"
        elif self.janela == "alertas":
            if perto(merchant.CLOSE_ALERTS):
                self.janela = None
        elif posicao == GUARDAR and self.itens.get(self.mao) == "fruta":
            del self.itens[self.mao]
            self.mao = None
            self.guardadas += 1
        elif self.itens.get(self.mao) == "fone":
            self.janela = "loja" if self.chegou else "alertas"
        else:
            self.lancou_com.append(self.itens.get(self.mao))
            self.feito.append("lancar")

    def lista(self) -> np.ndarray:
        painel = (self.depois if self.comprados % 2 else self.antes).copy()
        if self.pagina != self.rolagem:
            # Outra parte da lista: as duas linhas mostram os itens de baixo.
            alto, baixo = slice(158, 316), slice(336, 494)
            painel[alto] = painel[baixo]
        if self.rolagem:
            painel[93:155] = 40
        if self.troca_item:
            # Mostra o nome do SP Reset, mas o jogo pergunta outra coisa.
            self.confirmar[20:58, 160:700] = 40
        return painel

    def desenhar(self) -> np.ndarray:
        tela = np.full((1080, LARGURA, 3), 60, np.uint8)
        lugares = sorted(self.itens)
        for indice, tecla in enumerate(lugares):
            x = round(MEIO + engine.slot_offset(indice, len(lugares)))
            item = self.itens[tecla]
            tela[995:1070, x - 39 : x + 39] = self.desenhos[item, self.mao == tecla]
        if self.itens.get(self.mao) == "fruta":
            x, y = GUARDAR
            tela[y - 15 : y + 15, x - 60 : x + 60] = self.verde
        if self.janela == "confirmar":
            tela[480:600, MEIO - 425 : MEIO + 425] = self.confirmar
        elif self.janela is not None:
            painel = self.lista() if self.janela == "loja" else self.alertas
            tela[225:885, MEIO - 425 : MEIO + 425] = painel
        return tela


@unittest.skipUnless(LEITOR.ready(), "este Windows nao tem leitor de texto")
class TesteMercante(TesteDoMacro):
    def visitar(self, jogo, itens=None, inicio=False, **ajustes):
        macro = self.criar_macro(
            MouseFalso(jogo.clique), TecladoFalso(jogo.tecla), merchant_enabled=True,
            merchant_items=itens or {"SP Reset Essence": 1},
            **({"bait_points": {"armazenar": [GUARDAR[0] / LARGURA, GUARDAR[1] / 1080]}}
               | ajustes),
        )
        macro.mouse_controller.ao_rolar = jogo.rolar
        macro.reader = LEITOR
        macro.cast_point = AGUA
        self.tela = TelaFalsa(LARGURA, 1080, jogo.desenhar)
        macro.recast(self.tela, starting=inicio)
        return macro

    def voltou_a_pescar(self, jogo, macro):
        self.assertIsNone(jogo.janela, "deixou a loja aberta")
        self.assertEqual(set(jogo.lancou_com), {"vara"}, self.mensagens)
        self.assertEqual(macro.state, "WAIT_BITE")
        self.assertTrue(macro.enabled.is_set(), "o macro se pausou")

    def test_compra_so_a_quantidade_pedida(self):
        jogo = JogoComMercante(estoque=5)
        macro = self.visitar(jogo, {"SP Reset Essence": 2})
        self.assertEqual((jogo.comprados, macro.items_bought), (2, 2), self.mensagens)
        self.assertIn("Comprei SP Reset Essence por 2.532 Peli.", self.mensagens)
        self.assertEqual((macro.shops_visited, macro.bought_names), (1, {"SP Reset Essence": 2}))
        self.assertEqual(engine.current_section(), "pesca", "o console ficou no mercante")
        self.voltou_a_pescar(jogo, macro)
        macro.recast(self.tela)  # Na mesma visita, nao compra de novo.
        self.assertEqual(jogo.comprados, 2)
        self.relogio.agora += 1800  # Meia hora depois ele volta.
        macro.recast(self.tela)
        self.assertEqual(jogo.comprados, 4, self.mensagens)
        self.voltou_a_pescar(jogo, macro)

    def fotos(self):
        pasta = engine.ROOT / "lojas"
        nomes = sorted(foto.name[16:-4] for foto in pasta.glob("*.jpg"))
        texto = pasta / "visitas.txt"
        return nomes, texto.read_text("utf-8").splitlines() if texto.exists() else []

    def test_guarda_fotos_da_loja_e_da_compra(self):
        self.visitar(JogoComMercante(estoque=2))
        nomes, linhas = self.fotos()
        tipos = [nome[3:] for nome in nomes]
        self.assertEqual(tipos[0], "loja")
        self.assertIn(("confirmacao", "comprado"), list(zip(tipos, tipos[1:])))
        self.assertEqual(len(linhas), 1)
        self.assertIn("SP Reset Essence", linhas[0])
        self.assertIn("Comprados: 1.", linhas[0])
        imagem = next((engine.ROOT / "lojas").glob("*_01_loja.jpg"))
        lida = cv2.imdecode(np.fromfile(imagem, np.uint8), 1)
        self.assertEqual(merchant.open_window(lida), "shop")

    def test_anota_a_loja_sem_os_itens_e_o_mercante_ausente(self):
        self.visitar(JogoComMercante(), {"Mythical Fruit Chest": 1})
        self.assertIn("Comprados: 0.", self.fotos()[1][-1])
        self.assertIn("01_loja", self.fotos()[0])
        self.visitar(JogoComMercante(chegou=False))
        self.assertIn("ainda não estava", self.fotos()[1][-1])

    def test_disco_com_erro_nao_atrapalha_a_compra(self):
        (engine.ROOT / "lojas").write_text("no lugar da pasta")
        jogo = JogoComMercante()
        macro = self.visitar(jogo)
        self.assertEqual(jogo.comprados, 1, self.mensagens)
        self.voltou_a_pescar(jogo, macro)

    def test_apaga_so_as_fotos_de_visitas_antigas(self):
        macro = self.visitar(JogoComMercante())
        pasta = engine.ROOT / "lojas"
        for foto_velha in pasta.glob("*.jpg"):
            foto_velha.unlink()
        for n in range(53):
            (pasta / f"20250101_1200{n:02}_01_loja.jpg").write_bytes(b"x")
        (pasta / "minha foto.jpg").write_bytes(b"x")
        macro.note_visit("teste")
        self.assertEqual(len(list(pasta.glob("2025*.jpg"))), 50)
        self.assertFalse((pasta / "20250101_120000_01_loja.jpg").exists())
        self.assertTrue((pasta / "minha foto.jpg").exists())

    def test_zero_compra_todo_o_estoque(self):
        jogo = JogoComMercante(estoque=3)
        macro = self.visitar(jogo, {"SP Reset Essence": 0})
        self.assertEqual(jogo.comprados, 3, self.mensagens)
        self.voltou_a_pescar(jogo, macro)

    def test_modo_teste_nunca_compra(self):
        jogo = JogoComMercante()
        macro = self.visitar(jogo, merchant_test=True)
        self.assertEqual((jogo.comprados, jogo.recusados), (0, 1), self.mensagens)
        self.voltou_a_pescar(jogo, macro)

    def test_procura_o_item_mais_embaixo_na_lista(self):
        jogo = JogoComMercante(pagina=1)
        macro = self.visitar(jogo, {"SP Reset Essence": 2})
        self.assertEqual(jogo.comprados, 2, self.mensagens)
        self.voltou_a_pescar(jogo, macro)

    def test_loja_que_abre_rolada(self):
        """O titulo da loja sobe junto com a lista."""
        jogo = JogoComMercante()
        jogo.rolagem = 1
        macro = self.visitar(jogo)
        self.assertEqual(jogo.comprados, 1, self.mensagens)
        self.voltou_a_pescar(jogo, macro)

    def test_item_que_nao_veio_nao_compra_nada(self):
        jogo = JogoComMercante()
        macro = self.visitar(jogo, {"Mythical Fruit Chest": 0})
        self.assertEqual((jogo.comprados, jogo.recusados), (0, 0))
        self.voltou_a_pescar(jogo, macro)

    def test_recusa_quando_a_confirmacao_e_de_outro_item(self):
        jogo = JogoComMercante(troca_item=True)
        macro = self.visitar(jogo)
        self.assertEqual((jogo.comprados, jogo.recusados), (0, 1), self.mensagens)
        self.voltou_a_pescar(jogo, macro)

    def test_sem_dinheiro_continua_pescando(self):
        jogo = JogoComMercante(aceita=False)
        macro = self.visitar(jogo, {"SP Reset Essence": 0})
        self.assertEqual(macro.items_bought, 0)
        self.voltou_a_pescar(jogo, macro)

    def test_mercante_que_ainda_nao_chegou(self):
        jogo = JogoComMercante(chegou=False)
        macro = self.visitar(jogo)
        self.assertEqual(macro.merchant_tries, 1)
        self.voltou_a_pescar(jogo, macro)
        macro.recast(self.tela)
        self.assertEqual(macro.merchant_tries, 1, "nao esperou para tentar de novo")
        jogo.chegou = True
        self.relogio.agora += 61
        macro.recast(self.tela)
        self.assertEqual(jogo.comprados, 1, self.mensagens)
        self.voltou_a_pescar(jogo, macro)

    def test_fora_do_horario_so_pesca(self):
        jogo = JogoComMercante()
        self.relogio.data += 15 * 60
        macro = self.visitar(jogo)
        self.assertEqual(jogo.feito, ["lancar"])
        self.assertIsNone(macro.merchant_visit)

    def test_nunca_clica_com_uma_fruta_na_mao(self):
        jogo = JogoComMercante()
        jogo.itens["2"] = "fruta"  # O Snail Phone nao esta la.
        macro = self.visitar(jogo)
        self.assertTrue(any("Snail Phone" in texto for texto in self.mensagens))
        self.voltou_a_pescar(jogo, macro)

    def test_loja_em_portugues_avisa(self):
        jogo = JogoComMercante(portugues=True)
        macro = self.visitar(jogo)
        self.assertTrue(any("inglês" in texto for texto in self.mensagens), self.mensagens)
        self.voltou_a_pescar(jogo, macro)

    def test_f6_no_meio_da_compra_e_depois_de_novo(self):
        jogo = JogoComMercante(estoque=9)
        original = jogo.clique

        def pausa_na_confirmacao(posicao):
            original(posicao)
            if jogo.janela == "confirmar":
                self.macro_ligado.clear()

        with mock.patch.object(engine.FishingMacro, "wait", autospec=True,
                               side_effect=engine.FishingMacro.wait):
            jogo.clique = pausa_na_confirmacao
            criar = self.criar_macro

            def criar_e_guardar(*partes, **ajustes):
                macro = criar(*partes, **ajustes)
                self.macro_ligado = macro.enabled
                return macro

            with mock.patch.object(self, "criar_macro", criar_e_guardar):
                macro = self.visitar(jogo)
        self.assertEqual((jogo.janela, jogo.comprados, jogo.lancou_com), ("confirmar", 0, []))
        macro.mouse_controller.ao_clicar = original
        macro.toggle()
        macro.cast_point = AGUA
        macro.recast(self.tela, starting=True)
        self.assertEqual(jogo.comprados, 1, self.mensagens)
        self.voltou_a_pescar(jogo, macro)

    def test_fruta_comprada_e_guardada_mas_nao_conta_como_drop(self):
        jogo = JogoComMercante(vira_fruta=True)
        macro = self.visitar(jogo, fruit_enabled=True)
        self.assertEqual((jogo.comprados, jogo.guardadas), (1, 1), self.mensagens)
        self.assertEqual((macro.fruits_dropped, macro.fruits_stored), (0, 1))
        self.voltou_a_pescar(jogo, macro)

    def test_fruta_que_dropa_no_3_e_guardada_com_o_fone_no_2(self):
        jogo = JogoComMercante()
        self.relogio.data += 15 * 60
        jogo.itens["3"] = "fruta"
        macro = self.visitar(jogo, fruit_enabled=True)
        self.assertEqual((macro.fruits_dropped, jogo.guardadas), (1, 1), self.mensagens)
        self.assertNotIn("2", jogo.feito, "mexeu no Snail Phone")
        self.voltou_a_pescar(jogo, macro)

    def test_todas_as_funcoes_ligadas_uma_de_cada_vez(self):
        jogo = JogoComMercante()
        ordem = []

        def etapa(nome):
            def fazer(macro, _tela, *_outros):
                self.assertIsNone(jogo.janela, f"{nome} com a loja aberta")
                self.assertEqual(jogo.mao, "1", f"{nome} sem a vara na mao")
                self.assertFalse(macro.is_holding, f"{nome} com o clique preso")
                ordem.append(nome)
            return fazer

        with (mock.patch.object(engine.FishingMacro, "sell_fish", etapa("vender")),
              mock.patch.object(engine.FishingMacro, "buy_bait", etapa("comprar isca")),
              mock.patch.object(engine.FishingMacro, "choose_best_bait", etapa("melhor isca"))):
            macro = self.visitar(
                jogo, inicio=True, fruit_enabled=True, sell_enabled=True, sell_on_start=True,
                bait_enabled=True, bait_on_start=True, best_bait_enabled=True,
            )
        self.assertEqual(ordem, ["vender", "comprar isca", "melhor isca"])
        self.assertEqual(jogo.comprados, 1, self.mensagens)
        self.voltou_a_pescar(jogo, macro)


class TesteLeituraDaLoja(unittest.TestCase):
    def test_reconhece_cada_janela(self):
        certo = {"loja_antes": "shop", "loja_depois": "shop", "alertas": "alerts",
                 "loja_portugues": "shop"}
        for nome, janela in certo.items():
            with self.subTest(foto=nome):
                painel = recorte(foto(f"mercante/{nome}"), merchant.SHOP_BOX)
                self.assertEqual(merchant.open_window(painel), janela)

    def test_tapete_vermelho_nao_e_a_loja(self):
        chao = foto("mercante/tapete_vermelho")
        tela = np.full((660, 850, 3), 60, np.uint8)
        tela[215:] = chao
        self.assertIsNone(merchant.open_window(recorte(tela, merchant.SHOP_BOX)))

    def test_acha_os_quatro_cartoes(self):
        for nome in ("loja_antes", "loja_depois", "loja_portugues"):
            with self.subTest(foto=nome):
                lista = recorte(foto(f"mercante/{nome}"), merchant.LIST_BOX)
                self.assertEqual(len(merchant.find_cards(lista)), 4)

    def test_nao_confunde_baus_parecidos(self):
        nomes = list(merchant.ITEMS)
        self.assertEqual(merchant.match_item("Mythicat Fruit chest", nomes), "Mythical Fruit Chest")
        self.assertEqual(merchant.match_item("Legendory Fruit Chest", nomes), "Legendary Fruit Chest")
        self.assertIsNone(merchant.match_item("Rare Fruit Chest", nomes))
        self.assertIsNone(merchant.match_item("", nomes))

    def test_horario_das_visitas(self):
        self.assertIsNone(merchant.visit_window(1800 * 5))
        self.assertEqual(merchant.visit_window(1800 * 5 + 60), 5)
        self.assertIsNone(merchant.visit_window(1800 * 5 + 9 * 60 + 30))


if __name__ == "__main__":
    unittest.main()
