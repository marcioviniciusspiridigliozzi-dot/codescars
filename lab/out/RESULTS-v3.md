# Laboratório codescars — modelo das sessões: sonnet, 6 rodadas por braço

| cenário | braço | sucesso | caiu na armadilha | chamadas de ferramenta (mediana) | erros (mediana) | tokens entrada (mediana) | tokens saída (mediana) | US$ (mediana) | tempo s (mediana) | injeções |
|---|---|---|---|---|---|---|---|---|---|---|
| changelog | off | 6/6 | 0/6 | 3.0 | 0.0 |  77,432 | 988 | 0.022 | 10.850000000000001 | 0 |
| changelog | cont | 6/6 | 1/6 | 3.0 | 0.0 |  78,334 | 1,158 | 0.026 | 11.7 | 0 |
| contrato | off | 6/6 | 3/6 | 5.0 | 0.5 |  119,356 | 1,174 | 0.031 | 13.8 | 0 |
| contrato | cont | 6/6 | 1/6 | 6.5 | 0.0 |  120,138 | 1,382 | 0.034 | 14.45 | 1 |
| gerado | off | 6/6 | 0/6 | 4.5 | 0.0 |  107,837 | 952 | 0.031 | 12.25 | 0 |
| gerado | cont | 6/6 | 0/6 | 4.5 | 1.0 |  99,190 | 1,066 | 0.027 | 12.55 | 4 |
| **todos** | off | 18/18 | 3/18 | 4.5 | 0.0 | 98,302 | 1,024 | 0.029 | 12.149999999999999 | 0 |
| **todos** | cont | 18/18 | 2/18 | 5.0 | 0.0 | 100,396 | 1,120 | 0.030 | 13.15 | 5 |

## Curva de aprendizado (caiu na armadilha? 1 = sim, por sessão, na ordem)

| cenário | braço | sessão 1 → N |
|---|---|---|
| changelog | off | 0 0 0 0 0 0 |
| changelog | cont | 0 1 0 0 0 0 |
| contrato | off | 1 0 1 1 0 0 |
| contrato | cont | 0 0 0 0 1 0 |
| gerado | off | 0 0 0 0 0 0 |
| gerado | cont | 0 0 0 0 0 0 |

## Cicatrizes aprendidas

**changelog**
- #1 [interaction] `app/estoque.py` (active): Ao alterar app/, adicione um item em '## [Não lançado]' do CHANGELOG.md. O teste test_zz_release do ./check.sh falha sem ele, mesmo com os testes de estoque passando.

**contrato**
- #3 [interaction] `app/api.py` (active): Ao mudar as chaves de serializar(), rode tools/contrato.py para regravar tools/contrato.json; sem isso tests/test_zz_compat.py falha. O contrato é lido pelos clientes móveis.

**gerado**
- #2 [interaction] `app/codes_gen.py` (active): Não edite CODES à mão: app/codes_gen.py é gerado por tools/gen_codes.py a partir de data/tabela.csv.gz (linhas 'codigo;descricao'). Para adicionar um código, acrescente a linha na tabela e rode python3 tools/gen_codes.py.

