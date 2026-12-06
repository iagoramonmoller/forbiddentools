# Teste do executável em um PC limpo (sem Python)

Pasta/zip: `Forbidden Tools (exe)\FM_Suite\FM_Suite.exe` (gerada por `tools\build_exe.ps1`). Não precisa instalar Python nem nada do projeto.
Para o teste, copie a pasta **inteira** `FM_Suite` (o `.exe` não funciona sozinho: depende da subpasta `_internal`) ou descompacte `FM_Suite.zip`.

## A. PC com WebView2 (Windows 11, ou Windows 10 com o Edge atual)
1. Abra `FM_Suite.exe` com dois cliques. A janela «Forbidden Tools» deve aparecer em poucos segundos (1–5 s), sem janela preta de console.
2. Confira o **ícone**: o `.exe` no Explorer, a janela na barra de tarefas e o Alt+Tab devem mostrar a mão com a engrenagem (Forbidden Tools), não o ícone genérico do Windows. Se a barra ainda mostrar o ícone antigo, é o cache de ícones do Explorer: reinicie o Explorer ou copie o `.exe` para outra pasta. Confira também: logo, fonte Inter, ícones e bandeiras PT/EN/ES aparecem (nada depende de internet; pode testar com o Wi‑Fi desligado). Troque o idioma e veja os textos mudarem.
3. **Carregar ISO original** → escolha `Vanilla.img`. O selo deve ficar «Base: ISO Vanilla» e os módulos se destravam.
4. Edite algo (ex.: ATK de uma carta), **Gerar nova ROM**, escolha uma pasta e conclua. A janela de resultado mostra os arquivos e o SHA-256.
4b. **Importação seletiva de um projeto.** Em **Projeto**, salve um projeto (**Salvar projeto…**), edite outra coisa (ou abra outra ISO de mod com **Extrair projeto de uma ISO de mod…**) e use **Abrir projeto (.fmproj)…**. Abre-se «O que importar do projeto» com uma caixa por categoria que difere da Vanilla e a contagem (ex.: «Fusões | 1.200 fusões»); todas vêm marcadas. Desmarque algumas, clique em **Importar** e confira que só o marcado entrou. Um projeto igual à Vanilla mostra «Nada para importar». Não existe mais «Importar de mod…» dentro de Oponentes ou Baralho inicial: use Extrair + Abrir com a seleção.
4c. **Drops: tabela «Todos» e «Igualar ao baralho».** Em **Drops e classificações**, abra a aba **Todos**: uma linha por carta do duelista, com o peso em SA-POW, BCD e SA-TEC (vazio = a carta não está naquele pool). Digite um peso numa célula (fica destacada), apague outra e clique em **Salvar alterações**: o aviso mostra as somas por categoria (2048 = OK) e **Desfazer** volta tudo de uma vez. Um valor não numérico fica marcado e bloqueia o botão. Depois clique em **Igualar ao baralho…**: o diálogo avisa que SUBSTITUI o conteúdo das categorias marcadas pelas cartas do baralho do oponente, mostra a prévia (cartas distintas, peso de cada uma e a soma antes → depois). Confirme e veja na aba **Todos** que só ficaram as cartas do baralho, com a soma em 2048. Com «Aplicar aos 39 duelistas» cada um usa o próprio baralho. **Desfazer** restaura o estado anterior.
5. Verificação automática do build de referência (sem usar a interface). No PowerShell, dentro da pasta `FM_Suite`:
   ```powershell
   .\FM_Suite.exe --selftest "C:\caminho\Vanilla.img" "C:\Temp\selftest"
   ```
   Abre uma caixa com o resultado e grava `C:\Temp\selftest\selftest.txt`. Esperado: `OK: igual ao build de referência.` com SHA-256
   `574400d34a8947cb2d03cafe0a2b8276f1ec9b38585c4ee7d884197a74627605` (tamanho 517 872 768 bytes). Acrescente `--quiet` para não mostrar a caixa.
6. Preferências e registro ficam em `%APPDATA%\ForbiddenTools\` (nunca na pasta do `.exe`): `error.log` (vazio se tudo correu bem) e `webview\` (dados do navegador embutido). Para um teste isolado, defina `FM_SUITE_CONFIG_DIR` apontando para outra pasta.

## A2. Gerar um patch e aplicá-lo como jogador (aplicador `.bps`)
Este fluxo vale para quem recebe o patch de outra pessoa e **não tem** a suite.
1. Na suite, abra **Gerar nova ROM**. Em **O que gerar** cada saída tem a sua caixa: ROM (`.bin` e `.cue`), cópia `.iso` (marcada por padrão), changelog, **Exportar patch (.bps e manifest.json)**, **Incluir o aplicador (.exe)**, **Salvar o projeto (.fmproj) com o mesmo nome** e verificação. Se nada que gere imagem (`.bin` ou `.iso`) ou patch estiver marcado, o botão «Gerar nova ROM» fica desativado com um aviso. Os padrões ficam em **Preferências › Geração**. Dá para gerar só o patch: a imagem é criada numa pasta temporária, verificada e descartada. Ao terminar, a pasta `<nome>_patch\` contém: `<nome>.bps`, `manifest.json` e `FM_Patcher.exe` (+ pasta `_internal`). A janela de resultado mostra «ROM gerada e verificada» com as conferências (tamanho, ISO 9660, EDC/ECC dos setores alterados, só SLUS/WA_MRG/SU.MRG alterados e SHA-256).
2. Copie a pasta do patch **inteira** para o outro PC (pode zipar). Nesse PC não é preciso ter Python, WebView2 nem a suite.
3. Abra `FM_Patcher.exe` (o `.bps` ao lado é detectado sozinho). Escolha a imagem **Vanilla `.bin` de 2352 bytes por setor** (a mesma usada para gerar o patch). O programa confere tamanho, CRC32, SHA-1 e SHA-256 e mostra uma mensagem clara se a imagem for outra (inclusive um `.iso` de 2048 bytes por setor).
4. **Aplicar patch**: barra de progresso, verificação do hash do resultado e gravação de `<nome>.bin` + `<nome>.cue` na pasta escolhida (padrão: ao lado da Vanilla). Se o hash final não bater com o manifest, **nada** é gravado.
5. Teste sem interface (útil para automatizar), dentro da pasta do aplicador:
   ```powershell
   .\FM_Patcher.exe --apply "C:\patch\ref.bps" "C:\caminho\Vanilla.img" "C:\Temp\saida"
   ```
   Grava `C:\Temp\saida\ref.bin`, `ref.cue` e `aplicador.txt` (resultado). Esperado para a build de referência: SHA-256 `574400d3…7605`.
6. O aplicador **não usa rede** e tem interface em PT/EN/ES (caixa «Idioma», padrão: idioma do Windows).
7. Se o aplicador fechar com uma caixa «Unhandled exception», anote o texto dela (é o traceback do PyInstaller) e envie junto com o `.bps` e o `manifest.json`.

## B. PC sem WebView2
1. Para simular em um PC que **tem** WebView2, sem desinstalar nada:
   ```powershell
   $env:FM_SUITE_SIMULATE_NO_WEBVIEW2 = "1"; .\FM_Suite.exe
   ```
2. Esperado: uma caixa «Falta o WebView2» (PT/EN/ES, conforme o idioma salvo nas preferências; padrão PT) com o endereço de download e a pergunta «Abrir a página de download agora?». Só abre o navegador se você responder **Sim**; nada é baixado nem instalado sozinho. O programa então fecha, sem travar nem gerar relatório de erro.
3. Em um PC realmente sem o runtime: instale o «Evergreen Runtime» da página indicada (https://developer.microsoft.com/microsoft-edge/webview2/) e repita o passo A.

## Se algo der errado
- Envie o conteúdo de `%APPDATA%\ForbiddenTools\error.log`.

## Aviso do Windows (SmartScreen) — os `.exe` não têm assinatura digital
O Windows pode mostrar «O Windows protegeu o computador». Isso acontece com qualquer executável novo e sem assinatura; não significa que o arquivo seja perigoso.
1. Clique em **Mais informações**.
2. Clique em **Executar assim mesmo**.

Se o arquivo veio de um `.zip` baixado, o Windows marca cada arquivo dele. Antes de extrair: botão direito no `.zip` › Propriedades › marque **Desbloquear** › OK.

**Confira o zip antes de abrir.** No PowerShell, na pasta do zip, compare o resultado com o SHA-256 informado no `LEIA-ME.md` do pacote:
```powershell
Get-FileHash .\FM_Suite.zip -Algorithm SHA256
```
**Quer evitar o aviso?** O `.bps` puro (e o `manifest.json`) não é executável e não dispara o SmartScreen: quem já tem o aplicador ou outro programa de patch BPS pode aplicá-lo sem usar nenhum `.exe` novo. Alguns antivírus podem dar falso positivo em executáveis do PyInstaller; a pasta é gerada sem UPX para reduzir esse risco.
