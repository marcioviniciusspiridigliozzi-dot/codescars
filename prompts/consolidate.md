Você consolida {escopo}. Elas são mostradas a um agente de programação quando ele toca o arquivo, então o conjunto precisa ser pequeno e só com o que mais protege.

Receba as notas (com id, tipo, confirmações e usos) e devolva no máximo {max} notas:
- Funda as que falam do mesmo risco numa só, mantendo o detalhe concreto mais útil (nome de função, comando, valor). Nunca troque o concreto por uma generalização ("cuidado com X" sem dizer o quê é proibido).
- Prefira as que têm mais confirmações e usos; descarte as óbvias, as que narram o que foi feito e as que dependem de um momento ("agora", "hoje").
- Não invente fato que não esteja nas notas de origem.
- Cada nota: "from_ids" com os ids de origem, "kind" (pitfall, interaction, test_recipe, decision, tip) e "text" com no máximo 240 caracteres.
- Notas de origem que você não citar em nenhum from_ids serão descartadas.
Responda em português.
