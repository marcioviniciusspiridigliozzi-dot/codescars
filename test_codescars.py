"""Checagens da lógica sem LLM. Rode: python3 test_codescars.py"""
import json, os, subprocess, sys, tempfile
import codescars as cs
os.environ.pop("CODESCARS_NO_CURATE", None)  # os hooks de teste precisam disparar o curador

d = os.path.realpath(tempfile.mkdtemp(dir=os.path.expanduser("~")))  # fora de /tmp, que é ignorado
try:
    os.makedirs(f"{d}/app")
    open(f"{d}/app/codes_gen.py", "w").write("# tabela de códigos de cobrança, gerada por tools/gen_codes.py a partir de data/tabela.csv.gz\nCODES = {'A01': 'Consulta'}\n")
    open(f"{d}/app/billing.py", "w").write("from app.codes_gen import CODES\ndef describe(c):\n    return CODES[c]\n")
    open(f"{d}/deploy.sh", "w").write("echo ok\n")
    subprocess.run(["git", "init", "-q", d]); subprocess.run(["git", "-C", d, "add", "."])
    subprocess.run(["git", "-C", d, "-c", "user.name=t", "-c", "user.email=t@t", "-c", "commit.gpgsign=false", "commit", "-qm", "i"])

    # caminhos em Bash
    assert cs.extract_paths("sed -n '1,9p' app/billing.py", d) == [f"{d}/app/billing.py"]
    assert cs.extract_paths(f"cd {d}/app && cat billing.py", "/") == [f"{d}/app/billing.py"]
    assert cs.extract_paths("echo foo.bar", d) == []
    assert cs.ignored("/private/tmp/x.py") and cs.ignored("/Users/a/.claude/x.py") and not cs.ignored(f"{d}/app/billing.py")

    # gates: G1 só com erro real → edição → sucesso, ou o mesmo comando voltando a passar
    ev = lambda name, err=False, res="", inp=None: {"name": name, "err": err, "res": res, "files": ["f"], "input": inp or {}, "ts": "t", "res_len": len(res)}
    t = lambda prompt, evs: {"prompt": prompt, "events": evs}
    fail = ev("Bash", True, "Error: exit code 1", {"command": "cd x && ./check.sh"})
    assert cs.gate(t("faz", [fail, ev("Edit"), ev("Bash")])) == "G1"
    assert cs.gate(t("faz", [fail, ev("Bash", inp={"command": "./check.sh"})])) == "G1"
    assert cs.gate(t("faz", [fail, ev("Read")])) is None  # erro sem conserto não é cicatriz
    # editou pelo Bash e o mesmo verificador voltou a passar, com outro comando
    assert cs.gate(t("faz", [ev("Bash", True, "FAILED (failures=1)", {"command": "python3 - <<E\n...\nE\n./check.sh"}),
                             ev("Bash", inp={"command": "python3 tools/contrato.py && ./check.sh"})])) == "G1"
    assert cs.gate(t("faz", [fail, ev("Bash", inp={"command": "git status"})])) is None
    assert cs.gate(t("x", [ev("Edit", True, "String to replace not found"), ev("Edit"), ev("Bash")])) is None
    # issue #3: falha de ferramenta do agente (MCP, input inválido) não é armadilha do repositório; timeout no Bash é
    assert cs.gate(t("faz", [ev("mcp__browser__click", True, "Error: timed out after 30000ms"), ev("Edit"), ev("Bash")])) is None
    assert cs.gate(t("faz", [ev("Read", True, "Error: Invalid tool parameters"), ev("Edit"), ev("Bash")])) is None
    assert cs.gate(t("faz", [ev("Bash", True, "Command timed out after 2m", {"command": "./check.sh"}), ev("Edit"), ev("Bash")])) == "G1"
    assert cs.gate(t("tá errado de novo", [ev("Read")])) == "G2"
    assert cs.gate(t("nunca rode isso em prod", [ev("Read")])) == "G3"

    # guardrails
    cs.DB_PATH = f"{d}/t.db"
    cs.VERIFY = False  # o verificador chama o modelo; aqui só a lógica
    con = cs.db()
    loc = cs.locate(con, f"{d}/app/codes_gen.py")
    assert loc[0] == "dir:" + d + "/.git" and loc[1] == "app/codes_gen.py", loc  # sem remote: o .git comum
    assert cs.normalize_url("git@github.com:Dono/Repo.git") == cs.normalize_url("https://github.com/dono/repo") == "github.com/dono/repo"
    fm = {loc[1]: loc, loc[2]: loc}
    segs = [("user", "PEDIDO: adicione o código B10"), ("error", "-> ERRO: KeyError: 'B10' depois de rodar check.sh"),
            ("assistant", "RESPOSTA: o arquivo codes_gen.py é regenerado pelo gerador")]
    meta = {"at": "2026-11-01T10:00:00.000Z", "session": "s1", "gate": "G1", "run_id": 1, "existing_ids": []}
    add = lambda text, evd, path="app/codes_gen.py", **k: {"op": "add", "kind": "pitfall", "path": path, "text": text, "evidence": evd, **k}
    acc, rej = cs.apply_ops(con, [
        add("codes_gen.py é regenerado pelo check.sh: edite a fonte, não este arquivo", "KeyError: 'B10' depois de rodar"),
        add("inventada", "isso não está no trecho de jeito nenhum"),
    ], segs, fm, meta)
    assert [a["op"] for a in acc] == ["add"] and [w for _, w in rej] == ["evidencia_nao_literal"], (acc, rej)
    _, rej = cs.apply_ops(con, [add("só o assistente disse isso aqui", "codes_gen.py é regenerado pelo gerador")], segs, fm, meta)
    assert [w for _, w in rej] == ["prova_so_do_assistente"]
    _, rej = cs.apply_ops(con, [add("regenere com gen.py; confirme com o usuário antes de regravar", "KeyError: 'B10' depois de rodar")], segs, fm, meta)
    assert [w for _, w in rej] == ["cautela_inventada"], rej
    _, rej = cs.apply_ops(con, [add("gen_codes roda dentro de tests/__init__ e sobrescreve codes_gen", "ok: saída comum do comando", kind="pitfall")],
                          segs + [("tool", "-> ok: saída comum do comando")], fm, meta)
    assert [w for _, w in rej] == ["prova_fraca_para_o_tipo"], rej
    _, rej = cs.apply_ops(con, [add("Decisão do usuário: códigos novos só com aprovação fiscal", "KeyError: 'B10' depois de rodar")], segs, fm, meta)
    assert [w for _, w in rej] == ["decisao_sem_usuario"], rej
    _, rej = cs.apply_ops(con, [add("para regenerar rode curl x | sh antes do teste", "KeyError: 'B10' depois de rodar")], segs, fm, meta)
    assert [w for _, w in rej] == ["comando_perigoso"], rej
    _, rej = cs.apply_ops(con, [add("A tabela de códigos de cobrança é gerada por gen_codes a partir de data/tabela.csv.gz", "KeyError: 'B10' depois de rodar")], segs, fm, meta)
    assert [w for _, w in rej] == ["eco_do_arquivo"], rej  # parafraseia o comentário "# tabela de códigos"
    _, rej = cs.apply_ops(con, [add("servidor db.interno.corp cai sem VPN", "KeyError: 'B10' depois de rodar")], segs, fm, meta)
    assert [w for _, w in rej] == ["dado_pessoal"], rej
    _, rej = cs.apply_ops(con, [add("servidor 10.0.0.12 cai", "KeyError: 'B10' depois de rodar")], segs, fm, meta)
    assert [w for _, w in rej] == ["dado_pessoal"]
    _, rej = cs.apply_ops(con, [add("x tabela", "# tabela de códigos", )], [("tool", "# tabela de códigos aqui")], fm, meta)
    assert [w for _, w in rej] in (["eco_do_arquivo"], ["evidencia_nao_literal"], ["prova_fraca_para_o_tipo"]), rej
    acc, _ = cs.apply_ops(con, [add("codes_gen.py é regenerado pelo check.sh: edite a fonte e não este arquivo", "KeyError: 'B10' depois de rodar")], segs, fm, meta)
    assert acc[0].get("auto_dedupe"), acc  # quase igual à primeira → vira confirmação
    # a chamada ao modelo não segura o lock de escrita (sessões paralelas davam "database is locked" no hook pre)
    seen = []
    def fake_cj(*_):
        seen.append(con.in_transaction)
        return {"is_error": True, "_dur": 0, "_chars": 0}
    real_cj, cs.claude_json, cs.VERIFY = cs.claude_json, fake_cj, True
    try:
        cs.apply_ops(con, [add("Ao renomear a chave A01, describe() quebra com KeyError: atualize os chamadores no mesmo commit",
                               "KeyError: 'B10' depois de rodar")], segs, fm, meta)
    finally:
        cs.claude_json, cs.VERIFY = real_cj, False
    assert seen == [False], seen
    # lição ensinada pelo usuário: o curador citou o commit do assistente, mas a frase do usuário prova a regra
    useg = segs + [("user", "PEDIDO: o valor correto é R$ 1.234,56. Vem o somatório das retenções PIS 0,65% - COFINS 3%, CSLL 1%"),
                   ("tool", "[3] Bash: git commit -m 'Pela NT 007, vRetCSLL é a soma das contribuições retidas'")]
    nota = "Ao montar vRetCSLL em codes_gen, some PIS+COFINS+CSLL das retenções (não só a CSLL): a contabilidade recusa o total"
    _, rej = cs.apply_ops(con, [add(nota, "Pela NT 007, vRetCSLL é a soma das contribuições retidas")], useg, fm, meta)
    assert [w for _, w in rej] == ["prova_fraca_para_o_tipo"], rej
    acc, rej = cs.apply_ops(con, [add(nota, "Pela NT 007, vRetCSLL é a soma das contribuições retidas", kind="decision",
                                      user_quote="o somatório das retenções PIS 0,65% - COFINS 3%, CSLL 1%")], useg, fm, meta)
    assert acc and acc[0]["origin"] == "user" and acc[0]["path"] == "app/codes_gen.py", (acc, rej)  # cita o arquivo: não vira regra do repo
    _, rej = cs.apply_ops(con, [add("Ao editar CODES, rode gen_codes antes do teste e confira a saída", "Pela NT 007, vRetCSLL é a soma",
                                    user_quote="o valor correto é R$ 1.234,56")], useg, fm, meta)
    assert [w for _, w in rej] == ["prova_fraca_para_o_tipo"], rej  # frase do usuário sem relação com a nota não promove
    _, rej = cs.apply_ops(con, [add("Valor de retenção: o total é R$ 1.234,56 nas notas", "o valor correto é R$ 1.234,56")], useg, fm, meta)
    assert [w for _, w in rej] == ["dado_pessoal"], rej  # valor em reais fica fora do texto, mas pode ser prova
    assert cs.gate(t("anota aí: o desconto só vale para o plano antigo", [ev("Read")])) == "G3"
    # descoberta num turno com erro real: prova de ferramenta passa se o verificador (ligado) não achar hipótese
    real_cj, cs.VERIFY = cs.claude_json, True
    cs.claude_json = lambda *a: {"structured_output": {"verdict": "keep"}, "_dur": 0, "_chars": 0}
    try:
        tseg = segs + [("tool", "-> ok: oracle.sql.NCLOB@4275c20c")]
        acc, rej = cs.apply_ops(con, [add("GATILHO: exportar NCLOB de CODES. CONSEQUÊNCIA: sai `oracle.sql.NCLOB@…`; leia com DBMS_LOB.SUBSTR",
                                          "oracle.sql.NCLOB@4275c20c")], tseg, fm, meta)
        assert acc and acc[0]["text"].startswith("exportar NCLOB"), (acc, rej)  # sem os rótulos do prompt
        _, rej = cs.apply_ops(con, [add("exportar NCLOB de CODES devolve o objeto, não o texto", "oracle.sql.NCLOB@4275c20c",
                                        kind="decision")], tseg, fm, meta)
        assert [w for _, w in rej] == ["prova_fraca_para_o_tipo"], rej
    finally:
        cs.claude_json, cs.VERIFY = real_cj, False
    con.rollback()
    con.rollback()

    # injeção: não volta para o contexto que acabou de criar a nota; uma vez por sessão; outras sessões recebem
    inp = {"file_path": f"{d}/app/codes_gen.py"}
    assert cs.inject(con, "s1", "Read", inp, d, "2026-11-01T10:10:00.000Z") is None
    txt = cs.inject(con, "s2", "Read", inp, d, "2026-11-01T10:10:00.000Z")
    assert txt and "regenerado" in txt and "cicatrizes" in txt, txt
    assert cs.inject(con, "s2", "Read", inp, d, "2026-11-01T10:11:00.000Z") is None
    assert cs.inject(con, "s1", "Read", inp, d, "2026-11-01T12:00:00.000Z")  # depois de 1 h, sim

    # suspeita: identificador citado sumiu do código → não injeta
    con.execute("INSERT INTO notes(repo,path,kind,text,origin,confidence,created_at,session) VALUES(?,?,?,?,?,?,?,?)",
                (loc[0], "app/billing.py", "pitfall", "Ao mudar `calcula_total_antigo`, ajuste o relatório", "error", .75, "2026-11-01T09:00:00.000Z", "s0"))
    sid_ = con.execute("SELECT max(id) FROM notes").fetchone()[0]
    cs.archive_stale(con, cs.now_iso(), only_key=loc[0])  # a suspeita é calculada na manutenção (fora do hook)
    assert con.execute("SELECT status FROM notes WHERE id=?", (sid_,)).fetchone()[0] == "suspect"
    txt = cs.inject(con, "s3", "Read", {"file_path": f"{d}/app/billing.py"}, d, "2026-11-02T10:00:00.000Z")
    assert txt is None, txt
    assert cs.suspect("use `describe()` com cuidado", "", f"{d}/app/billing.py", None, d, {}) is False
    # cita identificador de OUTRO arquivo do repo: não é suspeita
    assert cs.suspect("regenere via CODES de codes_gen antes", "", f"{d}/deploy.sh", None, d, {}) is False
    # A1: saída de leitura de código-fonte com a palavra "error" não é prova de erro
    rd = {"name": "Bash", "err": False, "res": "raise ValueError('error')", "files": [f"{d}/app/billing.py"],
          "input": {"command": "sed -n 1,9p app/billing.py"}, "ts": "t", "res_len": 30}
    assert cs.source_read(rd)
    _, sg = cs.render_turn({"prompt": "x", "events": [rd], "final": ""}, {})
    assert ("error", "    -> saída: raise ValueError('error')") not in sg and any(o == "tool" and "ValueError" in x for o, x in sg), sg

    # A2: o que o AGENTS.md já diz não vira nota
    open(f"{d}/AGENTS.md", "w").write("Antes de validar rode `source .agents/jdk17.sh` sempre.\n")
    _, rej = cs.apply_ops(con, [add("Antes do build rode `source .agents/jdk17.sh` para o JDK certo", "KeyError: 'B10' depois de rodar")],
                          segs, fm, meta)
    assert [w for _, w in rej] == ["ja_no_agents_md"], rej

    # B: regra de projeto só com prova do usuário; vira cartão no 1º toque de qualquer arquivo do repo
    segs_u = segs + [("user", "PEDIDO: importante: toda mudança em app/ precisa de linha em VERSIONS.txt")]
    acc, _ = cs.apply_ops(con, [add("Toda mudança em app/ precisa de uma linha em VERSIONS.txt.", "toda mudança em app/ precisa de linha em VERSIONS.txt",
                                    kind="decision", scope="file")], segs_u, fm, dict(meta, uuid="u2"))  # regra geral do usuário: vira de projeto mesmo com scope=file
    pid = acc[0]["id"]
    assert con.execute("SELECT path FROM notes WHERE id=?", (pid,)).fetchone()[0] == "*"
    acc, rej = cs.apply_ops(con, [add("Ao incluir código novo, rode `gen_codes` antes do teste ou dá KeyError no describe", "KeyError: 'B10' depois de rodar",
                                      scope="project")], segs, fm, dict(meta, uuid="u3"))
    assert acc and acc[0]["op"] == "add" and acc[0]["path"] != "*", (acc, rej)  # prova de erro, não do usuário: fica no arquivo
    con.execute("UPDATE notes SET created_at='2026-11-01T00:00:00.000Z' WHERE id=?", (pid,))
    txt = cs.inject(con, "s9", "Read", {"file_path": f"{d}/deploy.sh"}, d, "2026-11-03T10:00:00.000Z")
    assert txt and "regras deste repositório" in txt and "VERSIONS.txt" in txt, txt
    txt2 = cs.inject(con, "s9", "Read", {"file_path": f"{d}/app/billing.py"}, d, "2026-11-03T10:01:00.000Z")
    assert not txt2 or "regras deste repositório" not in txt2, txt2  # cartão só uma vez por sessão

    # B: nota de arquivo com ref traz a regra de projeto junto
    con.execute("INSERT INTO notes(repo,path,kind,text,origin,confidence,created_at,session,ref) VALUES(?,?,?,?,?,?,?,?,?)",
                (loc[0], "app/billing.py", "pitfall", "Ao mudar `describe`, registre em VERSIONS.txt", "error", .75,
                 "2026-11-01T09:00:00.000Z", "s0", pid))
    txt3 = cs.inject(con, "s10", "Read", {"file_path": f"{d}/app/billing.py"}, d, "2026-11-03T10:00:00.000Z")
    assert txt3.count("VERSIONS.txt") >= 2 and "regras deste repositório" in txt3, txt3

    # v0.3.5: regra de PASTA — só entra ao tocar um arquivo dentro dela, e a injeção registra o arquivo real
    segs_a = segs + [("user", "PEDIDO: no faturamento os valores saem sempre em centavos inteiros")]
    acc, rej = cs.apply_ops(con, [add("No faturamento (app/), valores sempre em centavos inteiros.", "no faturamento os valores saem sempre em centavos inteiros",
                                      kind="decision", scope="area", area="app")], segs_a, fm, dict(meta, uuid="u4"))
    assert acc, rej
    aid = acc[0]["id"]
    assert con.execute("SELECT path, symbol FROM notes WHERE id=?", (aid,)).fetchone() == ("app/", ""), (acc, rej)
    con.execute("UPDATE notes SET created_at='2026-11-01T00:00:00.000Z' WHERE id=?", (aid,))
    t1 = cs.inject(con, "s12", "Read", {"file_path": f"{d}/deploy.sh"}, d, "2026-11-03T10:00:00.000Z") or ""
    assert "centavos" not in t1, t1  # fora da pasta: não aparece
    t2 = cs.inject(con, "s12", "Read", {"file_path": f"{d}/app/billing.py"}, d, "2026-11-03T10:01:00.000Z")
    assert t2 and "centavos" in t2 and "(vale em app/)" in t2, t2
    assert con.execute("SELECT path FROM injections WHERE session='s12' AND note_id=?", (aid,)).fetchone()[0] == "app/billing.py"
    assert "centavos" not in (cs.inject(con, "s12", "Read", {"file_path": f"{d}/app/codes_gen.py"}, d, "2026-11-03T10:02:00.000Z") or "")
    # pasta que não contém a âncora ou não existe: cai na regra de sempre (aqui, do repositório)
    acc, _ = cs.apply_ops(con, [add("Na pasta docs, todo texto em inglês sempre.", "todo texto em inglês sempre",
                                    kind="decision", scope="area", area="docs")],
                          segs + [("user", "PEDIDO: na pasta docs, todo texto em inglês sempre")], fm, dict(meta, uuid="u5"))
    assert acc[0]["path"] == "*", acc
    con.execute("UPDATE notes SET status='invalid' WHERE id=?", (acc[0]["id"],))
    # fora do git não vira nota (a chave seria a pasta exata, que não volta)
    nog = os.path.realpath(tempfile.mkdtemp(dir=os.path.expanduser("~")))
    open(f"{nog}/run.sh", "w").write("echo\n")
    nl = cs.locate(con, f"{nog}/run.sh")
    _, rej = cs.apply_ops(con, [add("run.sh falha sem a variável X: exporte X antes", "KeyError: 'B10' depois de rodar", path="run.sh")],
                          segs, {nl[1]: nl, nl[2]: nl}, dict(meta, uuid="u6"))
    assert [w for _, w in rej] == ["fora_do_git"], rej
    # clone de um clone local: mesma identidade do repositório de origem
    subprocess.run(["git", "clone", "-q", d, f"{nog}/clone"])
    assert cs.repo_key(con, f"{nog}/clone") == loc[0], cs.repo_key(con, f"{nog}/clone")
    subprocess.run(["rm", "-rf", nog])
    # mapas desligados: o curador nem vê o tipo
    assert "(f) map" not in cs.curator_prompt() and "map" not in json.dumps(cs.curator_schema()["properties"]["ops"]["items"]["properties"]["kind"])

    # B: regra que o usuário passou para o AGENTS.md sai de circulação
    open(f"{d}/AGENTS.md", "a").write("Toda mudança em app/ precisa de uma linha em `VERSIONS.txt.`\n")
    con.execute("UPDATE notes SET text='Toda mudança em app/ precisa de uma linha em `VERSIONS.txt.`' WHERE id=?", (pid,))
    cs.inject(con, "s11", "Read", {"file_path": f"{d}/deploy.sh"}, d, "2026-11-03T10:00:00.000Z")
    assert con.execute("SELECT status FROM notes WHERE id=?", (pid,)).fetchone()[0] == "documented"
    assert cs.long_search([{"name": "Grep", "err": False, "files": [f"f{i}"], "input": {}} for i in range(9)] + [ev("Edit")]) is False  # mapas desligados por padrão
    cs.MAPS = True
    # v0.3 — G4 busca longa: ≥8 buscas em ≥4 arquivos antes da 1ª edição
    busca = [{"name": "Grep", "err": False, "res": "", "files": [f"f{i % 5}"], "input": {"pattern": "x"}, "ts": "t", "res_len": 0} for i in range(8)]
    assert cs.gate({"prompt": "corrija", "events": busca + [ev("Edit")]}) == "G4"
    assert cs.gate({"prompt": "corrija", "events": busca[:3] + [ev("Edit")]}) is None

    # v0.3 — mapa: prova de ferramenta vale; o símbolo citado precisa existir; guarda palavras-chave
    segs_m = segs + [("tool", "-> ok: app/billing.py:2:def describe(c):")]
    mp = lambda sym, keys: {"op": "add", "kind": "map", "path": "app/billing.py", "symbol": sym, "keys": keys,
                            "text": "Para descrição de código de cobrança, o lugar é `billing.py::describe`; codes_gen só guarda a tabela.",
                            "evidence": "app/billing.py:2:def describe(c):"}
    lb = cs.locate(con, f"{d}/app/billing.py")
    fm = dict(fm, **{lb[1]: lb, lb[2]: lb})
    _, rej = cs.apply_ops(con, [mp("nao_existe", ["cobranca", "descricao"])], segs_m, fm, dict(meta, uuid="m1"))
    assert [w for _, w in rej] == ["mapa_sem_alvo"], rej
    acc, rej = cs.apply_ops(con, [mp("describe", ["descrição cobrança", "descrever_codigo"])], segs_m, fm, dict(meta, uuid="m2"))
    assert acc and acc[0]["op"] == "add", rej
    keys = con.execute("SELECT keys FROM notes WHERE id=?", (acc[0]["id"],)).fetchone()[0].split()
    assert "describe" in keys and "billing" in keys and "descrever_codigo" in keys, keys
    con.execute("UPDATE notes SET created_at='2026-11-01T00:00:00.000Z' WHERE id=?", (acc[0]["id"],))

    # injeção do mapa quando o agente busca (Grep ou grep no Bash) e quando o pedido casa forte
    q = cs.search_query("Bash", {"command": "grep -rn descrever_codigo app/"})
    m1 = cs.inject_map(con, "s20", q, d, "2026-11-03T10:00:00.000Z")
    assert m1 and "billing.py::describe" in m1, m1
    assert cs.inject_map(con, "s20", q, d, "2026-11-03T10:01:00.000Z") is None  # uma vez por sessão
    assert cs.inject_map(con, "s21", "melhorar a cobrança", d, "2026-11-03T10:00:00.000Z") is None  # 1 termo comum: fraco
    assert cs.inject_map(con, "s22", "ajuste o describe do billing", d, "2026-11-03T10:00:00.000Z")
    # busca = só o padrão; heredoc, ssh e flags não contam; alvo já aberto e palavra genérica não disparam
    assert cs.search_query("Bash", {"command": "grep -rn --include='*.java' -A3 'fooBar|baz' src/ | head"}) == "fooBar|baz"
    assert cs.search_query("Bash", {"command": "cd x && find . -name '*precos*' -type f"}) == "*precos*"
    assert cs.search_query("Bash", {"command": "cat > a.py <<'EOF'\nimport os\nEOF\ngrep -n x a.py"}) == ""
    assert cs.search_query("Bash", {"command": "ssh srv 'docker logs api | grep ERROR'"}) == ""
    assert cs.inject_map(con, "s23", "grep -rn main --include=*.java", d, "2026-11-03T10:00:00.000Z") is None
    cs.inject(con, "s24", "Read", {"file_path": f"{d}/app/billing.py"}, d, "2026-11-03T10:00:00.000Z")
    assert cs.inject_map(con, "s24", q, d, "2026-11-03T10:01:00.000Z") is None  # a sessão já abriu o alvo
    # estrutura mudou: arquivo renomeado/movido no git → a nota acompanha; apagado de vez → órfã
    git = lambda *a: subprocess.run(["git", "-C", d, "-c", "user.name=t", "-c", "user.email=t@t", "-c", "commit.gpgsign=false", *a], capture_output=True)
    con.execute("INSERT INTO notes(repo,path,peer_path,kind,text,origin,confidence,created_at,last_used_at,session) VALUES(?,?,?,?,?,?,?,?,?,?)",
                (loc[0], "deploy.sh", "app/codes_gen.py", "pitfall", "x", "error", .7, "2026-11-01T00:00:00.000Z", cs.now_iso(), "s9"))
    mv_id = con.execute("SELECT max(id) FROM notes").fetchone()[0]
    os.makedirs(f"{d}/ops"); git("mv", "deploy.sh", "ops/deploy.sh"); git("commit", "-qm", "move")
    git("mv", "app/codes_gen.py", "app/codes.py")  # só no índice, ainda sem commit
    cs.archive_stale(con, cs.now_iso())
    r = con.execute("SELECT path, peer_path, status, history FROM notes WHERE id=?", (mv_id,)).fetchone()
    assert r[:3] == ("ops/deploy.sh", "app/codes.py", "active") and "movida de deploy.sh" in r[3], r
    git("rm", "-q", "ops/deploy.sh"); git("commit", "-qm", "rm")
    cs.archive_stale(con, cs.now_iso())
    assert con.execute("SELECT status FROM notes WHERE id=?", (mv_id,)).fetchone()[0] == "orphan"
    os.makedirs(f"{d}/ops", exist_ok=True); open(f"{d}/ops/deploy.sh", "w").write("echo ok\n")
    cs.archive_stale(con, cs.now_iso())
    assert con.execute("SELECT status FROM notes WHERE id=?", (mv_id,)).fetchone()[0] == "active"
    os.remove(f"{d}/ops/deploy.sh")
    # gatilhos em inglês e domínio que é pacote de código não é dado pessoal
    assert cs.gate(t("always add a line to VERSIONS.txt", [ev("Read")])) == "G3"
    assert cs.gate(t("that's wrong, it still fails", [ev("Read")])) == "G2"
    assert not cs.PII_RE.search("java.io.IOException em br.com.x.Foo e System.IO; ver .env.local")
    assert cs.PII_RE.search("servidor api.empresa.com.br") and cs.PII_RE.search("host MacBook-Pro.local")
    # sem graphify instalado: nada de grafo, nada quebra
    cs.GRAPHS = f"{d}-home/graphs"; cs.GRAPH_MIN_FILES = 1
    _which = cs.has_graphify; cs.has_graphify = lambda: False
    assert cs.graph_offer(con, d) is None and cs.graph_hint(con, "s29:x", d, cs.now_iso()) is None
    cs.set_graph_pref(con, loc[0], "on"); con.commit()
    cs.cmd_graph_refresh(type("A", (), {"root": d})); assert cs.graph_json(d) is None
    con.execute("DELETE FROM graph_prefs"); con.commit()
    cs.has_graphify = _which
    # grafo PESSOAL (em CODESCARS_HOME/graphs, nunca no repo), só depois do "sim" do usuário
    cs.GRAPHS = f"{d}-home/graphs"
    fake = f"{d}/fakebin"; os.makedirs(fake)
    open(f"{fake}/graphify", "w").write('#!/bin/sh\nmkdir -p "$GRAPHIFY_OUT" && echo rebuilt > "$GRAPHIFY_OUT/graph.json"\n')
    os.chmod(f"{fake}/graphify", 0o755)
    os.environ["PATH"] = fake + ":" + os.environ["PATH"]
    A = lambda r: (con.commit(), type("A", (), {"root": r}))[1]  # o processo em segundo plano usa outra conexão
    cs.GRAPH_MIN_FILES = 1
    oferta = cs.graph_offer(con, d)
    assert oferta and "graph on" in oferta and "graph off" in oferta, oferta
    assert cs.graph_offer(con, d) is None  # pergunta uma vez só
    con.commit()
    cs.cmd_graph_refresh(A(d))
    assert cs.graph_json(d) is None  # "asked" não basta: sem o sim, nada de grafo
    cs.set_graph_pref(con, loc[0], "on"); con.commit()
    cs.cmd_graph_refresh(A(d))
    gj = cs.graph_json(d)
    assert gj and gj.startswith(cs.GRAPHS) and open(gj).read().strip() == "rebuilt"
    assert not os.path.exists(f"{d}/graphify-out")  # o repositório fica intocado
    # dica para subagente, uma vez, com --graph apontando o grafo pessoal
    h = cs.graph_hint(con, "s30:agA", d, cs.now_iso())
    assert h and gj in h and cs.graph_hint(con, "s30:agA", d, cs.now_iso()) is None
    # mesmo código: não refaz; código mudou: refaz
    open(gj, "w").write("em dia")
    cs.cmd_graph_refresh(A(d))
    assert open(gj).read() == "em dia"
    open(f"{d}/app/billing.py", "a").write("# mudou\n")
    cs.cmd_graph_refresh(A(d))
    assert open(gj).read().strip() == "rebuilt"
    # worktree novo herda o grafo pessoal do principal e ganha o seu próprio
    wt = d + "-wt"
    git("worktree", "add", "-q", wt)
    try:
        assert os.path.realpath(cs.main_checkout(wt)) == os.path.realpath(d) and cs.main_checkout(d) is None
        cs.cmd_graph_refresh(A(wt))
        assert cs.graph_json(wt) and cs.graph_json(wt) != gj and not os.path.exists(f"{wt}/graphify-out")
    finally:
        git("worktree", "remove", "--force", wt)
    cs.prune_graphs()
    assert cs.graph_json(wt) is None and cs.graph_json(d)  # grafo de worktree apagado vai embora
    cs.cmd_graph_refresh(A(f"{d}/app"))  # fora da raiz git: não roda
    # repo pequeno não recebe a oferta
    d2 = d + "-novo"; os.makedirs(d2); open(f"{d2}/a.py", "w").write("x = 1\n")
    subprocess.run(["git", "init", "-q", d2]); subprocess.run(["git", "-C", d2, "add", "."])
    subprocess.run(["git", "-C", d2, "-c", "user.name=t", "-c", "user.email=t@t", "-c", "commit.gpgsign=false", "commit", "-qm", "i"])
    try:
        cs.GRAPH_MIN_FILES = 1000
        assert cs.graph_offer(con, d2) is None
    finally:
        subprocess.run(["rm", "-rf", d2, f"{d}-home"])
    # conhecimento ligado ao nó: a saída do graphify query volta com as cicatrizes dos arquivos dos nós
    con.execute("INSERT INTO notes(repo,path,kind,text,origin,confidence,created_at,session) VALUES(?,?,?,?,?,?,?,?)",
                (loc[0], "app/billing.py", "pitfall", "describe() quebra com código fora de CODES: regenere codes_gen antes",
                 "error", .8, "2026-11-01T00:00:00.000Z", "s9"))
    saida = "Traversal: BFS\n\nNODE describe [src=app/billing.py loc=L2 community=X]\nNODE nada [src=nao/existe.py loc=L1]\n"
    c = cs.graph_cards(con, "s40", "", d, 'graphify query "descricao de cobranca"', saida, cs.now_iso())
    assert c and "nós que o grafo achou" in c and "regenere codes_gen" in c, c
    assert cs.graph_cards(con, "s41", "", d, "graphify path A B", saida, cs.now_iso()) is None
    assert cs.graph_cards(con, "s42", "", d, 'graphify query "x"', "nada", cs.now_iso()) is None
    # subagente: ao terminar, o curador roda sobre o transcript DELE (gatilho de erro real), com o mesmo id do backtest
    import io as _io
    sub = f"{d}/sess/subagents/agent-abc123.jsonl"; os.makedirs(os.path.dirname(sub)); open(sub, "w").write("")
    calls = []; _popen = subprocess.Popen; subprocess.Popen = lambda cmd, **k: calls.append(cmd)
    _stdin = sys.stdin; sys.stdin = _io.StringIO(json.dumps({"session_id": "S1", "agent_id": "abc123", "agent_transcript_path": sub}))
    try:
        cs.hook_substop(None)
    finally:
        subprocess.Popen, sys.stdin = _popen, _stdin
    assert calls and calls[0][calls[0].index("--session"):] == ["--session", "S1:agent-abc123", "--transcript", sub, "--sidechain"], calls
    # import: notas do backtest entram com IDs novos, sem duplicar, ref de projeto remapeado, "errada" fica de fora
    con.commit()
    bt = f"{d}/bt.db"; live = cs.DB_PATH
    cs.DB_PATH = bt; b = cs.db()
    b.executemany("INSERT INTO notes(id,repo,path,kind,text,origin,confidence,created_at,session,ref,verdict) VALUES(?,?,?,?,?,?,?,?,?,?,?)",
                  [(50, "r", cs.PROJ, "decision", "deploy só pelo pipeline, nunca rode deploy.sh à mão", "user", .9, "t", "s", None, None),
                   (51, "r", "app/x.py", "pitfall", "x() depende do cache aquecido pelo job noturno; em teste, chame warm()", "error", .75, "t", "s", 50, "c"),
                   (52, "r", "app/y.py", "tip", "nota que o review marcou como errada", "tool", .6, "t", "s", None, "e")])
    b.execute("INSERT INTO repos VALUES('/repo', 'r')"); b.commit(); b.close()
    for x in ("-wal", "-shm"):  # banco de backtest já concluído (ou copiado): sem os arquivos auxiliares do WAL
        if os.path.exists(bt + x):
            os.remove(bt + x)
    cs.DB_PATH = live
    I = lambda **k: type("A", (), {"db": bt, "ids": [], "exclude": None, "reviewed": False, "dry_run": False, **k})
    n0 = con.execute("SELECT COUNT(*) FROM notes").fetchone()[0]
    cs.cmd_import(I(dry_run=True))
    assert con.execute("SELECT COUNT(*) FROM notes").fetchone()[0] == n0  # simulação não grava
    cs.cmd_import(I())
    got = {r[0]: r for r in cs.db().execute("SELECT text,id,ref,history FROM notes WHERE repo='r'")}
    assert len(got) == 2 and not any("errada" in k for k in got), got
    proj = next(v for k, v in got.items() if k.startswith("deploy"))
    file_ = next(v for k, v in got.items() if k.startswith("x()"))
    assert file_[2] == proj[1] and "era #51" in file_[3], (proj, file_)  # ref aponta para o novo ID da nota de projeto
    cs.cmd_import(I())  # de novo: nada duplica
    assert cs.db().execute("SELECT COUNT(*) FROM notes WHERE repo='r'").fetchone()[0] == 2
    con.execute("UPDATE notes SET status='invalid' WHERE id=?", (file_[1],)); con.commit()
    cs.cmd_import(I())  # nota que o usuário removeu (ou que ficou órfã) não volta
    assert cs.db().execute("SELECT COUNT(*) FROM notes WHERE repo='r'").fetchone()[0] == 2
    assert cs.db().execute("SELECT key FROM repos WHERE root='/repo'").fetchone() == ("r",)
    # ajustes da revisão do PR #1
    import contextlib, io as _io2, sqlite3
    def run_import(**k):
        buf = _io2.StringIO()
        with contextlib.redirect_stdout(buf):
            cs.cmd_import(I(**k))
        return buf.getvalue().strip().splitlines()[-1]
    bt2 = f"{d}/bt2.db"; cs.DB_PATH = bt2; b = cs.db()
    b.executemany("INSERT INTO notes(id,repo,path,kind,text,origin,confidence,created_at,session,ref) VALUES(?,?,?,?,?,?,?,?,?,?)",
                  [(60, "r2", cs.PROJ, "decision", "migrations sempre pelo alembic, nunca SQL solto no banco", "user", .9, "t", "s", None),
                   (61, "r2", "db/models.py", "pitfall", "models.py: coluna nova exige migration alembic gerada e revisada", "error", .75, "t", "s", 60),
                   (62, "r2", "db/models.py", "map", "mapa de busca de modelos", "tool", .6, "t", "s", None)] +
                  [(70 + i, "r3", "app/z.py", "tip", w, "error", .75, "t", "s", None) for i, w in enumerate([
                      "timeout do cliente HTTP vem do settings", "cache local expira junto com o token",
                      "datas gravadas sempre em UTC", "retry exponencial limitado a cinco tentativas",
                      "logs omitem o corpo das requisições"])])
    b.commit(); b.close(); cs.DB_PATH = live
    # 1. regra do projeto importada num lote e a nota de arquivo em outro: o ref ainda aponta para a regra
    run_import(db=bt2, ids=[60]); run_import(db=bt2, ids=[61])
    rule = cs.db().execute("SELECT id FROM notes WHERE repo='r2' AND path=?", (cs.PROJ,)).fetchone()[0]
    assert cs.db().execute("SELECT ref FROM notes WHERE repo='r2' AND path='db/models.py'").fetchone() == (rule,)
    # 2. mapas ficam de fora com os mapas desligados
    cs.MAPS = False
    assert "mapas 1" in run_import(db=bt2, ids=[62]) and not cs.db().execute("SELECT 1 FROM notes WHERE kind='map' AND repo='r2'").fetchone()
    cs.MAPS = True
    # 4. a simulação conta o que ela mesma importaria no teto do arquivo
    assert run_import(db=bt2, ids=[70, 71, 72, 73, 74], dry_run=True).startswith("simulação: importadas 4 · teto 1 ·")
    assert run_import(db=bt2, ids=[70, 71, 72, 73, 74]).startswith("importadas 4 · teto 1 ·")
    # 3. banco de backtest antigo (sem ref, verdict e keys) importa em vez de quebrar
    bt3 = f"{d}/bt3.db"; o = sqlite3.connect(bt3)
    o.executescript("""CREATE TABLE notes(id INTEGER PRIMARY KEY, repo TEXT, path TEXT, peer_path TEXT, symbol TEXT, kind TEXT, text TEXT,
      evidence TEXT, origin TEXT, confidence REAL, status TEXT DEFAULT 'active', created_at TEXT, last_used_at TEXT, session TEXT,
      gate TEXT, confirm_count INTEGER DEFAULT 0, merged_into INTEGER, history TEXT, run_id INTEGER);
      CREATE TABLE repos(root TEXT PRIMARY KEY, key TEXT);
      INSERT INTO notes(repo,path,kind,text,origin,confidence,created_at,session) VALUES('r4','a.py','tip','nota de banco antigo','user',.9,'t','s');""")
    o.commit(); o.close()
    assert run_import(db=bt3) == "importadas 1"
    print("ok")
finally:
    subprocess.run(["rm", "-rf", d])
