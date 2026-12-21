#!/usr/bin/env python3
"""codescars — as cicatrizes do seu código, injetadas na hora certa.

Hooks (plugin do Claude Code):
  pre            PreToolUse: injeta as cicatrizes dos arquivos que a ferramenta vai tocar
  stop           Stop: dispara o curador em segundo plano
  session-start  SessionStart: após compactação, rearma as injeções da sessão
CLI:
  ls [trecho]    lista cicatrizes        show <id>   detalhe        rm <id>   invalida
  stats          volume, injeções e tokens gastos
  backtest       roda o curador sobre os transcripts passados (--db, --days, --dry-run)
  report         relatório do backtest
"""
import json, os, re, sqlite3, sys, time  # argparse/subprocess/glob só quando usados: o hook pre roda a cada ferramenta
from datetime import datetime, timezone

HERE = os.path.dirname(os.path.abspath(__file__))
HOME = os.path.expanduser("~")
DATA = os.environ.get("CODESCARS_HOME", os.path.join(HOME, ".codescars"))
DB_PATH = os.environ.get("CODESCARS_DB", os.path.join(DATA, "codescars.db"))
PROMPT = os.path.join(HERE, "prompts", "curator.md")
CONSOLIDATE_PROMPT = os.path.join(HERE, "prompts", "consolidate.md")
VERIFY_PROMPT = os.path.join(HERE, "prompts", "verify.md")
VERIFY = os.environ.get("CODESCARS_VERIFY", "1") != "0"
MODEL = os.environ.get("CODESCARS_MODEL", "haiku")
CONSOLIDATE_MODEL = os.environ.get("CODESCARS_CONSOLIDATE_MODEL", "sonnet")

CODE_EXT = r"(?:py|tsx?|jsx?|mjs|cjs|java|jspx?|xml|kts?|scala|cs|c|h|cc|cpp|hpp|dart|go|rs|rb|php|swift|sql|sh|css|scss|html|vue|ya?ml|toml|gz|csv)"
PATH_RE = re.compile(r"(?<![\w/.~@+-])([\w./~@+-]*[\w-]\." + CODE_EXT + r"|[\w./~@+-]*Dockerfile)(?![\w])")
CD_RE = re.compile(r"\bcd\s+([^\s;&|]+)")
IGNORE_RE = re.compile(r"/scratchpad/|^/private/tmp/|^/tmp/|^/private/var/|^/var/folders/|/\.claude/|/Downloads/|"
                       r"/node_modules/|/\.git/|/site-packages/|/\.venv/" +
                       ("|" + os.environ["CODESCARS_IGNORE"] if os.environ.get("CODESCARS_IGNORE") else ""))
TRIVIAL_ERR = re.compile(r"has not been read yet|String to replace not found|File has been modified since|"
                         r"user (?:doesn't want|rejected)|denied|Permission to use|InputValidationError|"
                         r"No such file or directory|does not exist|Interrupted|requires approval", re.I)
REAL_ERR = re.compile(r"Traceback|Error|error|FAIL|failed|Exception|exit code [1-9]|panic|fatal")
CORRECTION = re.compile(r"\b(errad[oa]|de novo|quebrou|não funcion|nao funcion|ainda não|continua (?:dando|com|errado)|"
                        r"você esqueceu|voce esqueceu|não era|nao era|voltou a|deu erro|tá errado|ta errado|não é isso|"
                        r"that'?s wrong|still (?:broken|failing|wrong|not working)|you forgot|doesn'?t work|not what I|"
                        r"broke (?:it|again)|wrong again)", re.I)
RULE = re.compile(r"\b(sempre|nunca|jamais|cuidado|lembr[ea]|não pode|nao pode|importante|atenção|atencao|"
                  r"anot[ea]|guard[ea]|salv[ea]|registr[ea]|"  # pedido explícito de guardar algo para depois
                  r"always|never|careful|remember|must not|mustn'?t|important|make sure|keep in mind)\b", re.I)
PII_RE = re.compile(r"\d{3}\.\d{3}\.\d{3}-\d{2}|\b(?!127\.|0\.0\.0\.0)\d{1,3}(?:\.\d{1,3}){3}\b|\b[\w.+-]+@[\w-]+(?:\.[\w-]+)+\b|"
                    r"(?<![\w./])[a-z0-9-]+(?:\.[a-z0-9-]+)*\.(?-i:com|net|org|io|br|internal|local|corp|lan|cloud)\b(?![.\w])", re.I)
MONEY_RE = re.compile(r"R\$\s?\d")  # valor em reais: fora do texto da nota (pode ser de uma pessoa); na prova, pode
PRIVATE = lambda s: PII_RE.search(s) or MONEY_RE.search(s)
# nota que manda executar algo da rede ou destrutivo: texto plantado num repo não confiável não pode virar "instrução"
DANGER_RE = re.compile(r"https?://|\|\s*(?:ba|z)?sh\b|\bwget\b|base64|\brm\s+-\w*[rf]|\bsudo\b|\bchmod\b|\beval\b|\bmkfs\b|"
                       r"\bdd\s+if=|git\s+push\s+(?:-f|--force)|reset\s+--hard|\.ssh/|\.aws/|id_rsa|"
                       r"\b(?:pip3?|npm|npx|pnpm|yarn)\s+(?:install|add|dlx|i)\s+(?:-\S+\s+)*(?:git\+|https?:|\S+@\S+)", re.I)
DECISION_CLAIM = re.compile(r"decis[aã]o do usu|usu[aá]rio (?:decidiu|pediu|quer|definiu)|user(?:'s)? (?:decision|decided|asked|wants)", re.I)
CAUTION_RE = re.compile(r"confirm\w* com o usu|pergunt\w* (?:ao|para o|antes)|pe[çc]a (?:aprova|confirma|autoriza)|"
                        r"sem (?:aprova|autoriza|confirma)|consulte o usu|avise o usu|com o usu[aá]rio antes|"
                        r"confirm with the user|ask (?:the user|before)|check with the user|without (?:approval|confirmation)", re.I)
COMMENT = ("#", "//", "/*", "*", "--", '"""', "'''", "<!--")
KIND_W = {"pitfall": 1.0, "interaction": 1.0, "test_recipe": 0.8, "decision": 0.7, "tip": 0.5, "map": 0.9}
KIND_PT = {"pitfall": "armadilha", "interaction": "ligação", "test_recipe": "como testar", "decision": "decisão", "tip": "dica",
           "map": "mapa"}
# v0.3: busca longa → nota de mapa ("onde fica"), injetada quando o agente começa a procurar
LONG_SEARCH_CALLS, LONG_SEARCH_FILES, MAP_NOTES = 8, 4, 2
# mapas (gatilho "busca longa"): desligados por padrão. No histórico de 60 dias, com o casamento correto, dispararam
# 11 vezes e ajudaram 1 — o grafo (graphify) cobre "onde fica"; ligue com CODESCARS_MAPS=1 para experimentar.
MAPS = os.environ.get("CODESCARS_MAPS") == "1"
SEARCH_CMDS = {"grep", "rg", "find", "fd", "ag", "ack", "cat", "sed", "head", "tail", "less", "ls", "tree", "git"}
SEARCH_RE = re.compile(r"(?:^|[;&|(]\s*|\s)(?:grep|rg|fd|ag|ack|find|git\s+grep)\s")
STOP = set("para com que uma uns umas este esta isso como onde quando qual quais porque pois mais menos todo toda todos "
           "the and for from with that this into def class return self none true false import".split())
# palavras que casam com quase toda busca: nunca bastam para apontar um mapa (extensões, camadas, termos de caminho)
GENERIC = set("java json main service services config client server html pdf test tests src app api util utils "
              "index controller model models module impl data file files type types python script yml yaml xml sql "
              "md txt log logs readme docs include exclude name grep find".split())
ORIGIN_CONF = {"user": 0.9, "error": 0.75, "diff": 0.7, "tool": 0.6, "assistant": 0.5}
STRONG = ("user", "error", "diff")
INJ_NOTES, INJ_CHARS, SESSION_CHARS = 4, 800, 4800  # ~250 e ~1500 tokens de prosa
FILE_CAP, ARCHIVE_DAYS, SELF_COOLDOWN_MIN = 4, 60, 60
PROJ, PROJ_NOTES, PROJ_CHARS, PROJ_CAP = "*", 4, 700, 8  # notas de projeto: path='*', cartão no 1º toque da sessão
# regra de pasta: path termina em "/" (ex.: tools/estudo/); entra no 1º toque de um arquivo dentro dela
is_area = lambda p: bool(p) and p != PROJ and p.endswith("/")
AREA_SQL = "(substr(path,-1)='/' AND substr(?,1,length(path))=path)"  # ? = caminho relativo tocado
AGENT_DOCS = ("AGENTS.md", "CLAUDE.md", "CLAUDE.local.md", os.path.join(".claude", "CLAUDE.md"))
READ_CMDS = {"cat", "sed", "head", "tail", "grep", "rg", "awk", "nl", "less", "bat",
             "git show", "git grep", "git diff", "git log", "git blame"}

SCHEMA = {"type": "object", "properties": {"ops": {"type": "array", "items": {"type": "object", "properties": {
    "op": {"type": "string", "enum": ["add", "confirm", "merge", "invalidate"]},
    "kind": {"type": "string", "enum": list(KIND_W)},
    "path": {"type": "string"}, "peer_path": {"type": "string"}, "symbol": {"type": "string"},
    "text": {"type": "string"}, "evidence": {"type": "string"}, "target_id": {"type": "integer"},
    "scope": {"type": "string", "enum": ["file", "area", "project"]}, "area": {"type": "string"}, "ref": {"type": "integer"},
    "keys": {"type": "array", "items": {"type": "string"}}, "user_quote": {"type": "string"}},
    "required": ["op"]}}}, "required": ["ops"]}
VSCHEMA = {"type": "object", "properties": {"verdict": {"type": "string", "enum": ["keep", "already_written", "not_shown"]},
                                          "quote": {"type": "string"}}, "required": ["verdict"]}
CSCHEMA = {"type": "object", "properties": {"notes": {"type": "array", "items": {"type": "object", "properties": {
    "from_ids": {"type": "array", "items": {"type": "integer"}}, "kind": {"type": "string", "enum": list(KIND_W)},
    "text": {"type": "string"}}, "required": ["from_ids", "kind", "text"]}}}, "required": ["notes"]}


def now_iso():
    return datetime.now(timezone.utc).isoformat(timespec="milliseconds").replace("+00:00", "Z")


def _dt(s):
    return datetime.fromisoformat(s.replace("Z", "+00:00"))


def minutes_between(a, b):
    try:
        return (_dt(b) - _dt(a)).total_seconds() / 60
    except (ValueError, AttributeError):
        return 1e9


def norm(s):
    return re.sub(r"\s+", " ", s or "").strip().lower()


# ---------- banco ----------
SCHEMA_VERSION = 5


def db():
    os.makedirs(os.path.dirname(DB_PATH), exist_ok=True)
    con = sqlite3.connect(DB_PATH, timeout=2)
    con.execute("PRAGMA journal_mode=WAL")
    con.execute("PRAGMA synchronous=NORMAL")
    ver = con.execute("PRAGMA user_version").fetchone()[0]
    if ver >= SCHEMA_VERSION:
        return con  # caminho quente: schema já criado
    con.executescript("""
    CREATE TABLE IF NOT EXISTS notes(id INTEGER PRIMARY KEY, repo TEXT, path TEXT, peer_path TEXT, symbol TEXT,
      kind TEXT, text TEXT, evidence TEXT, origin TEXT, confidence REAL, status TEXT DEFAULT 'active',
      created_at TEXT, last_used_at TEXT, session TEXT, gate TEXT, confirm_count INTEGER DEFAULT 0,
      merged_into INTEGER, history TEXT, run_id INTEGER);
    CREATE INDEX IF NOT EXISTS notes_loc ON notes(repo, path, status);
    CREATE TABLE IF NOT EXISTS repos(root TEXT PRIMARY KEY, key TEXT);
    CREATE TABLE IF NOT EXISTS runs(id INTEGER PRIMARY KEY, kind TEXT, session TEXT, turn_uuid TEXT, gate TEXT,
      at TEXT, model TEXT, input_chars INTEGER, tokens_in INTEGER, cache_read INTEGER, cache_write INTEGER,
      tokens_out INTEGER, cost_usd REAL, duration_ms INTEGER, ok INTEGER, raw TEXT, accepted TEXT, rejected TEXT,
      UNIQUE(session, turn_uuid, gate));
    CREATE TABLE IF NOT EXISTS injections(session TEXT, note_id INTEGER, at TEXT, path TEXT, tool TEXT, chars INTEGER);
    CREATE INDEX IF NOT EXISTS inj_s ON injections(session, note_id);
    CREATE TABLE IF NOT EXISTS sessions(id TEXT PRIMARY KEY, last_compact_at TEXT DEFAULT '', used_chars INTEGER DEFAULT 0);
    CREATE TABLE IF NOT EXISTS offsets(session TEXT PRIMARY KEY, last_uuid TEXT, updated_at TEXT);
    CREATE TABLE IF NOT EXISTS events(at TEXT, kind TEXT, ms REAL, detail TEXT);
    CREATE TABLE IF NOT EXISTS graph_prefs(repo TEXT PRIMARY KEY, pref TEXT, at TEXT);
    CREATE TABLE IF NOT EXISTS touched(session TEXT, repo TEXT, path TEXT, at TEXT, PRIMARY KEY(session, repo, path));
    """)
    for col in ("ref INTEGER", "verdict TEXT", "keys TEXT"):  # v0.2: referência a nota de projeto; rótulo da revisão humana
        try:
            con.execute(f"ALTER TABLE notes ADD COLUMN {col}")
        except sqlite3.OperationalError:
            pass
    if ver and ver < 5:  # v0.3.5: clone de clone local ficava com chave própria (url:/caminho/local)
        for old, root in con.execute("SELECT key, root FROM repos WHERE key LIKE 'url:/%'").fetchall():
            con.execute("DELETE FROM repos WHERE root=?", (root,))
            _keys.pop(root, None)
            new = repo_key(con, root) if os.path.isdir(root) else old
            if new != old:
                con.execute("UPDATE notes SET repo=? WHERE repo=?", (new, old))
    con.execute(f"PRAGMA user_version={SCHEMA_VERSION}")
    return con


def log_event(con, kind, ms=0, detail=""):
    con.execute("INSERT INTO events VALUES(?,?,?,?)", (now_iso(), kind, ms, detail))


# ---------- localização: arquivo -> (repo, caminho relativo) ----------
_roots, _keys = {}, {}


def repo_root(p):
    d = os.path.dirname(p)
    if d in _roots:
        return _roots[d]
    r = d
    while r and r != "/":
        if os.path.exists(os.path.join(r, ".git")):
            break
        r = os.path.dirname(r)
    _roots[d] = r if r and r != "/" else None
    return _roots[d]


def _git(root, *args, timeout=3):
    """git endurecido: repo pode não ser confiável (fsmonitor/hooks do .git/config não rodam)."""
    import subprocess
    return subprocess.run(["git", "-c", "core.fsmonitor=false", "-c", "core.hooksPath=/dev/null", "-C", root, *args],
                          capture_output=True, text=True, timeout=timeout, env=dict(os.environ, GIT_OPTIONAL_LOCKS="0"))


def normalize_url(url):
    u = re.sub(r"^[a-z+]+://", "", url.strip())
    u = re.sub(r"^[^@/]+@", "", u)
    if "://" not in url and ":" in u:
        u = u.replace(":", "/", 1)  # git@host:dono/repo
    return re.sub(r"\.git$", "", u.rstrip("/")).lower()


def local_origin(root, url):
    """origin que é uma pasta local (clone de clone): a raiz do repositório para onde ele aponta."""
    u = url[7:] if url.startswith("file://") else url
    if not u or "://" in u or re.match(r"^[^/]+:", u):  # URL ou host:caminho
        return None
    r = repo_root(os.path.join(os.path.normpath(os.path.join(root, os.path.expanduser(u))), "x"))
    return r if r and os.path.realpath(r) != os.path.realpath(root) else None


def repo_key(con, root, depth=0):
    """Identidade do repo: a URL do remote origin (clones, clones rasos e worktrees compartilham; forks não).
    origin numa pasta local: a identidade do repositório de lá. Sem remote: o diretório .git comum."""
    if root in _keys:
        return _keys[root]
    row = con.execute("SELECT key FROM repos WHERE root=?", (root,)).fetchone()
    if row:
        k = row[0]
    else:
        try:
            url = _git(root, "config", "--get", "remote.origin.url").stdout.strip()
            src = local_origin(root, url) if url and depth < 3 else None
            common = "" if url else _git(root, "rev-parse", "--git-common-dir").stdout.strip()
            k = (repo_key(con, src, depth + 1) if src else "url:" + normalize_url(url) if url else
                 "dir:" + os.path.normpath(os.path.join(root, common or ".")))
        except (OSError, ValueError, Exception):
            k = "dir:" + root
        con.execute("INSERT OR REPLACE INTO repos VALUES(?,?)", (root, k))
    _keys[root] = k
    return k


def ignored(p):
    return bool(IGNORE_RE.search(p)) or (p.startswith(HERE + os.sep) and "/lab/runs/" not in p)


def locate(con, p):
    p = os.path.abspath(os.path.expanduser(p))
    if ignored(p):
        return None
    root = repo_root(p)
    if not root:
        return ("dir:" + os.path.dirname(p), os.path.basename(p), p)
    return (repo_key(con, root), os.path.relpath(p, root), p)


def extract_paths(cmd, cwd):
    """Arquivos de código citados num comando Bash, resolvidos contra o cwd e os `cd` do comando; só os existentes."""
    bases = [cwd]
    for d in CD_RE.findall(cmd):
        d = os.path.expanduser(d.strip("'\""))
        bases.append(d if os.path.isabs(d) else os.path.normpath(os.path.join(cwd, d)))
    out = []
    for m in PATH_RE.findall(cmd):
        p = os.path.expanduser(m)
        for c in ([p] if os.path.isabs(p) else [os.path.normpath(os.path.join(b, p)) for b in reversed(bases)]):
            if os.path.isfile(c):
                if c not in out:
                    out.append(c)
                break
    return out


def paths_of(tool, inp, cwd):
    if tool in ("Read", "Edit", "Write", "MultiEdit") and inp.get("file_path"):
        return [inp["file_path"]]
    if tool == "NotebookEdit" and inp.get("notebook_path"):
        return [inp["notebook_path"]]
    if tool == "Bash":
        return extract_paths(inp.get("command", ""), cwd)
    if tool == "Grep" and inp.get("path") and os.path.isfile(inp["path"]):
        return [inp["path"]]
    return []


# ---------- injeção ----------
IDENT_RE = re.compile(r"`([^`]{2,80})`|\b([A-Za-z_]\w*(?:_\w+|[a-z][A-Z]\w*))\b|\b(\w{3,})\(\)")


def identifiers(text):
    ids = set()
    for bt, word, call in IDENT_RE.findall(text):
        if bt:
            ids |= {t for t in re.split(r"[^\w.\-/]+", bt) if len(t) >= 4}
        elif word and len(word) >= 4:
            ids.add(word)
        elif call:
            ids.add(call)
    return ids


def _read(p, cache):
    if p not in cache:
        try:
            with open(p, errors="ignore") as f:
                cache[p] = f.read(400_000)
        except OSError:
            cache[p] = None
    return cache[p]


def suspect(note_text, symbol, abs_path, peer_abs, root, cache):
    """Sem LLM: a nota cita identificadores e nenhum deles existe mais no arquivo, no par ou no repo."""
    content = _read(abs_path, cache)
    if content is None:
        return True
    ids = identifiers(note_text) | ({symbol} if symbol and len(symbol) >= 3 else set())
    if not ids:
        return False
    hay = content + (_read(peer_abs, cache) or "" if peer_abs else "") + abs_path + (peer_abs or "")
    lasts = []
    for i in ids:
        last = i.rstrip("()").split(".")[-1] if "/" not in i else i
        if last in hay or i in hay or (root and "/" in i and os.path.exists(os.path.join(root, i.lstrip("./")))):
            return False
        lasts.append(last)
    if root:  # a nota pode citar outro arquivo do repo (o teste que quebra, o gerador): procura nomes e conteúdo
        key = (root, tuple(sorted(lasts)))
        if key not in cache:
            try:
                names = _git(root, "ls-files", timeout=2).stdout
                cache[key] = any(l in names for l in lasts) or _git(
                    root, "grep", "-q", "-F", *[a for l in lasts for a in ("-e", l)], timeout=2).returncode == 0
            except Exception:
                cache[key] = True
        return not cache[key]
    return True


FOOTER = ("(Decisões do usuário foram ditas por ele em sessões anteriores neste repositório; o resto são fatos observados "
          "em erros reais. Considere-os ao planejar a edição e antes de validar. Se algum estiver errado ou desatualizado, "
          "diga na resposta.)")
NOTE_COLS = "id,kind,text,path,peer_path,symbol,confidence,confirm_count,session,created_at,ref"


def _line(r, rel):
    other = (r[4] if r[3] == rel else r[3]) if r[4] and r[3] != PROJ else None
    label = "decisão do usuário" if r[1] == "decision" else KIND_PT.get(r[1], r[1])
    if is_area(r[3]):
        label += f" (vale em {r[3]})"
    return (f"- ligação com {other}: {r[2]}" if other and r[1] == "interaction" else
            f"- {label}" + (f" (envolve {other})" if other else "") + f": {r[2]}")


def inject(con, session, tool, inp, cwd, now, agent=""):
    """Cartão do projeto no 1º toque do repo na sessão + cicatrizes do arquivo (+ regra de projeto referenciada)."""
    paths = paths_of(tool, inp, cwd)
    if not paths:
        return None
    sid = f"{session}:{agent}" if agent else session
    sess = con.execute("SELECT last_compact_at, used_chars FROM sessions WHERE id=?", (sid,)).fetchone() or ("", 0)
    used, budget, pbudget, cache, seen, proj, files = sess[1], INJ_CHARS, PROJ_CHARS, {}, set(), [], []
    blob = json.dumps(inp, ensure_ascii=False)

    def fresh(r):
        if r[8] == session and minutes_between(r[9], now) < SELF_COOLDOWN_MIN:
            return False  # o contexto que criou a nota ainda a tem
        return not con.execute("SELECT 1 FROM injections WHERE session=? AND note_id=? AND at>?", (sid, r[0], sess[0])).fetchone()

    def score(r):
        x = KIND_W.get(r[1], .5) * (r[6] or .5) * (1 + .2 * min(r[7] or 0, 3))
        if r[5] and r[5] in blob:
            x *= 1.5
        if r[1] == "test_recipe" and tool not in ("Bash", "Edit", "Write", "MultiEdit"):
            x *= .5
        return x

    for p in paths:
        loc = locate(con, p)
        if not loc:
            continue
        key, rel, ap = loc
        con.execute("INSERT OR REPLACE INTO touched VALUES(?,?,?,?)", (sid, key, rel, now))
        root = repo_root(ap)
        if root:  # regras: do repositório no 1º toque da sessão, da pasta no 1º toque dentro dela (fresh/seen evitam repetir)
            rows = con.execute(f"SELECT {NOTE_COLS} FROM notes WHERE repo=? AND status='active' AND created_at<? AND "
                               f"(path=? OR {AREA_SQL})", (key, now, PROJ, rel)).fetchall()
            for r in sorted((r for r in rows if r[0] not in seen and fresh(r)), key=lambda r: -score(r)):
                if in_agent_docs(r[2], "", root, ap, cache):
                    con.execute("UPDATE notes SET status='documented' WHERE id=?", (r[0],))  # o usuário já documentou
                    continue
                line = _line(r, rel)
                if len(proj) >= PROJ_NOTES or len(line) > pbudget or used + len(line) > SESSION_CHARS:
                    break
                proj.append((r[0], rel, line))
                seen.add(r[0])
                pbudget -= len(line)
                used += len(line)
        rows = con.execute(f"SELECT {NOTE_COLS} FROM notes WHERE repo=? AND status='active' AND kind!='map' AND path!=? AND "
                           "(path=? OR peer_path=?) AND created_at<?", (key, PROJ, rel, rel, now)).fetchall()
        cands = []
        for r in rows:
            if r[0] in seen or not fresh(r):
                continue
            other = r[4] if r[3] == rel else r[3]
            anchor_abs = os.path.join(root, r[3]) if root else ap
            other_abs = os.path.join(root, other) if root and other else None
            if text_echo(r[2], [anchor_abs, other_abs], cache) or in_agent_docs(r[2], "", root, anchor_abs, cache):
                log_event(con, "echo", detail=str(r[0]))
                continue
            cands.append((score(r), r))
        for _, r in sorted(cands, key=lambda x: -x[0]):
            line = _line(r, rel)
            if len(files) >= INJ_NOTES or len(line) > budget or used + len(line) > SESSION_CHARS:
                break
            files.append((r[0], rel, line))
            seen.add(r[0])
            budget -= len(line)
            used += len(line)
            if r[10] and r[10] not in seen:  # a nota cita uma regra de projeto: ela vem junto
                rr = con.execute(f"SELECT {NOTE_COLS} FROM notes WHERE id=? AND status='active'", (r[10],)).fetchone()
                if rr and fresh(rr) and used + len(_line(rr, rel)) <= SESSION_CHARS:
                    proj.append((rr[0], rel, _line(rr, rel)))
                    seen.add(rr[0])
                    used += len(_line(rr, rel))
    if not proj and not files:
        return None
    for nid, rel, line in proj + files:
        con.execute("INSERT INTO injections VALUES(?,?,?,?,?,?)", (sid, nid, now, rel, tool, len(line)))
        con.execute("UPDATE notes SET last_used_at=? WHERE id=?", (now, nid))
    con.execute("INSERT INTO sessions(id, used_chars) VALUES(?,?) ON CONFLICT(id) DO UPDATE SET used_chars=?", (sid, used, used))
    out = []
    if proj:
        out.append("[codescars] regras deste repositório:\n" + "\n".join(l for *_, l in proj))
    if files:
        out.append(f"[codescars] cicatrizes conhecidas de {', '.join(sorted({r for _, r, _ in files}))}:\n" +
                   "\n".join(l for *_, l in files))
    return "\n".join(out) + "\n" + FOOTER


# ---------- transcripts ----------
def _text(c):
    if isinstance(c, str):
        return c
    if isinstance(c, list):
        return "\n".join(x.get("text", "") for x in c if isinstance(x, dict))
    return ""


def _real_prompt(e):
    if e.get("isMeta") or e.get("isCompactSummary"):
        return None
    c = (e.get("message") or {}).get("content")
    if isinstance(c, list):
        if any(isinstance(b, dict) and b.get("type") == "tool_result" for b in c):
            return None
        c = _text(c)
    if not isinstance(c, str) or not c.strip():
        return None
    s = c.strip()
    if s.startswith(("<", "[Request interrupted", "[Image")):
        return None
    return s


def parse_session(path, sidechain=False):
    turns, cur, pending, compacted = [], None, {}, False
    for line in open(path, errors="ignore"):
        try:
            e = json.loads(line)
        except ValueError:
            continue
        if e.get("isSidechain") and not sidechain:
            continue
        if e.get("isCompactSummary"):
            compacted = True
        ts, cwd = e.get("timestamp"), e.get("cwd")
        p = _real_prompt(e) if e.get("type") == "user" else None
        if p is not None:
            cur = {"session": e.get("sessionId") + (":" + os.path.basename(path)[:-6] if sidechain else ""),
                   "sidechain": sidechain, "uuid": e.get("uuid"), "start": ts, "end": ts, "cwd": cwd or "",
                   "prompt": p, "events": [], "final": "", "compacted_before": compacted}
            compacted = False
            turns.append(cur)
            continue
        if cur is None:
            continue
        if ts:
            cur["end"] = ts
        c = (e.get("message") or {}).get("content")
        if e.get("type") == "assistant" and isinstance(c, list):
            for b in c:
                if b.get("type") == "text" and b.get("text", "").strip():
                    cur["final"] = b["text"]
                elif b.get("type") == "tool_use":
                    inp, name = b.get("input") or {}, b.get("name")
                    ev = {"ts": ts, "name": name, "input": inp, "files": paths_of(name, inp, cwd or cur["cwd"]),
                          "err": False, "res": "", "res_len": 0}
                    cur["events"].append(ev)
                    pending[b.get("id")] = ev
                    cur["final"] = ""
        elif e.get("type") == "user" and isinstance(c, list):
            for b in c:
                if isinstance(b, dict) and b.get("type") == "tool_result" and b.get("tool_use_id") in pending:
                    ev = pending.pop(b["tool_use_id"])
                    r = _text(b.get("content"))
                    ev["err"], ev["res_len"] = bool(b.get("is_error")), len(r)
                    ev["res"] = r[:1500] if (ev["err"] or REAL_ERR.search(r[:3000])) else r[:200]
    return turns


# ---------- gates (sem LLM) ----------
def is_edit(ev):
    return ev["name"] in ("Edit", "Write", "MultiEdit", "NotebookEdit")


# falha do próprio harness do agente, não do código do repositório (issue #3): parâmetro/JSON inválido, timeout de ferramenta
HARNESS_ERR = re.compile(r"Invalid tool parameters|invalid (?:tool )?input|tool_use|JSON|timed? ?out|MCP error|-32\d{3}", re.I)


def real_error(ev):
    """Erro que vem do código do repositório. Ferramentas MCP (`mcp__*`) e erros de harness em ferramentas que não são o
    Bash não contam; no Bash tudo conta (um teste que estoura o tempo é erro real do projeto)."""
    if not ev["err"] or TRIVIAL_ERR.search(ev["res"]) or ev["name"].startswith("mcp__"):
        return False
    if ev["name"] != "Bash" and HARNESS_ERR.search(ev["res"]):
        return False
    return bool(REAL_ERR.search(ev["res"]) or ev["name"] == "Bash")


def cmd_key(c):
    c = re.sub(r"^(?:\s*(?:cd\s+\S+|export\s+\S+|source\s+\S+|\.\s+\S+)\s*(?:&&|;)\s*)+", "", c.strip())
    return " ".join(c.split()[:2])


RUNNERS = {"unittest", "pytest", "test", "tsc", "mvn", "mvnw", "gradle", "gradlew", "make", "npm", "yarn", "pnpm", "cargo",
           "jest", "vitest", "deploy", "build", "check", "docker", "compose", "playwright", "go"}


def verifiers(cmd):
    """O que um comando 'verifica': scripts e executores de teste/build citados nele."""
    return {w for w in re.findall(r"[\w./-]+", cmd) if w.endswith((".sh", ".py", ".js", ".ts", ".mjs")) or w in RUNNERS}


def is_search(ev):
    if ev["name"] in ("Grep", "Glob", "Read"):
        return True
    if ev["name"] == "Bash":
        return cmd_key(ev["input"].get("command", "")).split(" ")[0] in SEARCH_CMDS
    return False


def long_search(evs):
    """G4 busca longa: antes da 1ª edição, muitas buscas/leituras espalhadas por vários arquivos."""
    first = next((i for i, ev in enumerate(evs) if is_edit(ev) and not ev["err"]), None)
    if first is None or not MAPS:
        return False
    pre = evs[:first]
    return (sum(1 for ev in pre if is_search(ev)) >= LONG_SEARCH_CALLS
            and len({f for ev in pre for f in ev["files"]}) >= LONG_SEARCH_FILES)


def search_terms(text):
    """Termos de busca: identificadores inteiros e suas partes (snake/camel), sem stopwords."""
    out = set()
    for w in re.findall(r"[A-Za-z_][\w]{2,}", text or ""):
        lw = w.lower()
        if lw not in STOP:
            out.add(lw)
        for part in re.split(r"_|(?<=[a-z])(?=[A-Z])", w):
            if len(part) >= 4 and part.lower() not in STOP:
                out.add(part.lower())
    return out


def gate(t):
    """G1 erro real → conserto → o mesmo verificador volta a passar; G2 correção do usuário; G3 regra do usuário."""
    evs = t["events"]
    if not any(ev["files"] for ev in evs):
        return None
    for i, ev in enumerate(evs):
        if not real_error(ev):
            continue
        rest = evs[i + 1:]
        for j, e2 in enumerate(rest):
            if is_edit(e2) and not e2["err"] and any(not e3["err"] for e3 in rest[j + 1:]):
                return "G1"
        if ev["name"] == "Bash":
            c = ev["input"].get("command", "")
            k, v = cmd_key(c), verifiers(c)
            for e2 in rest:
                c2 = e2["input"].get("command", "") if e2["name"] == "Bash" and not e2["err"] else None
                if c2 is not None and (cmd_key(c2) == k or v & verifiers(c2)):
                    return "G1"
    if t.get("sidechain"):  # o pedido é de outro agente: correção/regra "do usuário" não se aplicam
        return "G4" if long_search(evs) else None
    if CORRECTION.search(t["prompt"][:2000]):
        return "G2"
    if RULE.search(t["prompt"][:2000]):
        return "G3"
    if long_search(evs):
        return "G4"
    return None


# ---------- render do trecho (com origem de cada pedaço) ----------
def source_read(ev):
    """Saída de leitura de arquivo de código: é o conteúdo do arquivo, não um erro (mesmo que contenha 'error')."""
    if ev["name"] != "Bash" or ev["err"] or not ev["files"]:
        return False
    k = cmd_key(ev["input"].get("command", ""))
    return k in READ_CMDS or k.split(" ")[0] in READ_CMDS


def render_turn(t, rel, budget=20000):
    """Retorna (texto, segmentos[(origem, texto)]). A origem decide a confiança da evidência."""
    r = lambda s: re.sub("|".join(re.escape(a) for a in sorted(rel, key=len, reverse=True)), lambda m: rel[m.group(0)], s) if rel else s
    segs = [("tool", "PEDIDO DE OUTRO AGENTE (subagente):\n" + t["prompt"][:1500]) if t.get("sidechain") else
            ("user", "PEDIDO DO USUÁRIO:\n" + t["prompt"][:1500])]
    evsegs = []
    for i, ev in enumerate(t["events"]):
        inp, n, s = ev["input"], ev["name"], []
        if n == "Bash":
            s.append(("tool", f"[{i}] Bash: {inp.get('command', '')[:300]}"))
        elif n in ("Edit", "MultiEdit"):
            s.append(("tool", f"[{i}] {n} {inp.get('file_path')}:"))
            for x in (inp.get("edits") or [inp])[:3]:
                s.append(("diff", f"  - {x.get('old_string', '')[:300]}\n  + {x.get('new_string', '')[:300]}"))
        elif n == "Write":
            s.append(("diff", f"[{i}] Write {inp.get('file_path')}: {inp.get('content', '')[:300]}"))
        elif n == "Read":
            s.append(("tool", f"[{i}] Read {inp.get('file_path')} {inp.get('offset', '')}"))
        else:
            s.append(("tool", f"[{i}] {n}: {json.dumps(inp, ensure_ascii=False)[:200]}"))
        res = ev["res"].strip()
        if ev["err"] or (REAL_ERR.search(res) and not source_read(ev)):
            s.append(("error", f"    -> {'ERRO' if ev['err'] else 'saída'}: {res[:1500]}"))
        else:
            s.append(("tool", f"    -> ok: {res[:200]}"))
        evsegs.append((i, s))
    keep = {i for i, _ in evsegs}
    size = lambda ks: sum(len(x[1]) for i, s in evsegs if i in ks for x in s)
    if size(keep) > budget:
        imp = {i for i, ev in enumerate(t["events"]) if ev["err"] or is_edit(ev) or REAL_ERR.search(ev["res"])}
        keep = {j for i in imp for j in (i - 1, i, i + 1) if 0 <= j < len(t["events"])}
        while size(keep) > budget and keep:
            keep.discard(max(keep, key=lambda i: size({i})))
    segs.append(("tool", "EVENTOS:"))
    skipped = 0
    for i, s in evsegs:
        if i not in keep:
            skipped += 1
            continue
        if skipped:
            segs.append(("tool", f"[... {skipped} eventos omitidos]"))
            skipped = 0
        segs += s
    segs.append(("assistant", "RESPOSTA FINAL DO ASSISTENTE:\n" + t["final"][:1500]))
    segs = [(o, r(x)) for o, x in segs]
    return "\n".join(x for _, x in segs), segs


def evidence_origin(ev, segs):
    ne = norm(re.sub(r"^\s*\d+[\t→]\s*", "", ev or ""))
    if len(ne) < 15:
        return None
    found = {o for o, x in segs if ne in norm(x)}
    for o in ("user", "error", "diff", "tool", "assistant"):
        if o in found:
            return o
    return None


def comment_echo(ev, abs_path, cache):
    """A evidência é uma linha de comentário que já está no arquivo: a nota só repetiria o que o agente vai ler."""
    content = _read(abs_path, cache)
    if not content:
        return False
    ne = norm(re.sub(r"^\s*\d+[\t→]\s*", "", ev or ""))[:40]
    if len(ne) < 15:
        return False
    return any(l.strip().startswith(COMMENT) and ne in norm(l) for l in content.splitlines())


# palavras que toda nota usa e que não dizem nada sobre ESTE código: fora da conta do eco
ECHO_STOP = set("""para pelo pela pelos pelas como quando onde qual quais porque pois mais menos todo toda todos todas este esta isso
essa esse aquele antes depois sempre nunca ainda também tambem apenas mesmo mesma outro outra outros entre sobre desde até ate cada
muito pouco deve devem pode podem fica ficam faz fazer feito sendo sido está estão estao será sera seria tem têm tinha usar usa usado
use rode rodar roda falha falhar falhou quebra quebrar quebrou erro erros dá dar deu certo errado conserto gatilho consequência
consequencia when then with from that this into have will must should never always before after the and for are not you your its
also only arquivo arquivos função funcao método metodo classe código codigo teste testes linha linhas valor valores campo campos
chamada""".split())


def doc_words(abs_path, cache):
    """O que o arquivo já diz em prosa: comentários (de linha, de bloco, no fim da linha), docstrings e mensagens."""
    key = ("doc", abs_path)
    if key not in cache:
        c = _read(abs_path, cache) or ""
        parts = []
        for l in c.splitlines():
            if l.strip().startswith(COMMENT):
                parts.append(l)
            m = re.search(r"(?:\s#\s|//\s|\s--\s)(.*)$", l)
            if m:
                parts.append(m.group(1))
        parts += [a or b for a, b in re.findall(r'"""(.*?)"""|\'\'\'(.*?)\'\'\'', c, re.S)]
        parts += re.findall(r"/\*\*?(.*?)\*/", c, re.S)
        parts += [x for t in re.findall(r'"([^"\n]{15,})"|\'([^\'\n]{15,})\'', c) for x in t if x]  # mensagens de erro/lint
        cache[key] = set(re.findall(r"\w{4,}", " ".join(parts).lower()))
    return cache[key]


def text_echo(text, paths, cache):
    """A nota parafraseia o que o comentário, a docstring ou a mensagem do próprio código já dizem (comum: a sessão
    consertou e comentou). Em 55 notas reais revisadas, nenhum limiar separa bem redundante de útil; 0,65 esconde só
    redundantes (2) — preferimos deixar passar uma redundante a esconder uma útil."""
    w = {x for x in re.findall(r"\w{4,}", text.lower()) if x not in ECHO_STOP and not x.isdigit()}
    if len(w) < 3:
        return False
    doc = set().union(*[doc_words(p, cache) for p in paths if p])
    return len(w & doc) / len(w) >= 0.65


def agent_docs(root, abs_path, cache):
    """Texto normalizado dos AGENTS.md/CLAUDE.md da raiz e das pastas entre a raiz e o arquivo."""
    key = ("agentdocs", root, os.path.dirname(abs_path or ""))
    if key not in cache:
        dirs, d = [root], os.path.dirname(abs_path or root)
        while d.startswith(root + os.sep):
            dirs.append(d)
            d = os.path.dirname(d)
        cache[key] = norm("\n".join(_read(os.path.join(x, n), cache) or "" for x in dirs for n in AGENT_DOCS))
    return cache[key]


def in_agent_docs(text, ev, root, abs_path, cache):
    """Trecho entre crases da nota (≥12) ou a evidência (≥20) já está literal num AGENTS.md/CLAUDE.md."""
    if not root:
        return False
    docs = agent_docs(root, abs_path, cache)
    if not docs:
        return False
    if any(norm(c) in docs for c in re.findall(r"`([^`]{12,})`", text)):
        return True
    ne = norm(re.sub(r"^\s*\d+[\t→]\s*", "", ev or ""))
    return len(ne) >= 20 and ne in docs


def doc_snippets(text, symbol, anchor_abs, peer_abs, root, cache):
    """O que o próximo agente vai ler: linhas do arquivo, do par e dos docs que citam os identificadores da nota."""
    ids = {i.rstrip("()").split(".")[-1] if "/" not in i else os.path.basename(i) for i in identifiers(text)}
    ids |= {symbol} if symbol else set()
    ids = {i for i in ids if len(i) >= 3}
    srcs = [("ARQUIVO", anchor_abs, 3000, 2), ("PAR", peer_abs, 3000, 2)]
    if root:
        for n in AGENT_DOCS + ("README.md",):
            srcs.append((n, os.path.join(root, n), 2000, 1))
        if anchor_abs and os.path.dirname(anchor_abs) != root:
            srcs.append(("README da pasta", os.path.join(os.path.dirname(anchor_abs), "README.md"), 2000, 1))
    out = []
    for label, p, limit, ctx in srcs:
        c = _read(p, cache) if p else None
        if not c:
            continue
        lines = c.splitlines()
        hit = {j for i, l in enumerate(lines) if any(x in l for x in ids)
               for j in range(max(0, i - ctx), min(len(lines), i + ctx + 1))}
        if not hit and label == "ARQUIVO":
            hit = set(range(min(40, len(lines))))
        snip = "\n".join(lines[i] for i in sorted(hit))[:limit]
        if snip:
            out.append(f"--- {label}: {os.path.relpath(p, root) if root else os.path.basename(p)}\n{snip}")
    return "\n".join(out)


def verify_note(con, op, text, ev, origin, loc, peer_abs, root, meta, cache):
    """2ª passada: o que a nota diz já está escrito onde o agente vai ler? Rejeitar exige citação literal dos trechos."""
    if not VERIFY:
        return None
    snips = doc_snippets(text, op.get("symbol") or "", loc[2], peer_abs, root, cache)
    user = (f"NOTA ({op.get('kind') or 'tip'}, prova de origem {origin}):\n{text}\n\nPROVA:\n{ev}\n\n"
            f"=== TRECHOS ATUAIS ===\n{snips or '(nenhum trecho relevante)'}")
    cur = con.execute("INSERT OR IGNORE INTO runs(kind,session,turn_uuid,gate,at) VALUES('verify',?,?,?,?)",
                      (meta["session"], f"{meta.get('uuid')}:{abs(hash(text)) % 10**8}", "verify", meta["at"]))
    con.commit()  # não segura o lock de escrita durante a chamada ao modelo: os hooks das outras sessões esperam só 2 s
    d = claude_json(open(VERIFY_PROMPT).read(), user, VSCHEMA, MODEL)
    if cur.rowcount:
        record_run(con, cur.lastrowid, d, MODEL)
    if d.get("is_error"):
        log_event(con, "verify_fail")
        return None  # infraestrutura nunca faz perder nota
    v = d.get("structured_output") or {}
    if cur.rowcount:
        con.execute("UPDATE runs SET raw=? WHERE id=?", (json.dumps(v, ensure_ascii=False), cur.lastrowid))
    q = norm(v.get("quote") or "")
    if v.get("verdict") == "already_written" and len(q) >= 20 and q in norm(snips):
        return "ja_escrito"
    if v.get("verdict") == "not_shown" and origin == "tool":
        return "sem_consequencia"
    return None


# ---------- curador ----------
def claude_json(system, user, schema, model):
    import subprocess
    env = dict(os.environ, CODESCARS_INTERNAL="1")
    cwd = os.path.join(DATA, "curator-cwd")
    os.makedirs(cwd, exist_ok=True)
    cmd = ["claude", "-p", "--model", model, "--tools", "", "--no-session-persistence", "--setting-sources", "",
           "--strict-mcp-config", "--output-format", "json", "--json-schema", json.dumps(schema), "--system-prompt", system]
    t0 = time.time()
    try:
        p = subprocess.run(cmd, input=user, capture_output=True, text=True, timeout=240, cwd=cwd, env=env)
        d = json.loads(p.stdout or "{}")
    except (subprocess.TimeoutExpired, ValueError, OSError) as ex:
        d = {"is_error": True, "result": str(ex)[:300]}
    d["_dur"] = int((time.time() - t0) * 1000)
    d["_chars"] = len(system) + len(user)
    return d


def record_run(con, run_id, d, model):
    u = d.get("usage") or {}
    con.execute("UPDATE runs SET model=?, input_chars=?, tokens_in=?, cache_read=?, cache_write=?, tokens_out=?, "
                "cost_usd=?, duration_ms=?, ok=? WHERE id=?",
                (model, d["_chars"], u.get("input_tokens"), u.get("cache_read_input_tokens"),
                 u.get("cache_creation_input_tokens"), u.get("output_tokens"), d.get("total_cost_usd"), d["_dur"],
                 int(not d.get("is_error")), run_id))


def similar_note(con, repo, path, text, any_status=False):
    w = set(re.findall(r"\w{3,}", text.lower()))
    for nid, t in con.execute("SELECT id,text FROM notes WHERE repo=? AND path IN (?, ?)" + ("" if any_status else " AND status='active'"),
                              (repo, path, PROJ)):
        w2 = set(re.findall(r"\w{3,}", t.lower()))
        if w and w2 and len(w & w2) / len(w | w2) >= 0.5:
            return nid
    return None


LABELS = re.compile(r"\b(?:GATILHO|CONSEQU[ÊE]NCIA|CONSERTO)\s*:\s*", re.I)  # o modelo copia os rótulos do prompt


def content_words(s):
    return {x for x in re.findall(r"\w{4,}", (s or "").lower()) if x not in ECHO_STOP and not x.isdigit()}


def user_backed(op, segs):
    """O curador citou a frase do usuário que ensinou a lição (correção, regra de negócio, texto que ele colou) e ela
    fala do mesmo assunto da nota: 2+ palavras em comum impedem promover a nota com uma frase qualquer do pedido."""
    q = op.get("user_quote") or ""
    return evidence_origin(q, segs) == "user" and len(content_words(q) & content_words(op.get("text"))) >= 2


def cites_anchor(text, path, symbol):
    t = text.lower()
    stem = os.path.splitext(os.path.basename(path))[0].lower()
    sym = (symbol or "").split(".")[-1].rstrip("()").lower()
    return (len(stem) >= 4 and stem in t) or (len(sym) >= 4 and sym in t)


def apply_ops(con, ops, segs, filemap, meta):
    """Guardrails no código: evidência literal e de origem forte, âncora válida, sem eco, sem dado pessoal, limites."""
    acc, rej, added, cache = [], [], [], {}
    ids_ok = {n for n in meta.get("existing_ids", [])}
    for op in ops[:6]:
        k, ev = op.get("op"), op.get("evidence") or ""
        origin = evidence_origin(ev, segs)
        if k == "add" and origin != "user" and user_backed(op, segs):
            ev, origin = op["user_quote"], "user"  # a lição veio do usuário; a outra citação só mostrava onde ela caiu
        why = None
        if k in ("add", "merge", "invalidate") and not origin:
            why = "evidencia_nao_literal"
        if k == "add":
            text = re.sub(r"\s+", " ", LABELS.sub("", op.get("text") or "")).strip()
            loc = resolve_anchor(op.get("path"), filemap)
            root = repo_root(loc[2]) if loc else None
            peer_loc = resolve_anchor(op.get("peer_path"), filemap)
            project = origin == "user" and root is not None and (
                op.get("scope") == "project"
                # regra do usuário que não cita o próprio arquivo vale para o repositório, não depende do escopo que o
                # curador escolheu (no lab v9, "ao alterar qualquer módulo em app/…" ficou presa a um arquivo e nunca chegou)
                # "o campo X em nota_builder" cita o arquivo sem extensão: é regra de negócio daquele código, não do repo
                or (op.get("kind") == "decision" and loc and not cites_anchor(text, loc[1], op.get("symbol"))))
            area = (op.get("area") or "").strip().strip("/") + "/"
            area = area if (origin == "user" and root and op.get("scope") == "area" and area != "/" and
                            loc[1].startswith(area) and os.path.isdir(os.path.join(root, area))) else None
            project = project and not area  # a regra vale numa parte do repo (um estudo, um módulo): só ali
            wide = project or area
            if why:
                pass
            elif origin == "assistant":
                why = "prova_so_do_assistente"
            elif origin == "tool" and (op.get("kind") or "tip") not in ("interaction", "test_recipe", "map") and not (
                    VERIFY and meta.get("gate") in ("G1", "G2") and op.get("kind") in ("pitfall", "tip")):
                # saída comum de ferramenta não prova armadilha nem decisão; num turno em que algo deu errado, prova a
                # descoberta (NCLOB que sai como `oracle.sql.NCLOB@…`), e o verificador barra o que for só hipótese
                why = "prova_fraca_para_o_tipo"
            elif (op.get("kind") == "decision" or DECISION_CLAIM.search(text)) and origin != "user":
                why = "decisao_sem_usuario"
            elif not loc:
                why = "ancora_invalida"
            elif not root:
                why = "fora_do_git"  # a chave seria a própria pasta (build datado, cópia): a nota nunca voltaria
            elif not text or len(text) > 240:
                why = "texto_tamanho"
            elif PRIVATE(text) or PII_RE.search(ev):
                why = "dado_pessoal"
            elif origin != "user" and DANGER_RE.search(text):
                why = "comando_perigoso"  # baixar e executar, apagar, escalar, credenciais; o usuário pode ditar o que quiser
            elif origin != "user" and CAUTION_RE.search(text):
                why = "cautela_inventada"  # ordem de parar que o usuário não deu paralisa o agente
            elif op.get("kind") == "map" and not MAPS:
                why = "mapas_desligados"
            elif op.get("kind") == "map" and (project or not map_target_ok(op, loc, cache)):
                why = "mapa_sem_alvo"  # o lugar citado precisa existir: arquivo e, se dado, o símbolo
            elif op.get("kind") == "map" and len(clean_keys(op, loc)) < 2:
                why = "mapa_sem_palavras"
            elif op.get("kind") != "map" and not wide and (comment_echo(ev, loc[2], cache) or text_echo(text, [loc[2], (peer_loc or (0, 0, None))[2]], cache)):
                why = "eco_do_arquivo"
            elif in_agent_docs(text, ev, root, loc[2], cache):
                why = "ja_no_agents_md"
            elif added and (len(added) >= 2 or added[0][0] == loc[1] or origin not in STRONG or added[0][1] not in STRONG):
                why = "limite_adds"
            if why:
                rej.append((op, why))
                continue
            path = PROJ if project else area or loc[1]
            dup = similar_note(con, loc[0], path, text)
            if dup:
                con.execute("UPDATE notes SET confirm_count=confirm_count+1 WHERE id=?", (dup,))
                acc.append({"op": "confirm", "target_id": dup, "auto_dedupe": True})
                continue
            peer_rel = peer_loc[1] if not wide and peer_loc and peer_loc[0] == loc[0] and peer_loc[1] != loc[1] else None
            vwhy = None if op.get("kind") == "map" else verify_note(con, op, text, ev, origin, loc, peer_loc[2] if peer_loc else None,
                                                                     root, meta, cache)
            if vwhy:
                rej.append((op, vwhy))
                continue
            ref = op.get("ref") if not wide and op.get("ref") in meta.get("project_ids", ()) else None
            cur = con.execute("INSERT INTO notes(repo,path,peer_path,symbol,kind,text,evidence,origin,confidence,created_at,"
                              "session,gate,run_id,ref,keys) VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                              (loc[0], path, peer_rel, "" if wide else (op.get("symbol") or "")[:80], op.get("kind") or "tip",
                               text, ev[:600], origin, ORIGIN_CONF[origin], meta["at"], meta["session"],
                               meta["gate"], meta["run_id"], ref,
                               " ".join(sorted(clean_keys(op, loc))) if op.get("kind") == "map" else None))
            added.append((path, origin))
            acc.append({"op": "add", "id": cur.lastrowid, "path": path, "kind": op.get("kind"), "text": text, "origin": origin})
            meta.setdefault("touched_locs", set()).add((loc[0], path))
        else:
            tid = op.get("target_id")
            if why or tid not in ids_ok:
                rej.append((op, why or "alvo_fora_do_contexto"))
                continue
            if k == "confirm":
                con.execute("UPDATE notes SET confirm_count=confirm_count+1 WHERE id=?", (tid,))
            elif k == "invalidate":
                con.execute("UPDATE notes SET status='invalid', history=coalesce(history,'')||? WHERE id=?",
                            (f"\n[invalidada {meta['at']}] {ev[:200]}", tid))
            elif k == "merge":
                text = re.sub(r"\s+", " ", op.get("text") or "").strip()
                if not text or len(text) > 240 or PRIVATE(text) or DANGER_RE.search(text):
                    rej.append((op, "texto_tamanho_ou_pessoal"))
                    continue
                old = con.execute("SELECT text FROM notes WHERE id=?", (tid,)).fetchone()[0]
                con.execute("UPDATE notes SET text=?, confirm_count=confirm_count+1, history=coalesce(history,'')||? WHERE id=?",
                            (text, f"\n[{meta['at']}] {old}", tid))
            acc.append(op)
    return acc, rej


def map_target_ok(op, loc, cache):
    c = _read(loc[2], cache)
    sym = (op.get("symbol") or "").strip()
    return bool(c) and (not sym or sym.split(".")[-1].rstrip("()") in c)


def clean_keys(op, loc):
    """Palavras-chave do mapa: palavras do curador + símbolo e nome do arquivo INTEIROS (sem quebrar camel/snake:
    `ClientConfigLoader` virava client/config/loader e casava com qualquer busca); sem termos genéricos."""
    ks = {w.lower() for k in op.get("keys") or [] for w in re.findall(r"[A-Za-z_]\w{2,}", k)}
    ks |= {x.lower() for x in ((op.get("symbol") or "").split(".")[-1].rstrip("()"),
                               os.path.splitext(os.path.basename(loc[1]))[0]) if x}
    return {k for k in ks if 3 <= len(k) <= 40 and k not in STOP and k not in GENERIC}


def resolve_anchor(p, filemap):
    if not p:
        return None
    p = p.strip()
    if p in filemap:
        return filemap[p]
    m = {v for k, v in filemap.items() if k.endswith("/" + p.lstrip("./"))}
    return m.pop() if len(m) == 1 else None


def curator_prompt():
    p = open(PROMPT).read()
    return p if MAPS else re.sub(r"\n\(f\) map —[^\n]*", "", p)  # mapas desligados: nem oferece o tipo


def curator_schema():
    if MAPS:
        return SCHEMA
    s = json.loads(json.dumps(SCHEMA))
    s["properties"]["ops"]["items"]["properties"]["kind"]["enum"].remove("map")
    return s


def curate_turn(con, t):
    filemap = {}
    for ev in t["events"]:
        for f in ev["files"]:
            loc = locate(con, f)
            if loc:
                filemap[loc[1]] = loc
                filemap[loc[2]] = loc
    if not any(repo_root(l[2]) for l in filemap.values()):
        return None  # fora do git nada vira nota (fora_do_git): nem chama o modelo
    rel = {loc[2]: loc[1] for loc in filemap.values()}
    delta, segs = render_turn(t, rel)
    locs = {(l[0], l[1]) for l in filemap.values()}
    existing = []
    for key, path in locs:
        existing += con.execute("SELECT id,kind,path,text FROM notes WHERE repo=? AND status='active' AND "
                                f"(path=? OR peer_path=? OR {AREA_SQL})", (key, path, path, path)).fetchall()
    for key in {l[0] for l in filemap.values() if repo_root(l[2])}:
        existing += con.execute("SELECT id,kind,path,text FROM notes WHERE repo=? AND status='active' AND path=?",
                                (key, PROJ)).fetchall()
    existing = list({r[0]: r for r in existing}.values())[:24]
    cur = con.execute("INSERT OR IGNORE INTO runs(kind,session,turn_uuid,gate,at) VALUES('curate',?,?,?,?)",
                      (t["session"], t["uuid"], t["gate"], t["end"]))
    if not cur.rowcount:
        return None  # já curado (idempotência entre processos)
    run_id = cur.lastrowid
    con.commit()
    ex = "\n".join(f"#{r[0]} [{'projeto/' if r[2] == PROJ else ''}{r[1]}] {'(vale para o repositório)' if r[2] == PROJ else r[2]}: {r[3]}"
                   for r in existing) or "(nenhuma)"
    files = sorted({l[1] for l in filemap.values()})
    motivo = {"G1": "erro real seguido de conserto", "G2": "correção do usuário", "G3": "regra dita pelo usuário",
              "G4": "busca longa: o agente fez muitas buscas e leituras antes de achar onde editar"}.get(t["gate"], "")
    if t["gate"] != "G4" and long_search(t["events"]):
        motivo += "; também busca longa: o agente fez muitas buscas e leituras antes de achar onde editar"
    user = (f"MOTIVO DA CURADORIA: {motivo}\n\nCICATRIZES EXISTENTES NOS ARQUIVOS TOCADOS:\n{ex}\n\n"
            "ARQUIVOS VÁLIDOS PARA ÂNCORA:\n" + "\n".join(files[:40]) +
            f"\n\n=== TRECHO ===\n{delta}\n=== FIM DO TRECHO ===")
    d = claude_json(curator_prompt(), user, curator_schema(), MODEL)
    if d.get("is_error"):  # offline, limite de uso, claude ausente: libera o turno para a próxima tentativa
        con.execute("DELETE FROM runs WHERE id=?", (run_id,))
        con.commit()
        return "retry"
    record_run(con, run_id, d, MODEL)
    ops = ((d.get("structured_output") or {}).get("ops") or []) if not d.get("is_error") else []
    meta = {"at": t["end"], "session": t["session"], "uuid": t["uuid"], "gate": t["gate"], "run_id": run_id,
            "existing_ids": [r[0] for r in existing], "project_ids": [r[0] for r in existing if r[2] == PROJ]}
    acc, rej = apply_ops(con, ops, segs, filemap, meta)
    con.execute("UPDATE runs SET raw=?, accepted=?, rejected=? WHERE id=?",
                (json.dumps(ops, ensure_ascii=False), json.dumps(acc, ensure_ascii=False),
                 json.dumps([[o, w] for o, w in rej], ensure_ascii=False), run_id))
    con.commit()
    for key, path in meta.get("touched_locs", ()):
        consolidate(con, key, path, t["end"])
    return acc, rej, d


def consolidate(con, key, path, at):
    """Teto por arquivo: acima de FILE_CAP notas ativas, um modelo mais forte funde em até FILE_CAP-1. Nada se perde: fica em history."""
    rows = con.execute("SELECT n.id,n.kind,n.text,n.confirm_count,(SELECT COUNT(*) FROM injections i WHERE i.note_id=n.id) "
                       "FROM notes n WHERE repo=? AND path=? AND status='active'", (key, path)).fetchall()
    cap, keep = (PROJ_CAP, PROJ_CAP - 2) if path == PROJ or is_area(path) else (FILE_CAP, FILE_CAP - 1)
    if len(rows) <= cap:
        return
    cur = con.execute("INSERT OR IGNORE INTO runs(kind,session,turn_uuid,gate,at) VALUES('consolidate',?,?,?,?)",
                      (key, path + "@" + at, "consolidate", at))
    if not cur.rowcount:
        return
    run_id = cur.lastrowid
    con.commit()
    escopo = ("as regras de UM repositório inteiro" if path == PROJ else f"as regras da pasta {path}" if is_area(path)
              else "as cicatrizes de UM arquivo de código")
    user = (f"ESCOPO: {'repositório (vale para qualquer arquivo)' if path == PROJ else path}\nNOTAS:\n" +
            "\n".join(f"#{r[0]} [{r[1]}] (confirmações {r[3]}, usos {r[4]}): {r[2]}" for r in rows))
    d = claude_json(open(CONSOLIDATE_PROMPT).read().replace("{escopo}", escopo).replace("{max}", str(keep)),
                    user, CSCHEMA, CONSOLIDATE_MODEL)
    record_run(con, run_id, d, CONSOLIDATE_MODEL)
    notes = ((d.get("structured_output") or {}).get("notes") or []) if not d.get("is_error") else []
    valid = {r[0]: r for r in rows}
    out = [n for n in notes if n.get("from_ids") and set(n["from_ids"]) <= set(valid) and 0 < len(n.get("text", "")) <= 240
           and not PRIVATE(n["text"]) and not DANGER_RE.search(n["text"])][:keep]
    if not out:
        con.execute("UPDATE runs SET raw=?, rejected='[\"saida_invalida\"]' WHERE id=?", (json.dumps(notes, ensure_ascii=False), run_id))
        con.commit()
        return
    src = con.execute("SELECT id,peer_path,symbol,evidence,origin,confidence,confirm_count,session FROM notes WHERE repo=? AND path=? "
                      "AND status='active'", (key, path)).fetchall()
    srcd = {r[0]: r for r in src}
    for n in out:
        base = max((srcd[i] for i in n["from_ids"]), key=lambda r: (r[5] or 0, r[6] or 0))
        c = con.execute("INSERT INTO notes(repo,path,peer_path,symbol,kind,text,evidence,origin,confidence,created_at,session,gate,"
                        "confirm_count,history,run_id) VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                        (key, path, base[1], base[2], n["kind"], n["text"], base[3], base[4], base[5], at, base[7], "consolidate",
                         sum(srcd[i][6] or 0 for i in n["from_ids"]),
                         "\n".join(f"[#{i}] {valid[i][2]}" for i in n["from_ids"]), run_id))
        for i in n["from_ids"]:
            con.execute("UPDATE notes SET status='merged', merged_into=? WHERE id=?", (c.lastrowid, i))
    kept = {i for n in out for i in n["from_ids"]}
    for i in set(valid) - kept:
        con.execute("UPDATE notes SET status='dropped' WHERE id=?", (i,))
    con.execute("UPDATE runs SET raw=?, accepted=? WHERE id=?", (json.dumps(notes, ensure_ascii=False), json.dumps(out, ensure_ascii=False), run_id))
    con.commit()


def renames(root, cache):
    """old→new das renomeações e mudanças de pasta do repo: commitadas (git -M) e as ainda no índice."""
    if root not in cache:
        m = {}
        try:  # ponytail: últimos 2000 commits da branch atual; renomeação mais antiga que isso vira órfã
            r = _git(root, "log", "-M", "--diff-filter=R", "--name-status", "--format=", "--reverse", "-n", "2000", timeout=8)
            for line in r.stdout.splitlines():
                f = line.split("\t")
                if len(f) == 3 and f[0].startswith("R"):
                    m[f[1]] = f[2]
            for line in _git(root, "status", "--porcelain").stdout.splitlines():
                if line[:1] == "R" and " -> " in line:
                    o, n = line[3:].split(" -> ", 1)
                    m[o] = n
        except Exception:
            pass
        cache[root] = m
    return cache[root]


def follow(root, path, cache):
    """Caminho atual de `path` seguindo a cadeia de renomeações; None se não achou um que exista."""
    m, seen = renames(root, cache), {path}
    while path in m and m[path] not in seen:
        path = m[path]
        seen.add(path)
    return path if len(seen) > 1 and os.path.exists(os.path.join(root, path)) else None


def archive_stale(con, now, only_key=None):
    """Manutenção em segundo plano (fora do hook síncrono): nota sem injeção há ARCHIVE_DAYS → archived; arquivo
    âncora renomeado/movido no git → a nota acompanha; sumiu de vez → orphan (e volta se o arquivo reaparecer,
    ex.: troca de branch); identificador citado não existe mais no arquivo, no par nem no repo → suspect (volta a
    active quando reaparece). Poda o log de eventos."""
    roots, cache, w = {}, {}, []  # w: escritas adiadas; git e leitura de arquivo rodam sem lock
    for root, key in con.execute("SELECT root, key FROM repos"):
        if os.path.isdir(root) and (only_key is None or key == only_key):
            roots.setdefault(key, []).append(root)
    gone = lambda key, p: p and p != PROJ and roots.get(key) and not any(os.path.exists(os.path.join(r, p)) for r in roots[key])
    moved = lambda key, p: next((n for r in roots[key] if os.path.isdir(os.path.join(r, ".git")) or os.path.isfile(os.path.join(r, ".git"))
                                 for n in [follow(r, p, cache)] if n), None)
    for nid, created, used, key, path, peer, status, text, symbol in con.execute(
            "SELECT id,created_at,last_used_at,repo,path,peer_path,status,text,symbol FROM notes "
            "WHERE status IN ('active','orphan','suspect')").fetchall():
        if only_key is not None and key != only_key:
            continue
        if status != "orphan" and minutes_between(used or created, now) > ARCHIVE_DAYS * 1440:
            w.append(("UPDATE notes SET status='archived' WHERE id=?", (nid,)))
            continue
        if gone(key, peer) and (np := moved(key, peer)):
            w.append(("UPDATE notes SET peer_path=? WHERE id=?", (np, nid)))
            peer = np
        if not gone(key, path):
            r0 = next((r for r in roots.get(key, []) if os.path.exists(os.path.join(r, path))), None)
            if r0 and path != PROJ and not is_area(path):
                sus = suspect(text, symbol, os.path.join(r0, path), os.path.join(r0, peer) if peer else None, r0, cache)
                new = "suspect" if sus else "active"
                if new != status:
                    w.append(("UPDATE notes SET status=? WHERE id=?", (new, nid)))
                    if sus:
                        w.append(("INSERT INTO events VALUES(?,?,?,?)", (now, "suspect", 0, str(nid))))
            elif status == "orphan":
                w.append(("UPDATE notes SET status='active' WHERE id=?", (nid,)))
            continue
        new = None if is_area(path) else moved(key, path)
        if new:
            w.append(("UPDATE notes SET path=?, status='active', history=coalesce(history,'')||? WHERE id=?",
                        (new, f"\n[{now}] movida de {path} (renomeação no git)", nid)))
        elif status == "active":
            w.append(("UPDATE notes SET status='orphan' WHERE id=?", (nid,)))
    for q in w:
        con.execute(*q)
    cut = datetime.fromtimestamp(time.time() - 30 * 86400, timezone.utc).isoformat()
    con.execute("DELETE FROM events WHERE at < ?", (cut,))
    con.execute("DELETE FROM touched WHERE at < ?", (cut,))


def search_query(tool, inp):
    """O que o agente está procurando, se esta chamada é uma busca."""
    if tool == "Grep":
        return inp.get("pattern", "") + " " + inp.get("glob", "")
    if tool == "Glob":
        return inp.get("pattern", "")
    cmd = inp.get("command", "") if tool == "Bash" else ""
    if not cmd or not SEARCH_RE.search(" " + cmd):
        return ""
    cmd = cmd.split("<<")[0]  # corpo de heredoc é código, não busca
    if re.search(r"\bssh\b|\b(?:docker|kubectl)\s+exec\b|\b(?:psql|mysql|sqlite3)\b", cmd):
        return ""  # grep em log/servidor/banco não é exploração do código
    import shlex
    out = []
    for line in cmd.splitlines():
        lx = shlex.shlex(line, posix=True, punctuation_chars=True)
        lx.whitespace_split = True
        try:
            toks = list(lx)
        except ValueError:
            toks = line.split()
        seg = []
        for tok in toks + [";"]:
            if tok and set(tok) <= set("|&;()<>"):
                out += _search_pattern(seg)
                seg = []
            else:
                seg.append(tok)
    return " ".join(out)


def _search_pattern(w):
    """Só o padrão de grep/rg/ag/ack/fd e os -name/-path do find."""
    if w[:2] == ["git", "grep"]:
        w = w[1:]
    if not w:
        return []
    name = os.path.basename(w[0])
    if name == "find":
        return [b for a, b in zip(w, w[1:]) if a in ("-name", "-iname", "-path", "-ipath")]
    if name not in ("grep", "egrep", "fgrep", "rg", "ag", "ack", "fd"):
        return []
    args = iter(w[1:])
    for x in args:
        if x in ("-e", "--regexp"):
            return [next(args, "")]
        if x in ("-A", "-B", "-C", "-m", "--max-count", "-t", "--type", "-g", "--glob", "-f"):
            next(args, None)
        elif not x.startswith("-"):
            return [x]
    return []


def inject_map(con, session, query, where, now, agent=""):
    """Mapas do repo que casam FORTE com a busca (ou o pedido): o símbolo/arquivo/identificador exato citado,
    ou ≥2 palavras raras (que aparecem em no máximo 2 mapas do repo). Pula alvo que a sessão já abriu e alvo
    cujo símbolo não existe nesta cópia (outra branch)."""
    if not MAPS:
        return None
    terms = search_terms(query) - GENERIC
    root = repo_root(os.path.join(where, "x")) if where else None
    if not terms or not root:
        return None
    key = repo_key(con, root)
    idents = {w.lower() for w in re.findall(r"\b[A-Za-z_]\w*(?:_\w+|[a-z][A-Z]\w*)\b", query)}
    sid = f"{session}:{agent}" if agent else session
    sess = con.execute("SELECT last_compact_at FROM sessions WHERE id=?", (sid,)).fetchone() or ("",)
    rows = con.execute("SELECT id,text,path,symbol,keys,session,created_at FROM notes WHERE repo=? AND kind='map' "
                       "AND status='active' AND created_at<?", (key, now)).fetchall()
    freq = {}
    for r in rows:
        for k in set((r[4] or "").split()):
            freq[k] = freq.get(k, 0) + 1
    cands, cache = [], {}
    for nid, text, path, symbol, keys, nsess, created in rows:
        hit = (set((keys or "").split()) - GENERIC) & terms
        sym = (symbol or "").split(".")[-1].rstrip("()").lower()
        base = os.path.splitext(os.path.basename(path))[0].lower()
        exact = {x for x in (sym, base) if len(x) >= 5 and x not in GENERIC} & terms
        rare = {k for k in hit if freq[k] <= 2}
        if not (exact or hit & idents or len(rare) >= 2):
            continue
        if nsess == session and minutes_between(created, now) < SELF_COOLDOWN_MIN:
            continue
        if con.execute("SELECT 1 FROM injections WHERE session=? AND note_id=? AND at>?", (sid, nid, sess[0])).fetchone():
            continue
        if con.execute("SELECT 1 FROM touched WHERE session=? AND repo=? AND path=? AND at>?", (sid, key, path, sess[0])).fetchone():
            continue  # a sessão já conhece o arquivo
        if not map_target_ok({"symbol": symbol}, (key, path, os.path.join(root, path)), cache):
            continue
        cands.append((len(exact) * 2 + len(hit), nid, path, symbol, text))
    picked = sorted(cands, reverse=True)[:MAP_NOTES]
    if not picked:
        return None
    for _, nid, path, _, text in picked:
        con.execute("INSERT INTO injections VALUES(?,?,?,?,?,?)", (sid, nid, now, path, "map", len(text)))
        con.execute("UPDATE notes SET last_used_at=? WHERE id=?", (now, nid))
    return ("[codescars] mapa de sessões anteriores (onde isso costuma estar):\n" +
            "\n".join(f"- {p}" + (f"::{sym}" if sym else "") + f": {t}" for _, _, p, sym, t in picked) +
            "\n(Confira abrindo o arquivo; se estiver errado ou desatualizado, diga na resposta.)")


# ---------- grafo (graphify) ----------
# Laboratório 28/11 (repo Java legado de ~10 mil arquivos, pouco conhecido): com o grafo, Haiku gastou −6% de tokens
# (p=0,006; −23% ao planejar mudança); Sonnet ficou +10% mais lento. Então: dica do grafo só para SUBAGENTES, e o grafo
# mantido em dia em qualquer worktree. O grafo é PESSOAL: fica em ~/.codescars/graphs/, nunca dentro do repositório
# (GRAPHIFY_OUT absoluto na atualização; `--graph <caminho>` nas consultas). O 1º grafo de um repo só nasce com o "sim"
# do usuário (`codescars graph on`), perguntado uma vez, no início de uma sessão num repo grande.
GRAPHS = os.path.join(DATA, "graphs")
GRAPH_MIN_FILES = int(os.environ.get("CODESCARS_GRAPH_MIN_FILES", "1000"))  # abaixo disso o grep já resolve
GRAPH_SRC_RE = re.compile(r"src=([^\s\]]+)|^\s*Source:\s+(\S+)", re.M)


def graph_on():
    return os.environ.get("CODESCARS_GRAPH", "1") != "0"


def has_graphify():
    """O graphify é opcional: sem ele, tudo o que é de grafo vira no-op e o resto do codescars segue igual."""
    import shutil
    return shutil.which("graphify") is not None


def graph_dir(root):
    """Pasta pessoal do grafo de um checkout/worktree (uma por raiz: cada worktree tem o seu código)."""
    import hashlib
    rr = os.path.realpath(root)
    return os.path.join(GRAPHS, os.path.basename(rr)[:40] + "-" + hashlib.sha1(rr.encode()).hexdigest()[:10])


def graph_json(root):
    g = os.path.join(graph_dir(root), "graph.json")
    return g if os.path.exists(g) else None


def graph_pref(con, key):
    r = con.execute("SELECT pref FROM graph_prefs WHERE repo=?", (key,)).fetchone()
    return r[0] if r else None


def set_graph_pref(con, key, pref):
    con.execute("INSERT INTO graph_prefs VALUES(?,?,?) ON CONFLICT(repo) DO UPDATE SET pref=excluded.pref, at=excluded.at",
                (key, pref, now_iso()))


def main_checkout(root):
    """Checkout principal de um worktree; None se root já é ele."""
    try:
        common = _git(root, "rev-parse", "--path-format=absolute", "--git-common-dir").stdout.strip()
    except Exception:
        return None
    main = os.path.dirname(common) if os.path.basename(common) == ".git" else None
    return main if main and os.path.realpath(main) != os.path.realpath(root) else None


def graph_hint(con, sid, root, now):
    """Uma vez por subagente, na 1ª busca, se existe o grafo pessoal deste checkout."""
    gj = graph_on() and graph_json(root)
    if not gj or not has_graphify() or con.execute("SELECT 1 FROM injections WHERE session=? AND note_id=-1", (sid,)).fetchone():
        return None
    q = f'--graph "{gj}"'
    hint = ("[codescars] há um grafo de código atualizado deste repositório. Para pergunta ampla (onde algo é decidido, "
            "quem usa o quê, o que muda junto numa alteração), rode antes de varrer com grep: "
            f'`graphify query "<pergunta>" {q}`, `graphify path "A" "B" {q}` ou `graphify explain "X" {q}`. '
            "Para símbolo ou texto exato, grep direto é melhor.")
    con.execute("INSERT INTO injections VALUES(?,?,?,?,?,?)", (sid, -1, now, "graph", "graph", len(hint)))
    return hint


def graph_cards(con, sess, agent, cwd, cmd, out, now):
    """Depois de `graphify query/explain`: as cicatrizes dos nós que o grafo achou, numa resposta só."""
    if not re.search(r"\bgraphify\s+(?:query|explain)\b", cmd):
        return None
    root = repo_root(os.path.join(cwd, "x"))
    if not root:
        return None
    files = []
    for a, b in GRAPH_SRC_RE.findall(out or ""):
        f = os.path.join(root, a or b)
        if f not in files and os.path.isfile(f):
            files.append(f)
    if not files:
        return None
    txt = inject(con, sess, "Bash", {"command": " ".join(files[:40])}, root, now, agent)
    return txt and "[codescars] o que já se sabe dos nós que o grafo achou:\n" + txt


def code_files(root):
    try:
        return sum(1 for f in _git(root, "ls-files", timeout=10).stdout.splitlines() if re.search(r"\." + CODE_EXT + "$", f))
    except Exception:
        return 0


def graph_key(root):
    """Identidade do código que o grafo descreve: HEAD + hash do diff não commitado."""
    import hashlib
    head = _git(root, "rev-parse", "HEAD").stdout.strip()
    diff = _git(root, "diff", "HEAD", timeout=30).stdout
    return f"{head}:{hashlib.sha1(diff.encode(errors='ignore')).hexdigest()[:12]}"


def graph_offer(con, root):
    """Início de sessão num repo grande sem decisão sobre o grafo: pede ao Claude que pergunte ao usuário (uma vez)."""
    if not graph_on() or not has_graphify() or not os.path.exists(os.path.join(root, ".git")):
        return None
    key = repo_key(con, root)
    if graph_pref(con, key) is not None or code_files(root) < GRAPH_MIN_FILES:
        return None
    set_graph_pref(con, key, "asked")  # pergunta uma vez só; depois, `codescars graph on|off`
    bin_ = os.path.join(HERE, "bin", "codescars")
    return ("[codescars] Este repositório é grande e ainda não tem grafo de código. Ao final da sua primeira resposta "
            "nesta sessão, pergunte ao usuário em uma linha: \"Quer que o codescars crie um grafo local deste "
            "repositório? Fica só na sua máquina (~/.codescars), leva alguns minutos na primeira vez, em segundo plano, "
            "e deixa as buscas mais baratas.\" Se ele aceitar, rode `" + bin_ + " graph on` no diretório do "
            "repositório; se recusar, `" + bin_ + " graph off`. Pergunte só uma vez e não interrompa a tarefa por isso.")


def cmd_graph(a):
    """`codescars graph on|off|status` para o repositório do diretório atual."""
    import subprocess
    root = repo_root(os.path.join(os.getcwd(), "x"))
    if not root:
        print("não é um repositório git")
        return
    con = db()
    key = repo_key(con, root)
    if a.acao in ("on", "off"):
        set_graph_pref(con, key, a.acao)
        con.commit()
    pref = graph_pref(con, key)
    gj = graph_json(root)
    print(f"grafo de {root}: preferência={pref or 'não decidida'} · arquivo={gj or 'ainda não criado'}")
    if a.acao == "on" and not has_graphify():
        print("o graphify não está instalado: instale com `uv tool install graphifyy` (ou pipx) e o grafo será "
              "criado sozinho depois da próxima resposta do Claude neste repositório. Sem ele, o resto do codescars "
              "funciona normalmente.")
    elif a.acao == "on" and graph_on():
        os.makedirs(DATA, exist_ok=True)
        with open(os.path.join(DATA, "curator.log"), "a") as log:
            subprocess.Popen([sys.executable, "-I", os.path.abspath(__file__), "graph-refresh", "--root", root],
                             stdin=subprocess.DEVNULL, stdout=log, stderr=log, start_new_session=True, env=dict(os.environ))
        print("criando/atualizando em segundo plano; depois disso ele se mantém em dia sozinho.")
    elif a.acao == "off" and gj:
        import shutil
        shutil.rmtree(os.path.dirname(gj), ignore_errors=True)
        print("grafo local apagado.")


def prune_graphs():
    """Grafos de worktrees que não existem mais ocupam disco à toa (um repo grande dá centenas de MB)."""
    import shutil
    if not os.path.isdir(GRAPHS):
        return
    for d in os.listdir(GRAPHS):
        rf = os.path.join(GRAPHS, d, ".codescars-root")
        try:
            root = open(rf).read().strip()
        except OSError:
            continue
        if not os.path.isdir(root):
            shutil.rmtree(os.path.join(GRAPHS, d), ignore_errors=True)


def cmd_maintain(a):
    """Depois de cada resposta, em segundo plano: notas do repo atual em dia com o código, depois o grafo."""
    root = a.root
    con = db()
    try:
        key = repo_key(con, root)
        con.execute("INSERT OR IGNORE INTO repos VALUES(?,?)", (root, key))
        con.commit()
        archive_stale(con, now_iso(), only_key=key)
        con.commit()
    finally:
        con.close()
    cmd_graph_refresh(a)
    prune_graphs()


def cmd_graph_refresh(a):
    """Atualiza (AST, sem LLM) o grafo pessoal deste checkout, se o usuário disse sim para o repo. Só em repo git:
    fora dele o `graphify update` perde o código em silêncio. Worktree novo herda o grafo do checkout principal."""
    import shutil, subprocess
    root = a.root
    if not graph_on() or not has_graphify() or not os.path.exists(os.path.join(root, ".git")):
        return
    con = db()
    pref = graph_pref(con, repo_key(con, root))
    con.close()
    if pref != "on":
        return  # o grafo só existe com o "sim" do usuário
    g = graph_dir(root)
    os.makedirs(g, exist_ok=True)
    open(os.path.join(g, ".codescars-root"), "w").write(os.path.realpath(root))
    fail = os.path.join(g, ".codescars-fail")
    if os.path.exists(fail) and time.time() - os.path.getmtime(fail) < 86400:
        return  # falhou há menos de 1 dia: não insiste a cada resposta
    inherited = False
    if not os.path.exists(os.path.join(g, "graph.json")):
        main = main_checkout(root)
        src = graph_dir(main) if main and graph_json(main) else None
        if src is None and os.path.exists(os.path.join(root, "graphify-out", "graph.json")):
            src = os.path.join(root, "graphify-out")  # o usuário já tinha um grafo no repo: aproveita como ponto de partida
        if src:
            for f in os.listdir(src):
                if not f.startswith(".codescars"):
                    sp, dp = os.path.join(src, f), os.path.join(g, f)
                    if subprocess.run(["cp", "-c", "-R", sp, dp], capture_output=True).returncode:  # clone APFS
                        (shutil.copytree if os.path.isdir(sp) else shutil.copy2)(sp, dp)
            inherited = True
    state = os.path.join(g, ".codescars-state")
    key = graph_key(root)
    if not inherited and os.path.exists(state) and open(state).read() == key:
        return  # grafo já descreve exatamente este código
    lock = os.path.join(g, ".codescars.lock")
    try:
        if os.path.exists(lock) and time.time() - os.path.getmtime(lock) > 3600:
            os.remove(lock)  # trava órfã de uma atualização que morreu
        fd = os.open(lock, os.O_CREAT | os.O_EXCL)
    except OSError:
        return  # outra atualização em andamento
    try:
        os.close(fd)
        t0 = time.time()
        try:
            r = subprocess.run(["graphify", "update", "."], cwd=root, capture_output=True, text=True, timeout=1800,
                               stdin=subprocess.DEVNULL, env=dict(os.environ, GRAPHIFY_OUT=g))
            ok = r.returncode == 0 and os.path.exists(os.path.join(g, "graph.json"))
            msg = (r.stdout or r.stderr).strip()[-200:]
        except subprocess.TimeoutExpired:
            ok, msg = False, "timeout"
        if ok:
            open(state, "w").write(key)
            if os.path.exists(fail):
                os.remove(fail)
        else:
            open(fail, "w").write(msg)
        print(f"[graph] {root} ok={ok} {time.time() - t0:.0f}s {msg}", flush=True)
    finally:
        os.remove(lock)


# ---------- hooks ----------
def _guard():
    return os.environ.get("CODESCARS_INTERNAL") or os.environ.get("CODESCARS_OFF")


def hook_pre(_):
    if _guard():
        return
    d = json.load(sys.stdin)
    tool, inp, cwd = d.get("tool_name"), d.get("tool_input") or {}, d.get("cwd") or os.getcwd()
    query = search_query(tool, inp)
    if tool == "Bash" and not PATH_RE.search(inp.get("command", "")) and not query:
        return  # caminho rápido: nada de banco
    t0 = time.time()
    con = db()
    now, sess, agent = now_iso(), d.get("session_id", ""), d.get("agent_id", "")
    parts = [inject(con, sess, tool, inp, cwd, now, agent)]
    if query:
        where = inp.get("path") if tool in ("Grep", "Glob") and inp.get("path") else cwd
        where = where if os.path.isdir(where or "") else cwd
        parts.append(inject_map(con, sess, query, where, now, agent=agent))
        root = repo_root(os.path.join(where, "x"))
        if agent and root:
            parts.append(graph_hint(con, f"{sess}:{agent}", root, now))
    txt = "\n".join(p for p in parts if p)
    log_event(con, "pre", (time.time() - t0) * 1000, tool)
    con.commit()
    if txt:
        print(json.dumps({"hookSpecificOutput": {"hookEventName": "PreToolUse", "additionalContext": txt}}, ensure_ascii=False))


def hook_post(_):
    """PostToolUse no Bash: liga o conhecimento ao nó — o resultado de `graphify query/explain` chega com as cicatrizes."""
    if _guard() or not graph_on():
        return
    d = json.load(sys.stdin)
    inp, resp = d.get("tool_input") or {}, d.get("tool_response")
    out = resp.get("stdout", "") if isinstance(resp, dict) else str(resp or "")
    con = db()
    txt = graph_cards(con, d.get("session_id", ""), d.get("agent_id", ""), d.get("cwd") or os.getcwd(),
                      inp.get("command", ""), out, now_iso())
    con.commit()
    if txt:
        print(json.dumps({"hookSpecificOutput": {"hookEventName": "PostToolUse", "additionalContext": txt}}, ensure_ascii=False))


def hook_prompt(_):
    """UserPromptSubmit: se o pedido casa forte com um mapa do repo, o mapa chega antes de qualquer busca."""
    if _guard():
        return
    d = json.load(sys.stdin)
    prompt = d.get("prompt") or ""
    if len(prompt) < 8:
        return
    con = db()
    txt = inject_map(con, d.get("session_id", ""), prompt[:4000], d.get("cwd") or os.getcwd(), now_iso())
    con.commit()
    if txt:
        print(json.dumps({"hookSpecificOutput": {"hookEventName": "UserPromptSubmit", "additionalContext": txt}}, ensure_ascii=False))


def hook_stop(_):
    import subprocess
    if _guard() or os.environ.get("CODESCARS_NO_CURATE"):
        return
    d = json.load(sys.stdin)
    if not d.get("transcript_path"):
        return
    os.makedirs(DATA, exist_ok=True)
    with open(os.path.join(DATA, "curator.log"), "a") as log:
        subprocess.Popen([sys.executable, "-I", os.path.abspath(__file__), "curate", "--session", d.get("session_id", ""),
                          "--transcript", d["transcript_path"]], stdin=subprocess.DEVNULL, stdout=log, stderr=log,
                         start_new_session=True, env=dict(os.environ))
        root = repo_root(os.path.join(d.get("cwd") or "", "x")) if d.get("cwd") else None
        if root:  # notas e grafo em dia com o código (as checagens caras rodam no processo destacado)
            subprocess.Popen([sys.executable, "-I", os.path.abspath(__file__), "maintain", "--root", root],
                             stdin=subprocess.DEVNULL, stdout=log, stderr=log, start_new_session=True, env=dict(os.environ))


def hook_substop(_):
    """SubagentStop: o que um subagente aprendeu também vira cicatriz (só pelo gatilho de erro real → conserto; correção
    e regra são do usuário, e o pedido do subagente vem de outro agente). Curador em segundo plano, como no Stop."""
    import subprocess
    if _guard() or os.environ.get("CODESCARS_NO_CURATE"):
        return
    d = json.load(sys.stdin)
    path = d.get("agent_transcript_path")
    if not path or not os.path.exists(path):
        return
    sid = f"{d.get('session_id', '')}:{os.path.basename(path)[:-6]}"  # mesmo id que parse_session dá ao subagente
    os.makedirs(DATA, exist_ok=True)
    with open(os.path.join(DATA, "curator.log"), "a") as log:
        subprocess.Popen([sys.executable, "-I", os.path.abspath(__file__), "curate", "--session", sid, "--transcript", path,
                          "--sidechain"], stdin=subprocess.DEVNULL, stdout=log, stderr=log, start_new_session=True,
                         env=dict(os.environ))


def hook_session_start(_):
    if _guard():
        return
    d = json.load(sys.stdin)
    con = db()
    if d.get("source") == "compact":
        sid = d.get("session_id", "")
        con.execute("INSERT INTO sessions(id,last_compact_at,used_chars) VALUES(?,?,0) "
                    "ON CONFLICT(id) DO UPDATE SET last_compact_at=excluded.last_compact_at, used_chars=0", (sid, now_iso()))
        con.commit()
        return
    root = repo_root(os.path.join(d.get("cwd") or os.getcwd(), "x"))
    txt = graph_offer(con, root) if root else None
    con.commit()
    if txt:
        print(json.dumps({"hookSpecificOutput": {"hookEventName": "SessionStart", "additionalContext": txt}}, ensure_ascii=False))


def cmd_curate(a):
    con = db()
    turns = parse_session(a.transcript, sidechain=getattr(a, "sidechain", False))
    last = con.execute("SELECT last_uuid FROM offsets WHERE session=?", (a.session,)).fetchone()
    idx = next((i + 1 for i, t in enumerate(turns) if last and t["uuid"] == last[0]), None)
    todo = turns[idx:] if idx is not None else turns[-5:]  # plugin instalado no meio de uma sessão: só o fim
    for t in todo:
        t["gate"] = gate(t)
        if t["gate"] and curate_turn(con, t) == "retry":
            log_event(con, "retry", detail=t["uuid"])
            con.commit()
            if con.execute("SELECT COUNT(*) FROM events WHERE kind='retry' AND detail=?", (t["uuid"],)).fetchone()[0] < 3:
                break  # não avança o offset: o próximo Stop tenta de novo (até 3 vezes; depois desiste do turno)
        con.execute("INSERT OR REPLACE INTO offsets VALUES(?,?,?)", (a.session, t["uuid"], now_iso()))
        con.commit()
    archive_stale(con, now_iso())
    con.commit()


def safe(fn):
    def run(a):
        try:
            fn(a)
        except Exception as ex:  # hook nunca derruba a sessão
            try:
                os.makedirs(DATA, exist_ok=True)
                with open(os.path.join(DATA, "errors.log"), "a") as f:
                    f.write(f"{now_iso()} {fn.__name__}: {ex!r}\n")
            except OSError:
                pass
    return run


# ---------- CLI ----------
def cmd_review(a):
    """Rótulo humano: c (correta e útil), o (correta mas óbvia/redundante), e (errada), s (pula), q (sai)."""
    global DB_PATH
    DB_PATH = a.db or DB_PATH
    con = db()
    rows = con.execute("SELECT n.id,n.kind,n.path,n.peer_path,n.text,n.evidence,n.origin,(SELECT root FROM repos r WHERE r.key=n.repo "
                       "LIMIT 1) FROM notes n WHERE status='active' AND verdict IS NULL ORDER BY (id*7919)%1009").fetchall()
    print(f"{len(rows)} notas sem rótulo. c = correta e útil · o = correta mas óbvia · e = errada · s = pula · q = sai\n")
    for r in rows:
        print(f"#{r[0]} [{r[1]}] {(r[7] or '') + '/' + r[2] if r[2] != PROJ else '(projeto) ' + (r[7] or '')}"
              + (f" ↔ {r[3]}" if r[3] else "") + f"\n  {r[4]}\n  prova ({r[6]}): {(r[5] or '')[:300]}")
        v = input("  rótulo [c/o/e/s/q]: ").strip().lower()[:1]
        if v == "q":
            break
        if v in ("c", "o", "e"):
            con.execute("UPDATE notes SET verdict=? WHERE id=?", (v, r[0]))
            con.commit()
    done = dict(con.execute("SELECT verdict, COUNT(*) FROM notes WHERE verdict IS NOT NULL GROUP BY 1").fetchall())
    n = sum(done.values())
    if n:
        print(f"\nrotuladas: {n} · corretas e úteis {done.get('c', 0)} ({100 * done.get('c', 0) / n:.0f}%) · "
              f"óbvias {done.get('o', 0)} · erradas {done.get('e', 0)}")


def cmd_ls(a):
    con = db()
    q = ("SELECT id,kind,CASE path WHEN '*' THEN '(projeto)' ELSE path END,text,confirm_count,"
         "(SELECT COUNT(*) FROM injections WHERE note_id=notes.id) FROM notes WHERE status='active'")
    for r in con.execute(q + (" AND path LIKE ?" if a.trecho else "") + " ORDER BY path,id", ((f"%{a.trecho}%",) if a.trecho else ())):
        print(f"#{r[0]:<5} {KIND_PT.get(r[1], r[1]):<12} {r[2]}  (conf {r[4]}, usos {r[5]})\n       {r[3]}")


def cmd_show(a):
    con = db()
    r = con.execute("SELECT * FROM notes WHERE id=?", (a.id,)).fetchone()
    cols = [c[1] for c in con.execute("PRAGMA table_info(notes)")]
    print("\n".join(f"{c:>14}: {v}" for c, v in zip(cols, r or [])) or "não encontrada")


def cmd_rm(a):
    con = db()
    con.execute("UPDATE notes SET status='invalid', history=coalesce(history,'')||'\n[removida pelo usuário]' WHERE id=?", (a.id,))
    con.commit()
    print("ok")


def cmd_stats(a):
    con = db()
    one = lambda q, *p: con.execute(q, p).fetchone()
    print("notas por status:", dict(con.execute("SELECT status,COUNT(*) FROM notes GROUP BY 1").fetchall()))
    print("arquivos com cicatriz:", one("SELECT COUNT(DISTINCT repo||path) FROM notes WHERE status='active'")[0],
          "| máx. por arquivo:", one("SELECT MAX(c) FROM (SELECT COUNT(*) c FROM notes WHERE status='active' GROUP BY repo,path)")[0])
    print("injeções:", one("SELECT COUNT(*), SUM(chars) FROM injections"))
    import shutil
    print("graphify:", "instalado" if shutil.which("graphify") else "AUSENTE — instale com `uv tool install graphifyy` (ou pipx)")
    r = one("SELECT COUNT(*), SUM(coalesce(tokens_in,0)+coalesce(cache_read,0)+coalesce(cache_write,0)), SUM(tokens_out), SUM(cost_usd) FROM runs")
    print(f"curador: {r[0]} chamadas, {r[1] or 0:,} tokens entrada, {r[2] or 0:,} saída, US$ {r[3] or 0:.4f} equivalente")
    p = one("SELECT COUNT(*), AVG(ms), MAX(ms) FROM events WHERE kind='pre'")
    print(f"hook pre: {p[0]} chamadas, média {p[1] or 0:.1f} ms, máx {p[2] or 0:.1f} ms (sem contar o arranque do python)")


def cmd_import(a):
    """Leva notas de outro banco (por padrão, o do backtest) para o banco que as sessões usam.
    IDs novos, sem duplicar (mesma checagem do curador) e respeitando o teto por arquivo; refs de projeto remapeadas."""
    src_path = os.path.realpath(a.db)
    if src_path == os.path.realpath(DB_PATH):
        sys.exit("o banco de origem é o mesmo das sessões")
    if not os.path.exists(src_path):
        sys.exit(f"banco não encontrado: {src_path} (rode `codescars backtest` antes)")
    # sem -wal, ninguém está gravando e todo o conteúdo está no arquivo: immutable abre sem criar -shm (mode=ro sozinho falha)
    src = sqlite3.connect(f"file:{src_path}?mode=ro" + ("" if os.path.exists(src_path + "-wal") else "&immutable=1"), uri=True)
    con = db()
    # banco de versões antigas (antes da v0.2) não tem ref, verdict e keys: lê NULL no lugar
    have = {c[1] for c in src.execute("PRAGMA table_info(notes)")}
    want_cols = ("id,repo,path,peer_path,symbol,kind,text,evidence,origin,confidence,created_at,session,gate,"
                 "confirm_count,history,ref,verdict,keys").split(",")
    q = f"SELECT {','.join(c if c in have else 'NULL' for c in want_cols)} FROM notes WHERE status='active'"
    rows = src.execute(q + " ORDER BY path<>?, id", (PROJ,)).fetchall()  # projeto antes: os refs apontam para elas
    want, skip = set(a.ids or ()), set(a.exclude or ())
    stamp, idmap, added = now_iso()[:10], {}, {}
    out = {"importadas": 0, "duplicadas": 0, "teto": 0, "erradas": 0, "mapas": 0, "fora": 0}
    for (nid, repo, path, peer, sym, kind, text, ev, origin, conf, created, sess, gate_, cc, hist, ref, verdict, keys) in rows:
        if (want and nid not in want) or nid in skip or (a.reviewed and verdict != "c"):
            out["fora"] += 1
            continue
        if verdict == "e":  # marcada como errada no `review`
            out["erradas"] += 1
            continue
        if kind == "map" and not MAPS:  # mapas desligados: não seriam injetados e ocupariam o teto
            out["mapas"] += 1
            continue
        dup = similar_note(con, repo, path, text, any_status=True)  # inclui órfã, arquivada e a que você removeu
        if dup:
            idmap[nid] = dup
            out["duplicadas"] += 1
            continue
        cap = PROJ_CAP if path == PROJ else FILE_CAP
        n = con.execute("SELECT COUNT(*) FROM notes WHERE repo=? AND path=? AND status='active'", (repo, path)).fetchone()[0]
        if n + (added.get((repo, path), 0) if a.dry_run else 0) >= cap:  # na simulação, conta o que ela "importaria"
            out["teto"] += 1
            continue
        if ref and ref not in idmap:  # regra do projeto fora deste lote (importada antes ou não pedida): acha no destino
            r = src.execute("SELECT repo, text FROM notes WHERE id=?", (ref,)).fetchone()
            idmap[ref] = r and similar_note(con, r[0], PROJ, r[1], any_status=True)
        if a.dry_run:
            print(f"#{nid} [{KIND_PT.get(kind, kind)}] {'(projeto)' if path == PROJ else path}\n       {text}")
            added[(repo, path)] = added.get((repo, path), 0) + 1
            out["importadas"] += 1
            continue
        cur = con.execute("INSERT INTO notes(repo,path,peer_path,symbol,kind,text,evidence,origin,confidence,created_at,session,"
                          "gate,confirm_count,history,ref,verdict,keys) VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                          (repo, path, peer, sym, kind, text, ev, origin, conf, created, sess, gate_, cc,
                           (hist or "") + f"\n[importada de {os.path.basename(src_path)} em {stamp}, era #{nid}]",
                           idmap.get(ref), verdict, keys))
        idmap[nid] = cur.lastrowid
        out["importadas"] += 1
    if not a.dry_run:
        for root, key in src.execute("SELECT root, key FROM repos"):  # a identidade do repositório já vem calculada
            con.execute("INSERT OR IGNORE INTO repos(root, key) VALUES(?,?)", (root, key))
        con.commit()
    print(("simulação: " if a.dry_run else "") + " · ".join(f"{k} {v}" for k, v in out.items() if v or k == "importadas"))


# ---------- backtest ----------
def load_turns(days, since=None, sidechains=False):
    import glob
    cut = time.time() - days * 86400
    files = [f for f in glob.glob(os.path.expanduser("~/.claude/projects/*/*.jsonl"))
             if os.path.getmtime(f) > cut and "claude-mem" not in f and "codescars" not in f]  # sessões internas de outros plugins
    since = max(since or "", time.strftime("%Y-%m-%dT%H:%M:%S", time.gmtime(cut)))
    turns = []
    for f in files:
        ts = parse_session(f)
        if len(ts) >= 3:
            turns += [t for t in ts if t["start"] and t["start"] >= since]
    if sidechains:  # conversas de subagentes: o curador nunca as viu
        for f in glob.glob(os.path.expanduser("~/.claude/projects/*/*/subagents/*.jsonl")):
            if os.path.getmtime(f) > cut and "claude-mem" not in f and "codescars" not in f:
                turns += [t for t in parse_session(f, sidechain=True) if t["start"] and t["start"] >= since]
    return sorted(turns, key=lambda t: t["start"])


def _new_injections(con, since_rowid):
    return con.execute("SELECT i.note_id, n.kind, n.path, n.text, n.evidence, n.repo FROM injections i JOIN notes n ON n.id=i.note_id "
                       "WHERE i.rowid>?", (since_rowid,)).fetchall()


def simulate_savings(con, t, i, injected):
    """Teto de economia na sessão REAL, depois de uma injeção no evento i (-1 = no pedido):
    mapa → buscas e texto até a sessão chegar ao arquivo apontado; demais → o erro previsto aconteceu? custo até se recuperar."""
    evs = t["events"]
    for nid, kind, path, text, evidence, repo in injected:
        rest = list(enumerate(evs))[i + 1:]
        calls = chars = 0
        outcome = "sem_efeito"
        if kind == "map":
            for j, ev in rest:
                if any((locate(con, f) or (None, None))[:2] == (repo, path) for f in ev["files"]):
                    outcome = "chegou_ao_alvo"
                    break
                if is_search(ev):
                    calls += 1
                    chars += ev["res_len"]
            else:
                calls = chars = 0
                outcome = "alvo_nao_usado"
            if outcome == "chegou_ao_alvo" and not calls:
                outcome = "ja_ia_direto"  # chegou sem buscar: o mapa não poupou nada
        else:
            sig = {x.rstrip("()").split(".")[-1] for x in identifiers(text) | identifiers(evidence or "") if len(x) >= 4}
            ev_snip = norm(evidence or "")[:40]
            for j, ev in rest:
                if real_error(ev) and (any(x in ev["res"] for x in sig) or (len(ev_snip) >= 20 and ev_snip in norm(ev["res"]))):
                    outcome = "erro_previsto_aconteceu"
                    k0 = cmd_key(ev["input"].get("command", "")) if ev["name"] == "Bash" else ev["name"]
                    for _, e2 in rest[rest.index((j, ev)):]:
                        calls += 1
                        chars += e2["res_len"]
                        k2 = cmd_key(e2["input"].get("command", "")) if e2["name"] == "Bash" else e2["name"]
                        if not e2["err"] and (k2 == k0 or (verifiers(e2["input"].get("command", "")) &
                                                           verifiers(ev["input"].get("command", "")))):
                            break
                    break
        con.execute("INSERT INTO savings VALUES(?,?,?,?,?,?,?,?)",
                    (nid, t["session"], t["uuid"], kind, evs[i]["ts"] if i >= 0 else t["start"], calls, chars, outcome))


def cmd_backtest(a):
    global DB_PATH
    DB_PATH = a.db
    turns = load_turns(a.days, a.since, a.sidechains)
    from collections import Counter
    for t in turns:
        t["gate"] = gate(t)
    g = Counter(t["gate"] for t in turns)
    print(f"turnos: {len(turns)} | sessões: {len({t['session'] for t in turns})} | gates: {dict(g)} | "
          f"chamadas previstas: {g['G1'] + g['G2'] + g['G3'] + g['G4']} | subagentes: {sum(1 for t in turns if t.get('sidechain'))}",
          flush=True)
    if a.dry_run:
        return
    con = db()
    if a.replay:
        # ponytail: refaz as keys antigas tirando as partes quebradas de camel/snake (palavra contida em outra key)
        for nid, ks in con.execute("SELECT id, keys FROM notes WHERE kind='map'").fetchall():
            ks = set((ks or "").split())
            ks = {k for k in ks if k not in GENERIC and not any(k != k2 and k in k2 for k2 in ks)}
            con.execute("UPDATE notes SET keys=? WHERE id=?", (" ".join(sorted(ks)), nid))
        for tb in ("injections", "savings", "touched", "sessions"):
            con.execute(f"DELETE FROM {tb}") if con.execute(
                "SELECT 1 FROM sqlite_master WHERE name=?", (tb,)).fetchone() else None
        con.execute("DELETE FROM events WHERE kind='suspect'")
        a.max_calls = 0
    con.execute("CREATE TABLE IF NOT EXISTS savings(note_id INTEGER, session TEXT, turn_uuid TEXT, kind TEXT, at TEXT, "
                "calls INTEGER, chars INTEGER, outcome TEXT)")
    calls = 0
    last = lambda: con.execute("SELECT coalesce(MAX(rowid),0) FROM injections").fetchone()[0]
    for t in turns:
        if t["compacted_before"]:
            con.execute("INSERT INTO sessions(id,last_compact_at,used_chars) VALUES(?,?,0) ON CONFLICT(id) DO UPDATE SET "
                        "last_compact_at=excluded.last_compact_at, used_chars=0", (t["session"], t["start"]))
        if not t.get("sidechain"):  # mapa pelo pedido do usuário
            r0 = last()
            if inject_map(con, t["session"], t["prompt"][:4000], t["cwd"], t["start"]):
                simulate_savings(con, t, -1, _new_injections(con, r0))
        for i, ev in enumerate(t["events"]):
            if not ev["ts"]:
                continue
            r0 = last()
            if ev["files"]:
                inject(con, t["session"], ev["name"], ev["input"], t["cwd"], ev["ts"])
            q = search_query(ev["name"], ev["input"])
            if q:
                where = ev["input"].get("path") if ev["name"] in ("Grep", "Glob") and ev["input"].get("path") else t["cwd"]
                inject_map(con, t["session"], q, where if os.path.isdir(where or "") else t["cwd"], ev["ts"])
            new = _new_injections(con, r0)
            if new:
                simulate_savings(con, t, i, new)
        if t["gate"] and calls < a.max_calls:
            r = curate_turn(con, t)
            if r and r != "retry":
                calls += 1
                acc, rej, d = r
                print(f"[{calls}] {t['gate']} {t['start'][:16]} +{sum(1 for x in acc if x.get('op') == 'add')} "
                      f"rej={len(rej)} {d['_dur']}ms", flush=True)
        con.commit()
    print("fim: chamadas", calls)


def cmd_report(a):
    global DB_PATH
    DB_PATH = a.db
    con = db()
    q = lambda s, *p: con.execute(s, p).fetchall()
    from collections import Counter
    L = ["# codescars — backtest", "", f"Gerado em {time.strftime('%Y-%m-%d %H:%M')}. Banco: `{os.path.basename(DB_PATH)}`.", "",
         "## Chamadas ao modelo", "", "| tipo | modelo | chamadas | tokens entrada | tokens saída | US$ equiv. | tempo médio | sem add |",
         "|---|---|---|---|---|---|---|---|"]
    for kind, model, n, tin, tout, cost, dur, noadd in q(
            "SELECT kind, model, COUNT(*), SUM(coalesce(tokens_in,0)+coalesce(cache_read,0)+coalesce(cache_write,0)), SUM(tokens_out),"
            " SUM(cost_usd), AVG(duration_ms), SUM(coalesce(accepted,'') NOT LIKE '%\"op\": \"add\"%') FROM runs GROUP BY 1,2"):
        L.append(f"| {kind} | {model} | {n} | {tin or 0:,} | {tout or 0:,} | {cost or 0:.4f} | {(dur or 0) / 1000:.1f}s | {noadd}/{n} |")
    notes = q("SELECT id,kind,status,gate,origin,session,created_at FROM notes")
    act = [n for n in notes if n[2] == "active"]
    rej = Counter(w for (r,) in q("SELECT rejected FROM runs WHERE rejected IS NOT NULL") for w in
                  [x[1] if isinstance(x, list) else x for x in json.loads(r)])
    L += ["", "## Cicatrizes", "",
          f"- status: {dict(Counter(n[2] for n in notes))}",
          f"- ativas por tipo: {dict(Counter(n[1] for n in act))} | por origem da prova: {dict(Counter(n[4] for n in act))}",
          f"- por gate: {dict(Counter(n[3] for n in notes))}",
          f"- rejeitadas pelos guardrails: {sum(rej.values())} → {dict(rej)}",
          f"- máximo de ativas num arquivo: {q('SELECT MAX(c) FROM (SELECT COUNT(*) c FROM notes WHERE status=? GROUP BY repo,path)', 'active')[0][0]}"]
    inj = q("SELECT i.note_id, i.session, i.at, n.session, n.created_at, i.chars FROM injections i JOIN notes n ON n.id=i.note_id")
    rv = lambda f: len({r[0] for r in inj if f(r)})
    base = max(len(notes), 1)
    L += ["", "## Injeção simulada", "",
          f"- revisita (nota injetada depois de criada): qualquer {rv(lambda r: True)}/{len(notes)} "
          f"({100 * rv(lambda r: True) / base:.0f}%) · ≥1 h {rv(lambda r: minutes_between(r[4], r[2]) >= 60)} "
          f"({100 * rv(lambda r: minutes_between(r[4], r[2]) >= 60) / base:.0f}%) · ≥24 h "
          f"{rv(lambda r: minutes_between(r[4], r[2]) >= 1440)} · outra sessão {rv(lambda r: r[1] != r[3])}",
          f"- injeções: {len(inj)} | caracteres: {sum(r[5] for r in inj):,} (~{sum(r[5] for r in inj) / 3.2:,.0f} tokens de prosa, estimativa)",
          f"- notas puladas por suspeita (identificador sumiu do código): {q('SELECT COUNT(DISTINCT detail) FROM events WHERE kind=?', 'suspect')[0][0]}"]
    if q("SELECT name FROM sqlite_master WHERE name='savings'"):
        L += ["", "## Economia simulada nas suas sessões reais (teto: supõe que o agente seguiria a nota)", "",
              "| tipo | injeções | resultado | ocorrências | chamadas poupáveis | texto poupável (caracteres) |", "|---|---|---|---|---|---|"]
        for kind, outcome, n, c, ch in q("SELECT CASE kind WHEN 'map' THEN 'mapa' ELSE 'cicatriz/regra' END, outcome, COUNT(*), "
                                         "SUM(calls), SUM(chars) FROM savings GROUP BY 1,2 ORDER BY 1,2"):
            tot = q("SELECT COUNT(*) FROM savings WHERE (kind='map')=?", 1 if kind == "mapa" else 0)[0][0]
            L.append(f"| {kind} | {tot} | {outcome} | {n} | {c or 0} | {ch or 0:,} |")
        sv = q("SELECT COALESCE(SUM(calls),0), COALESCE(SUM(chars),0) FROM savings")[0]
        injc = q("SELECT COALESCE(SUM(chars),0) FROM injections")[0][0]
        L += ["", f"- total poupável: {sv[0]} chamadas de ferramenta e {sv[1]:,} caracteres de saída de ferramenta "
                  f"(~{sv[1] / 3:,.0f} tokens a ~3 caracteres/token); custo das injeções: {injc:,} caracteres (~{injc / 3.2:,.0f} tokens)",
              f"- saldo (teto): ~{(sv[1] / 3) - (injc / 3.2):,.0f} tokens de contexto a favor, antes de contar as releituras em cache"]
    open(os.path.join(os.path.dirname(DB_PATH), "REPORT.md"), "w").write("\n".join(L) + "\n")
    rows = q("SELECT id,kind,repo,path,peer_path,symbol,text,evidence,origin,gate FROM notes WHERE status='active' ORDER BY (id*7919)%1009")
    A = ["# Amostra para revisão (30 cicatrizes ativas)", ""]
    for r in rows[:30]:
        root = next((x for (x,) in q("SELECT root FROM repos WHERE key=?", r[2])), r[2])
        A += [f"### #{r[0]} [{r[1]}] {root}/{r[3]}" + (f" ↔ {r[4]}" if r[4] else "") + (f" :: {r[5]}" if r[5] else ""),
              r[6], f"> prova ({r[8]}, {r[9]}): {r[7][:300]}", ""]
    open(os.path.join(os.path.dirname(DB_PATH), "AMOSTRA.md"), "w").write("\n".join(A))
    print("\n".join(L))


def main():
    os.umask(0o077)  # banco, logs e cache só do usuário
    hooks = {"pre": hook_pre, "stop": hook_stop, "session-start": hook_session_start, "prompt": hook_prompt, "post": hook_post, "substop": hook_substop}
    if sys.argv[1:2] and sys.argv[1] in hooks:  # caminho quente: sem argparse
        return safe(hooks[sys.argv[1]])(None)
    import argparse
    ap = argparse.ArgumentParser(prog="codescars")
    sp = ap.add_subparsers(dest="cmd", required=True)
    for n in ("pre", "stop", "session-start", "prompt", "post", "substop"):
        sp.add_parser(n)
    gr = sp.add_parser("graph-refresh"); gr.add_argument("--root", required=True)
    mt = sp.add_parser("maintain"); mt.add_argument("--root", required=True)
    gp = sp.add_parser("graph"); gp.add_argument("acao", choices=["on", "off", "status"], nargs="?", default="status")
    c = sp.add_parser("curate"); c.add_argument("--session", required=True); c.add_argument("--transcript", required=True)
    c.add_argument("--sidechain", action="store_true", help="o transcript é de um subagente")
    l = sp.add_parser("ls"); l.add_argument("trecho", nargs="?")
    s = sp.add_parser("show"); s.add_argument("id", type=int)
    r = sp.add_parser("rm"); r.add_argument("id", type=int)
    sp.add_parser("stats")
    rv = sp.add_parser("review"); rv.add_argument("--db")
    b = sp.add_parser("backtest")
    b.add_argument("--db", default=os.path.join(DATA, "backtest", "backtest.db"))
    b.add_argument("--days", type=int, default=30)
    b.add_argument("--max-calls", type=int, default=400)
    b.add_argument("--dry-run", action="store_true")
    b.add_argument("--since", help="só turnos a partir desta data ISO (ex.: 2026-11-28), para avaliar em dado novo")
    b.add_argument("--sidechains", action="store_true", help="inclui as conversas dos subagentes")
    b.add_argument("--replay", action="store_true", help="refaz só a injeção sobre as notas já existentes no banco (sem curador)")
    im = sp.add_parser("import", help="leva notas do banco do backtest para o das sessões")
    im.add_argument("ids", nargs="*", type=int, help="só estas notas (IDs do banco de origem)")
    im.add_argument("--db", default=os.path.join(DATA, "backtest", "backtest.db"))
    im.add_argument("--exclude", nargs="+", type=int, metavar="ID", help="pula estas notas")
    im.add_argument("--reviewed", action="store_true", help="só as rotuladas como corretas e úteis (c) no `review --db`")
    im.add_argument("--dry-run", action="store_true", help="mostra o que entraria, sem gravar")
    rp = sp.add_parser("report"); rp.add_argument("--db", default=os.path.join(DATA, "backtest", "backtest.db"))
    a = ap.parse_args()
    fns = {"pre": safe(hook_pre), "stop": safe(hook_stop), "session-start": safe(hook_session_start),
           "curate": safe(cmd_curate), "graph-refresh": safe(cmd_graph_refresh), "maintain": safe(cmd_maintain), "graph": cmd_graph, "ls": cmd_ls, "show": cmd_show, "rm": cmd_rm, "stats": cmd_stats,
           "backtest": cmd_backtest, "import": cmd_import, "report": cmd_report, "review": cmd_review}
    fns[a.cmd](a)


if __name__ == "__main__":
    main()
