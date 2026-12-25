# Instalador e atualizações

## Para quem usa
- Baixe `ForbiddenTools-Setup-<versão>.exe` na página de [Releases](https://github.com/iagoramonmoller/forbiddentools/releases) e execute.
- Instala **só para você** (sem administrador) em `%LOCALAPPDATA%\Programs\Forbidden Tools`; na primeira tela dá para escolher «para todos os usuários» (pede administrador). Cria o atalho no Menu Iniciar (e, se marcar, na Área de trabalho) e registra o programa em **Configurações › Aplicativos › Aplicativos instalados**, de onde se desinstala.
- O instalador não tem assinatura digital: o SmartScreen pode avisar. **Mais informações › Executar assim mesmo**.
- Ao desinstalar, o programa pergunta se quer apagar também as preferências (`%APPDATA%\ForbiddenTools`); a resposta padrão é **não**. Seus projetos, ISOs e patches nunca são tocados.

## Atualizações
- Em **Preferências › Atualizações** o botão *Procurar atualizações* compara a versão instalada com as releases do GitHub (pré-releases incluídas, porque o projeto está em BETA). A opção *Buscar ao abrir* (ligada por padrão, no máximo uma vez por dia) faz a mesma conferência em segundo plano e só avisa se houver versão nova. **Nada é atualizado sozinho.**
- No aviso há as novidades da release, e os botões *Ver no GitHub* e *Baixar e instalar*. Este baixa `ForbiddenTools-Setup-<versão>.exe` **da própria release do repositório**, confere o SHA-256, abre o instalador e fecha o app (se houver alterações sem salvar, pede para salvar antes). O instalador atualiza por cima e mantém as preferências.
- Sem internet (ou se o GitHub recusar) a conferência falha em silêncio ao abrir e com um aviso curto quando pedida; o app segue normal.
- A API do GitHub sem login permite 60 consultas/hora por IP; se estourar, o app usa o feed `releases.atom`, que não tem esse limite.

## Para quem publica uma versão
1. Mude `SUITE_VERSION` em `services/version.py` (SemVer: `0.9.2`, `0.10.0-beta.1`…) e atualize o CHANGELOG.
2. `powershell -ExecutionPolicy Bypass -File tools\build_installer.ps1` — refaz o app (PyInstaller, com o aplicador) e gera `dist\installer\ForbiddenTools-Setup-<versão>.exe` e `….exe.sha256`. Requer o Inno Setup 6 (`winget install JRSoftware.InnoSetup --scope user`). `-SkipBuild` reaproveita `dist\FM_Suite`.
3. Crie a release no GitHub com a tag `v<versão>` (marque *pre-release* enquanto for BETA) e anexe **os dois arquivos**: o `.exe` e o `.exe.sha256`. O nome `ForbiddenTools-Setup-*.exe` é o que o app procura; sem o `.sha256` (ou o `digest` que o próprio GitHub calcula) o app só oferece abrir a página da release.
4. Teste antes de anunciar: instale a versão anterior, abra *Preferências › Atualizações* e confirme que a nova aparece.

O `AppId` do instalador (`installer\ForbiddenTools.iss`) é fixo: é ele que faz a versão nova atualizar por cima da antiga. Não o altere.
