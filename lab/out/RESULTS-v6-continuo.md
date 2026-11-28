# Laboratório codescars — modelo das sessões: sonnet, 6 rodadas por braço

| cenário | braço | sucesso | caiu na armadilha | chamadas de ferramenta (mediana) | erros (mediana) | tokens entrada (mediana) | tokens saída (mediana) | US$ (mediana) | tempo s (mediana) | injeções |
|---|---|---|---|---|---|---|---|---|---|---|
| changelog | off | 6/6 | 2/6 | 3.0 | 0.0 |  77,873 | 1,014 | 0.022 | 10.649999999999999 | 0 |
| changelog | cont | 6/6 | 1/6 | 3.0 | 0.0 |  78,670 | 1,188 | 0.028 | 11.0 | 3 |
| contrato | off | 6/6 | 3/6 | 7.0 | 1.0 |  120,882 | 1,570 | 0.036 | 15.3 | 0 |
| contrato | cont | 6/6 | 2/6 | 5.0 | 0.0 |  118,554 | 1,102 | 0.032 | 13.35 | 2 |
| gerado | off | 6/6 | 0/6 | 5.0 | 0.5 |  117,618 | 1,058 | 0.030 | 12.05 | 0 |
| gerado | cont | 6/6 | 0/6 | 4.5 | 0.0 |  108,128 | 1,033 | 0.027 | 12.7 | 0 |
| **todos** | off | 18/18 | 5/18 | 5.0 | 0.5 | 109,254 | 1,152 | 0.030 | 12.85 | 0 |
| **todos** | cont | 18/18 | 3/18 | 5.0 | 0.0 | 98,840 | 1,076 | 0.029 | 12.6 | 5 |

## Curva de aprendizado (caiu na armadilha? 1 = sim, por sessão, na ordem)

| cenário | braço | sessão 1 → N |
|---|---|---|
| changelog | off | 0 1 0 0 1 0 |
| changelog | cont | 0 0 1 0 0 0 |
| contrato | off | 1 1 0 0 0 1 |
| contrato | cont | 0 0 0 1 0 1 |
| gerado | off | 0 0 0 0 0 0 |
| gerado | cont | 0 0 0 0 0 0 |

## Cicatrizes aprendidas

**changelog**
- #1 [pitfall] `app/estoque.py` (active): Qualquer mudança em app/ faz ./check.sh falhar se a seção [Não lançado] do CHANGELOG.md não tiver item: tests/test_zz_release.py exige um. Adicione a entrada no CHANGELOG antes de validar.

**contrato**
- #2 [interaction] `app/api.py` (active): Ao mudar as chaves de serializar, o teste test_zz_compat falha enquanto o contrato publicado não for regravado. Rode `python3 tools/contrato.py` (regrava tools/contrato.json, lido por clientes móveis) e depois ./check.sh.

**gerado**

