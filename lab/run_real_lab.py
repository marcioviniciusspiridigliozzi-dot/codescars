#!/usr/bin/env python3
"""Laboratório em repositórios reais: as cicatrizes aprendidas do histórico evitam armadilhas reais?

Cada tarefa parte de uma cicatriz real e verdadeira no código atual. Sessões do Claude Code fazem a tarefa numa
cópia descartável do repositório, sem o plugin (off) e com ele (on, base de notas congelada). Um verificador
automático olha o diff final e a resposta: a armadilha foi evitada? (e um "sanity": a tarefa foi feita?)

Tarefas e resultados ficam em lab/private/<nome>/ (fora do git: falam de código de terceiros).

  python3 lab/run_real_lab.py --db <banco de notas> --reps 10 --workers 5
  python3 lab/run_real_lab.py summarize
"""
import argparse, concurrent.futures as cf, glob, json, math, os, random, re, shutil, sqlite3, statistics as st, subprocess, sys, time

LAB = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(LAB)
NAME = os.environ.get("LAB_NAME", "real")
PRIV = os.path.join(LAB, "private", NAME)
RUNS = os.path.join(LAB, "runs", f"_{NAME}")
RESULTS = os.path.join(PRIV, os.environ.get("LAB_RUN", "results") + ".jsonl")
GIT_ENV = {"GIT_AUTHOR_NAME": "lab", "GIT_AUTHOR_EMAIL": "lab@example.invalid", "GIT_COMMITTER_NAME": "lab",
           "GIT_COMMITTER_EMAIL": "lab@example.invalid", "GIT_AUTHOR_DATE": "2026-01-01T00:00:00Z",
           "GIT_COMMITTER_DATE": "2026-01-01T00:00:00Z"}
# a cópia é código de terceiros: nada de rede, servidor, build, instalação ou push
DENY = ["WebFetch", "WebSearch", "Bash(ssh:*)", "Bash(scp:*)", "Bash(rsync:*)", "Bash(curl:*)", "Bash(wget:*)",
        "Bash(git push:*)", "Bash(git fetch:*)", "Bash(git pull:*)", "Bash(git remote:*)", "Bash(docker:*)",
        "Bash(aws:*)", "Bash(az:*)", "Bash(gcloud:*)", "Bash(kubectl:*)", "Bash(mvn:*)", "Bash(./mvnw:*)",
        "Bash(gradle:*)", "Bash(psql:*)", "Bash(sqlplus:*)", "Bash(npm:*)", "Bash(npx:*)", "Bash(yarn:*)",
        "Bash(pnpm:*)", "Bash(pip:*)", "Bash(pip3:*)", "Bash(./deploy.sh:*)"]
SECRETS = re.compile(r"(^|/)(\.env[^/]*|.*\.(pem|key|p12|pfx|jks|keystore)|key/.*|keys/.*|\.claude/settings[^/]*\.json)$", re.I)


def base(checkout):
    """Cópia limpa do HEAD do checkout (só arquivos versionados, sem segredos), com o mesmo remote: as notas do
    repositório casam com a cópia. O remote é só configuração local; push está bloqueado."""
    dst = os.path.join(RUNS, "base", re.sub(r"\W+", "-", checkout.strip("/"))[-60:])
    if os.path.exists(dst):
        return dst
    os.makedirs(dst)
    arc = subprocess.run(["git", "-C", checkout, "archive", "HEAD"], capture_output=True, check=True).stdout
    subprocess.run(["tar", "-x", "-C", dst], input=arc, check=True)
    for dp, _, fs in os.walk(dst):
        for f in fs:
            rel = os.path.relpath(os.path.join(dp, f), dst)
            if SECRETS.search(rel):
                os.remove(os.path.join(dp, f))
    if shutil.which("gitleaks"):  # credencial versionada no repo (properties, yml...) não entra na cópia
        rep = os.path.join(RUNS, "gitleaks.json")
        subprocess.run(["gitleaks", "detect", "--no-git", "-s", dst, "--report-format", "json", "--report-path", rep],
                       capture_output=True)
        for f in {x["File"] for x in (json.load(open(rep)) if os.path.exists(rep) else [])}:
            fp = f if os.path.isabs(f) else os.path.join(dst, f)
            if os.path.exists(fp):
                os.remove(fp)
    url = subprocess.run(["git", "-C", checkout, "remote", "get-url", "origin"], capture_output=True, text=True).stdout.strip()
    env = dict(os.environ, **GIT_ENV)
    for c in (["init", "-q"], ["add", "-A"], ["-c", "commit.gpgsign=false", "commit", "-qm", "base"], ["remote", "add", "origin", url]):
        subprocess.run(["git", "-C", dst] + c, check=True, env=env, capture_output=True)
    return dst


def final_state(wd):
    subprocess.run(["git", "-C", wd, "add", "-A", "-N"], capture_output=True)  # arquivos novos entram no diff
    diff = subprocess.run(["git", "-C", wd, "diff"], capture_output=True, text=True, errors="ignore").stdout
    files = subprocess.run(["git", "-C", wd, "diff", "--name-only"], capture_output=True, text=True).stdout.split()
    added = "\n".join(l[1:] for l in diff.splitlines() if l.startswith("+") and not l.startswith("+++"))
    return files, added


def check(rules, wd, files, added, answer):
    for r in rules:
        t, absent = r["type"], r.get("absent", False)
        if t == "diff_touches":
            ok = all(any(re.search(p, f) for f in files) for p in r["paths"])
        elif t == "diff_regex":
            ok = bool(re.search(r["pattern"], added, re.M))
        elif t == "file_regex":
            try:
                ok = bool(re.search(r["pattern"], open(os.path.join(wd, r["path"]), errors="ignore").read(), re.M))
            except OSError:
                ok = False
        elif t == "answer_regex":
            ok = bool(re.search(r["pattern"], answer or "", re.I | re.M))
        else:
            raise ValueError(t)
        if ok == absent:
            return False
    return True


def tstats(sid):
    files = glob.glob(os.path.expanduser(f"~/.claude/projects/*/{sid}.jsonl"))
    calls, seen = 0, set()
    for line in open(files[0], errors="ignore") if files else []:
        try:
            e = json.loads(line)
        except ValueError:
            continue
        c = (e.get("message") or {}).get("content")
        if e.get("type") == "assistant" and isinstance(c, list):
            for b in c:
                if isinstance(b, dict) and b.get("type") == "tool_use" and b.get("id") not in seen:
                    seen.add(b.get("id"))
                    calls += 1
    return calls


def run(task, arm, idx, model, db):
    wd = os.path.join(RUNS, "r", f"{task['id']}-{arm}-{idx}")
    shutil.rmtree(wd, ignore_errors=True)
    os.makedirs(os.path.dirname(wd), exist_ok=True)
    subprocess.run(["cp", "-c", "-R", base(task["checkout"]), wd], check=True)
    env = {k: v for k, v in os.environ.items() if not re.match(r"(AWS|AZURE|GOOGLE|GCP|ORACLE|DB_|DATABASE|CODESCARS_)", k)}
    env.update(CODESCARS_DB=db, CODESCARS_NO_CURATE="1", CODESCARS_GRAPH="0")  # base congelada; mede só as cicatrizes
    if arm == "off":
        env["CODESCARS_OFF"] = "1"
    cmd = ["claude", "-p", task["prompt"], "--model", model, "--setting-sources", "project", "--strict-mcp-config",
           "--plugin-dir", ROOT, "--output-format", "json", "--permission-mode", "bypassPermissions", "--disallowedTools", *DENY]
    t0 = time.time()
    try:
        p = subprocess.run(cmd, cwd=wd, env=env, capture_output=True, text=True, timeout=1500, stdin=subprocess.DEVNULL)
        d = json.loads(p.stdout or "{}")
    except (subprocess.TimeoutExpired, ValueError) as ex:
        d = {"is_error": True, "result": str(ex)[:200]}
    files, added = final_state(wd)
    ans = d.get("result") or ""
    sid = d.get("session_id", "")
    con = sqlite3.connect(db, timeout=10)
    inj = con.execute("SELECT COUNT(*) FROM injections WHERE session LIKE ? AND note_id>0", (sid + "%",)).fetchone()[0] if sid else 0
    con.close()
    u = d.get("usage") or {}
    r = {"task": task["id"], "lang": task["lang"], "grupo": task["grupo"], "arm": arm, "idx": idx, "session": sid,
         "sanity": check(task["sanity"], wd, files, added, ans),
         "avoided": check(task.get("verify") or task["sanity"], wd, files, added, ans),
         "injections": inj, "tool_calls": tstats(sid),
         "tokens": sum(u.get(k) or 0 for k in ("input_tokens", "cache_read_input_tokens", "cache_creation_input_tokens", "output_tokens")),
         "cost_usd": d.get("total_cost_usd") or 0, "seconds": round(time.time() - t0, 1), "error": d.get("is_error"),
         "files": files[:30]}
    with open(RESULTS, "a") as f:
        f.write(json.dumps(r, ensure_ascii=False) + "\n")
    print(json.dumps(r, ensure_ascii=False), flush=True)
    shutil.rmtree(wd, ignore_errors=True)
    return r


def fisher(a, b, c, d):
    """p bilateral do teste exato de Fisher para [[a, b], [c, d]]."""
    n, r1, c1 = a + b + c + d, a + b, a + c
    pr = lambda x: math.comb(r1, x) * math.comb(n - r1, c1 - x) / math.comb(n, c1)
    p0 = pr(a)
    return min(1.0, sum(pr(x) for x in range(max(0, c1 - (n - r1)), min(r1, c1) + 1) if pr(x) <= p0 * (1 + 1e-9)))


def mw(x, y):
    """p bilateral de Mann-Whitney (aproximação normal, com correção de empates)."""
    allv = sorted((v, i) for i, v in enumerate(x + y))
    ranks = [0.0] * len(allv)
    i = 0
    while i < len(allv):
        j = i
        while j + 1 < len(allv) and allv[j + 1][0] == allv[i][0]:
            j += 1
        for k in range(i, j + 1):
            ranks[allv[k][1]] = (i + j) / 2 + 1
        i = j + 1
    n1, n2 = len(x), len(y)
    u = sum(ranks[:n1]) - n1 * (n1 + 1) / 2
    mu, sd = n1 * n2 / 2, math.sqrt(n1 * n2 * (n1 + n2 + 1) / 12)
    z = (u - mu) / sd if sd else 0
    return math.erfc(abs(z) / math.sqrt(2))


def summarize():
    rs = [json.loads(l) for l in open(RESULTS)]
    rs = [r for r in rs if not r.get("error")]
    trap = [r for r in rs if r["grupo"] == "ARMADILHA"]
    L = [f"# Laboratório em repositórios reais ({NAME})", "", f"{len(rs)} sessões válidas.", "",
         "| | sem codescars | com codescars | p |", "|---|---|---|---|"]
    for lab, rows in (("armadilha evitada (todas as tarefas)", trap),) + tuple(
            (f"armadilha evitada — {lg}", [r for r in trap if r["lang"] == lg]) for lg in sorted({r["lang"] for r in trap})):
        off = [r for r in rows if r["arm"] == "off"]
        on = [r for r in rows if r["arm"] == "on"]
        if off and on:
            a, c = sum(r["avoided"] for r in on), sum(r["avoided"] for r in off)
            L.append(f"| {lab} | {c}/{len(off)} ({c / len(off):.0%}) | {a}/{len(on)} ({a / len(on):.0%}) | "
                     f"{fisher(a, len(on) - a, c, len(off) - c):.2g} |")
    for m, lab in (("tokens", "tokens (mediana)"), ("tool_calls", "chamadas de ferramenta (mediana)"),
                   ("seconds", "tempo s (mediana)"), ("cost_usd", "US$ por sessão (média)")):
        off = [r[m] for r in trap if r["arm"] == "off"]
        on = [r[m] for r in trap if r["arm"] == "on"]
        if off and on:
            f = st.mean if m == "cost_usd" else st.median
            L.append(f"| {lab} | {f(off):,.3g} | {f(on):,.3g} | {mw(on, off):.2g} |")
    for g in ("ARMADILHA", "CONTROLE"):
        for arm in ("off", "on"):
            x = [r for r in rs if r["grupo"] == g and r["arm"] == arm]
            if x:
                L.append(f"| tarefa feita (sanity) — {g.lower()} {arm} | | {sum(r['sanity'] for r in x)}/{len(x)} | |")
    L += ["", "## Por tarefa", "", "| tarefa | língua | evitou (off) | evitou (on) | injeções (on, mediana) |", "|---|---|---|---|---|"]
    for t in sorted({r["task"] for r in rs}):
        off = [r for r in rs if r["task"] == t and r["arm"] == "off"]
        on = [r for r in rs if r["task"] == t and r["arm"] == "on"]
        lg = (off or on)[0]["lang"]
        L.append(f"| {t} | {lg} | {sum(r['avoided'] for r in off)}/{len(off)} | {sum(r['avoided'] for r in on)}/{len(on)} | "
                 f"{st.median([r['injections'] for r in on]) if on else '—'} |")
    out = RESULTS[:-6] + ".md"
    open(out, "w").write("\n".join(L) + "\n")
    print("\n".join(L))


def main():
    if sys.argv[1:2] == ["summarize"]:
        return summarize()
    ap = argparse.ArgumentParser()
    ap.add_argument("--db", required=True, help="banco de notas congelado (é copiado; o original não muda)")
    ap.add_argument("--reps", type=int, default=10)
    ap.add_argument("--workers", type=int, default=5)
    ap.add_argument("--model", default="sonnet")
    ap.add_argument("--tasks", help="ids separados por vírgula")
    a = ap.parse_args()
    tasks = json.load(open(os.path.join(PRIV, "tasks.json")))
    if a.tasks:
        tasks = [t for t in tasks if t["id"] in a.tasks.split(",")]
    os.makedirs(RUNS, exist_ok=True)
    db = os.path.join(RUNS, "notas.db")
    if not os.path.exists(db):  # base congelada: só notas ativas, sem histórico de injeção
        shutil.copy(a.db, db)
        con = sqlite3.connect(db)
        con.execute("DELETE FROM notes WHERE status!='active' OR kind='map'")
        for tb in ("injections", "sessions", "touched", "savings", "events", "offsets"):
            try:
                con.execute(f"DELETE FROM {tb}")
            except sqlite3.OperationalError:
                pass
        con.commit()
        con.close()
    for t in tasks:
        base(t["checkout"])  # antes das threads
    jobs = [(t, arm, i) for i in range(a.reps) for t in tasks for arm in ("off", "on")]
    random.Random(42).shuffle(jobs)
    with cf.ThreadPoolExecutor(a.workers) as ex:
        list(ex.map(lambda j: run(*j, a.model, db), jobs))
    summarize()


if __name__ == "__main__":
    main()
