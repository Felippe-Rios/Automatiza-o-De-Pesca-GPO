"""Atualizar o macro mantem os pontos marcados?"""

import json
import tempfile
import unittest
from pathlib import Path
from unittest import mock

import gpo_fishing_macro as engine


class TesteConfiguracao(unittest.TestCase):
    def setUp(self) -> None:
        pasta = tempfile.TemporaryDirectory()
        self.addCleanup(pasta.cleanup)
        self.pasta = Path(pasta.name)

    def test_programa_instalado_usa_pasta_propria(self):
        programa = self.pasta / "programa"
        programa.mkdir()
        with mock.patch.dict("os.environ", LOCALAPPDATA=str(self.pasta / "dados")):
            escolhida = engine.data_folder(programa, frozen=True)
            self.assertEqual(escolhida, self.pasta / "dados" / "GPO Fishing Macro")
            self.assertTrue(escolhida.is_dir())
            # Quem ja tinha a configuracao ao lado do programa continua com ela.
            (programa / engine.CONFIG_NAME).write_text("{}", encoding="utf-8")
            self.assertEqual(engine.data_folder(programa, frozen=True), programa)

    def carregar(self, conteudo):
        arquivo = self.pasta / engine.CONFIG_NAME
        if conteudo is not None:
            arquivo.write_text(json.dumps(conteudo), encoding="utf-8")
        with mock.patch.object(engine, "CONFIG_PATH", arquivo):
            return engine.load_config()

    def test_primeira_vez_mostra_o_guia(self):
        self.assertFalse(self.carregar(None)["setup_done"])

    def test_configuracao_antiga_mantem_os_pontos(self):
        antiga = {"config_version": 3, "bait_points": {"sim": [0.4, 0.9]}, "bait_amount": 30}
        nova = self.carregar(antiga)
        self.assertEqual(nova["bait_points"], {"sim": [0.4, 0.9]})
        self.assertEqual(nova["bait_amount"], 30)
        self.assertTrue(nova["setup_done"], "nao precisa ver o guia de novo")
        self.assertIn("sell_enabled", nova, "faltou uma opcao nova")


if __name__ == "__main__":
    unittest.main()
