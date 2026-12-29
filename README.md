<div align="center">
  <img src="assets/icone.png" width="88" alt="">
  <h1>GPO Fishing Macro</h1>
  <p>Automação de pesca para o Grand Piece Online (Roblox), feita em Python com visão computacional.</p>
  <p><a href="https://github.com/Felippe-Rios/Automatiza-o-De-Pesca-GPO/releases/latest"><b>Baixar o instalador para Windows</b></a></p>
</div>

<p align="center">
  <img src="imagens/inicio.png" width="720" alt="Tela inicial do programa, com o macro pescando, os contadores e o histórico">
</p>

O programa olha para a tela, encontra o peixe no minigame de pesca e controla o mouse para mantê-lo dentro da barra. Ele só usa a imagem da tela, o mouse e o teclado: não lê a memória do jogo nem altera os arquivos dele.

> [!WARNING]
> Macros podem ir contra as regras do Roblox ou do jogo e causar punição na conta. Este é um projeto de estudo, e o uso é por sua conta.

## Em ação

<p align="center">
  <img src="imagens/minigame.webp" width="600" alt="Animação do macro jogando o minigame: a barra preta acompanha a linha do peixe até ele ser pescado">
</p>

Um minigame completo, jogado pelo macro. A barra preta acompanha a linha branca do peixe enquanto a barra verde enche.

## O que ele faz

- **Pesca sozinho:** lança a vara, espera o peixe morder e joga o minigame.
- **Usa a melhor isca:** começa pela lendária, passa para a rara quando ela acaba e termina na comum.
- **Compra iscas** a cada quantidade de lançamentos que você escolher.
- **Guarda frutas** quando uma aparece na hotbar e conta quantas droparam. Se o jogo não aceitar, leva a fruta para o inventário.
- **Vende só os peixes que você escolher:** comuns, raros, roxos ou lendários. Os outros ficam guardados. Perto do limite, vende um por vez para não desperdiçar peixes. Para quando o dinheiro chega ao limite do jogo.
- **Compra no mercante viajante:** a cada meia hora, entre dois lançamentos, abre a loja com o Snail Phone, compra os itens que você escolheu e volta a pescar. Guarda fotos de cada loja aberta, para você conferir depois. Precisa do jogo em inglês.
- **Avisa quando nada morde:** depois de 10 lançamentos seguidos sem mordida, mostra um aviso, guarda uma foto da tela e continua tentando.

Escolher a isca, comprar, guardar, vender e visitar o mercante são opcionais. Dá para ligar um só ou todos juntos: o macro faz uma coisa de cada vez, sempre entre dois lançamentos.

## Telas

| Vender peixes | Comprar iscas |
|---|---|
| ![Tela de venda, com as opções e os pontos marcados](imagens/vender.png) | ![Tela de iscas, com a quantidade e os pontos marcados](imagens/iscas.png) |

<p align="center">
  <img src="imagens/loja.png" width="600" alt="Painel do mercante, com o temporizador, os itens comprados e o console">
</p>

<p align="center">
  <img src="imagens/mercante.png" width="600" alt="Tela do mercante, com os itens escolhidos e a quantidade de cada um">
</p>

Na primeira vez, um guia mostra o que marcar na tela do jogo:

<p align="center">
  <img src="imagens/guia.png" width="360" alt="Primeiro passo do guia, com o que preparar antes de começar">
</p>

As imagens das telas usam dados de exemplo.

## Como funciona

1. **Captura:** o `mss` fotografa só a área do minigame, várias vezes por segundo.
2. **Visão:** o OpenCV e o NumPy procuram o tubo azul pela cor e pelo contorno. Dentro dele, acham a linha branca do peixe e a barra preta.
3. **Previsão:** a velocidade dos últimos 100 ms indica onde o peixe e a barra vão estar logo depois.
4. **Controle:** o `pynput` segura ou solta o botão do mouse para aproximar a barra do peixe.

O macro roda em uma *thread* separada da janela, para a interface não travar durante a pesca.

### Desafios resolvidos

- **A cor muda com a hora do dia no jogo.** Por isso o tubo é reconhecido também pela forma: uma coluna azul estreita com contorno escuro dos dois lados.
- **O minigame muda de tamanho com a distância da câmera.** O programa procura o tubo em vários tamanhos e amplia a imagem até o tamanho em que as medidas foram feitas.
- **O aviso de tecla do jogo pode cobrir o minigame.** O programa reconhece esse aviso e ajusta a leitura das linhas escurecidas por ele.
- **Peixes raros têm uma borda animada na loja.** Para saber se a venda deu certo, ele compara só o preço e a quantidade, e não o cartão inteiro.
- **Cada peixe tem uma raridade, mas ela não está escrita na lista.** O programa descobre pela cor da moldura. Na dúvida, não vende.
- **Os itens do mercante mudam de lugar a cada visita.** O programa acha os cartões na tela e lê os nomes com o leitor de texto do próprio Windows. Antes de aceitar, confere o nome na confirmação.

## Como usar

Você precisa do Windows 10 ou 11 e do Roblox no monitor principal.

1. Abra a [última versão](https://github.com/Felippe-Rios/Automatiza-o-De-Pesca-GPO/releases/latest) e baixe o arquivo `GPO-Fishing-Setup`.
2. Abra o arquivo e clique em **Avançar** até o fim. Não precisa instalar o Python.
3. Abra o programa e siga o guia.
4. Com o mouse sobre a água, aperte **F6** para começar.

O Windows pode mostrar um aviso, porque o instalador não tem assinatura digital. Se quiser continuar, clique em **Mais informações → Executar assim mesmo**.

| Tecla | O que faz |
|---|---|
| **F6** | Inicia ou pausa |
| **F8** | Abre a caixa para marcar a área do minigame; de novo, salva |
| **F9** | Marca um ponto na tela |

O [LEIA-ME.txt](LEIA-ME.txt) traz mais detalhes e o que fazer se algo falhar.

## Para quem programa

Para gerar o programa você mesmo, instale o [Python 3.13](https://www.python.org/downloads/) com a opção **Add Python to PATH**, baixe o projeto em **Code → Download ZIP** e abra o `instalar.bat`. O programa aparece na pasta `dist`.

Para abrir direto do código:

```powershell
python -m pip install -r requirements.txt
python gpo_app.py
```

Para testar o macro sem abrir o jogo (leva menos de um minuto):

```powershell
python -m unittest
```

Os testes usam fotos reais do minigame, inclusive com o brilho da tela baixo, e simulam a pesca, a troca de isca, a compra, as frutas, a venda e o mercante.

| Arquivo | Conteúdo |
|---|---|
| `gpo_app.py` | Janela, telas e guia da primeira vez |
| `gpo_fishing_macro.py` | Visão, controle do minigame, compra, frutas e venda |
| `gpo_merchant.py` | Leitura da loja do mercante |
| `gpo_sale.py` | Leitura da lista de peixes e das raridades |
| `instalar.bat` | Gera o programa na pasta `dist` |
| `criar_instalador.bat` | Gera o instalador (precisa do Inno Setup 6) |
| `testes/` | Testes automáticos e as fotos que eles usam |
| `ferramentas/` | Scripts que criam os ícones e as imagens desta página |

**Tecnologias:** Python, OpenCV, NumPy, mss, pynput, OCR do Windows (WinRT), CustomTkinter, PyInstaller e Inno Setup.
