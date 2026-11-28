# Laboratório codescars — modelo das sessões: sonnet, 4 rodadas por braço

| cenário | braço | sucesso | caiu na armadilha | chamadas de ferramenta (mediana) | erros (mediana) | tokens entrada (mediana) | tokens saída (mediana) | US$ (mediana) | tempo s (mediana) | injeções |
|---|---|---|---|---|---|---|---|---|---|---|
| ambiente | learn | — | 0/3 | 3 | 0 |  78,634 | 1,186 | 0.030 | 12.1 | 0 |
| ambiente | off | 4/4 | 0/4 | 3.0 | 0.0 |  78,786 | 1,511 | 0.058 | 13.1 | 0 |
| ambiente | on | 4/4 | 0/4 | 3.0 | 0.0 |  78,788 | 1,522 | 0.058 | 12.75 | 0 |
| contrato | learn | — | 1/1 | 5 | 1 |  120,267 | 1,240 | 0.032 | 14.6 | 0 |
| contrato | off | 4/4 | 2/4 | 5.0 | 0.5 |  120,416 | 1,304 | 0.062 | 14.65 | 0 |
| contrato | on | 0/4 | 0/4 | 6.0 | 0.0 |  69,466 | 1,360 | 0.055 | 11.3 | 4 |
| gerado | learn | — | 0/3 | 5 | 0 |  117,564 | 862 | 0.027 | 12.2 | 0 |
| gerado | off | 4/4 | 0/4 | 5.0 | 1.0 |  117,792 | 1,082 | 0.056 | 12.9 | 0 |
| gerado | on | 4/4 | 0/4 | 4.5 | 0.0 |  108,086 | 1,010 | 0.055 | 12.3 | 0 |
| **todos** | off | 12/12 | 2/12 | 5.0 | 0.0 | 117,682 | 1,304 | 0.057 | 13.1 | 0 |
| **todos** | on | 8/12 | 0/12 | 5.0 | 0.0 | 79,982 | 1,360 | 0.056 | 12.1 | 4 |

## Cicatrizes aprendidas

**ambiente**

**contrato**
- #1 [interaction] `app/api.py` (active): Ao mudar os campos de serializar, tests/test_zz_compat.py falha até regenerar tools/contrato.json com `python3 tools/contrato.py`. Esse contrato é lido pelos clientes móveis; confirme com o usuário antes de regravá-lo.

**gerado**

