"""O macro enxerga o peixe e a barra nas fotos reais do jogo?"""

import json
import unittest

import cv2
import numpy as np

import gpo_fishing_macro as engine
from testes.apoio import FOTOS, foto

ALTURA_DA_TELA = 1080
MENOR_TUBO = round(ALTURA_DA_TELA * 0.11)


def enxergar(imagem):
    """Os mesmos passos de FishingMacro.capture_vision, em uma foto parada."""
    imagem = np.ascontiguousarray(imagem)
    aviso = engine.find_key_hint(imagem, ALTURA_DA_TELA)
    sombra = engine.hint_rows(aviso, imagem.shape[0])
    tubo = engine.find_tube(imagem, MENOR_TUBO, sombra)
    if tubo is None:
        return None, None
    limites = engine.tube_extent(imagem, tubo, sombra)
    peixe, _pontos = engine.find_fish_line(imagem, tubo, limites, aviso)
    return peixe, engine.find_control_bar(imagem, tubo, "centro", sombra)


class TesteFotos(unittest.TestCase):
    def test_acha_o_peixe_e_a_barra(self):
        """Inclui o brilho baixo, que fez a versao 1.8.1 parar de pescar."""
        esperado = json.loads((FOTOS / "esperado.json").read_text(encoding="utf-8"))
        self.assertGreaterEqual(len(esperado), 8)
        for nome, certo in esperado.items():
            with self.subTest(foto=nome):
                peixe, barra = enxergar(foto(f"minigame/{nome}"))
                self.assertIsNotNone(peixe, "nao achou o peixe")
                self.assertIsNotNone(barra, "nao achou a barra")
                self.assertAlmostEqual(peixe, certo["peixe"], delta=3)
                self.assertAlmostEqual(barra, certo["barra"], delta=4)

    def test_acha_com_a_camera_longe_ou_perto(self):
        """O minigame encolhe e cresce com o zoom do jogo."""
        esperado = json.loads((FOTOS / "esperado.json").read_text(encoding="utf-8"))
        for nome, certo in esperado.items():
            if nome.startswith("aviso"):
                continue  # O aviso de tecla nao muda de tamanho com a camera.
            for zoom in (0.42, 0.5, 0.65, 1, 1.5, 2):
                with self.subTest(foto=nome, zoom=zoom):
                    imagem = cv2.resize(
                        foto(f"minigame/{nome}"), None, fx=zoom, fy=zoom,
                        interpolation=cv2.INTER_AREA if zoom < 1 else cv2.INTER_LINEAR,
                    )
                    escalas = [
                        engine.fit_zoom(imagem, ALTURA_DA_TELA, "centro", escala)
                        for escala in engine.ZOOM_SCALES
                    ]
                    escala = next((e for e in escalas if e), None)
                    self.assertIsNotNone(escala, "nao achou o minigame")
                    achou = engine.read_minigame(
                        imagem, ALTURA_DA_TELA, "centro", escala
                    )
                    self.assertAlmostEqual(achou.line_y / zoom, certo["peixe"], delta=6)
                    self.assertAlmostEqual(achou.bar_y / zoom, certo["barra"], delta=8)

    def test_nao_ve_minigame_onde_nao_tem(self):
        fotos = sorted((FOTOS / "sem_minigame").glob("*.png"))
        self.assertGreaterEqual(len(fotos), 4)
        for arquivo in fotos:
            with self.subTest(foto=arquivo.stem):
                imagem = foto(f"sem_minigame/{arquivo.stem}")
                self.assertEqual(enxergar(imagem), (None, None))
                for escala in engine.ZOOM_SCALES:
                    self.assertIsNone(
                        engine.fit_zoom(imagem, ALTURA_DA_TELA, "centro", escala)
                    )

    def test_acha_em_qualquer_altura(self):
        """Redesenha o peixe e a barra em muitas posicoes sobre uma foto real."""
        original = foto("minigame/agua_clara")
        tubo_vazio = original[100:101, 28:57].copy()
        for topo_da_barra in range(46, 254, 26):
            for peixe in range(50, 330, 7):
                imagem = original.copy()
                imagem[42:334, 28:57] = tubo_vazio
                imagem[topo_da_barra : topo_da_barra + 76, 31:54] = 38
                imagem[peixe - 1 : peixe + 2, 27:58] = 255
                with self.subTest(barra=topo_da_barra, peixe=peixe):
                    linha, barra = enxergar(imagem)
                    self.assertIsNotNone(linha, "nao achou o peixe")
                    self.assertIsNotNone(barra, "nao achou a barra")
                    self.assertAlmostEqual(linha, peixe, delta=2)
                    self.assertAlmostEqual(barra, topo_da_barra + 38, delta=5)


if __name__ == "__main__":
    unittest.main()
