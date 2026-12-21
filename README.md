<p align="center"><img src="assets/icon.svg" width="112" alt="codescars: um grafo de três nós com uma ligação costurada"></p>

# codescars

[![testes](https://github.com/marcioviniciusspiridigliozzi-dot/codescars/actions/workflows/test.yml/badge.svg)](https://github.com/marcioviniciusspiridigliozzi-dot/codescars/actions/workflows/test.yml) ![licença MIT](https://img.shields.io/badge/licen%C3%A7a-MIT-blue) ![Claude Code plugin](https://img.shields.io/badge/Claude%20Code-plugin-orange)

**O seu código lembra onde já doeu. Agora o Claude também.**

Toda equipe tem aquele conhecimento que não está escrito em lugar nenhum: o teste distante que quebra quando você muda um campo, a regra de release que todo mundo esquece, o comando certo para validar, o arquivo que parece ser o lugar certo mas só repassa a chamada. O **codescars** é um plugin para o [Claude Code](https://claude.com/claude-code) que aprende esse conhecimento **sozinho, a partir das suas próprias sessões**, e o entrega ao agente **no momento exato em que ele toca o código** — preso ao nó certo do grafo do seu repositório.

Sem comando novo, sem `.md` espalhado, sem você precisar lembrar de documentar.

> **English summary.** codescars is a Claude Code plugin that learns a codebase's "scars" — pitfalls, hidden couplings, team rules, the right way to test — from your own sessions, and injects them right before Claude touches the file. Knowledge is attached to the nodes of a local code graph ([graphify](https://pypi.org/project/graphifyy/), optional), so a single graph query answers both *where is it* and *what already broke there*. Measured on v0.3 with real Claude Code sessions: on 12 real pitfalls taken from production repositories (Java, Python, React), mistakes dropped **57%** (30 → 13 in 120 sessions, p = 0.007), and on the pitfalls Claude doesn't catch on its own, success went from **50% to 93%**. In controlled lab runs with a learned scar, the trap rate fell from 20/30 to 5/30, with **34% fewer tokens, 40% fewer tool calls and 42% lower cost** per session (p < 0.001). The curator costs about **US$ 0.40/month**. Prompts are in Portuguese (translations welcome!). macOS and Linux.

## Em 30 segundos

Uma sessão sua caiu numa armadilha e consertou. Na próxima vez que **qualquer** sessão (sua ou de um subagente) for mexer naquele arquivo, o Claude recebe isto antes de agir:

```
[codescars] cicatrizes conhecidas de app/api.py:
- ligação com tools/contrato.json: Ao mudar as chaves de serializar, o teste test_zz_compat falha
  enquanto o contrato publicado não for regravado. Rode `python3 tools/contrato.py` e depois ./check.sh.
```

Ninguém escreveu essa nota. Ela nasceu de um erro real, foi conferida por regras no código e agora protege todas as sessões seguintes.

E quando o agente pergunta ao grafo onde algo está, a resposta já vem com o que se sabe daquele lugar:

```
$ graphify query "onde a descrição do código de cobrança é montada"
NODE describe [src=app/billing.py loc=L2 ...]
...
[codescars] o que já se sabe dos nós que o grafo achou:
- describe() quebra com código fora de CODES: regenere codes_gen antes de testar.
```

## O que você ganha

| | resultado medido (v0.3) |
|---|---|
| **Menos erros em código real** | em 12 armadilhas reais, tiradas de repositórios de produção em Java, Python e React, os erros caíram **57%**: de 30 para 13 em 120 sessões (p = 0,007). Nas armadilhas que o Claude não percebe sozinho, ele passou a acertar **93%** das vezes, contra 50% |
| **Menos tropeços repetidos** | no laboratório, onde a cicatriz já tinha sido aprendida, a armadilha caiu de **20 em 30** sessões para **5 em 30** (p < 0,001) |
| **Regras do time respeitadas** | uma regra dita uma vez pelo usuário passou a ser seguida em **15 de 15** sessões novas (sem o plugin: 4 de 15) |
| **Mais rápido e mais barato quando há cicatriz** | **−34% de tokens**, **−40% de chamadas de ferramenta**, **−32% de tempo** e **−42% de custo** por sessão (medianas, p < 0,001) |
| **Busca mais enxuta em código desconhecido** | apontado para o grafo, o Haiku gastou **−6% de tokens** no geral (p = 0,006) e **−23%** ao planejar mudanças num repositório Java de ~10 mil arquivos |
| **Custo de manutenção quase zero** | o curador (Haiku) custa ~**US$ 0,40 por mês** de uso de modelo num histórico real de 60 dias |
| **Invisível no dia a dia** | o hook leva **~15 ms** num comando comum e **~40 ms** ao abrir um arquivo |
| **Não incha** | no máximo 4 notas por arquivo; acima disso elas são fundidas; nota que não aparece em 60 dias é arquivada |

Os detalhes de cada número, com as condições e os limites, estão em [O que foi medido](#o-que-foi-medido).

## Como funciona

O codescars organiza o conhecimento em três camadas, todas automáticas:

| camada | o que guarda | quando aparece |
|---|---|---|
| **Cicatriz do nó** | armadilha, ligação perigosa entre arquivos, receita de teste, dica — presa a um arquivo ou função | quando o agente lê ou edita aquele arquivo, ou quando o grafo devolve aquele nó |
| **Aprendizado do código** | regra de negócio ou porquê que você ensinou sobre um arquivo ("esse campo leva a soma de PIS, COFINS e CSLL"), inclusive de um texto que você colou | quando o agente lê ou edita aquele arquivo |
| **Regra do projeto** | decisão que você disse em voz alta ("toda mudança em `app/` precisa de linha no VERSIONS.txt"); se ela vale só numa parte do código (um estudo, um módulo), fica presa àquela pasta | no primeiro toque no repositório em cada sessão — ou, a regra de pasta, no primeiro toque dentro dela |
| **Grafo do código** (graphify) | quem chama quem, onde cada coisa mora — local, na sua máquina | quando o agente consulta o grafo; criado com o seu "sim" e mantido em dia sozinho |

```
Claude vai ler/editar/buscar
 └─ PreToolUse (síncrono, sem LLM, ~15–40 ms)
      arquivo → (repositório, caminho) → cicatrizes ativas → injeta (≤ 4 notas do arquivo, ≤ ~250 tokens;
      no 1º toque do repositório, também as regras do projeto; no 1º toque de uma pasta, as regras dela)
      1ª busca de um subagente → avisa que o grafo existe

Claude consulta o grafo (graphify query / explain)
 └─ PostToolUse
      nós devolvidos → arquivos → cicatrizes desses arquivos → anexa à resposta

Claude termina a resposta
 └─ Stop (assíncrono, não bloqueia)
      filtro sem LLM: houve erro real → conserto → o mesmo teste voltou a passar?
                      o usuário corrigiu o agente? ditou uma regra? pediu "anota/guarda isso"?
      se sim → curador (Haiku, pelo seu próprio `claude`) propõe adicionar/confirmar/fundir/invalidar
             → regras no código decidem o que entra
      e, em segundo plano: notas conferidas contra o código atual; grafo criado ou atualizado se o código mudou

Um subagente termina
 └─ SubagentStop (assíncrono)
      o mesmo curador lê o transcript do subagente: o que ele errou e consertou também vira cicatriz
```

### Conhecimento de qualidade, por construção

O curador é um modelo pequeno, então quem decide o que entra é o código, não o prompt:

- **Só o que deixou marca.** O curador só é chamado quando algo aconteceu de verdade: um erro real seguido de conserto e verificação, uma correção sua ou uma regra que você ditou. ~60% das chamadas terminam sem nota nova, de propósito.
- **Erro do repositório, não do agente.** Falhas das ferramentas do próprio agente (ferramentas MCP, parâmetro ou JSON inválido, timeout de ferramenta) não contam como armadilha do código; um teste que estoura o tempo no Bash conta.
- **Prova literal.** Toda nota precisa citar um trecho literal da sessão; prova vinda só da resposta do assistente é recusada; decisão só entra com fala do usuário. Quando a lição veio de você, o curador cita a sua frase, e é ela que vale como prova, mesmo que a sessão também tenha escrito a regra num commit. Uma descoberta feita a partir da saída de um comando (o campo que volta como objeto, a lista que usa outro código) entra quando algo deu errado no turno, e a segunda passada barra o que for só hipótese.
- **Sem repetição.** Recusa nota que só parafraseia um comentário do arquivo ou o que já está no `AGENTS.md`/`CLAUDE.md`; quase-duplicata vira confirmação da nota existente.
- **Sem cautela inventada.** Notas do tipo "confirme com o usuário antes" são barradas — na primeira rodada do laboratório, uma nota assim fez 4 de 4 sessões pararem para perguntar em vez de concluir.
- **Segunda opinião.** Uma segunda passada do modelo confere se a nota não está repetindo algo que já estava escrito.
- **Sempre atual.** Depois de cada resposta, em segundo plano, as notas do repositório são conferidas contra o código: se o arquivo foi renomeado ou movido no git, a nota vai junto; se a função citada sumiu, a nota deixa de aparecer (e volta se ela voltar); se o arquivo sumiu, a nota sai de circulação até ele reaparecer (numa troca de branch, por exemplo).
- **Tamanho controlado.** Até 4 notas por arquivo e 8 regras por projeto; acima disso, um modelo mais forte (Sonnet) funde as notas guardando o histórico. Teto de ~1500 tokens injetados por contexto (cada subagente e cada compactação começam de novo).

### O grafo: seu, local, e sempre em dia

O codescars usa o [graphify](https://pypi.org/project/graphifyy/) como mapa do código e cuida dele por você:

- **é pessoal, como as notas:** o grafo fica em `~/.codescars/graphs/`, na sua máquina. Nada é gravado dentro do repositório — nem pasta, nem `.gitignore`, nem configuração do git;
- **só nasce com o seu "sim":** na primeira sessão num repositório grande (≥ 1000 arquivos de código), o Claude pergunta, uma única vez, se você quer o grafo. Respondeu sim, ele é criado em segundo plano — num repositório de ~10 mil arquivos Java, ~4 minutos, só análise sintática, sem custo de modelo. Mudou de ideia? `bin/codescars graph on` ou `bin/codescars graph off` (que também apaga o grafo local);
- **atualiza depois de cada resposta** se o código mudou desde a última atualização (incremental, segundos; se uma atualização falhar, espera um dia antes de tentar de novo);
- **funciona em worktrees**: cada worktree tem o seu grafo, que nasce como cópia do grafo do checkout principal e se atualiza sozinho; o de um worktree apagado é removido (o hook de commit do próprio graphify só cobre o checkout principal, e é assim que grafos envelhecem sem ninguém notar);
- **nunca roda fora de um repositório git**, onde o `graphify update` pode descartar o código sem avisar;
- se você já tinha um `graphify-out/` no repositório, ele é aproveitado como ponto de partida e não é alterado.

A dica de usar o grafo vai **para os subagentes**, que normalmente rodam em modelos rápidos e são quem mais ganha com ele. A sessão principal já se orienta muito bem sozinha.

## O que foi medido

Medimos a versão atual (v0.3) em três frentes, sempre com sessões reais do Claude Code (Sonnet), com e sem o plugin, em cópias descartáveis dos repositórios. Testes: Fisher para a armadilha, Mann-Whitney para o resto. Os resultados do laboratório sintético, inclusive das rodadas que deram errado e nos ensinaram algo, estão em `lab/out/`.

### 1. Repositórios reais: as cicatrizes evitam erros de verdade?

Partimos de cicatrizes que o curador aprendeu sozinho no histórico real de um desenvolvedor e escolhemos 12 que continuavam verdadeiras no código atual: um parâmetro que não pode ser removido, uma coluna que precisa de migração manual, um estado que não pode ir para a URL, um seletor de teste ambíguo. Para cada uma, uma tarefa realista que passa pelo arquivo, **sem nenhuma dica da armadilha**, e um verificador automático no resultado final (o diff e a resposta). 10 sessões sem e 10 com o plugin por tarefa, em repositórios de produção em Java, Python e React/TSX.

| 120 + 120 sessões | sem codescars | com codescars | |
|---|---|---|---|
| **armadilha evitada** | 90/120 (75%) | **107/120 (89%)** | p = 0,007 |
| erros | 30 | **13 (−57%)** | |
| React/TSX | 13/30 (43%) | **27/30 (90%)** | p < 0,001 |
| Java | 37/50 | 40/50 | |
| Python | 40/40 | 40/40 | o Claude já acertava sozinho |
| tarefa concluída | 120/120 | 120/120 | |
| tokens, chamadas, custo | | iguais | sem diferença significativa |

Em 7 das 12 tarefas o Claude acertou sozinho todas as vezes: a armadilha estava à vista no código. Nas tarefas em que ele errava sem o plugin (separadas depois de ver os dados, sem contar uma que nenhum dos dois braços acertou), a taxa de acerto foi de **50% para 93%** (20/40 → 37/40). É exatamente para isso que a cicatriz existe: o conhecimento que não está escrito no código. Em 2 tarefas de controle, que tocam arquivos com cicatriz mas não têm nada a ver com ela, o plugin não atrapalhou (+1% de tokens).

### 2. Laboratório controlado: as sessões aprendem sozinhas?

Repositórios pequenos com uma armadilha que só aparece ao executar (um contrato que precisa ser regravado, uma regra do time). Tudo do zero: banco vazio, uma sessão cai na armadilha e o curador registra a cicatriz; depois, 15 sessões novas sem e 15 com o plugin por cenário.

| cenários com cicatriz aprendida, 30 + 30 sessões | sem codescars | com codescars | |
|---|---|---|---|
| **caiu na armadilha** | 20/30 | **5/30** | p < 0,001 |
| regra do time desrespeitada | 11/15 | **0/15** | p < 0,001 |
| tokens de entrada (mediana) | 119 mil | **78 mil (−34%)** | p < 0,001 |
| chamadas de ferramenta | 5 | **3 (−40%)** | p < 0,001 |
| tempo | 12,5 s | **8,5 s (−32%)** | p < 0,001 |
| custo por sessão | US$ 0,031 | **US$ 0,018 (−42%)** | p < 0,001 |
| tarefa concluída | 29/30 | **30/30** | |

Num terceiro cenário, nenhuma das 5 sessões de aprendizado caiu na armadilha, então não havia o que aprender; sem nota, os dois braços ficaram iguais dentro do ruído. Num cenário de controle sem armadilha, o plugin custou +0,6 s e +US$ 0,002 por sessão (o cartão com as regras do projeto) e não mudou nenhum acerto.

### 3. Histórico real: o que o curador aprende do dia a dia?

O curador rodou sobre 60 dias de transcripts reais de um desenvolvedor (1.182 turnos, incluindo os de subagentes), em vários repositórios de produção:

| | |
|---|---|
| chamadas ao curador | 241 em 60 dias, mais 68 conferências rápidas (~US$ 0,80 no total, ~US$ 0,40/mês) |
| notas criadas | 63 cicatrizes e regras, no máximo 3 por arquivo |
| propostas barradas pelas regras do código | 67 (prova fraca, eco do que já estava escrito, dado pessoal, texto longo) |
| notas que voltaram a aparecer depois de criadas | 41, das quais 29 em outra sessão principal |
| qualidade (58 das 63 notas, conferidas contra o código atual por um modelo revisor) | **47% corretas e úteis**, 43% corretas mas redundantes (repetem um comentário ou mensagem que o código já tem: custam tokens, mas não enganam), **10% erradas** (código que mudou depois, uma decisão revertida no mesmo dia). Reduzir a redundância é a principal melhoria em aberto |

### Relatos de quem usa

- **[@cauamgs](https://github.com/cauamgs)** — TypeScript/Electron, Java, Python e sites; 30 dias de histórico, 24 sessões. O curador aprendeu 18 notas e **16 foram corretas e úteis na revisão humana dele**, com ~US$ 0,20 de curador no mês. As mais valiosas foram as regras ditas por ele mesmo, como "consultas ao banco de homologação só com SELECT", lembrada 9 vezes. ([#2](https://github.com/marcioviniciusspiridigliozzi-dot/codescars/issues/2))

Rodou no seu histórico? Abra uma issue com os números agregados de `codescars report` (sem conteúdo das sessões): cada relato ajuda a mostrar onde o plugin funciona.

### O que ainda queremos medir (ajuda bem-vinda!)

- **Cicatrizes + grafo juntos, e a dica por hook.** O ganho de receber as cicatrizes no resultado do grafo, e o da dica entregue aos subagentes, ainda não foram medidos.
- **Menos notas redundantes.** Quase metade das notas repete o que um comentário já diz. Ideias para o curador perceber isso antes de gravar são muito bem-vindas.
- **Mais repositórios e linguagens.** Os números acima vêm de repositórios Java, Python e React e de cenários sintéticos. Se você rodar `codescars backtest` e `codescars report` no seu histórico e compartilhar os números agregados, isso ajuda muito.

## Instalação

Requer Claude Code, `git` e Python 3.9+ (só biblioteca padrão). macOS e Linux; no Windows, via WSL.

**O graphify é opcional.** Sem ele, as cicatrizes e as regras do projeto funcionam exatamente igual; só a camada do grafo fica inativa — nenhuma pergunta, nenhum erro. Se quiser o grafo:

```
uv tool install graphifyy        # ou: pipx install graphifyy
```

No Claude Code:

```
/plugin marketplace add marcioviniciusspiridigliozzi-dot/codescars
/plugin install codescars@codescars
```

Pronto. Não há nada para configurar. O que acontece a partir daí:

- **No começo, nada visível.** A primeira cicatriz nasce quando uma sessão erra, conserta e verifica, ou quando você corrige o agente ou dita uma regra. A partir daí ela aparece para as próximas sessões que tocarem aquele arquivo.
- **Num repositório grande** (≥ 1000 arquivos de código), o Claude pergunta uma vez se você quer um grafo local. Se sim, ele é criado em `~/.codescars/graphs/` e se mantém em dia sozinho; o repositório não ganha nenhum arquivo.
- **Para ver o que foi aprendido:** `bin/codescars ls`. Para desligar numa sessão: `CODESCARS_OFF=1`; de vez: `/plugin disable codescars`.

Sem o graphify, `codescars stats` lembra como instalar; nada mais muda.

Para testar sem instalar: `claude --plugin-dir /caminho/para/codescars`.

## Comandos

O executável fica na pasta do plugin (`bin/codescars`; numa instalação pelo marketplace, em `~/.claude/plugins/cache/codescars/codescars/<versão>/`).

```
bin/codescars ls [trecho]   # cicatrizes ativas (filtra por caminho)
bin/codescars show <id>     # detalhe, evidência e histórico da nota
bin/codescars rm <id>       # invalida uma nota (fica no histórico)
bin/codescars stats         # volume, injeções, custo do curador, latência do hook, graphify
bin/codescars graph [on|off] # grafo local do repositório atual: criar e manter / apagar (sem argumento: estado)
bin/codescars backtest      # roda o curador sobre seus transcripts passados (banco separado, em ~/.codescars/backtest)
bin/codescars report        # relatório do backtest, com a economia estimada
bin/codescars import [ids]   # leva notas do backtest para o banco das sessões (--exclude, --reviewed, --dry-run)
```

**Do backtest para as sessões.** O backtest grava num banco separado, então o que ele aprendeu não aparece nas suas sessões até você importar. Revise com `codescars report` (gera `AMOSTRA.md`) ou rotule com `codescars review --db ~/.codescars/backtest/backtest.db`, e depois:

```
bin/codescars import --dry-run           # o que entraria
bin/codescars import --exclude 2 3       # todas as ativas, menos estas
bin/codescars import --reviewed          # só as que você rotulou como corretas e úteis
```

As notas ganham IDs novos, as já existentes (mesmo órfãs ou removidas por você) não se repetem, o teto por arquivo vale (também na simulação), as notas marcadas como erradas no `review` ficam de fora, e os mapas só entram com `CODESCARS_MAPS=1`. A ligação de uma nota com a regra do projeto se mantém mesmo quando a regra foi importada antes, em outro lote. Bancos de backtest de versões antigas também são aceitos. A identidade dos repositórios e worktrees que o backtest viu também é copiada; sem ela, uma nota de arquivo que só existe num worktree viraria órfã.

Dizer numa sessão "essa nota está errada" também funciona: o curador vê e invalida.

## Configuração (opcional)

| variável | padrão | |
|---|---|---|
| `CODESCARS_MODEL` | `haiku` | modelo do curador |
| `CODESCARS_CONSOLIDATE_MODEL` | `sonnet` | modelo que funde notas quando um arquivo passa de 4 |
| `CODESCARS_HOME` / `CODESCARS_DB` | `~/.codescars` | onde ficam o banco SQLite e os logs |
| `CODESCARS_GRAPH` | `1` | `0` desliga a camada do grafo (pergunta, atualização, dica e cicatrizes no resultado) |
| `CODESCARS_GRAPH_MIN_FILES` | `1000` | tamanho mínimo (arquivos de código) para oferecer um grafo |
| `CODESCARS_MAPS` | — | `1` liga os mapas experimentais de "busca longa" (desligados por padrão: o grafo cobre melhor) |
| `CODESCARS_IGNORE` | — | regex extra de caminhos a ignorar |
| `CODESCARS_OFF` | — | desliga tudo |
| `CODESCARS_PYTHON` | detectado | interpretador Python |

**Identidade do repositório** = URL do remote `origin`, então clones e worktrees do mesmo projeto compartilham as notas (forks não). Um clone de uma pasta local (`git clone ~/repo /tmp/build`) herda a identidade do repositório de lá. Sem remote, vale o diretório `.git`. Fora de um repositório git nada vira nota: a única identidade seria a própria pasta, e a nota nunca mais apareceria.

## Privacidade e segurança

- **Tudo fica na sua máquina**, em `~/.codescars/` (visível só para o seu usuário): as notas, os grafos e os logs. Nada é gravado dentro dos seus repositórios, então nada vai parar num commit. O curador envia trechos das sessões ao modelo pelo seu próprio `claude`, exatamente como uma sessão normal, usando a sua assinatura ou chave.
- **Dados pessoais:** notas com padrão de CPF, e-mail, IP, domínio ou valores em R$ são recusadas. Nomes de pessoas e empresas não são detectados automaticamente — revise com `codescars ls` se trabalhar com dados sensíveis.
- **Repositórios não confiáveis:** texto plantado num repositório (saída de teste, mensagem de erro) poderia induzir uma nota. Por isso cada nota vale só para o seu repositório, o texto injetado deixa claro que não é instrução do usuário, e notas com download, `| sh`, remoção recursiva, `sudo`, credenciais e similares são recusadas quando não vêm de você. Mesmo assim, em repositórios em que você não confia, use `CODESCARS_OFF=1`.
- As chamadas ao `git` feitas pelo plugin desativam `core.fsmonitor` e `core.hooksPath` do repositório; o graphify nunca é instalado automaticamente.

## Contribua

O codescars é pequeno de propósito (um arquivo Python, só biblioteca padrão) e fácil de entender. Boas portas de entrada:

- **Traduzir os prompts** (`prompts/*.md`) para inglês e outras línguas — os gatilhos (correção, regra) já entendem português e inglês.
- **Novos cenários de laboratório** em `lab/scenarios/` — cada um é um repositório mínimo com uma armadilha, uma tarefa e um `verify.sh`.
- **Seguir funções renomeadas**, não só arquivos (hoje a nota de uma função que mudou de nome deixa de aparecer, em vez de acompanhá-la).
- **Cicatrizes em `graphify path`** (hoje só `query` e `explain` trazem as notas junto).
- **Seus números:** rode `bin/codescars backtest` e `bin/codescars report` no seu histórico e abra uma issue com os agregados (sem conteúdo das sessões).

Para rodar os testes: `python3 test_codescars.py`. Para reproduzir o laboratório:

```
python3 lab/run_lab.py --v7 --n 10                               # cicatrizes: com × sem × versão anterior
python3 lab/run_lab.py summarize lab/out/results-v7.json         # refaz as tabelas
LAB_REPO=<nome> python3 lab/run_graph_lab.py --reps 3 --model haiku   # grafo × sem grafo num repositório seu
```

O `run_graph_lab.py` espera uma cópia do repositório em `lab/runs/_<nome>/` e as tarefas em `lab/private/<nome>/tasks.json` (fora do git, porque falam do seu código). As sessões do laboratório rodam com permissões liberadas, sem rede, dentro de cópias descartáveis.

## Limitações conhecidas

- A nota chega quando o agente toca o arquivo ou consulta o grafo. Um comando que não cita arquivo nenhum (`pytest` puro) não dispara injeção.
- A detecção de "erro real" e a extração de caminhos de comandos Bash são heurísticas.
- Com muitas sessões em paralelo, o banco pode estar ocupado num instante; nesse caso o hook simplesmente não injeta naquela chamada.
- Os prompts estão em português.

## Contribuidores

- [@marcioviniciusspiridigliozzi-dot](https://github.com/marcioviniciusspiridigliozzi-dot): criação e manutenção
- [@cauamgs](https://github.com/cauamgs): comando `import` ([#1](https://github.com/marcioviniciusspiridigliozzi-dot/codescars/pull/1)), primeiro relato de uso ([#2](https://github.com/marcioviniciusspiridigliozzi-dot/codescars/issues/2)) e o diagnóstico das falhas do harness ([#3](https://github.com/marcioviniciusspiridigliozzi-dot/codescars/issues/3))

Quer aparecer aqui? Veja [Contribua](#contribua).

## Licença

MIT
