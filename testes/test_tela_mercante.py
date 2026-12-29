"""Tela Mercante: guarda as escolhas e avisa quando falta algo?"""

import json
import tempfile
import time
import unittest
from pathlib import Path
from unittest import mock

import gpo_app
import gpo_fishing_macro as engine


class SemAtalhos:
    def __init__(self, *_partes) -> None:
        pass

    start = stop = lambda self: None


class TesteTelaMercante(unittest.TestCase):
    def setUp(self) -> None:
        pasta = tempfile.TemporaryDirectory()
        self.addCleanup(pasta.cleanup)
        self.arquivo = Path(pasta.name) / engine.CONFIG_NAME
        self.arquivo.write_text(
            json.dumps({"setup_done": True, "config_version": 3, "bait_points": {}}),
            encoding="utf-8",
        )
        self.mensagens: list[str] = []
        for alvo, nome, falso in (
            (engine, "CONFIG_PATH", self.arquivo),
            (gpo_app.keyboard, "GlobalHotKeys", SemAtalhos),
            (engine.FishingMacro, "tick", lambda *_: time.sleep(0.01)),
            (gpo_app, "is_running", lambda _programa: self.outro_aberto),
            (gpo_app, "print", self.mensagens.append),
        ):
            troca = mock.patch.object(alvo, nome, falso, create=True)
            troca.start()
            self.addCleanup(troca.stop)
        self.outro_aberto = False
        saida = mock.patch.multiple("sys", stdout=mock.DEFAULT, stderr=mock.DEFAULT)
        saida.start()
        self.addCleanup(saida.stop)
        root = gpo_app.ctk.CTk()
        root.withdraw()
        self.app = gpo_app.App(root)
        self.app.macro.reader = mock.Mock(ready=lambda: True)
        self.addCleanup(self.app.close)

    def test_escolhas_e_avisos(self):
        app = self.app
        self.assertTrue(app.can_start(), "desligado, nao pode atrapalhar a pesca")

        app.merchant_on.set(True)
        self.assertFalse(app.can_start(), "sem nenhum item")
        self.assertIn("Escolha pelo menos um item", self.mensagens[-1])

        app.merchant_chosen["SP Reset Essence"].set(True)
        app.merchant_limits["SP Reset Essence"].set("dois")
        self.assertFalse(app.can_start())
        app.merchant_limits["SP Reset Essence"].set("2")
        app.merchant_others.set("Rare Fruit Chest, ")
        self.assertTrue(app.can_start(), self.mensagens)
        salvo = json.loads(self.arquivo.read_text(encoding="utf-8"))
        self.assertEqual(salvo["merchant_items"], {"SP Reset Essence": 2, "Rare Fruit Chest": 1})
        self.assertTrue(salvo["merchant_enabled"])

        self.outro_aberto = True
        self.assertFalse(app.can_start())
        self.assertIn("Feche o ZenithMacro", self.mensagens[-1])
        self.outro_aberto = False

        app.macro.reader = mock.Mock(ready=lambda: False)
        self.assertFalse(app.can_start())
        self.assertIn("Desligue a compra no mercante", self.mensagens[-1])

    def test_cada_mensagem_vai_para_o_seu_console(self):
        app = self.app
        fila = gpo_app.QueueWriter(app.events)
        while not app.events.empty():
            app.events.get()
        fila.write("Vara lancada")
        with engine.talking_about("mercante"):
            fila.write("Visitando o mercante...")
        fila.write("Voltei a pescar")
        while not app.events.empty():
            secao, texto = app.events.get()
            app.add_message(texto, secao)
        pesca = app.logs["pesca"].get("1.0", "end")
        loja = app.logs["mercante"].get("1.0", "end")
        self.assertIn("Vara lancada", pesca)
        self.assertIn("Voltei a pescar", pesca)
        self.assertNotIn("Visitando", pesca)
        self.assertIn("Visitando", loja)
        self.assertNotIn("Voltei", loja)

    def test_barra_troca_de_lado_e_lembra_a_tela(self):
        app = self.app
        app.show("vender")
        app.tabs["mercante"].invoke()
        self.assertEqual((app.section, app.page), ("mercante", "loja"))
        app.tabs["pesca"].invoke()
        self.assertEqual((app.section, app.page), ("pesca", "vender"))
        visiveis = [nome for nome, botao in app.menu.items() if botao.winfo_manager()]
        self.assertEqual(visiveis, list(gpo_app.SECTIONS["pesca"][1]))

    def test_temporizador_e_contadores(self):
        app = self.app
        chegada = 1_800_000_000  # Uma hora cheia.
        for segundos, proxima, some in ((0, "30:00", "10:00"), (135, "27:45", "07:45"),
                                        (599, "20:01", "00:01"), (600, "20:00", "Sem loja agora"),
                                        (1799, "00:01", "Sem loja agora")):
            with self.subTest(segundos=segundos), \
                    mock.patch.object(gpo_app.time, "time", lambda: chegada + segundos):
                app.refresh_shop()
                self.assertEqual(app.counters["next_shop"].cget("text"), proxima)
                self.assertEqual(app.counters["shop_left"].cget("text"), some)
        self.assertEqual(app.counters["names"].cget("text"), "Nada ainda")
        app.macro.shops_visited, app.macro.items_bought = 2, 3
        app.macro.bought_names = {"Dark Root": 1, "SP Reset Essence": 2}
        app.refresh_shop()
        self.assertEqual(app.counters["shops"].cget("text"), "2")
        self.assertEqual(app.counters["bought"].cget("text"), "3")
        self.assertEqual(app.counters["names"].cget("text"), "1x Dark Root, 2x SP Reset Essence")

    def test_raridades_escolhidas_ficam_salvas(self):
        app = self.app
        self.assertTrue(app.apply())
        salvo = json.loads(self.arquivo.read_text(encoding="utf-8"))
        self.assertEqual(salvo["sell_rarities"], ["comum", "rara"], "lendario desprotegido")
        app.rarities["roxa"].set(True)
        app.apply()
        salvo = json.loads(self.arquivo.read_text(encoding="utf-8"))
        self.assertEqual(salvo["sell_rarities"], ["comum", "rara", "roxa"])


if __name__ == "__main__":
    unittest.main()
