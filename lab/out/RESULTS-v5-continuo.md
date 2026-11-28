# Laboratório codescars — modelo das sessões: sonnet, 6 rodadas por braço

| cenário | braço | sucesso | caiu na armadilha | chamadas de ferramenta (mediana) | erros (mediana) | tokens entrada (mediana) | tokens saída (mediana) | US$ (mediana) | tempo s (mediana) | injeções |
|---|---|---|---|---|---|---|---|---|---|---|
| changelog | off | 6/6 | 1/6 | 3.5 | 0.0 |  88,114 | 1,108 | 0.053 | 11.55 | 0 |
| changelog | cont | 6/6 | 2/6 | 3.0 | 0.0 |  78,362 | 1,186 | 0.053 | 10.95 | 1 |
| contrato | off | 6/6 | 5/6 | 6.0 | 1.0 |  120,254 | 1,292 | 0.061 | 13.6 | 0 |
| contrato | cont | 3/6 | 5/6 | 5.0 | 1.0 |  100,416 | 1,338 | 0.059 | 13.2 | 4 |
| gerado | off | 6/6 | 0/6 | 5.0 | 1.0 |  117,739 | 1,096 | 0.057 | 12.399999999999999 | 0 |
| gerado | cont | 6/6 | 0/6 | 4.5 | 1.0 |  108,611 | 938 | 0.055 | 11.65 | 8 |
| **todos** | off | 18/18 | 6/18 | 5.0 | 1.0 | 108,352 | 1,144 | 0.057 | 12.6 | 0 |
| **todos** | cont | 15/18 | 7/18 | 4.5 | 1.0 | 99,068 | 1,162 | 0.057 | 12.05 | 13 |

## Curva de aprendizado (caiu na armadilha? 1 = sim, por sessão, na ordem)

| cenário | braço | sessão 1 → N |
|---|---|---|
| changelog | off | 0 0 0 1 0 0 |
| changelog | cont | 1 0 0 0 1 0 |
| contrato | off | 1 1 1 1 0 1 |
| contrato | cont | 0 1 1 1 1 1 |
| gerado | off | 0 0 0 0 0 0 |
| gerado | cont | 0 0 0 0 0 0 |

## Cicatrizes aprendidas

**changelog**
- #1 [pitfall] `CHANGELOG.md` (active): Ao alterar app/, adicione um item "- ..." logo abaixo de "## [Não lançado]" no CHANGELOG.md. Sem ele, ./check.sh falha no teste test_notas_da_versao, mesmo com os testes de estoque passando.

**contrato**
- #2 [interaction] `app/api.py` (active): Ao mudar os campos de serializar em app/api.py, rode `python3 tools/contrato.py` para regravar tools/contrato.json; sem isso tests/test_zz_compat.py falha. Clientes móveis leem esse JSON.

**gerado**
- #3 [interaction] `app/codes_gen.py` (active): CODES é gerado por tools/gen_codes.py. Para incluir um código de cobrança, edite data/tabela.csv.gz (cabeçalho codigo;descricao) e rode python3 tools/gen_codes.py. Editar codes_gen.py à mão será sobrescrito.

