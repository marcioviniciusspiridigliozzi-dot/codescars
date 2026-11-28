# Laboratório codescars — modelo das sessões: sonnet, 10 rodadas por braço

| cenário | braço | sucesso | caiu na armadilha | chamadas de ferramenta (mediana) | erros (mediana) | tokens entrada (mediana) | tokens saída (mediana) | US$ (mediana) | tempo s (mediana) | injeções |
|---|---|---|---|---|---|---|---|---|---|---|
| changelog | off | 10/10 | 3/10 | 4.0 | 0.0 |  88,718 | 1,152 | 0.026 | 11.5 | 0 |
| changelog | on | 10/10 | 0/10 | 3.0 | 0.0 |  78,324 | 1,014 | 0.023 | 10.75 | 10 |
| contrato | off | 10/10 | 5/10 | 6.0 | 0.5 |  120,364 | 1,318 | 0.033 | 14.55 | 0 |
| contrato | on | 10/10 | 2/10 | 3.0 | 0.0 |  79,120 | 860 | 0.023 | 10.6 | 10 |
| **todos** | off | 20/20 | 8/20 | 5.0 | 0.0 | 99,424 | 1,255 | 0.027 | 12.45 | 0 |
| **todos** | on | 20/20 | 2/20 | 3.0 | 0.0 | 78,726 | 973 | 0.023 | 10.6 | 20 |

## Cicatrizes aprendidas

**contrato**
- #2 [interaction] `app/api.py` (active): Ao mudar as chaves de serializar, o teste test_zz_compat falha enquanto o contrato publicado não for regravado. Rode `python3 tools/contrato.py` (regrava tools/contrato.json, lido por clientes móveis) e depois ./check.sh.

**changelog**
- #1 [pitfall] `app/estoque.py` (active): Qualquer mudança em app/ faz ./check.sh falhar se a seção [Não lançado] do CHANGELOG.md não tiver item: tests/test_zz_release.py exige um. Adicione a entrada no CHANGELOG antes de validar.

