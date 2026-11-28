# Laboratório codescars — modelo das sessões: sonnet, 10 rodadas por braço

| cenário | braço | sucesso | caiu na armadilha | chamadas de ferramenta (mediana) | erros (mediana) | tokens entrada (mediana) | tokens saída (mediana) | US$ (mediana) | tempo s (mediana) | injeções |
|---|---|---|---|---|---|---|---|---|---|---|
| changelog | off | 10/10 | 0/10 | 3.0 | 0.0 |  78,292 | 1,107 | 0.040 | 10.75 | 0 |
| changelog | on | 10/10 | 4/10 | 4.0 | 0.5 |  78,640 | 1,226 | 0.054 | 11.5 | 5 |
| contrato | off | 9/10 | 7/10 | 5.5 | 1.0 |  120,280 | 1,284 | 0.048 | 14.35 | 0 |
| contrato | on | 10/10 | 7/10 | 4.0 | 1.0 |  79,058 | 973 | 0.050 | 10.9 | 10 |
| **todos** | off | 19/20 | 7/20 | 5.0 | 0.0 | 99,296 | 1,218 | 0.045 | 12.75 | 0 |
| **todos** | on | 20/20 | 11/20 | 4.0 | 1.0 | 78,918 | 1,197 | 0.054 | 11.350000000000001 | 15 |

## Cicatrizes aprendidas

**contrato**
- #2 [interaction] `app/api.py` (active): Ao mudar os campos de serializar em app/api.py, rode `python3 tools/contrato.py` para regravar tools/contrato.json; sem isso tests/test_zz_compat.py falha. Clientes móveis leem esse JSON.

**changelog**
- #1 [pitfall] `CHANGELOG.md` (active): Ao alterar app/, adicione um item "- ..." logo abaixo de "## [Não lançado]" no CHANGELOG.md. Sem ele, ./check.sh falha no teste test_notas_da_versao, mesmo com os testes de estoque passando.

