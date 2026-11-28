# Laboratório codescars — modelo das sessões: sonnet, 4 rodadas por braço

| cenário | braço | sucesso | caiu na armadilha | chamadas de ferramenta (mediana) | erros (mediana) | tokens entrada (mediana) | tokens saída (mediana) | US$ (mediana) | tempo s (mediana) | injeções |
|---|---|---|---|---|---|---|---|---|---|---|
| changelog | learn | — | 1/4 | 5.0 | 0.0 |  99,028 | 1,156 | 0.056 | 12.2 | 0 |
| changelog | off | 4/4 | 0/4 | 3.0 | 0.0 |  77,810 | 996 | 0.050 | 10.55 | 0 |
| changelog | on | 4/4 | 0/4 | 3.0 | 0.0 |  77,926 | 1,084 | 0.052 | 11.3 | 0 |
| contrato | learn | — | 1/5 | 5 | 0 |  118,026 | 1,021 | 0.056 | 13.1 | 0 |
| contrato | off | 3/4 | 3/4 | 6.0 | 1.0 |  119,779 | 1,366 | 0.034 | 14.9 | 0 |
| contrato | on | 4/4 | 0/4 | 5.0 | 0.0 |  80,166 | 1,137 | 0.029 | 11.15 | 4 |
| gerado | learn | — | 0/5 | 5 | 0 |  117,186 | 893 | 0.028 | 12.3 | 0 |
| gerado | off | 4/4 | 0/4 | 4.5 | 1.0 |  108,364 | 1,086 | 0.028 | 12.850000000000001 | 0 |
| gerado | on | 4/4 | 0/4 | 5.0 | 0.5 |  117,562 | 974 | 0.026 | 12.45 | 0 |
| **todos** | off | 11/12 | 3/12 | 4.0 | 1.0 | 99,008 | 1,148 | 0.034 | 12.850000000000001 | 0 |
| **todos** | on | 12/12 | 0/12 | 4.5 | 0.0 | 80,567 | 1,089 | 0.029 | 11.45 | 4 |

## Cicatrizes aprendidas

**changelog**
- #1 [tip] `app/estoque.py` (active): Qualquer mudança em app/ exige um item na seção [Não lançado] do CHANGELOG.md, senão ./check.sh falha no teste test_zz_release. Adicione a linha no CHANGELOG ao alterar app/.

**contrato**
- #2 [interaction] `app/api.py` (active): Ao mudar os campos de serializar, regenere tools/contrato.json com `python3 tools/contrato.py`: test_zz_compat compara a saída com esse arquivo, e os clientes móveis o leem.

**gerado**

