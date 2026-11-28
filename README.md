# codescars

[![testes](https://github.com/marcioviniciusspiridigliozzi-dot/codescars/actions/workflows/test.yml/badge.svg)](https://github.com/marcioviniciusspiridigliozzi-dot/codescars/actions/workflows/test.yml) ![licença MIT](https://img.shields.io/badge/licen%C3%A7a-MIT-blue) ![Claude Code plugin](https://img.shields.io/badge/Claude%20Code-plugin-orange)

**O seu código lembra onde já doeu. Agora o Claude também.**

Toda equipe tem aquele conhecimento que não está escrito em lugar nenhum: o teste distante que quebra quando você muda um campo, a regra de release que todo mundo esquece, o comando certo para validar, o arquivo que parece ser o lugar certo mas só repassa a chamada. O **codescars** é um plugin para o [Claude Code](https://claude.com/claude-code) que aprende esse conhecimento **sozinho, a partir das suas próprias sessões**, e o entrega ao agente **no momento exato em que ele toca o código** — preso ao nó certo do grafo do seu repositório.

Sem comando novo, sem `.md` espalhado, sem você precisar lembrar de documentar.

> **English summary.** codescars is a Claude Code plugin that learns a codebase's "scars" — pitfalls, hidden couplings, team rules, the right way to test — from your own sessions, and injects them right before Claude touches the file. Knowledge is attached to the nodes of a code graph ([graphify](https://pypi.org/project/graphifyy/)), so a single graph query answers both *where is it* and *what already broke there*. In controlled lab runs, sessions with learned scars fell into the trap **0/40 times vs 17/40** without the plugin (p < 0.001), with **20% fewer input tokens** (median) and **fewer tool calls**. In a large unfamiliar Java repository, pointing a fast model (Haiku) to the graph cut its tokens by **6% overall (p = 0.006) and 23% when planning changes**. The curator costs about **US$ 0.40/month** of model usage. Prompts are in Portuguese (translations welcome!). macOS and Linux.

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

| | resultado medido |
|---|---|
| **Menos tropeços repetidos** | com as cicatrizes, as sessões caíram na armadilha **0 de 40** vezes, contra **17 de 40** sem o plugin (p < 0,001) |
| **Regras do time respeitadas** | uma regra dita uma vez pelo usuário passou a ser seguida em **10 de 10** sessões novas (sem o plugin: 2 de 10) |
| **Menos tokens e menos idas e vindas** | **−20% de tokens de entrada** (mediana, p = 0,012) e **−21% de chamadas de ferramenta** (média, p = 0,003) por sessão |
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
| **Regra do projeto** | decisão que você disse em voz alta ("toda mudança em `app/` precisa de linha no VERSIONS.txt") | no primeiro toque no repositório em cada sessão |
| **Grafo do código** (graphify) | quem chama quem, onde cada coisa mora — local, na sua máquina | quando o agente consulta o grafo; criado com o seu "sim" e mantido em dia sozinho |

```
Claude vai ler/editar/buscar
 └─ PreToolUse (síncrono, sem LLM, ~15–40 ms)
      arquivo → (repositório, caminho) → cicatrizes ativas → injeta (≤ 4 notas do arquivo, ≤ ~250 tokens;
      no 1º toque do repositório, também as regras do projeto)
      1ª busca de um subagente → avisa que o grafo existe

Claude consulta o grafo (graphify query / explain)
 └─ PostToolUse
      nós devolvidos → arquivos → cicatrizes desses arquivos → anexa à resposta

Claude termina a resposta
 └─ Stop (assíncrono, não bloqueia)
      filtro sem LLM: houve erro real → conserto → o mesmo teste voltou a passar?
                      o usuário corrigiu o agente? ditou uma regra?
      se sim → curador (Haiku, pelo seu próprio `claude`) propõe adicionar/confirmar/fundir/invalidar
             → regras no código decidem o que entra
      e, em segundo plano: notas conferidas contra o código atual; grafo criado ou atualizado se o código mudou
```

### Conhecimento de qualidade, por construção

O curador é um modelo pequeno, então quem decide o que entra é o código, não o prompt:

- **Só o que deixou marca.** O curador só é chamado quando algo aconteceu de verdade: um erro real seguido de conserto e verificação, uma correção sua ou uma regra que você ditou. ~60% das chamadas terminam sem nota nova, de propósito.
- **Prova literal.** Toda nota precisa citar um trecho literal da sessão; prova vinda só da resposta do assistente é recusada; decisão só entra com fala do usuário.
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

Medimos em três frentes, sempre comparando sessões reais do Claude Code com e sem o plugin. Todos os resultados, inclusive das rodadas que deram errado e nos ensinaram algo, estão em `lab/out/`.

### 1. Laboratório controlado: as sessões aprendem?

Repositórios pequenos com uma armadilha que só aparece ao executar (um teste distante, uma regra de release, uma regra do time). Sessões Sonnet fazem a mesma tarefa com e sem as cicatrizes aprendidas antes por outras sessões. 10 sessões por braço em cada cenário (v0.2):

| medianas, 40 sessões por braço | sem codescars | com codescars | |
|---|---|---|---|
| caiu na armadilha | 17/40 | **0/40** | p = 1,7 × 10⁻⁶ (Fisher) |
| tarefa concluída | 39/40 | **40/40** | |
| tokens de entrada | 97,9 mil | **78,3 mil** | −20%, p = 0,012 |
| chamadas de ferramenta | 4 | **3** | −21% nas médias, p = 0,003 |
| tempo | 10,7 s | **9,4 s** | −13% (não significativo, p ≈ 0,07) |
| custo por sessão | US$ 0,051 | **US$ 0,049** | −7% nas médias (marginal, p = 0,046) |

Testes: Fisher para a armadilha, Mann-Whitney para o resto. Os tokens de entrada são quase todos leitura de cache, por isso o custo cai menos que os tokens.

No cenário de regra do projeto, a versão anterior (cicatriz presa só a um arquivo) já reduzia a armadilha de 8/10 para 2/10; com a camada de regras do projeto, foi a **0/10**. Num cenário de controle sem armadilha, o plugin não atrapalhou: mesmas chamadas e acertos (+0,5 s e +US$ 0,002 na mediana).

### 2. Histórico real: o que o curador aprende do seu dia a dia?

O curador rodou sobre 60 dias de transcripts reais de um desenvolvedor (1.182 turnos, incluindo os de subagentes), em vários repositórios de produção:

| | |
|---|---|
| chamadas ao curador | 241 em 60 dias, mais 68 conferências rápidas (~US$ 0,80 no total, ~US$ 0,40/mês) |
| notas criadas | 63 cicatrizes e regras, no máximo 3 por arquivo |
| propostas barradas pelas regras do código | 67 (prova fraca, eco do que já estava escrito, dado pessoal, texto longo) |
| notas que voltaram a aparecer depois de criadas | 41, das quais 29 em outra sessão principal |
| vezes em que a nota apontava o erro que a sessão cometeu em seguida | 10 de 520 injeções (casamento automático), com até 112 chamadas de ferramenta poupáveis — 82 delas numa única sessão |
| qualidade (30 notas sorteadas, conferidas contra o código por um modelo revisor) | **63% corretas e úteis**, 30% corretas mas redundantes, 7% erradas (intervalo de confiança de 95%: 45–78%). Medido na v0.1, no mesmo histórico usado para calibrar os filtros; a próxima medição será em sessões novas, pelo protocolo de `docs/AVALIACAO.md` |

### 3. Repositórios reais: o grafo ajuda a achar as coisas?

Tarefas tiradas de sessões reais (e, num repositório sem histórico, escritas a partir do código), com resposta conferida no código: "onde é decidido X", "quem usa o que isto grava", "planeje esta mudança e liste os arquivos". Mesmo código, mesma tarefa, com e sem grafo; 3 repetições por tarefa. O agente foi apontado para o grafo por uma seção no `CLAUDE.md`, na sessão principal; o codescars entrega a mesma orientação por hook aos subagentes, o que ainda não foi medido separadamente.

| repositório | modelo | com grafo | |
|---|---|---|---|
| Java legado, ~10 mil arquivos, sem `CLAUDE.md` | **Haiku** | **−6% de tokens no geral** (p = 0,006); **−23% ao planejar mudanças**; −10% para localizar; +4% em "quem usa o quê" (a ligação passa por XML, que o grafo de código não enxerga) | grafo usado em 100% das sessões; tempo igual |
| o mesmo | Sonnet | sem ganho de tokens; um pouco mais lento | o Sonnet já acha sozinho em ~6 chamadas |
| ~500 arquivos Java, com `CLAUDE.md` maduro | Haiku e Sonnet | sem diferença | um bom `CLAUDE.md` já faz o papel do mapa |

Em todas as rodadas a taxa de acerto ficou perto de 100% com e sem grafo: o ganho do grafo é chegar à mesma resposta gastando menos tokens. Foi isso que definiu o desenho atual — grafo mantido sempre em dia, dica para os subagentes e as cicatrizes anexadas ao resultado.

### O que ainda queremos medir (ajuda bem-vinda!)

- **Cicatrizes + grafo juntos, e a dica por hook.** O ganho de receber as cicatrizes no resultado do grafo, e o da dica entregue aos subagentes, ainda não foram medidos.
- **Mais repositórios e linguagens.** Os números acima vêm de Java, Python e repositórios sintéticos. Se você rodar `codescars backtest` e `codescars report` no seu histórico e compartilhar os números agregados, isso ajuda muito.
- **Tarefas mais difíceis.** Nossas tarefas de busca ficaram fáceis para os modelos atuais; cenários onde o agente se perde de verdade são as melhores contribuições para o laboratório.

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
```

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

**Identidade do repositório** = URL do remote `origin`, então clones e worktrees do mesmo projeto compartilham as notas (forks não). Sem remote, vale o diretório `.git`.

## Privacidade e segurança

- **Tudo fica na sua máquina**, em `~/.codescars/` (visível só para o seu usuário): as notas, os grafos e os logs. Nada é gravado dentro dos seus repositórios, então nada vai parar num commit. O curador envia trechos das sessões ao modelo pelo seu próprio `claude`, exatamente como uma sessão normal, usando a sua assinatura ou chave.
- **Dados pessoais:** notas com padrão de CPF, e-mail, IP, domínio ou valores em R$ são recusadas. Nomes de pessoas e empresas não são detectados automaticamente — revise com `codescars ls` se trabalhar com dados sensíveis.
- **Repositórios não confiáveis:** texto plantado num repositório (saída de teste, mensagem de erro) poderia induzir uma nota. Por isso cada nota vale só para o seu repositório, o texto injetado deixa claro que não é instrução do usuário, e notas com download, `| sh`, remoção recursiva, `sudo`, credenciais e similares são recusadas quando não vêm de você. Mesmo assim, em repositórios em que você não confia, use `CODESCARS_OFF=1`.
- As chamadas ao `git` feitas pelo plugin desativam `core.fsmonitor` e `core.hooksPath` do repositório; o graphify nunca é instalado automaticamente.

## Contribua

O codescars é pequeno de propósito (um arquivo Python, só biblioteca padrão) e fácil de entender. Boas portas de entrada:

- **Traduzir os prompts** (`prompts/*.md`) para inglês e outras línguas — os gatilhos (correção, regra) já entendem português e inglês.
- **Curar subagentes ao vivo** (hook `SubagentStop`): hoje o curador vê os subagentes só no `backtest`.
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
- O curador aprende com a sessão principal; o que acontece dentro de subagentes ainda não vira cicatriz ao vivo.
- Os prompts estão em português.

## Licença

MIT
