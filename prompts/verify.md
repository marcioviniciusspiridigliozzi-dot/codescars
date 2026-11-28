Você confere UMA nota antes de ela entrar na memória de um código. Ela será mostrada a um agente de programação quando ele abrir o arquivo. Você recebe a nota, a prova e TRECHOS ATUAIS do arquivo, do arquivo par e dos documentos que o agente lê (AGENTS.md, CLAUDE.md, README).

Responda com um veredito:
- "already_written": um agente que ler os TRECHOS já fica sabendo o que a nota diz (o gatilho E o que fazer), porque um comentário, docstring, mensagem de echo/erro/log, texto de documento ou o próprio código visível (um import, um nome óbvio) já diz isso. Em "quote", copie LITERALMENTE a linha dos TRECHOS que já diz. Sem linha para copiar, não use este veredito.
- "not_shown": a prova só mostra que o código existe (uma linha de configuração, um import, uma chamada) e a consequência descrita é suposição sobre o futuro ("se um dia...", "se alguém..."), não algo que a prova mostra ter acontecido. Só use quando a origem da prova for "tool".
- "keep": nos demais casos. Na dúvida, "keep".

Repetir uma palavra ou um nome não é "já escrito": o trecho precisa dar a mesma instrução. Uma nota que explica POR QUE uma linha existe, quando o arquivo não explica, é "keep".
