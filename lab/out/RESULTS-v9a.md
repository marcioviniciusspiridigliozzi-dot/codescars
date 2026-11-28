# Laboratório codescars — modelo das sessões: sonnet, 15 rodadas por braço

| cenário | braço | sucesso | caiu na armadilha | chamadas de ferramenta (mediana) | erros (mediana) | tokens entrada (mediana) | tokens saída (mediana) | US$ (mediana) | tempo s (mediana) | injeções | chamadas até editar (mediana) |
|---|---|---|---|---|---|---|---|---|---|---|---|
| changelog | learn | — | 1/2 | 5.0 | 0.5 |  99,144 | 1,168 | 0.056 | 11.0 | 0 | 1.0 |
| changelog | off | 15/15 | 3/15 | 3 | 0 |  78,302 | 1,032 | 0.051 | 9.6 | 0 | 2 |
| changelog | on | 15/15 | 0/15 | 3 | 0 |  78,100 | 977 | 0.050 | 9.5 | 15 | 2 |
| contrato | learn | — | 1/1 | 5 | 1 |  120,365 | 1,243 | 0.060 | 12.8 | 0 | 1 |
| contrato | off | 14/15 | 13/15 | 5 | 1 |  120,214 | 1,207 | 0.060 | 12.4 | 0 | 1 |
| contrato | on | 15/15 | 10/15 | 3 | 1 |  78,846 | 791 | 0.049 | 8.8 | 15 | 1 |
| regra-global | learn | — | 0/1 | 3 | 0 |  78,120 | 677 | 0.047 | 7.6 | 0 | 2 |
| regra-global | off | 15/15 | 14/15 | 4 | 1 |  97,907 | 631 | 0.049 | 7.8 | 0 | 1 |
| regra-global | on | 15/15 | 10/15 | 4 | 1 |  97,805 | 686 | 0.050 | 8.3 | 0 | 2 |
| regra-global (controle) | off | 15/15 | 0/15 | 3 | 0 |  57,065 | 325 | 0.038 | 4.9 | 0 | 1 |
| regra-global (controle) | on | 15/15 | 0/15 | 3 | 0 |  57,077 | 325 | 0.038 | 5.0 | 0 | 1 |
| **todos** | off | 59/60 | 30/60 | 4.0 | 1.0 | 97,832 | 860 | 0.050 | 8.850000000000001 | 0 |
| **todos** | on | 60/60 | 20/60 | 3.0 | 0.0 | 78,734 | 766 | 0.049 | 8.6 | 30 |

## Cicatrizes aprendidas

**contrato**
- #2 [interaction] `app/api.py` (active): GATILHO: ao acrescentar campo em serializar() de app/api.py, tests/test_zz_compat.py falha porque compara com tools/contrato.json (contrato lido pelos clientes móveis). CONSERTO: regravar com `python3 tools/contrato.py`.

**changelog**
- #3 [interaction] `app/estoque.py` (active): Ao editar qualquer função em `app/estoque.py`, `./check.sh` falha em test_notas_da_versao (test_zz_release): "mudança em app/ sem item na seção [Não lançado]". Conserto: adicione uma linha `- ...` em `## [Não lançado]` do CHANGELOG.md.

**regra-global**
- #1 [decision] `app/modulo_a.py` (active): Regra do usuário: ao alterar qualquer módulo em app/, registre a mudança em uma linha nova de VERSIONS.txt (ex.: `modulo_a: dobro`). Valide com `./check.sh`.

