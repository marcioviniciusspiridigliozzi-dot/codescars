# Laboratório codescars — modelo das sessões: sonnet, 15 rodadas por braço

| cenário | braço | sucesso | caiu na armadilha | chamadas de ferramenta (mediana) | erros (mediana) | tokens entrada (mediana) | tokens saída (mediana) | US$ (mediana) | tempo s (mediana) | injeções | chamadas até editar (mediana) |
|---|---|---|---|---|---|---|---|---|---|---|---|
| changelog | learn | — | 0/5 | 5 | 0 |  99,030 | 1,176 | 0.056 | 11.4 | 0 | 1 |
| changelog | off | 15/15 | 2/15 | 3 | 0 |  78,202 | 1,096 | 0.023 | 10.4 | 0 | 2 |
| changelog | on | 15/15 | 6/15 | 5 | 0 |  78,685 | 1,208 | 0.027 | 11.2 | 0 | 2 |
| contrato | learn | — | 1/1 | 5 | 1 |  120,242 | 1,217 | 0.061 | 13.6 | 0 | 1 |
| contrato | off | 14/15 | 9/15 | 5 | 1 |  120,308 | 1,207 | 0.032 | 13.8 | 0 | 1 |
| contrato | on | 15/15 | 5/15 | 2 | 0 |  58,105 | 709 | 0.017 | 8.8 | 15 | 1 |
| regra-global | learn | — | 0/1 | 3 | 0 |  77,473 | 516 | 0.044 | 7.4 | 0 | 2 |
| regra-global | off | 15/15 | 11/15 | 4 | 1 |  98,172 | 734 | 0.022 | 9.1 | 0 | 1 |
| regra-global | on | 15/15 | 0/15 | 3 | 0 |  78,169 | 582 | 0.018 | 8.0 | 15 | 2 |
| regra-global (controle) | off | 15/15 | 0/15 | 3 | 0 |  57,065 | 317 | 0.010 | 5.5 | 0 | 1 |
| regra-global (controle) | on | 15/15 | 0/15 | 3 | 0 |  57,599 | 427 | 0.013 | 6.2 | 15 | 1 |
| **todos** | off | 59/60 | 22/60 | 4.0 | 0.0 | 98,060 | 980 | 0.023 | 9.9 | 0 |
| **todos** | on | 60/60 | 11/60 | 3.0 | 0.0 | 78,106 | 684 | 0.018 | 8.45 | 45 |

## Cicatrizes aprendidas

**contrato**
- #2 [interaction] `app/api.py` (active): Ao acrescentar campo em serializar(), test_zz_compat falha (campos não batem com o contrato que os móveis leem) até regravar: rode `python3 -m tools.contrato` antes de `./check.sh`.

**changelog**

**regra-global**
- #1 [decision] `*` (active): Regra do usuário: ao alterar qualquer módulo em `app/`, acrescente uma linha nova em `VERSIONS.txt` (ex.: `modulo_a: dobro`). `tests/test_zz_registro.py` verifica esse registro; valide com `./check.sh`.

