"""O macro joga o minigame inteiro, do lancamento ate o fim?"""

import math
import unittest

import numpy as np

import gpo_fishing_macro as engine
from testes.apoio import MouseFalso, TelaFalsa, TesteDoMacro, foto

PASSO = 0.02
# Cores (azul, verde, vermelho) medidas nas fotos: agua, tubo e barra.
BRILHO_NORMAL = ((185, 68, 2), (255, 226, 100), 37)
BRILHO_BAIXO = ((226, 82, 0), (255, 255, 37), 48)
ALTURA_DA_BARRA = 76
AREA = (1003, 368, 186, 474)  # esquerda, topo, largura e altura


class JogoFalso:
    """Um minigame desenhado: segurar o clique faz a barra subir."""

    def __init__(self, cores, anda=0) -> None:
        self.agua, self.azul, self.cinza = cores
        self.anda = anda
        self.t = 0.0
        self.peixe, self.barra, self.velocidade = 590, 520.0, 0.0
        self.aparece = True
        self.tela = np.zeros((1080, 1920, 3), np.uint8)

    def avancar(self, segurando: bool) -> None:
        self.t += PASSO
        self.peixe = round(590 + 105 * math.sin(self.t * 1.1))
        self.velocidade += (-900 if segurando else 900) * PASSO
        self.velocidade = max(-260, min(260, self.velocidade))
        self.barra += self.velocidade * PASSO
        if not 474 <= self.barra <= 698:
            self.barra = max(474, min(698, self.barra))
            self.velocidade = 0.0

    def desenhar(self) -> np.ndarray:
        tela = self.tela
        tela[350:860, 940:1250] = self.agua  # So a parte que o macro olha.
        if self.aparece:
            x = 1048 - round(self.anda * min(1, self.t / 6))
            barra = round(self.barra)
            tela[430:742, x - 12 : x + 13] = self.cinza
            tela[436:736, x - 5 : x + 6] = self.azul
            tela[barra - 38 : barra + 38, x - 12 : x + 13] = self.cinza
            tela[self.peixe - 1 : self.peixe + 2, x - 14 : x + 15] = 255
        return tela


class TesteMinigame(TesteDoMacro):
    def preparar(self, jogo):
        esquerda, topo, largura, altura = AREA
        area = [esquerda / 1920, topo / 1080, largura / 1920, altura / 1080]
        macro = self.criar_macro(minigame_area=area, **engine.detector_areas(area))
        macro.state, macro.state_time = "WAIT_BITE", self.relogio.agora
        return macro, TelaFalsa(1920, 1080, jogo.desenhar)

    def jogar(self, jogo, segundos=12):
        """Devolve em que parte do tempo o peixe ficou dentro da barra."""
        macro, tela = self.preparar(jogo)
        dentro = total = 0
        while jogo.t < segundos:
            macro.tick(tela)
            jogo.avancar(macro.is_holding)
            self.relogio.sleep(PASSO)
            if jogo.t > 1:
                self.assertEqual(macro.state, "REELING", f"parou em {jogo.t:.1f}s")
                total += 1
                dentro += abs(jogo.barra - jogo.peixe) <= ALTURA_DA_BARRA / 2
        self.assertEqual(macro.minigames, 1)
        # O tubo some quando o peixe e pescado.
        jogo.aparece = False
        for _ in range(60):
            macro.tick(tela)
            self.relogio.sleep(PASSO)
            if macro.state == "WAIT_BITE":
                break
        self.assertEqual(macro.state, "WAIT_BITE", "nao lancou de novo")
        self.assertFalse(macro.is_holding, "ficou com o clique preso")
        return dentro / total

    def test_brilho_normal(self):
        self.assertGreater(self.jogar(JogoFalso(BRILHO_NORMAL)), 0.95)

    def test_brilho_baixo(self):
        self.assertGreater(self.jogar(JogoFalso(BRILHO_BAIXO)), 0.95)

    def test_tubo_andando_para_o_lado(self):
        self.assertGreater(self.jogar(JogoFalso(BRILHO_NORMAL, anda=45)), 0.95)

    def test_sem_mordida_lanca_de_novo_e_depois_pausa(self):
        jogo = JogoFalso(BRILHO_NORMAL)
        jogo.aparece = False
        macro, tela = self.preparar(jogo)
        for _ in range(4000):
            macro.tick(tela)
            self.relogio.sleep(PASSO)
            if not macro.enabled.is_set():
                break
        self.assertFalse(macro.enabled.is_set(), "nao pausou")
        self.assertEqual(macro.minigames, 0)
        self.assertEqual(self.mensagens.count("Sem mordida. Lançando de novo."), 3)

    def test_peixe_escondido_no_topo_continua_segurando(self):
        """O texto "Segure o clique" cobre o peixe no alto do tubo."""
        jogo = JogoFalso(BRILHO_NORMAL)
        macro, tela = self.preparar(jogo)
        macro.state = "REELING"
        topo = round(macro.config["play_area"][1] * 1080)
        visao = engine.Vision(topo + 5, topo + 40, 0.5, 17)
        macro.capture_vision = lambda _tela: visao
        for _ in range(10):
            macro.tick(tela)
            self.relogio.sleep(PASSO)
        visao = engine.Vision(None, topo + 40, 0.5, 0)
        for _ in range(40):
            macro.tick(tela)
            self.relogio.sleep(PASSO)
            self.assertTrue(macro.is_holding)
        self.assertEqual(macro.state, "REELING")


if __name__ == "__main__":
    unittest.main()
