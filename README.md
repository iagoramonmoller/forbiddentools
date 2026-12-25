# Forbidden Tools — Yu-Gi-Oh! Forbidden Memories ROM Suite & ISO Recompiler

**Idiomas:** 🇧🇷 Português (este) · [🇬🇧 English](README_EN.md) · [🇪🇸 Español](README_ES.md)

> ⚠️ **VERSÃO BETA.** Esta ferramenta está em fase de testes: os testes manuais ainda estão em andamento e **podem existir bugs**. Faça backup das suas imagens e dos seus projetos e, se encontrar algum problema, **[abra uma issue](https://github.com/iagoramonmoller/forbiddentools/issues)** — toda ajuda é bem-vinda.

[![Licença: MIT](https://img.shields.io/badge/Licen%C3%A7a-MIT-yellow.svg)](LICENSE)
[![Python 3.10+](https://img.shields.io/badge/python-3.10%2B-blue.svg)](https://www.python.org/)

## O que o programa faz

O Forbidden Tools gera **versões modificadas de Yu-Gi-Oh! Forbidden Memories** (PlayStation 1, `SLUS-01411`) a partir da **sua própria ISO Vanilla** do jogo. Você edita o jogo numa interface gráfica e o programa grava uma nova imagem de disco (`.bin`/`.cue` e/ou `.iso`) com os setores recalculados (EDC/ECC), pronta para emulador ou console com leitor óptico.

Você pode editar:

- **Cartas** (nome, ATK, DEF, guardian stars, senha, custo, descrição) e a arte das cartas;
- **Fusões** (criar, trocar o resultado, apagar);
- **Oponentes** (baralho de cada um dos 39 duelistas) e **Drops e classificações** (os três pools S/A Pow, BCD e S/A Tec de cada duelista);
- **Baralho inicial** (os 7 pools de sorteio);
- **Motor e recompensas** (multiplicador de drops e opções avançadas) e a **Tela inicial** (logo e fundo);
- **Projetos `.fmproj`**: salvam só o que difere da Vanilla, podem ser abertos depois (com importação seletiva por categoria) e extraídos de uma ISO de mod;
- **Patch `.bps` + Aplicador**: em vez de distribuir a ISO, você distribui um patch pequeno; quem joga aplica com o Aplicador usando a própria Vanilla.

O programa **não inclui nem distribui ROMs ou ISOs**. Você precisa da sua própria imagem Vanilla.

## Estado do projeto

- **Repositório:** [iagoramonmoller/forbiddentools](https://github.com/iagoramonmoller/forbiddentools) (fork de [ZeuskaF/ygo-fm-rom-suite](https://github.com/ZeuskaF/ygo-fm-rom-suite)).
- **Beta.** O desenvolvimento das funções está concluído, mas a verificação manual (extrair um mod, importar por categoria, gerar a ROM e jogar; aplicar um patch com o Aplicador; testar o motor de drops em aparelho real) ainda está em andamento. Podem existir bugs.
- **Como reportar problemas:** abra uma [issue](https://github.com/iagoramonmoller/forbiddentools/issues) dizendo o que você fez, o que esperava e o que aconteceu (e a versão, se souber). Não anexe ISOs nem ROMs.
- **A Vanilla é sua.** Nenhum dado do jogo (ISO, ROM, tabelas de cartas ou de fusões) está neste repositório: tudo é lido da imagem Vanilla que **você** carrega.
- **Testes automatizados:** ficam apenas na máquina de desenvolvimento, porque dependem da imagem do jogo; por isso não estão no repositório.

## Requisitos

- **Windows 10 ou 11** com o **WebView2 Runtime** (já vem com o Microsoft Edge atual). Desenvolvido e testado no Windows.
- Uma ISO/BIN **Vanilla** de Yu-Gi-Oh! Forbidden Memories (NTSC-U, `SLUS-01411`). O programa confere a assinatura dos arquivos `SLUS`, `WA_MRG.MRG` e `SU.MRG` e recusa qualquer outra imagem como base.
- Para rodar do código: Python 3.10 ou mais novo e as dependências de `requirements.txt` (Pillow e pywebview).

## Como obter e executar

**Executável (Windows).** Ainda não há versão publicada. Para gerar o seu:

```powershell
pip install -r requirements-build.txt
powershell -ExecutionPolicy Bypass -File tools\build_exe.ps1 -Patcher -Zip
```

A pasta `dist\FM_Suite\` contém `FM_Suite.exe` (e o Aplicador em `dist\FM_Suite\Aplicador\`). Os executáveis não são assinados digitalmente: o SmartScreen do Windows pode avisar na primeira execução («Mais informações» → «Executar assim mesmo»).

**Do código-fonte:**

```bash
pip install -r requirements.txt
python -m webui
```

Dados do usuário (idioma, tema, registro de erros) ficam em `%APPDATA%\ForbiddenTools\` e nunca na pasta do programa.

## Fluxo básico

1. Em **Projeto**, carregue a ISO Vanilla.
2. Edite cartas, fusões, oponentes, drops, baralho inicial, motor ou tela inicial. A tela **Prévia de alterações** mostra o que difere da Vanilla.
3. Clique em **Gerar nova ROM**, escolha a pasta e o nome, marque o que quer gravar e confirme.
4. Opcional: **Salvar projeto (.fmproj)** para continuar depois.

### O que a geração pode gravar (cada item é opcional)

- ROM (`.bin` + `.cue`) e/ou cópia `.iso`;
- changelog (`.md`);
- patch `.bps` + `manifest.json` (e, junto, o Aplicador para jogadores);
- projeto `.fmproj` com o mesmo nome.

A imagem gerada é verificada (tamanho, ISO 9660, EDC/ECC dos setores alterados, só os arquivos esperados alterados e SHA-256). A geração pode ser cancelada; nada fica pela metade na pasta de saída.

## Projetos `.fmproj`

- **Abrir projeto (.fmproj)…** valida o arquivo e abre o diálogo «O que importar do projeto»: uma caixa por categoria que **difere da Vanilla**, com a contagem (cartas, fusões, duelistas, pools…). Só o marcado é aplicado; conflitos com o que você já editou são listados antes.
- **Extrair projeto de uma ISO de mod…** é outra função: compara a ISO de um mod com a Vanilla e cria um `.fmproj`, sem carregar o mod. Além do que a suíte edita, recupera a **tela inicial** (logo e fundo, reconstruídos do disco) e a **arte das cartas** (imagem grande e miniatura, copiadas fielmente do disco, só as que diferem da Vanilla). Atenção: essa arte é de terceiros; confirme com o autor do mod antes de compartilhar o `.fmproj`.
- Formato: ver [docs/FMPROJ.md](docs/FMPROJ.md).

## Patch `.bps` e Aplicador

O `.bps` é um patch binário (formato de byuu/higan) criado contra a sua Vanilla. O `manifest.json` ao lado registra a base esperada e o SHA-256 do resultado. O **Aplicador** (`FM_Patcher.exe`) abre a Vanilla do jogador, confere que é a base correta, aplica o patch, verifica o hash e grava a nova imagem. Não é preciso instalar Python nem este programa.

## Estrutura do repositório

```
core/        núcleo: leitura/escrita do disco, cartas, fusões, drops, baralho inicial, motor, projeto
services/    lógica sem interface (sessão, geração, patch BPS, i18n, preferências…)
webui/       interface atual (pywebview): api.py, app.py, static/ (HTML, CSS, JS, fonte)
patcher/     Aplicador de patch (stdlib + tkinter)
locales/     textos em pt, en e es
legacy/      interface antiga em Tk, mantida como referência (ver legacy/README.md)
assets/      ícone do aplicativo
tools/       build do executável e geração do ícone
docs/        documentação
```

## O que mudou em relação ao original

Este projeto é um fork de [ZeuskaF/ygo-fm-rom-suite](https://github.com/ZeuskaF/ygo-fm-rom-suite). Em relação a ele:

1. **Nova interface web** (pywebview, WebView2) com tema claro/escuro e idiomas PT, EN e ES, no lugar da interface Tk.
2. **Camada `services/` sem interface**, que concentra a lógica antes presa ao `gui.py` e é usada pela nova interface (e pela antiga).
3. **Base sempre Vanilla**, validada pela assinatura (SHA-256) de `SLUS`, `WA_MRG.MRG` e `SU.MRG`; no fluxo novo não se usa um mod como base.
4. **Projetos `.fmproj`** (só as diferenças da Vanilla, com conflitos): abrir com **importação seletiva por categoria** e **extrair** de uma ISO de mod como função separada.
5. **Geração com saídas opcionais** (`.bin`+`.cue`, `.iso`, changelog, patch, projeto), saída temporária publicada só no fim, **verificação da imagem** e **cancelamento**.
6. **Patch `.bps` + `manifest.json`** (BPS em Python puro, com verificação por aplicação numa cópia) e **Aplicador** independente para jogadores.
7. **Internacionalização** em três idiomas, com todos os textos em catálogos (`locales/`), inclusive as mensagens do núcleo.
8. **Empacotamento com PyInstaller** (`tools/build_exe.ps1`), autoteste do executável (`--selftest`) e avisos de terceiros.
9. **Tela inicial, Prévia de alterações, Registro, Preferências e Zona de perigo** na nova interface, além de «Igualar categorias» e «Igualar pesos» em Drops e «Ir ao primeiro erro» em Cartas.
10. **Auditoria de compatibilidade do núcleo:** validação que bloqueia exportações inválidas, motor de drops reescrito (multiplicador de 1 a 100), relatório de bytes alterados e limite das descrições.
11. **Correções:** o estado real ao salvar um drop é mostrado na confirmação, o multiplicador de drops tem valor de reserva seguro, e outras listadas em [CHANGELOG.md](CHANGELOG.md).
12. **Removidos:** a mesclagem de duas ISOs (`core/merger.py`), a linha de comando, o campo «Dificuldade/Agressividade IA» e o botão «+48 peso» do baralho inicial. A importação por seção de «Importar de mod…» foi trocada pela importação seletiva em Projeto.
13. **Drops: tabela «Todos» e «Igualar ao baralho».** A aba «Todos» lista todos os drops do duelista (união dos três pools) numa tabela com um peso por categoria, edição direta das células, somas ao vivo (2048) e desfazer; «Igualar ao baralho…» substitui as categorias escolhidas pelas cartas do baralho do oponente, com peso igual (cada duelista usa o próprio baralho no modo «todos os 39»), com prévia e desfazer.
14. **Aba «Ausentes», baralho inicial mais claro e Projeto responsivo.** «Ausentes» é uma tela própria dentro de Drops: lista as cartas que nenhum duelista dropa (busca, filtro por tipo, ordenação), permite marcar carta a carta o(s) pool(s) de destino (SA-POW/BCD/SA-TEC) e o peso inicial (16 por padrão), mostra o resumo (cartas e soma antes → depois, fecha em 2048) e aplica em lote com desfazer. No baralho inicial, cada pool aparece como «Pool N · conteúdo · N sorteios» (os sorteios não são editáveis), com «Sorteia X carta(s) por baralho» e o total «= 40 cartas». A tela Projeto passa a usar a largura inteira do quadro.
15. **Extrair projeto recupera tela inicial e arte das cartas.** Além do que a suíte já edita, o `.fmproj` extraído de uma ISO de mod passa a trazer o logo e o fundo da tela inicial (reconstruídos do disco) e a arte das cartas (imagem grande e miniatura copiadas fielmente, só as que diferem da Vanilla, no campo opcional `art_raw`, sem mudar a versão do formato). Projetos antigos continuam abrindo. O preto da arte importada em RGB agora sai opaco (0x8000), como na Vanilla.
16. **Ordenação por coluna, tela inicial do `.fmproj` e exportar só a arte.** Clique no cabeçalho de qualquer tabela para ordenar (de novo inverte; um terceiro clique volta à ordem original); vale para Cartas, Fusões (por par e grupos), Oponentes, Drops (inclusive Todos e Ausentes), Prévia de alterações e diálogos, e é só visual. Abrir um `.fmproj` agora carrega de verdade o logo e o fundo da tela inicial (aba Tela inicial com prévia, Prévia de alterações, geração e ao salvar o projeto). A Prévia de alterações ocupa toda a largura e ganhou a categoria **Arte**. **Exportar arte (PNG)** grava só a ilustração interna da carta (102×96, com transparência), não o quadro composto.
17. **Avisos do núcleo no idioma da interface.** Os avisos e erros que o núcleo escreve em espanhol (simulação da Prévia, conversores da tela inicial, abrir/salvar/extrair projeto, motor de drops) agora aparecem em PT, EN ou ES conforme a interface; o que não tem tradução continua no texto original.
18. **Interface Tk antiga mantida em `legacy/`**, apenas como referência até o 1.0.

## Créditos e licenças

- Projeto original: **ZeuskaF**, [ygo-fm-rom-suite](https://github.com/ZeuskaF/ygo-fm-rom-suite) — licença MIT. O aviso de copyright original está em [LICENSE](LICENSE).
- Este fork foi desenvolvido por **Iago**, com a coautoria de **Claude** (Anthropic), que consta nos commits.
- Fonte **Inter** (SIL Open Font License 1.1) — `webui/static/fonts/OFL.txt`.
- Componentes de terceiros do executável (pywebview, pythonnet etc.): [THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md).

## Aviso legal

*Yu-Gi-Oh!* e *Yu-Gi-Oh! Forbidden Memories* são marcas e direitos autorais da Konami Digital Entertainment e de Kazuki Takahashi. Este projeto é independente, sem fins comerciais, voltado a pesquisa, preservação e modding. **Nenhuma ROM, ISO ou dado proprietário do jogo é distribuído aqui**: use somente a sua própria cópia legítima.
