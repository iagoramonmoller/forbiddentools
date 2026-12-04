# Glossário oficial de tradução (PT-BR / EN / ES)

Fonte de verdade para `locales/pt.json`, `locales/en.json` e `locales/es.json`. Qualquer tradução nova deve usar estes termos.
O teste `tests/test_i18n.py` falha se «mazo/mazos» aparecer em `pt.json` ou `en.json`.

## Termos fixos

| Conceito | PT-BR | EN | ES (fonte) |
|---|---|---|---|
| Baralho de um duelista / do jogador | baralho (**nunca «mazo»**) | deck | mazo |
| Baralho inicial | baralho inicial | Starting deck | Mazo inicial |
| Pool de baralho (técnico) | pool Deck | Deck pool | pool Deck |
| Fusão / fusões | fusão / fusões | fusion(s) | fusión / fusiones |
| Oponente(s) | oponente(s) | opponent(s) | oponente(s) |
| Drops | drops | drops | drops |
| ISO original | ISO original | original ISO | ISO original |
| ISO Vanilla | ISO Vanilla | Vanilla ISO | ISO Vanilla |
| Gerar nova ROM | Gerar nova ROM | Generate new ROM | Generar nueva ROM |
| Salvar / Abrir projeto | Salvar / Abrir projeto | Save / Open project | Guardar / Abrir proyecto |
| Restaurar originais | Restaurar originais | Restore originals | Restaurar originales |
| Zona de perigo | Zona de perigo | Danger zone | Zona de peligro |
| Prévia de alterações | Prévia de alterações | Change preview | Vista previa de cambios |
| Simular compilação | Simular compilação | Simulate build | Simular compilación |
| Registro e console | Registro e console | Log and console | Registro y consola |
| Preferências | Preferências | Preferences | Preferencias |
| Compilar (a ROM) | compilar / compilação | build | compilar / compilación |
| Excluir (apagar) | excluir / exclusão | delete / deletion | eliminar / eliminación |
| Baú de cartas do jogador | baú | chest | baúl |
| Sorteio de carta (pool) | sorteio | draw | extracción / sorteo |
| Classificação do duelo (POW/TEC + S/A/B/C/D) | classificação (a letra: «rank») | rating (the letter: «rank») | calificación (la letra: «rango») |
| Senha da carta (8 dígitos) | senha | password | contraseña |
| Custo da carta | custo (Star Chips) | cost (Star Chips) | coste / costo |

## Termos técnicos que **não** se traduzem

SLUS, WA_MRG, SU.MRG, EDC / ECC, Reed-Solomon L-EC, pool, SA-POW, BCD, SA-TEC, POW, TEC, Guardian Star, Starchips / Star Chips,
starter slots, ATK, DEF, LP, PNG, ISO, CUE, BIN, MOD, DuckStation, ePSXe, RetroArch.

## Convenções

- Parâmetros `{nome}` e formatos (`{id:03d}`, `{count:,}`, `{value!r}`) ficam **idênticos** em todos os idiomas.
- Quebras de linha, espaços iniciais/finais e símbolos (`➔`, `⛔`, `⚠`, `✔`, `⚪`, `«»`) se mantêm como no ES.
- Nomes de botões citados dentro de frases usam as mesmas palavras do botão: «📜 Carregar ISO original» / «📜 Load original ISO».
- PT-BR: registro neutro, imperativo de 2ª pessoa «você» (Selecione, Carregue). EN: imperativo curto (Select, Load).
- Maiúsculas: títulos de diálogo em PT/EN com só a 1ª palavra maiúscula (como no Figma: «Zona de perigo», «Danger zone»).

## Chaves ambíguas (decisão tomada)

| Chave(s) | Ambiguidade | Decisão |
|---|---|---|
| `ui.module.drops`, `ranks.*` | «calificación» = nota do duelo e também o pool de drop | PT «classificação», EN «rating»; a letra S/A/B/C/D é «rank» |
| `*.equalize_plan_*` | «igualar categorías» | PT «categorias» (os 3 pools de drop), EN «categories» |
| `common.restablecido`, `common.confirmar_restablecimiento` | «restablecer» ≠ «restaurar» (voltar ao padrão vs. às originais) | PT «redefinir», EN «reset»; «restaurar/restore» fica só para a ISO original |
| `common.atencion` / `common.advertencia` | dois títulos quase iguais | PT «Atenção» / «Aviso», EN «Attention» / «Warning» |
| `starter.*` «sorteo/extracción» | sorteio de uma carta do pool | PT «sorteio», EN «draw» |
| `restore.*` «ámbito» | escopo da restauração | PT «escopo», EN «scope» |
| `cards.open_bulk_edit_dialog_7/8` «Estrella 1/2» | refere-se a Guardian Star | PT «Estrela 1/2», EN «Star 1/2» (como no ES) |
| `validation.*` «extracciones» (draws) | pesos × sorteios do baralho inicial | PT «sorteios», EN «draws» |
| `changelog.*` «arte inyectado» | arte personalizada gravada na ISO | PT «injetada», EN «injected» |
