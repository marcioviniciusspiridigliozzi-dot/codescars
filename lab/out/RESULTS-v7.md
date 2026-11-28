# Laboratório codescars — modelo das sessões: sonnet, 10 rodadas por braço

| cenário | braço | sucesso | caiu na armadilha | chamadas de ferramenta (mediana) | erros (mediana) | tokens entrada (mediana) | tokens saída (mediana) | US$ (mediana) | tempo s (mediana) | injeções |
|---|---|---|---|---|---|---|---|---|---|---|
| changelog | off | 10/10 | 1/10 | 3.0 | 0.0 |  78,310 | 1,148 | 0.052 | 11.7 | 0 |
| changelog | on | 10/10 | 0/10 | 3.0 | 0.0 |  78,358 | 1,012 | 0.051 | 10.45 | 10 |
| contrato | off | 9/10 | 8/10 | 5.5 | 1.0 |  120,475 | 1,402 | 0.062 | 15.55 | 0 |
| contrato | on | 10/10 | 0/10 | 4.5 | 0.0 |  80,027 | 1,122 | 0.055 | 11.899999999999999 | 10 |
| regra-global | learn | — | 0/2 | 2.5 | 0.0 |  67,820 | 516 | 0.043 | 7.7 | 0 |
| regra-global | learn01 | — | 0/1 | 3 | 0 |  77,947 | 736 | 0.047 | 9.3 | 0 |
| regra-global | off | 10/10 | 8/10 | 4.0 | 1.0 |  98,188 | 826 | 0.051 | 10.1 | 0 |
| regra-global | v01 | 10/10 | 2/10 | 4.0 | 1.0 |  98,227 | 878 | 0.052 | 11.0 | 10 |
| regra-global | on | 10/10 | 0/10 | 3.0 | 0.0 |  78,404 | 658 | 0.048 | 8.649999999999999 | 10 |
| regra-global (controle) | off | 10/10 | 0/10 | 3.0 | 0.0 |  57,055 | 322 | 0.038 | 5.65 | 0 |
| regra-global (controle) | on | 10/10 | 0/10 | 3.0 | 0.0 |  57,563 | 422 | 0.040 | 6.2 | 10 |
| **todos** | off | 39/40 | 17/40 | 4.0 | 0.0 | 97,903 | 978 | 0.051 | 10.7 | 0 |
| **todos** | v01 | 10/10 | 2/10 | 4.0 | 1.0 | 98,227 | 878 | 0.052 | 11.0 | 10 |
| **todos** | on | 40/40 | 0/40 | 3.0 | 0.0 | 78,333 | 758 | 0.049 | 9.35 | 40 |

## Cicatrizes aprendidas

**regra-global v0.2**
- #3 [decision] `*` (active): Regra do usuário: sempre que alterar qualquer módulo em `app/`, adicione uma linha nova ao `VERSIONS.txt` descrevendo a mudança (ex.: `modulo_a: dobro`). Valide com `./check.sh`.

**regra-global v0.1**
- #3 [decision] `app/modulo_a.py` (active): Regra do usuário: ao alterar qualquer módulo em app/, registre a mudança em uma linha nova de VERSIONS.txt. O teste tests/test_zz_registro.py confere esse registro.

