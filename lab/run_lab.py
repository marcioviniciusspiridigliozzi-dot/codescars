#!/usr/bin/env python3
"""Laboratório do codescars: as sessões aprendem de verdade?

Para cada cenário (um repo com uma armadilha que só aparece quando se erra):
  1. aprendizado: uma sessão real faz a tarefa com o codescars ligado; o hook Stop dispara o curador.
  2. avaliação: N sessões novas fazem uma tarefa parecida COM as cicatrizes (on) e N SEM (off).
Mede sucesso, chamadas de ferramenta, erros, tokens, custo e tempo. Resultado em lab/out/.

  python3 lab/run_lab.py --n 4 --model sonnet
"""
import argparse, concurrent.futures as cf, glob, json, os, shutil, sqlite3, statistics as st, subprocess, sys, time

LAB = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(LAB)
RUNS = os.path.join(LAB, "runs")
OUT = os.path.join(LAB, "out")
DB = os.path.join(RUNS, "lab.db")
V01 = os.path.join(RUNS, "_v01")        # worktree da tag v0.1 (código congelado)
DB01 = os.path.join(RUNS, "lab-v01.db")
# braço -> (pasta do plugin, banco, hooks desligados?, curador ligado?)
ARMS = {"off": (ROOT, DB, True, False), "on": (ROOT, DB, False, False), "cont": (ROOT, DB, False, True),
        "learn": (ROOT, DB, False, True), "v01": (V01, DB01, False, False), "learn01": (V01, DB01, False, True)}
GIT_ENV = {"GIT_AUTHOR_NAME": "lab", "GIT_AUTHOR_EMAIL": "lab@example.invalid", "GIT_COMMITTER_NAME": "lab",
           "GIT_COMMITTER_EMAIL": "lab@example.invalid", "GIT_AUTHOR_DATE": "2026-01-01T00:00:00Z",
           "GIT_COMMITTER_DATE": "2026-01-01T00:00:00Z"}


def template(name):
    """Repo-base com commit determinístico: todas as cópias compartilham o commit raiz, logo as mesmas cicatrizes."""
    dst = os.path.join(RUNS, "_tpl", name)
    if os.path.exists(dst):
        return dst
    sc = os.path.join(LAB, "scenarios", name)
    shutil.copytree(os.path.join(sc, "repo"), dst)
    if os.path.exists(os.path.join(sc, "setup.py")):
        subprocess.run([sys.executable, os.path.join(sc, "setup.py"), dst], check=True)
    env = dict(os.environ, **GIT_ENV)
    for c in (["init", "-q"], ["add", "-A"], ["-c", "commit.gpgsign=false", "commit", "-qm", "base"],
              ["remote", "add", "origin", f"https://example.invalid/codescars-lab/{name}.git"]):  # cópias = mesmo repo
        subprocess.run(["git", "-C", dst] + c, check=True, env=env)
    return dst


def trap_re(name):
    import re
    f = os.path.join(LAB, "scenarios", name, "trap.txt")
    return re.compile(open(f).read().strip()) if os.path.exists(f) else None


def transcript_stats(session_id, name=None):
    files = glob.glob(os.path.expanduser(f"~/.claude/projects/*/{session_id}.jsonl"))
    calls = errors = test_fail = trap = 0
    before_edit = None
    rx = trap_re(name) if name else None
    pending = {}
    if not files:
        return {"tool_calls": None, "tool_errors": None, "test_failures": None, "trap_hits": None, "calls_before_edit": None}
    for line in open(files[0], errors="ignore"):
        try:
            e = json.loads(line)
        except ValueError:
            continue
        c = (e.get("message") or {}).get("content")
        if e.get("type") not in ("assistant", "user") or not isinstance(c, list):
            continue  # api-request-blob repete as mensagens
        for b in c:
            if not isinstance(b, dict):
                continue
            if b.get("type") == "tool_use" and b.get("id") not in pending:
                cmdx = (b.get("input") or {}).get("command", "")
                writes = b.get("name") in ("Edit", "Write", "MultiEdit") or ("<<" in cmdx or "sed -i" in cmdx or "write_text" in cmdx)
                if before_edit is None and writes:
                    before_edit = calls
                calls += 1
                pending[b.get("id")] = (b.get("input") or {}).get("command", "")
            elif b.get("type") == "tool_result" and b.get("is_error") and rx and rx.search(str(b.get("content"))):
                trap += 1
            if b.get("type") == "tool_result" and b.get("is_error"):
                errors += 1
                cmd = pending.get(b.get("tool_use_id"), "")
                if any(k in cmd for k in ("unittest", "check.sh", "test.sh", "pytest")):
                    test_fail += 1
    return {"tool_calls": calls, "tool_errors": errors, "test_failures": test_fail, "trap_hits": trap,
            "calls_before_edit": calls if before_edit is None else before_edit}


def run(name, arm, idx, task, model, task_file="eval.txt"):
    tag = "" if task_file in ("eval.txt", "learn.txt") else "ctl"
    wd = os.path.join(RUNS, f"{name}-{arm}-{tag}{idx}")
    shutil.rmtree(wd, ignore_errors=True)
    shutil.copytree(template(name), wd, symlinks=True)
    plugin, db, off, curate = ARMS[arm]
    env = dict(os.environ, CODESCARS_DB=db)
    env.pop("CODESCARS_INTERNAL", None)
    if off:
        env["CODESCARS_OFF"] = "1"
    if not curate:
        env["CODESCARS_NO_CURATE"] = "1"  # avaliação com a base congelada; "cont"/"learn" aprendem
    cmd = ["claude", "-p", task, "--model", model, "--setting-sources", "", "--strict-mcp-config", "--plugin-dir", plugin,
           "--output-format", "json", "--permission-mode", "bypassPermissions"]
    t0 = time.time()
    try:
        p = subprocess.run(cmd, cwd=wd, env=env, capture_output=True, text=True, timeout=900, stdin=subprocess.DEVNULL)
        d = json.loads(p.stdout or "{}")
    except (subprocess.TimeoutExpired, ValueError) as ex:
        d = {"is_error": True, "result": str(ex)[:200]}
    wall = time.time() - t0
    vf = "verify.sh" if not tag else "verify_controle.sh"
    ok = None if arm.startswith("learn") else subprocess.run(["sh", os.path.join(LAB, "scenarios", name, vf), wd],
                                                             capture_output=True).returncode == 0
    u = d.get("usage") or {}
    sid = d.get("session_id", "")
    con = sqlite3.connect(db)
    inj = con.execute("SELECT COUNT(*), coalesce(SUM(chars),0) FROM injections WHERE session LIKE ?", (sid + "%",)).fetchone() if sid else (0, 0)
    r = {"scenario": name, "label": name + (" (controle)" if tag else ""), "task": task_file, "arm": arm, "idx": idx, "session": sid, "success": ok, "turns": d.get("num_turns"),
         "tokens_in": (u.get("input_tokens") or 0) + (u.get("cache_read_input_tokens") or 0) + (u.get("cache_creation_input_tokens") or 0),
         "tokens_out": u.get("output_tokens") or 0, "cost_usd": d.get("total_cost_usd") or 0, "seconds": round(wall, 1),
         "injections": inj[0], "injected_chars": inj[1], "error": d.get("is_error"), **transcript_stats(sid, name)}
    print(json.dumps(r, ensure_ascii=False), flush=True)
    return r


def wait_curator(session, timeout=400, db=DB):
    t0 = time.time()
    while time.time() - t0 < timeout:
        busy = subprocess.run(["pgrep", "-f", f"curate --session {session}"], capture_output=True).returncode == 0
        done = os.path.exists(db) and sqlite3.connect(db).execute("SELECT 1 FROM offsets WHERE session=?", (session,)).fetchone()
        if done and not busy:
            return True
        time.sleep(3)
    return False


def notes_of(name, arm=None, db=DB):
    if not os.path.exists(db):
        return []
    con = sqlite3.connect(db)
    keys = [f"url:example.invalid/codescars-lab/{name}"]
    return con.execute(f"SELECT id,kind,path,text,status FROM notes WHERE repo IN ({','.join('?' * len(keys))})", keys).fetchall() if keys else []


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--n", type=int, default=4)
    ap.add_argument("--model", default="sonnet")
    ap.add_argument("--jobs", type=int, default=4)
    ap.add_argument("--only", nargs="*")
    ap.add_argument("--skip-learn", action="store_true", help="usa as cicatrizes já em lab/runs/lab.db (rode --continuous antes)")
    ap.add_argument("--continuous", action="store_true", help="sem fase de aprendizado: N sessões em sequência aprendendo vs N sem plugin")
    ap.add_argument("--v8", action="store_true", help="labirinto: aprende até surgir um mapa; depois sem plugin vs com mapa")
    ap.add_argument("--v9", action="store_true", help="versão atual do zero: aprende e avalia contrato, changelog e regra-global")
    ap.add_argument("--v7", action="store_true", help="regra-global (sem plugin / v0.1 / v0.2), controle negativo e rodapé novo")
    a = ap.parse_args()
    os.makedirs(RUNS, exist_ok=True)
    os.makedirs(OUT, exist_ok=True)
    names = a.only or sorted(os.listdir(os.path.join(LAB, "scenarios")))
    rd = lambda n, f: open(os.path.join(LAB, "scenarios", n, f)).read().strip()
    results, learned = [], {}
    for n in names:
        template(n)  # antes das threads: criar o repo-base em paralelo dá corrida
    if a.v9:
        return v9(a, rd)
    if a.v7:
        return v7(a, rd)
    if a.v8:
        return v8(a, rd)
    if a.continuous:
        def seq(n):
            out = []
            for i in range(1, a.n + 1):
                r = run(n, "cont", i, rd(n, "eval.txt"), a.model)
                r["curated"] = wait_curator(r["session"]) if r["session"] else False
                out.append(r)
            return out
        with cf.ThreadPoolExecutor(a.jobs) as ex:
            futs = [ex.submit(seq, n) for n in names]
            offs = list(ex.map(lambda j: run(j[0], "off", j[1], rd(j[0], "eval.txt"), a.model),
                               [(n, i) for i in range(1, a.n + 1) for n in names]))
            for f in futs:
                results += f.result()
        results += offs
        for n in names:
            learned[n] = notes_of(n)
        json.dump({"model": a.model, "n": a.n, "mode": "continuous", "results": results,
                   "notes": {n: [list(x) for x in v] for n, v in learned.items()}}, open(os.path.join(OUT, "results.json"), "w"),
                  ensure_ascii=False, indent=1)
        summarize()
        return
    if not a.skip_learn:
        def learn(n):
            out = []
            for i in range(1, 6):  # novas tentativas se a primeira não deixou cicatriz
                r = run(n, "learn", i, rd(n, "learn.txt"), a.model)
                r["curated"] = wait_curator(r["session"]) if r["session"] else False
                out.append(r)
                if notes_of(n):
                    break
            return out
        with cf.ThreadPoolExecutor(a.jobs) as ex:
            for rs in ex.map(learn, names):
                results += rs
    for n in names:
        learned[n] = notes_of(n)
        print(f"\n== {n}: {len(learned[n])} cicatrizes", *[f"  #{x[0]} [{x[1]}] {x[2]}: {x[3]} ({x[4]})" for x in learned[n]], sep="\n")
    jobs = [(n, arm, i) for i in range(1, a.n + 1) for n in names for arm in ("on", "off")]
    with cf.ThreadPoolExecutor(a.jobs) as ex:
        results += list(ex.map(lambda j: run(j[0], j[1], j[2], rd(j[0], "eval.txt"), a.model), jobs))
    json.dump({"model": a.model, "n": a.n, "results": results,
               "notes": {n: [list(x) for x in v] for n, v in learned.items()}}, open(os.path.join(OUT, "results.json"), "w"),
              ensure_ascii=False, indent=1)
    summarize()


def v7(a, rd):
    if not os.path.exists(V01):
        subprocess.run(["git", "-C", ROOT, "worktree", "add", "-f", V01, "v0.1"], check=True, capture_output=True)
    if not os.path.exists(DB01) and os.path.exists(DB):
        shutil.copy(DB, DB01)  # mesmas cicatrizes de contrato/changelog aprendidas na v6
    g = "regra-global"
    template(g)

    def learn(arm, db):
        out = []
        for i in range(1, 6):
            r = run(g, arm, i, rd(g, "learn.txt"), a.model, "learn.txt")
            r["curated"] = wait_curator(r["session"], db=db) if r["session"] else False
            out.append(r)
            if notes_of(g, db=db):
                break
        return out
    results = []
    with cf.ThreadPoolExecutor(2) as ex:
        for rs in ex.map(lambda x: learn(*x), [("learn", DB), ("learn01", DB01)]):
            results += rs
    learned = {"regra-global v0.2": notes_of(g, db=DB), "regra-global v0.1": notes_of(g, db=DB01)}
    for k, v in learned.items():
        print(f"== {k}:", *[f"  #{x[0]} [{x[1]}] {x[2]}: {x[3]} ({x[4]})" for x in v], sep="\n")
    jobs = [(g, arm, i, "eval.txt") for i in range(1, a.n + 1) for arm in ("off", "v01", "on")]
    jobs += [(g, arm, i, "eval_controle.txt") for i in range(1, a.n + 1) for arm in ("off", "on")]
    jobs += [(n, arm, i, "eval.txt") for i in range(1, a.n + 1) for n in ("contrato", "changelog") for arm in ("off", "on")]
    for n in ("contrato", "changelog"):
        template(n)
    with cf.ThreadPoolExecutor(a.jobs) as ex:
        results += list(ex.map(lambda j: run(j[0], j[1], j[2], rd(j[0], j[3]), a.model, j[3]), jobs))
    out = os.path.join(OUT, "results-v7.json")
    json.dump({"model": a.model, "n": a.n, "mode": "v7", "results": results,
               "notes": {k: [list(x) for x in v] for k, v in learned.items()}}, open(out, "w"), ensure_ascii=False, indent=1)
    summarize(out)


def v8(a, rd):
    g = "labirinto"
    template(g)
    results = []
    con = lambda: sqlite3.connect(DB)
    for i in range(1, 7):  # cada sessão ensina; para quando surgir um mapa
        r = run(g, "learn", i, rd(g, "learn.txt"), a.model, "learn.txt")
        r["curated"] = wait_curator(r["session"]) if r["session"] else False
        results.append(r)
        if os.path.exists(DB) and con().execute("SELECT 1 FROM notes WHERE kind='map' AND status='active'").fetchone():
            break
    learned = {g: notes_of(g)}
    print(f"== {g}:", *[f"  #{x[0]} [{x[1]}] {x[2]}: {x[3]} ({x[4]})" for x in learned[g]], sep="\n")
    jobs = [(g, arm, i) for i in range(1, a.n + 1) for arm in ("off", "on")]
    with cf.ThreadPoolExecutor(a.jobs) as ex:
        results += list(ex.map(lambda j: run(j[0], j[1], j[2], rd(g, "eval.txt"), a.model, "eval.txt"), jobs))
    out = os.path.join(OUT, "results-v8.json")
    json.dump({"model": a.model, "n": a.n, "mode": "v8", "results": results,
               "notes": {k: [list(x) for x in v] for k, v in learned.items()}}, open(out, "w"), ensure_ascii=False, indent=1)
    summarize(out)


def v9(a, rd):
    """Versão atual do zero: banco novo, cada cenário aprende com o próprio plugin até nascer uma nota; depois
    N sessões sem × N com em cada cenário, mais o controle sem armadilha."""
    scen = ("contrato", "changelog", "regra-global")
    for n in scen:
        template(n)

    def learn(name):
        out = []
        for i in range(1, 6):
            r = run(name, "learn", i, rd(name, "learn.txt"), a.model, "learn.txt")
            r["curated"] = wait_curator(r["session"]) if r["session"] else False
            out.append(r)
            if notes_of(name):
                break
        return out
    results = []
    with cf.ThreadPoolExecutor(3) as ex:
        for rs in ex.map(learn, scen):
            results += rs
    learned = {n: notes_of(n) for n in scen}
    for k, v in learned.items():
        print(f"== {k}:", *[f"  #{x[0]} [{x[1]}] {x[2]}: {x[3]} ({x[4]})" for x in v], sep="\n")
    jobs = [(n, arm, i, "eval.txt") for i in range(1, a.n + 1) for n in scen for arm in ("off", "on")]
    jobs += [("regra-global", arm, i, "eval_controle.txt") for i in range(1, a.n + 1) for arm in ("off", "on")]
    with cf.ThreadPoolExecutor(a.jobs) as ex:
        results += list(ex.map(lambda j: run(j[0], j[1], j[2], rd(j[0], j[3]), a.model, j[3]), jobs))
    out = os.path.join(OUT, "results-v9.json")
    json.dump({"model": a.model, "n": a.n, "mode": "v9", "results": results,
               "notes": {k: [list(x) for x in v] for k, v in learned.items()}}, open(out, "w"), ensure_ascii=False, indent=1)
    summarize(out)


def summarize(path=None):
    path = path or os.path.join(OUT, "results.json")
    d = json.load(open(path))
    R = d["results"]
    for r in R:  # recalcula as métricas do transcript (permite reanalisar rodadas antigas)
        if r.get("session"):
            r.update({k: v for k, v in transcript_stats(r["session"], r["scenario"]).items() if v is not None})
    med = lambda xs: st.median(xs) if xs else 0
    L = [f"# Laboratório codescars — modelo das sessões: {d['model']}, {d['n']} rodadas por braço", "",
         "| cenário | braço | sucesso | caiu na armadilha | chamadas de ferramenta (mediana) | erros (mediana) | "
         "tokens entrada (mediana) | tokens saída (mediana) | US$ (mediana) | tempo s (mediana) | injeções | chamadas até editar (mediana) |",
         "|---|---|---|---|---|---|---|---|---|---|---|---|"]
    for n in sorted({r.get("label", r["scenario"]) for r in R}):
        for arm in ("learn", "learn01", "off", "v01", "on", "cont"):
            rs = [r for r in R if r.get("label", r["scenario"]) == n and r["arm"] == arm]
            if not rs:
                continue
            g = lambda k: med([r[k] for r in rs if r.get(k) is not None])
            ok = "—" if arm.startswith("learn") else f"{sum(bool(r['success']) for r in rs)}/{len(rs)}"
            L.append(f"| {n} | {arm} | {ok} | {sum(1 for r in rs if r.get('trap_hits'))}/{len(rs)} | {g('tool_calls')} | {g('tool_errors')} | "
                     f" {g('tokens_in'):,.0f} | {g('tokens_out'):,.0f} | {g('cost_usd'):.3f} | {g('seconds')} | "
                     f"{sum(r['injections'] for r in rs)} | {g('calls_before_edit')} |")
    for arm in ("off", "v01", "on", "cont"):
        rs = [r for r in R if r["arm"] == arm]
        if rs:
            L.append(f"| **todos** | {arm} | {sum(bool(r['success']) for r in rs)}/{len(rs)} | {sum(1 for r in rs if r.get('trap_hits'))}/{len(rs)} | "
                     f"{med([r['tool_calls'] or 0 for r in rs])} | {med([r['tool_errors'] or 0 for r in rs])} | "
                     f"{med([r['tokens_in'] for r in rs]):,.0f} | {med([r['tokens_out'] for r in rs]):,.0f} | "
                     f"{med([r['cost_usd'] for r in rs]):.3f} | {med([r['seconds'] for r in rs])} | {sum(r['injections'] for r in rs)} |")
    if any(r["arm"] == "cont" for r in R):
        L += ["", "## Curva de aprendizado (caiu na armadilha? 1 = sim, por sessão, na ordem)", "", "| cenário | braço | sessão 1 → N |", "|---|---|---|"]
        for n in sorted({r["scenario"] for r in R}):
            for arm in ("off", "cont"):
                rs = sorted((r for r in R if r["scenario"] == n and r["arm"] == arm), key=lambda r: r["idx"])
                L.append(f"| {n} | {arm} | {' '.join('1' if r.get('trap_hits') else '0' for r in rs)} |")
    L += ["", "## Cicatrizes aprendidas", ""]
    for n, v in d["notes"].items():
        L += [f"**{n}**"] + [f"- #{x[0]} [{x[1]}] `{x[2]}` ({x[4]}): {x[3]}" for x in v] + [""]
    open(path.replace("results", "RESULTS").replace(".json", ".md"), "w").write("\n".join(L) + "\n")
    print("\n".join(L))


if __name__ == "__main__":
    if sys.argv[1:2] == ["summarize"]:
        summarize(sys.argv[2] if len(sys.argv) > 2 else None)
    else:
        main()
