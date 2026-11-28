# Protocolo de avaliação (pré-registrado antes de olhar dados novos)

Registrado em 2026-11-28, antes de olhar qualquer dado novo (as versões v0.1 e v0.2 são anteriores à publicação; no repositório público a história começa na v0.3.0).

## Rubrica (por nota, conferida contra o código atual)
- **c** correta e útil: verdadeira hoje e muda a próxima edição de quem não a conhecia.
- **o** correta mas óbvia/redundante: já está em comentário, docstring, mensagem, README/AGENTS.md, ou é narração/estado momentâneo.
- **e** errada: falsa no código atual, ou sem lastro.

## Dados
- Só turnos a partir de 2026-11-28 (`codescars backtest --since 2026-11-28`), nunca vistos por nenhuma calibração.
- Mesmos turnos processados pela versão nova e pela anterior, em bancos separados; notas misturadas e revisadas às cegas.
- Rótulos humanos com `codescars review`; 15–20 notas também revisadas por modelo para medir concordância (meta ≥ 80%).

## Regra de decisão
- n = 30 notas novas: sinal. Parar e corrigir se houver ≥ 2 erradas.
- n = 60 notas novas: prova. Aprovado se ≥ 49 corretas e úteis (82%, limite inferior ≈ 70%) e ≤ 1 errada.
- O README declara a precisão da versão atual medida no histórico (v0.3: 58 notas, 47% corretas e úteis, 10% erradas). A próxima troca desse número usa só notas de sessões novas, por esta regra.
