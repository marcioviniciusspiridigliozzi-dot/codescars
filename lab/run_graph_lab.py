#!/usr/bin/env python3
"""Laboratório num repo real: o grafo (graphify) economiza tokens/tempo e acha o lugar certo?

Braços (mesmo código, mesma tarefa, codescars desligado):
  sem_grafo   — cópia do repo sem graphify-out e sem a seção "## graphify" do CLAUDE.md
  grafo_velho — com o graphify-out como está na máquina (pode estar desatualizado)
  grafo_novo  — com o graphify-out refeito por `graphify update` no commit da cópia

Tarefas e gabaritos ficam FORA do repo público (lab/private/<nome>/tasks.json): falam do código de um cliente.

  python3 lab/run_graph_lab.py --reps 3 --workers 4            # roda
  python3 lab/run_graph_lab.py summarize                        # só resume
"""
import argparse, concurrent.futures as cf, glob, json, os, random, re, shutil, statistics as st, subprocess, sys, time

LAB = os.path.dirname(os.path.abspath(__file__))
NAME = os.environ.get("LAB_REPO", "repo")
SRC = os.path.join(LAB, "runs", f"_{NAME}")          # base/, graph-stale/graphify-out, graph-fresh-src/graphify-out
PRIV = os.path.join(LAB, "private", NAME)
ARMS = ("sem_grafo", "grafo_velho", "grafo_novo")
GRAPH = {"grafo_velho": os.path.join(SRC, "graph-stale", "graphify-out"),
         "grafo_novo": os.path.join(SRC, "graph-fresh-src", "graphify-out")}
GIT_ENV = {"GIT_AUTHOR_NAME": "lab", "GIT_AUTHOR_EMAIL": "lab@example.invalid", "GIT_COMMITTER_NAME": "lab",
           "GIT_COMMITTER_EMAIL": "lab@example.invalid", "GIT_AUTHOR_DATE": "2026-01-01T00:00:00Z",
           "GIT_COMMITTER_DATE": "2026-01-01T00:00:00Z"}
# a cópia é código de cliente: nada de rede, servidor, build ou push
DENY = ["WebFetch", "WebSearch", "Bash(ssh:*)", "Bash(scp:*)", "Bash(rsync:*)", "Bash(curl:*)", "Bash(wget:*)",
        "Bash(git push:*)", "Bash(git fetch:*)", "Bash(git pull:*)", "Bash(docker:*)", "Bash(aws:*)", "Bash(az:*)",
        "Bash(gcloud:*)", "Bash(kubectl:*)", "Bash(mvn:*)", "Bash(./mvnw:*)", "Bash(gradle:*)", "Bash(psql:*)",
        "Bash(sqlplus:*)", "Bash(npm:*)", "Bash(pip:*)"]
RESULTS = os.path.join(PRIV, os.environ.get("LAB_RUN", "results") + ".jsonl")
# repo sem a seção no CLAUDE.md: o braço com grafo recebe esta
GRAPHIFY_MD = """
## graphify

Knowledge graph do repo em `graphify-out/` (god nodes, comunidades, relações cross-file).

- Pergunta de codebase ampla (arquitetura, "quem usa o quê", relações entre arquivos):
  `graphify query "<pergunta>"` · `graphify path "<A>" "<B>"` · `graphify explain "<conceito>"` —
  devolvem subgrafo escopado, menor que grep bruto. Para achar uma linha/símbolo específico,
  grep/Glob direto está certo.
- `graphify-out/GRAPH_REPORT.md` só para revisão ampla de arquitetura.
"""
SEARCH = re.compile(r"(?:^|[;&|(]\s*|\s)(?:grep|rg|fd|ag|ack|find|git\s+grep)\s")


def template(arm):
    dst = os.path.join(SRC, "tpl", arm)
    if os.path.exists(dst):
        return dst
    shutil.copytree(os.path.join(SRC, "base"), dst, symlinks=True)
    md = os.path.join(dst, "CLAUDE.md")
    if arm == "sem_grafo" and os.path.exists(md):
        txt = open(md).read()
        open(md, "w").write(re.sub(r"\n## graphify\n.*?(?=\n## |\Z)", "\n", txt, flags=re.S))
    elif arm != "sem_grafo" and "## graphify" not in (open(md).read() if os.path.exists(md) else ""):
        with open(md, "a") as f:
            f.write(GRAPHIFY_MD)
    env = dict(os.environ, **GIT_ENV)
    for c in (["init", "-q"], ["add", "-A"], ["-c", "commit.gpgsign=false", "commit", "-qm", "base"]):
        subprocess.run(["git", "-C", dst] + c, check=True, env=env, capture_output=True)
    if arm in GRAPH:  # fora do git, como na máquina do usuário
        shutil.copytree(GRAPH[arm], os.path.join(dst, "graphify-out"))
    return dst


def stats(sid):
    files = glob.glob(os.path.expanduser(f"~/.claude/projects/*/{sid}.jsonl"))
    s = {"tool_calls": 0, "searches": 0, "reads": 0, "graphify": 0, "result_chars": 0}
    if not files:
        return s
    seen = set()
    for line in open(files[0], errors="ignore"):
        try:
            e = json.loads(line)
        except ValueError:
            continue
        c = (e.get("message") or {}).get("content")
        if e.get("type") not in ("assistant", "user") or not isinstance(c, list):
            continue
        for b in c:
            if not isinstance(b, dict):
                continue
            if b.get("type") == "tool_use" and b.get("id") not in seen:
                seen.add(b.get("id"))
                s["tool_calls"] += 1
                n, cmd = b.get("name"), (b.get("input") or {}).get("command", "")
                s["graphify"] += "graphify" in cmd
                s["searches"] += n in ("Grep", "Glob") or (n == "Bash" and bool(SEARCH.search(" " + cmd)))
                s["reads"] += n == "Read"
            elif b.get("type") == "tool_result":
                s["result_chars"] += len(json.dumps(b.get("content"), ensure_ascii=False))
    return s


def score(task, answer):
    hits = [g for g in task["gold"] if re.search(g, answer or "", re.I)]
    wrong = [g for g in task.get("distratores", []) if re.search(g, answer or "", re.I)]
    return len(hits), len(hits) >= task["min_hits"] and task["gold"][0] in hits, wrong  # gold[0] = item central, obrigatório


def run(task, arm, idx, model):
    wd = os.path.join(SRC, "r", f"{task['id']}-{arm}-{idx}")
    shutil.rmtree(wd, ignore_errors=True)
    os.makedirs(os.path.dirname(wd), exist_ok=True)
    subprocess.run(["cp", "-c", "-R", template(arm), wd], check=True)  # clone APFS: instantâneo
    env = {k: v for k, v in os.environ.items() if not re.match(r"(AWS|AZURE|GOOGLE|GCP|ORACLE|DB_|DATABASE)", k)}
    env.update(CODESCARS_OFF="1")
    cmd = ["claude", "-p", task["prompt"], "--model", model, "--setting-sources", "project", "--strict-mcp-config",
           "--output-format", "json", "--permission-mode", "bypassPermissions", "--disallowedTools", *DENY]
    t0 = time.time()
    try:
        p = subprocess.run(cmd, cwd=wd, env=env, capture_output=True, text=True, timeout=1200, stdin=subprocess.DEVNULL)
        d = json.loads(p.stdout or "{}")
    except (subprocess.TimeoutExpired, ValueError) as ex:
        d = {"is_error": True, "result": str(ex)[:200]}
    u = d.get("usage") or {}
    hits, ok, wrong = score(task, d.get("result", ""))
    r = {"task": task["id"], "grupo": task["grupo"], "arm": arm, "idx": idx, "session": d.get("session_id", ""),
         "ok": ok, "hits": hits, "gold": len(task["gold"]), "distratores": len(wrong), "turns": d.get("num_turns"),
         "tokens": sum(u.get(k) or 0 for k in ("input_tokens", "cache_read_input_tokens", "cache_creation_input_tokens", "output_tokens")),
         "tokens_out": u.get("output_tokens") or 0, "cost_usd": d.get("total_cost_usd") or 0,
         "seconds": round(time.time() - t0, 1), "error": d.get("is_error"), "answer": (d.get("result") or "")[:4000],
         **stats(d.get("session_id", ""))}
    with open(RESULTS, "a") as f:
        f.write(json.dumps(r, ensure_ascii=False) + "\n")
    print(json.dumps({k: v for k, v in r.items() if k != "answer"}, ensure_ascii=False), flush=True)
    shutil.rmtree(wd, ignore_errors=True)
    return r


def perm_test(a, b, n=20000):
    """p bilateral da diferença de médias por permutação (sem scipy)."""
    if not a or not b:
        return None
    obs, pool, k, hit = abs(st.mean(a) - st.mean(b)), a + b, len(a), 0
    rnd = random.Random(7)
    for _ in range(n):
        rnd.shuffle(pool)
        hit += abs(st.mean(pool[:k]) - st.mean(pool[k:])) >= obs - 1e-12
    return hit / n


def summarize():
    rs = [json.loads(l) for l in open(RESULTS)]
    rs = [r for r in rs if not r.get("error")]
    tasks = sorted({r["task"] for r in rs})
    # normaliza por tarefa: razão contra a mediana do sem_grafo naquela tarefa (tarefas têm tamanhos muito diferentes)
    base = {(t, m): st.median([r[m] for r in rs if r["task"] == t and r["arm"] == "sem_grafo"] or [0])
            for t in tasks for m in ("tokens", "seconds", "tool_calls", "result_chars")}
    L = [f"# Laboratório {NAME}: grafo × sem grafo", "", f"{len(rs)} sessões válidas, {len(tasks)} tarefas.", "",
         "| braço | n | acerto | tokens (mediana) | tempo s | chamadas | buscas | graphify | razão tokens vs sem_grafo | razão tempo |",
         "|---|---|---|---|---|---|---|---|---|---|"]
    ratio = {}
    for arm in ARMS:
        x = [r for r in rs if r["arm"] == arm]
        if not x:
            continue
        ratio[arm] = {m: [r[m] / base[(r["task"], m)] for r in x if base[(r["task"], m)]] for m in ("tokens", "seconds")}
        L.append(f"| {arm} | {len(x)} | {sum(r['ok'] for r in x)}/{len(x)} | {st.median(r['tokens'] for r in x):,.0f} | "
                 f"{st.median(r['seconds'] for r in x):.0f} | {st.median(r['tool_calls'] for r in x):.0f} | "
                 f"{st.median(r['searches'] for r in x):.0f} | {sum(r['graphify'] > 0 for r in x)}/{len(x)} | "
                 f"{st.median(ratio[arm]['tokens']):.2f} | {st.median(ratio[arm]['seconds']):.2f} |")
    L += ["", "p (permutação, razão por tarefa vs sem_grafo): " + "; ".join(
        f"{arm}: tokens p={perm_test(ratio[arm]['tokens'], ratio['sem_grafo']['tokens']):.3f}, "
        f"tempo p={perm_test(ratio[arm]['seconds'], ratio['sem_grafo']['seconds']):.3f}"
        for arm in ARMS[1:] if arm in ratio and "sem_grafo" in ratio), "",
          "## Por grupo", "", "| grupo | braço | acerto | tokens (mediana) | tempo s |", "|---|---|---|---|---|"]
    for g in sorted({r["grupo"] for r in rs}):
        for arm in ARMS:
            x = [r for r in rs if r["grupo"] == g and r["arm"] == arm]
            if x:
                L.append(f"| {g} | {arm} | {sum(r['ok'] for r in x)}/{len(x)} | {st.median(r['tokens'] for r in x):,.0f} | "
                         f"{st.median(r['seconds'] for r in x):.0f} |")
    L += ["", "## Por tarefa", "", "| tarefa | " + " | ".join(f"{a} acerto · tokens" for a in ARMS) + " |", "|---" * (len(ARMS) + 1) + "|"]
    for t in tasks:
        cells = []
        for arm in ARMS:
            x = [r for r in rs if r["task"] == t and r["arm"] == arm]
            cells.append(f"{sum(r['ok'] for r in x)}/{len(x)} · {st.median(r['tokens'] for r in x):,.0f}" if x else "—")
        L.append(f"| {t} | " + " | ".join(cells) + " |")
    out = RESULTS[:-6] + ".md"
    open(out, "w").write("\n".join(L) + "\n")
    print("\n".join(L))


def main():
    if sys.argv[1:2] == ["summarize"]:
        return summarize()
    ap = argparse.ArgumentParser()
    ap.add_argument("--reps", type=int, default=3)
    ap.add_argument("--workers", type=int, default=4)
    ap.add_argument("--model", default="sonnet")
    ap.add_argument("--tasks", help="ids separados por vírgula")
    ap.add_argument("--arms", default=",".join(ARMS))
    a = ap.parse_args()
    tasks = json.load(open(os.path.join(PRIV, "tasks.json")))
    if a.tasks:
        tasks = [t for t in tasks if t["id"] in a.tasks.split(",")]
    arms = a.arms.split(",")
    for arm in arms:
        template(arm)
    jobs = [(t, arm, i) for i in range(a.reps) for t in tasks for arm in arms]
    random.Random(42).shuffle(jobs)  # intercala braços: carga e horário não favorecem nenhum
    with cf.ThreadPoolExecutor(a.workers) as ex:
        list(ex.map(lambda j: run(*j, a.model), jobs))
    summarize()


if __name__ == "__main__":
    main()
