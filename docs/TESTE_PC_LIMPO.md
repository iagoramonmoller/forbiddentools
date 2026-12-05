# Teste do executável em um PC limpo (sem Python)

Pasta/zip: `Forbidden Tools (exe)\FM_Suite\FM_Suite.exe` (gerada por `tools\build_exe.ps1`). Não precisa instalar Python nem nada do projeto.
Para o teste, copie a pasta **inteira** `FM_Suite` (o `.exe` não funciona sozinho: depende da subpasta `_internal`) ou descompacte `FM_Suite.zip`.

## A. PC com WebView2 (Windows 11, ou Windows 10 com o Edge atual)
1. Abra `FM_Suite.exe` com dois cliques. A janela «Forbidden Tools» deve aparecer em poucos segundos (1–5 s), sem janela preta de console.
2. Confira: logo, fonte Inter, ícones e bandeiras PT/EN/ES aparecem (nada depende de internet; pode testar com o Wi‑Fi desligado). Troque o idioma e veja os textos mudarem.
3. **Carregar ISO original** → escolha `Vanilla.img`. O selo deve ficar «Base: ISO Vanilla» e os módulos se destravam.
4. Edite algo (ex.: ATK de uma carta), **Gerar nova ROM**, escolha uma pasta e conclua. A janela de resultado mostra os arquivos e o SHA-256.
5. Verificação automática do build de referência (sem usar a interface). No PowerShell, dentro da pasta `FM_Suite`:
   ```powershell
   .\FM_Suite.exe --selftest "C:\caminho\Vanilla.img" "C:\Temp\selftest"
   ```
   Abre uma caixa com o resultado e grava `C:\Temp\selftest\selftest.txt`. Esperado: `OK: igual ao build de referência.` com SHA-256
   `574400d34a8947cb2d03cafe0a2b8276f1ec9b38585c4ee7d884197a74627605` (tamanho 517 872 768 bytes). Acrescente `--quiet` para não mostrar a caixa.
6. Preferências e registro ficam em `%APPDATA%\ForbiddenTools\` (nunca na pasta do `.exe`): `error.log` (vazio se tudo correu bem) e `webview\` (dados do navegador embutido). Para um teste isolado, defina `FM_SUITE_CONFIG_DIR` apontando para outra pasta.

## B. PC sem WebView2
1. Para simular em um PC que **tem** WebView2, sem desinstalar nada:
   ```powershell
   $env:FM_SUITE_SIMULATE_NO_WEBVIEW2 = "1"; .\FM_Suite.exe
   ```
2. Esperado: uma caixa «Falta o WebView2» (PT/EN/ES, conforme o idioma salvo nas preferências; padrão PT) com o endereço de download e a pergunta «Abrir a página de download agora?». Só abre o navegador se você responder **Sim**; nada é baixado nem instalado sozinho. O programa então fecha, sem travar nem gerar relatório de erro.
3. Em um PC realmente sem o runtime: instale o «Evergreen Runtime» da página indicada (https://developer.microsoft.com/microsoft-edge/webview2/) e repita o passo A.

## Se algo der errado
- Envie o conteúdo de `%APPDATA%\ForbiddenTools\error.log`.
- O Windows SmartScreen pode avisar «O Windows protegeu o computador» (executável novo, sem assinatura digital): «Mais informações» → «Executar assim mesmo». Alguns antivírus podem dar falso positivo em executáveis do PyInstaller; a pasta é gerada sem UPX para reduzir esse risco.
