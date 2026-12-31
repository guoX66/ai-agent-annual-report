"""Read the logs AI coding agents keep on this machine and print one JSON line per session. Read-only, standard library only.

  python read_logs.py --machine NAME --since 2026-01-01T00:00:00 --until 2027-01-01T00:00:00 [--part 0/4] [--text start] [folder ...]
  ssh HOST python3 - --machine NAME ... < read_logs.py          (leaves nothing behind on the other machine)

Looks in the usual places under the home folder, and in any extra folder given, where sessions are recognised by content.
--since / --until   UTC. Lines outside are left out.
--part i/n          read only the i-th of n shares, so that several copies can run side by side.
--idle 45           a silence of so many minutes counts as a gap.
--text none|start|full   how much of what you typed is kept: nothing, the first 300 characters, or up to 6000.
                    Passwords and keys are masked by pattern. That catches most of them, not all.
--skip REGEX        sessions in folders that match are left out altogether: no numbers, no text. So is every session that does not say where it ran.
--hex ...           all of the above as hex-coded JSON, for collect.py: no remote shell can garble it.

A session line:
  machine, tool, id, file, parent, folder, origin (you | helper | review | called | empty), client, start, end
  usage    [[hour, model, requests, fresh input, cache read, cache write, of which one-hour cache, output]]
  replies  the same with a reply id in front, for Claude Code: resumed sessions copy old replies, so make_report.py counts every id once
  unlisted [[hour, model, tokens]] requests that other tools' ledgers never see (Codex compacting a long context)
  messages [[time, characters, images, typed by you, text, id]]
  turns    [[end, milliseconds, finished]]      gaps [[start, seconds]] --idle minutes or more without a single line
  edits    [[id, file type, lines added, lines removed]]      calls {tool name: times}
Other lines: tool "codex-index" (thread titles, who started whom), "codex-empty" (a log without anything to count), "ccswitch" (CC Switch's ledger), "trace" (days Claude Code's own
statistics mention), {"error": ...} for whatever could not be read, and a last line "done" with the number of sessions left out.
Never ignore an error line, or an output without "done": both mean missing data.
"""
import argparse, collections, datetime as D, difflib, glob, hashlib, io, json, os, re, sqlite3, sys

try:
    from compression.zstd import ZstdFile          # Python 3.14+
    unzip = lambda h: ZstdFile(h)
except ImportError:
    try:
        import zstandard
        unzip = lambda h: io.BufferedReader(zstandard.ZstdDecompressor().stream_reader(h, read_across_frames=True), 1 << 20)
    except ImportError:
        unzip = None

HOME = os.path.expanduser('~')
C, dd = collections.Counter, collections.defaultdict

# ---------------------------------------------------------------- masking
SECRET = re.compile(
    r'(?i)((?:密码|口令|密钥)|(?:密码|口令|密钥|password|passwd|pwd|secret|api[_ -]?key|token|uuid)[^\n:：=是为]{0,8}(?:是|为|[:：=]|\s)\s*["\'`]?)(?=[\x21-\x7e]{4,})[\x21-\x7e]+'
    r'|(?<![A-Za-z0-9])(?:sk-[A-Za-z0-9_.-]{8,}|gh[pousr]_\w{20,}|github_pat_\w{20,}|AIza[A-Za-z0-9_-]{30,}|hf_\w{20,}|eyJ[A-Za-z0-9_-]{20,}\.[A-Za-z0-9_.-]{20,})'
    r'|(?<![A-Za-z0-9])(?=[A-Za-z0-9]*[A-Za-z])(?=[A-Za-z0-9]*\d)[A-Za-z0-9]{24,}(?![A-Za-z0-9])')


def random_looking(s):
    """Keys jump between capitals, small letters and digits at almost every step; names do not."""
    k = [(c.isupper(), c.islower(), c.isdigit()) for c in s]
    return sum(a != b for a, b in zip(k, k[1:])) > len(s) * .5


def mask(text):
    if A.text == 'none':
        return ''
    text = SECRET.sub(lambda m: (m.group(1) or '') + '***', text[:6000])
    text = re.sub(r'[A-Za-z0-9_+=-]{20,}', lambda m: '***' if random_looking(m.group()) else m.group(), text)
    return text if A.text == 'full' else text[:300]


# ---------------------------------------------------------------- one session
def iso(ms):
    return D.datetime.fromtimestamp(ms / 1000, D.timezone.utc).strftime('%Y-%m-%dT%H:%M:%S.000Z')


left_out = dict(matched=0, unplaced=0)


class Session:
    def __init__(self, tool, sid, file=None, folder=None, **more):
        self.r = dict(machine=A.machine, tool=tool, id=sid, file=file, folder=folder, parent=None, origin='you', client=None)
        self.r.update(more)
        self.use, self.calls, self.times = dd(lambda: [0] * 6), C(), []
        self.messages, self.edits, self.turns, self.gaps, self.replies = [], [], [], [], []
        self.path = ''

    def spend(self, ts, model, fresh, read, write, out, hour_write=0, requests=1):
        if inside(ts):
            self.times.append(ts)
            for i, v in enumerate((requests, fresh, read, write, hour_write, out)):
                self.use[(ts[:13], model or '?')][i] += v or 0

    def say(self, ts, text, images=0, yours=True, uid=None):
        if inside(ts):
            self.times.append(ts)
            text = text or ''
            self.messages.append([ts, len(text), images, yours, mask(text) if yours else '', uid])

    def print(self, **more):
        if not self.times or skip(self.r['folder'], self.path):
            return
        self.r.update(start=min(self.times), end=max(self.times), usage=[[*k, *v] for k, v in sorted(self.use.items())], replies=self.replies,
                      messages=self.messages, turns=self.turns, gaps=self.gaps, edits=self.edits, calls=dict(self.calls), **more)
        emit(self.r)


def inside(ts):
    return A.since <= ts < A.until


def skip(folder, path=''):
    """Shall this session be left alone? One that does not say where it ran cannot be judged, so then it is left alone as well."""
    if not A.skip:
        return False
    hit = any(A.skip.search(p.replace('\\', '/')) for p in (folder, path) if p)
    left_out['matched'] += hit
    left_out['unplaced'] += not hit and not folder
    return hit or not folder


def emit(r):
    print(json.dumps(r, ensure_ascii=False))


def kind_of(path):
    ext = os.path.splitext(path)[1].lower()
    return ext or '(none)'


# ---------------------------------------------------------------- Codex
LINE = re.compile(rb'"type":"(session_meta|turn_context|event_msg|response_item|token_usage_record)"')
PAYLOAD = re.compile(rb'"payload":\{"type":"([a-z_]+)"')
ITEM = re.compile(rb'"item":\{"type":"([A-Za-z]+)"')
STAMP = re.compile(rb'"timestamp":"([^"]{19})')
NAME = re.compile(rb'"name":"([^"]{1,80})"')
REQUEST = re.compile(r'##+ My request(?: for Codex)?:?\s*', re.I)  # editor plugins put open files and selections first
CARD = re.compile(r'<send_user_message_question_reply>\s*(\[.*?\])\s*</send_user_message_question_reply>', re.S)
INJECTED = ('<heartbeat>', '<codex_internal', '<environment_context', '<recommended_plugins', '# AGENTS.md', '<turn_aborted', '<external_codex',
            '<user_instructions', '<skill>', '<subagent_notification', '<INSTRUCTIONS', '<goal_context', '<system')  # sent as "user", typed by nobody


def codex_tokens(u):
    """[fresh, read, write, out, total]; Codex counts cached tokens inside input."""
    i, r, w, o = (u.get(k) or 0 for k in ('input_tokens', 'cached_input_tokens', 'cache_write_input_tokens', 'output_tokens'))
    return [max(i - r - w, 0), r, w, o, u.get('total_tokens') or i + o]


def codex_changes(uid, changes):
    rows = []
    for k, (path, c) in enumerate((changes or {}).items()):
        if not isinstance(c, dict):
            continue
        add = rem = 0
        if c.get('unified_diff'):
            for ln in c['unified_diff'].splitlines():
                add += ln.startswith('+') and not ln.startswith('+++')
                rem += ln.startswith('-') and not ln.startswith('---')
        elif isinstance(c.get('content'), str):
            n = len(c['content'].splitlines())
            add, rem = (0, n) if c.get('type') == 'delete' else (n, 0)
        rows.append([f'{uid}:{k}', kind_of(path), add, rem])
    return rows


def codex(path):
    s = Session('codex', None, os.path.basename(path))
    model = total = copied_until = before = None
    old_style, new_style, offered, patched = [], [], {}, set()
    broken = 0
    each, told = [], C()      # newer logs also list every request one by one: those missing from the running total are compactions
    unlisted = C()

    def ask(ts, text, images):
        text = REQUEST.split(text)[-1].strip()
        card = CARD.match(text)
        if card:  # the answer to an agent's question: a message of yours, but a picked option is not your own wording
            own = [x['answer'] for x in json.loads(card.group(1)) if x.get('answer') and x['answer'] not in offered.get(json.loads(x['questionItemId'])[1], ())]
            text = '\n'.join([*own, text[card.end():].strip()]).strip()
        return ts, text, images, not text.startswith(INJECTED)

    with open(path, 'rb') as h:
        if path.endswith('.zst') and not unzip:
            raise RuntimeError('compressed log: needs Python 3.14 or "pip install zstandard"')
        for line in (unzip(h) if path.endswith('.zst') else h):
            try:
                head = line[:420]
                at = STAMP.search(head[:120])
                ts = at.group(1).decode() if at else ''
                if ts >= A.until:
                    continue
                if ts:
                    now = D.datetime.fromisoformat(ts)
                    if before and (now - before).total_seconds() >= A.idle * 60 and ts >= A.since:
                        s.gaps.append([before.isoformat(), round((now - before).total_seconds())])
                    before = now
                m = LINE.search(head)
                if not m:
                    continue
                kind = m.group(1)
                p = PAYLOAD.search(head)
                p = p.group(1) if p else b''
                if copied_until and ts and ts <= copied_until and kind in (b'response_item', b'event_msg') and p != b'token_count':
                    continue  # a fork begins by writing down its parent's history again, all stamped with the moment of the fork
                if kind == b'session_meta':
                    if s.r['id']:
                        continue  # a fork repeats its parent's first line
                    d = json.loads(line)['payload']
                    src, thread = d.get('source'), d.get('thread_source')
                    origin = ('review' if thread == 'guardian_review' or isinstance(src, dict) and 'guardian' in json.dumps(src) else
                              'helper' if thread == 'subagent' or isinstance(src, dict) else
                              'empty' if thread == 'onboarding_checklist' else
                              'called' if src == 'exec' and d.get('originator') == 'codex_exec' else 'you')
                    s.r.update(id=d.get('id'), folder=d.get('cwd'), client=d.get('originator'), origin=origin, parent=d.get('parent_thread_id') or d.get('forked_from_id'))
                    if (d.get('forked_from_id') or thread == 'subagent') and d.get('timestamp'):
                        copied_until = (D.datetime.fromisoformat(d['timestamp'][:19]) + D.timedelta(seconds=2)).isoformat()
                elif kind == b'turn_context':
                    model = json.loads(line)['payload'].get('model') or model
                elif kind == b'token_usage_record':
                    d = json.loads(line)
                    if inside(ts) and not (copied_until and ts <= copied_until):
                        each.append((d['timestamp'], d['payload'].get('model') or model, codex_tokens(d['payload']['usage'])))
                elif p == b'token_count':
                    d = json.loads(line)
                    info = d['payload'].get('info')
                    if not info:
                        continue
                    new, last = codex_tokens(info['total_token_usage']), codex_tokens(info['last_token_usage'])
                    old, total = total, new
                    if copied_until and ts <= copied_until or old and new[4] == old[4]:
                        continue  # the parent's spending written down again, or the same total sent twice
                    told[last[4]] += 1
                    step = last if not old or new[4] < old[4] or new[4] - old[4] == last[4] or each else [max(a - b, 0) for a, b in zip(new, old)]
                    s.spend(d['timestamp'], model, *step[:4])
                elif ts < A.since:
                    continue
                elif kind == b'response_item':
                    if p in (b'function_call', b'custom_tool_call'):
                        n = NAME.search(head)
                        n = n.group(1).decode('utf-8', 'replace') if n else '?'
                        s.calls[n] += 1
                        if n == 'request_user_input_async':
                            d = json.loads(line)['payload']
                            asked = json.loads(d.get('arguments') or d.get('input') or '{}').get('questions') or []
                            offered[d.get('call_id')] = {o.get('label') if isinstance(o, dict) else o for q in asked for o in q.get('options') or []}
                elif p in (b'task_complete', b'turn_aborted'):
                    d = json.loads(line)
                    s.times.append(d['timestamp'])
                    s.turns.append([d['timestamp'], d['payload'].get('duration_ms') or 0, p == b'task_complete'])
                elif p == b'item_completed':
                    t = ITEM.search(line[:900])
                    t = t.group(1) if t else b''
                    if t == b'FileChange':
                        it = json.loads(line)['payload']['item']
                        if it.get('status') == 'completed' and it.get('id') not in patched:
                            patched.add(it.get('id'))
                            s.edits += codex_changes(it.get('id'), it.get('changes'))
                    elif t == b'UserMessage':
                        d = json.loads(line)
                        c = [x for x in d['payload']['item'].get('content') or [] if isinstance(x, dict)]
                        new_style.append(ask(d['timestamp'], '\n'.join(x['text'] for x in c if x.get('text')), sum('image' in str(x.get('type', '')).lower() for x in c)))
                elif p == b'user_message':
                    d = json.loads(line)
                    q = d['payload']
                    old_style.append(ask(d['timestamp'], q.get('message') or '', len(q.get('images') or []) + len(q.get('local_images') or [])))
                elif p == b'patch_apply_end':
                    q = json.loads(line)['payload']
                    if q.get('success') and q.get('call_id') not in patched:
                        patched.add(q.get('call_id'))
                        s.edits += codex_changes(q.get('call_id'), q.get('changes'))
            except ValueError:
                broken += line.endswith(b'\n')  # a last line without its end is a session still being written
    if broken:
        emit(dict(machine=A.machine, tool='codex', file=s.r['file'], error=f'{broken} damaged lines, whatever they held is missing'))
    if not s.r['id']:
        return
    for ts, m, u in each:
        if told[u[4]]:
            told[u[4]] -= 1
        else:  # compacting a long context: a request of its own that the running total leaves out
            unlisted[(ts[:13], m or '?')] += u[4]
            s.spend(ts, m, *u[:4])
    for m in new_style or old_style:
        s.say(*m)
    if s.times:
        s.print(unlisted=[[*k, v] for k, v in unlisted.items()])
    elif not skip(s.r['folder']):  # nothing to count, but the file is there: CC Switch's total for it is not a deleted session
        emit(dict(machine=A.machine, tool='codex-empty', file=s.r['file']))


def codex_index():
    """Codex names its threads and knows which one started which; some logs leave the parent out."""
    for home in homes('CODEX_HOME', '.codex'):
        for f in sorted(glob.glob(home + '/state_*.sqlite'))[-1:]:
            c = readonly(f)
            has = {t for (t,) in c.execute("select name from sqlite_master where type='table'")}
            folder = 'cwd' if 'threads' in has and 'cwd' in {r[1] for r in c.execute('pragma table_info(threads)')} else 'null'
            titles = c.execute(f'select id, title, {folder} from threads').fetchall() if 'threads' in has and A.text != 'none' else []
            emit(dict(machine=A.machine, tool='codex-index', titles={i: mask((t or '')[:400]) for i, t, p in titles if not (A.skip and (p is None or A.skip.search(p.replace('\\', '/'))))},
                      started=c.execute('select parent_thread_id, child_thread_id from thread_spawn_edges').fetchall() if 'thread_spawn_edges' in has else []))


# ---------------------------------------------------------------- Claude Code
PROGRAM = ('<wake', 'Continue from where you left off', '<relay', '<task-notification', '<command-', '<local-command', '[Request interrupted', '<system-reminder', '<bash-', 'Caveat:')
SETTING = re.compile(r'<command-name>/(model|autocompact|compact|effort|config|permissions|mcp|resume|rename|fast|theme|output-style|login|logout|clear)\b')
FORWARDED = re.compile(r'<message\b(?=[^>]*\bfrom="human")[^>]*\bid="([^"]+)"[^>]*>(.*?)</message>', re.S)  # typed by a person, delivered inside a wake-up notice


def claude_patch(res):
    """(path, added, removed) from an edit's result."""
    if not isinstance(res, dict) or not res.get('filePath'):
        return None
    lines = [ln for h in res.get('structuredPatch') or [] for ln in h.get('lines', [])]
    add, rem = sum(x.startswith('+') for x in lines), sum(x.startswith('-') for x in lines)
    if not lines and res.get('type') == 'create' and isinstance(res.get('content'), str):
        add = len(res['content'].splitlines())
    return (res['filePath'], add, rem) if lines or add else None


def claude_edit(name, i):
    """The same worked out from the call: a subagent's log leaves the result's patch out."""
    if name == 'Write':
        return i.get('file_path') or '', len((i.get('content') or '').splitlines()), 0
    d = list(difflib.unified_diff((i.get('old_string') or '').splitlines(), (i.get('new_string') or '').splitlines(), lineterm='', n=0))[2:]
    return i.get('file_path') or '', sum(x.startswith('+') for x in d), sum(x.startswith('-') for x in d)


def claude(path):
    name = os.path.basename(path)
    helper = 'subagents' in path.replace('\\', '/').split('/') or name.startswith('agent-')
    s = Session('claude', name[:-6], name)
    s.path = path
    best, called, ids, entry, broken = {}, {}, C(), C(), 0
    with open(path, 'rb') as h:
        for line in h:
            if b'"type":"assistant"' not in line and b'"type":"user"' not in line:
                continue
            try:
                d = json.loads(line)
            except ValueError:
                broken += line.endswith(b'\n')  # a last line without its end is a session still being written
                continue
            t, m, ts = d.get('type'), d.get('message'), d.get('timestamp') or ''
            if t not in ('assistant', 'user') or not isinstance(m, dict) or not inside(ts):
                continue
            s.times.append(ts)
            s.r['folder'] = s.r['folder'] or d.get('cwd')
            ids[d.get('sessionId')] += 1
            entry[d.get('entrypoint') or ''] += 1
            c = m.get('content')
            if t == 'assistant':
                for x in c if isinstance(c, list) else []:
                    if isinstance(x, dict) and x.get('type') == 'tool_use' and x.get('id') not in called:
                        called[x.get('id')] = (x.get('name'), x.get('input') or {})
                        s.calls[x.get('name') or '?'] += 1
                u = m.get('usage')
                if not u or m.get('model') == '<synthetic>':
                    continue
                write, hour = u.get('cache_creation_input_tokens') or 0, (u.get('cache_creation') or {}).get('ephemeral_1h_input_tokens') or 0
                row = [ts, m.get('model'), 1, u.get('input_tokens') or 0, u.get('cache_read_input_tokens') or 0, write, hour, u.get('output_tokens') or 0]
                old = best.get(m.get('id'))   # one reply is written as several lines; the last one has the full output count
                if not old or row[7] >= old[7]:
                    best[m.get('id')] = [old[0] if old else ts, *row[1:]]
                continue
            res = d.get('toolUseResult')
            results = [x for x in c if isinstance(x, dict) and x.get('type') == 'tool_result'] if isinstance(c, list) else []
            p = claude_patch(res)
            if p:
                s.edits.append([next((x.get('tool_use_id') for x in results), d.get('uuid')), kind_of(p[0]), p[1], p[2]])
            elif not isinstance(res, dict):
                for x in results:
                    n, i = called.get(x.get('tool_use_id'), (None, None))
                    if n in ('Edit', 'Write') and not x.get('is_error'):
                        f, add, rem = claude_edit(n, i)
                        s.edits.append([x['tool_use_id'], kind_of(f), add, rem])
            if d.get('isMeta') or d.get('isSidechain') or d.get('isCompactSummary') or helper:
                continue
            if isinstance(res, dict) and isinstance(res.get('answers'), dict):  # you answered its question card
                options = {o.get('label') for q in res.get('questions') or [] for o in q.get('options') or []}
                got = [x for a in res['answers'].values() for x in (a if isinstance(a, list) else [a]) if isinstance(x, str)]
                s.say(ts, '\n'.join(a for a in got if not set(a.split(', ')) <= options), uid=d.get('uuid'))
                continue
            if results:
                continue
            images = sum(isinstance(x, dict) and x.get('type') == 'image' for x in c) if isinstance(c, list) else 0
            text = ('\n'.join(x.get('text', '') for x in c if isinstance(x, dict) and x.get('type') == 'text') if isinstance(c, list) else c or '').strip()
            if text.startswith('<wake'):
                for i, x in FORWARDED.findall(text):
                    if x.strip():
                        s.say(ts, x.strip(), uid=i)
                continue
            args = re.search(r'<command-args>(.*?)</command-args>', text, re.S) if text.startswith('<command-') else None
            if args and args.group(1).strip() and not SETTING.search(text):  # a slash command with a request typed after it
                text = args.group(1).strip()
            sender = d.get('origin')
            sender = sender.get('kind') if isinstance(sender, dict) else sender
            yours = not text.startswith(PROGRAM) and sender in (None, 'human') and d.get('turnOrigin') in (None, 'human')
            s.say(ts, text, images, yours, d.get('uuid'))
    if broken:
        emit(dict(machine=A.machine, tool='claude', file=name, error=f'{broken} damaged lines, whatever they held is missing'))
    client = max(entry, key=entry.get) if entry else ''
    s.replies = [[k, *v] for k, v in best.items()]
    s.r.update(client=client or None, origin='helper' if helper else 'called' if client.startswith('sdk') else 'you', parent=max(ids, key=ids.get) if helper and ids else None)
    s.print()


def trace():
    """Days on which Claude Code's own statistics show conversations. Its transcripts are deleted after a while, these totals stay."""
    days = set()
    for home in homes('CLAUDE_CONFIG_DIR', '.claude'):
        if os.path.exists(home + '/stats-cache.json'):
            days |= {d['date'] for d in json.load(open(home + '/stats-cache.json', encoding='utf-8')).get('dailyActivity', []) if d.get('sessionCount')}
    if days:
        emit(dict(machine=A.machine, tool='trace', days=sorted(days)))


# ---------------------------------------------------------------- the others
def readonly(path):
    return sqlite3.connect('file:' + path.replace('\\', '/').replace('?', '%3f').replace('#', '%23') + '?mode=ro', uri=True, timeout=5)


def rows(path, tool, packed=False):
    """The JSON lines of a file. A damaged line is left out and reported; a last line without its end belongs to a session still being written."""
    broken = 0
    with open(path, 'rb') as h:
        for line in unzip(h) if packed else h:
            try:
                yield json.loads(line)
            except ValueError:
                broken += line.endswith(b'\n')
    if broken:
        emit(dict(machine=A.machine, tool=tool, file=os.path.basename(path), error=f'{broken} damaged lines, whatever they held is missing'))


def text_of(c):
    return c if isinstance(c, str) else '\n'.join(x.get('text', '') for x in c or [] if isinstance(x, dict))


def opencode():
    for f in {os.environ.get('XDG_DATA_HOME', HOME + '/.local/share') + '/opencode/opencode.db', HOME + '/.local/share/opencode/opencode.db'}:
        if os.path.exists(f):
            c = readonly(f)
            for sid, folder, parent in c.execute('select id, directory, parent_id from session_v2').fetchall():
                guard(opencode_chat, sid, folder, parent, c)


def opencode_chat(sid, folder, parent, c):
    s = Session('opencode', sid, folder=folder, parent=parent, origin='helper' if parent else 'you')
    for t, data in c.execute("select type, data from session_message where session_id=? and type in ('user','assistant')", (sid,)):
        d = json.loads(data)
        ts = iso(d['time']['created'])
        if t == 'user':
            s.say(ts, d.get('text'))
            continue
        k, m = d.get('tokens') or {}, d.get('model') or {}
        cache = k.get('cache') or {}
        s.spend(ts, f"{m.get('id')}@{m.get('providerID')}", k.get('input'), cache.get('read'), cache.get('write'), (k.get('output') or 0) + (k.get('reasoning') or 0))
    for (data,) in c.execute("select data from session_part where session_id=? and type='tool'", (sid,)):
        d = json.loads(data)
        n, state = d.get('tool') or d.get('name') or '?', d.get('state') or {}
        s.calls[n] += 1
        got = (state.get('metadata') or {}).get('answers') if n == 'question' else None
        if got:
            options = {o.get('label') for q in (state.get('input') or {}).get('questions') or [] for o in q.get('options') or []}
            at = d.get('time') or state.get('time') or {}
            s.say(iso(at.get('completed') or at.get('end') or at.get('created') or at.get('start')), '\n'.join(x for a in got for x in a if x not in options))
    s.print()


def dsh():
    found = {}  # one session can be stored in two log versions and in two homes: newest version, first home
    roots = [HOME + '/.dsh/sessions', *(p + '/dsh-desktop/harness/sessions' for p in APPDATA), *(f for f in A.folders if 'dsh' in f.lower())]
    for root in roots:
        for f in glob.glob(root + '/*/*/session.v*.jsonl*'):
            sid = os.path.basename(os.path.dirname(f))
            if sid not in found or (found[sid][0] == root and f > found[sid][1]):
                found[sid] = (root, f)
    for _, f in found.values():
        guard(dsh_chat, f)


def dsh_chat(f):
    sid = os.path.basename(os.path.dirname(f))
    if not f.endswith('.jsonl') and not unzip:
        raise RuntimeError('compressed log: needs Python 3.14 or "pip install zstandard"')
    s, cards = Session('dsh', sid, folder=os.path.basename(os.path.dirname(os.path.dirname(f)))), set()
    for d in rows(f, 'dsh', not f.endswith('.jsonl')):
        t, x = d.get('type'), d.get('data') or {}
        if t == 'session':
            s.r.update(origin='helper' if d.get('delegationDepth') else 'you', parent=d.get('parentSessionId') or d.get('parentId'))
        elif t == 'assistant/message':
            u = x.get('usage') or {}  # input leaves the cache out here
            s.spend(iso(d['time']), ((x.get('message') or {}).get('source') or {}).get('model'), u.get('inputTokens'), u.get('cacheReadTokens'), u.get('cacheWriteTokens'), u.get('outputTokens'))
        elif t == 'user/message':
            m = x.get('message') or x
            if (m.get('source') or {}).get('kind') in (None, 'user', 'human', 'prompt'):
                s.say(iso(d['time']), text_of(m.get('content')))
        elif t == 'tool/call':
            n = x.get('name') or (x.get('call') or {}).get('name') or '?'
            s.calls[n] += 1
            if n == 'ask_user_question':
                cards.add(x.get('callId'))
        elif t == 'tool/result' and (x.get('message') or {}).get('toolCallId') in cards:
            try:
                got = json.loads(x['message']['content'][0]['text'])['answers']
            except (ValueError, KeyError, IndexError, TypeError):
                continue  # closed without an answer
            s.say(iso(d['time']), '\n'.join(a['custom'] for a in got if a.get('custom')))
    s.print()


def varint(b, i):
    r = s = 0
    while True:
        x = b[i]
        i += 1
        r |= (x & 127) << s
        s += 7
        if x < 128:
            return r, i


def fields(b):
    """One level of a protobuf message: {field number: [values]}."""
    o, i = dd(list), 0
    while i < len(b):
        k, i = varint(b, i)
        w = k & 7
        if w == 0:
            v, i = varint(b, i)
        else:
            if w == 2:
                n, i = varint(b, i)
            else:
                n = 8 if w == 1 else 4
            v = b[i:i + n]
            i += n
        o[k >> 3].append(v)
    return o


def antigravity():
    """Its databases hold protobuf without a published layout; the field numbers below are deduced."""
    for app in ('antigravity-cli', 'antigravity'):
        base = f'{HOME}/.gemini/{app}'
        if not os.path.exists(base + '/conversation_summaries.db'):
            continue
        info = {a: b for a, *b in readonly(base + '/conversation_summaries.db').execute('select conversation_id, workspace_uris, last_modified_time, parent_conversation_id from conversation_summaries')}
        for f in glob.glob(base + '/conversations/*.db'):
            guard(antigravity_chat, f, app, *info.get(os.path.basename(f)[:-3], (None, None, None)))


def antigravity_chat(f, app, folder, changed, parent):
    sid = os.path.basename(f)[:-3]
    s = Session('antigravity', sid, folder=re.sub(r'[\[\]"]', '', folder or '') or None, client=app, parent=parent or None, origin='helper' if parent else 'you')
    stamp = str(changed)[:19].replace(' ', 'T') + '.000Z' if changed else iso(os.path.getmtime(f) * 1000)
    c, bad, replies = readonly(f), 0, []
    for kind, meta, body in c.execute('select step_type, metadata, step_payload from steps order by idx'):
        try:
            ts = iso(fields(fields(meta)[1][0])[1][0] * 1000)
        except Exception:
            ts = stamp
        if kind == 14:
            try:
                s.say(ts, fields(fields(body)[19][0])[2][0].decode())
            except Exception:
                s.say(ts, '')
        elif kind == 15:  # a reply; gen_metadata has one row for each, in the same order
            replies.append(ts)
    for i, (data,) in enumerate(c.execute('select data from gen_metadata order by idx').fetchall()):
        try:
            g = fields(fields(data)[1][0])
            u = fields(g[4][0])
            n = lambda k: u[k][0] if u.get(k) else 0
            s.spend(replies[i] if i < len(replies) else stamp, g[19][0].decode() if g.get(19) else '?', n(2), n(5), 0, n(3))
        except Exception:
            bad += 1
    if bad:
        emit(dict(machine=A.machine, tool='antigravity', file=sid, error=f'{bad} replies not understood, their tokens are missing'))
    s.print()


def gemini():
    for root in glob.glob(HOME + '/.gemini/tmp/*/chats'):
        for f in glob.glob(root + '/session-*.json') + glob.glob(root + '/session-*.jsonl') + glob.glob(root + '/*/*.jsonl'):  # the last kind: subagents, in a folder named after the session that started them
            guard(gemini_chat, f, os.path.dirname(root))


def gemini_chat(f, project):
    """Old files are one JSON document. Newer ones grow by a line per change, and a message is written again when something was added to it."""
    if f.endswith('.json'):
        with open(f, encoding='utf-8') as h:
            lines = [json.load(h)]
    else:
        lines = rows(f, 'gemini')
    about, said = {}, {}
    for d in lines:
        if 'id' in d and 'type' in d:
            said[d['id']] = d
            continue
        more = d.get('$set') or d  # "$rewindTo" takes messages back, but they have been paid for all the same
        about.update({k: more[k] for k in ('sessionId', 'kind') if more.get(k)})
        said.update({m.get('id') or i: m for i, m in enumerate(more.get('messages') or [])})
    try:
        folder = open(project + '/.project_root', encoding='utf-8').read().strip()
    except OSError:
        folder = os.path.basename(project)
        folder = None if re.fullmatch(r'[0-9a-f]{64}', folder) else folder
    helper = about.get('kind') == 'subagent'
    s = Session('gemini', about.get('sessionId') or os.path.basename(f), folder=folder, origin='helper' if helper else 'you', parent=os.path.basename(os.path.dirname(f)) if helper else None)
    for m in said.values():
        text = text_of(m.get('displayContent') or m.get('content'))
        if m['type'] == 'user' and not helper and not text.startswith(('<session_context', '<hook_context')):
            s.say(m['timestamp'], text)
        k = m.get('tokens')
        if k:  # input includes the cache here, output leaves the thinking out
            s.spend(m['timestamp'], m.get('model'), (k.get('input') or 0) - (k.get('cached') or 0) + (k.get('tool') or 0), k.get('cached'), 0, (k.get('output') or 0) + (k.get('thoughts') or 0))
        for t in m.get('toolCalls') or []:
            s.calls[t.get('name') or '?'] += 1
    s.print()


def qwen(f):
    """Qwen Code: a line per record, Gemini's message format, token counts on every reply."""
    helper = os.path.basename(f).startswith('agent-')
    s = Session('qwen', os.path.basename(f)[:-6], parent=os.path.basename(os.path.dirname(f)) if helper else None, origin='helper' if helper else 'you')
    for d in rows(f, 'qwen'):
        if d.get('forkedFrom'):
            continue  # a branch begins with a copy of the session it came from
        ts, parts, u = d.get('timestamp') or '', [x for x in (d.get('message') or {}).get('parts') or [] if isinstance(x, dict)], d.get('usageMetadata')
        s.r['folder'] = s.r['folder'] or d.get('cwd')
        if d.get('type') == 'user':
            if not helper and not d.get('isSidechain') and d.get('subtype') in (None, 'mid_turn_user_message') and d.get('provenance') in (None, 'real_user'):
                s.say(ts, text_of(parts), sum('inlineData' in x for x in parts), uid=d.get('uuid'))
        elif d.get('type') == 'assistant':
            if u:
                asked, cached = u.get('promptTokenCount') or 0, u.get('cachedContentTokenCount') or 0
                s.spend(ts, d.get('model'), asked - cached, cached, 0, max((u.get('totalTokenCount') or 0) - asked, u.get('candidatesTokenCount') or 0))
            for x in parts:
                if x.get('functionCall'):
                    s.calls[x['functionCall'].get('name') or '?'] += 1
    s.print()


def kimi():
    for home in homes('KIMI_SHARE_DIR', '.kimi'):
        try:
            with open(home + '/kimi.json', encoding='utf-8') as h:
                known = {hashlib.md5(w['path'].encode()).hexdigest(): w['path'] for w in json.load(h).get('work_dirs') or []}
        except (OSError, ValueError):
            known = {}
        seen = set()
        for f in sorted(glob.glob(home + '/sessions/*/*/wire.jsonl'), key=os.path.getmtime):
            guard(kimi_chat, f, known, seen)


def kimi_chat(f, known, seen):
    """Kimi CLI: a log of events. A forked session starts with a copy of the old one's events, time stamps included. The model is not written down."""
    *_, place, sid, _ = f.replace('\\', '/').split('/')
    s = Session('kimi', sid, sid, folder=known.get(place))
    for d in rows(f, 'kimi'):
        event, moment = d.get('message') or {}, d.get('timestamp')
        copy = (moment, json.dumps(event, sort_keys=True))
        if not moment or copy in seen:
            continue
        seen.add(copy)
        ts, yours = iso(moment * 1000), event.get('type') in ('TurnBegin', 'SteerInput')
        while event.get('type') == 'SubagentEvent':
            event = event['payload'].get('event') or {}
        body = event.get('payload') or {}
        if yours:
            said = body.get('user_input')
            s.say(ts, text_of(said), sum('image' in str(x.get('type')) for x in said if isinstance(x, dict)) if isinstance(said, list) else 0)
        elif event.get('type') == 'StatusUpdate' and body.get('token_usage'):
            u = body['token_usage']
            s.spend(ts, None, u.get('input_other'), u.get('input_cache_read'), u.get('input_cache_creation'), u.get('output'))
        elif event.get('type') == 'ToolCall':
            s.calls[(body.get('function') or {}).get('name') or '?'] += 1
    s.print()


def openclaw():
    for f in glob.glob(HOME + '/.openclaw/agents/*/sessions/*.jsonl*'):
        guard(openclaw_chat, f)


def openclaw_chat(f):
    s, last = Session('openclaw', os.path.basename(f).split('.')[0]), None
    for d in rows(f, 'openclaw'):
        m, ts = d.get('message') or {}, d.get('timestamp')
        if m.get('role') == 'user':
            text = re.sub(r'(Conversation info|Sender) \(untrusted metadata\):\s*```json.*?```|^\[[^\]]*UTC\]', '', text_of(m.get('content')), flags=re.S | re.M).strip()
            now = D.datetime.fromisoformat(ts[:19])
            if text and 'A new session was started via' not in text and not (last and last[0] == text and (now - last[1]).total_seconds() <= 3):  # a retry writes it down again
                s.say(ts, text)
                last = text, now
        elif m.get('role') == 'assistant':
            u = m.get('usage') or {}
            if u.get('totalTokens'):
                s.spend(ts, m.get('model'), u.get('input'), u.get('cacheRead'), u.get('cacheWrite'), u.get('output'))
            for x in m.get('content') or []:
                if isinstance(x, dict) and x.get('type') == 'toolCall':
                    s.calls[x.get('name') or '?'] += 1
    s.print()


def ccswitch():
    """CC Switch keeps its own daily totals, also for sessions that were deleted since."""
    f = HOME + '/.cc-switch/cc-switch.db'
    if not os.path.exists(f):
        return
    c = readonly(f)
    has = {t for (t,) in c.execute("select name from sqlite_master where type='table'")}
    r = dict(machine=A.machine, tool='ccswitch', days=[], logs=[], twice=[], files=[])
    lo, hi = (int(D.datetime.fromisoformat(t + '+00:00').timestamp()) for t in (A.since, A.until))
    if 'usage_daily_rollups' in has:
        r['days'] = c.execute('select date, app_type, model, sum(request_count), sum(input_tokens), sum(cache_read_tokens), sum(cache_creation_tokens), sum(output_tokens) from usage_daily_rollups group by 1,2,3').fetchall()
    if 'proxy_request_logs' in has:
        r['logs'] = c.execute("select strftime('%Y-%m-%dT%H', created_at, 'unixepoch'), app_type, model, count(*), sum(input_tokens), sum(cache_read_tokens), sum(cache_creation_tokens), sum(output_tokens)"
                              ' from proxy_request_logs where created_at >= ? and created_at < ? group by 1,2,3', (lo, hi)).fetchall()
    twice = {}  # dozens of requests of one session within one second: a forked log read in together with its parent's history
    for b in glob.glob(HOME + '/.cc-switch/backups/*.db') + [f]:
        try:
            twice.update({(s, t, m): (t, m, *v) for s, t, m, *v in readonly(b).execute(
                'select session_id, created_at, model, count(*), sum(input_tokens - cache_read_tokens), sum(cache_read_tokens), sum(cache_creation_tokens), sum(output_tokens) from proxy_request_logs'
                " where app_type='codex' and session_id is not null and created_at >= ? and created_at < ? group by 1, 2, 3 having count(*) >= 15", (lo, hi))})
        except sqlite3.Error:
            pass  # an old backup without this table
    r['twice'] = list(twice.values())
    if 'session_log_sync' in has:  # the logs it has read, to tell which are gone now
        r['files'] = [[os.path.basename(p.replace('\\', '/')), t] for p, t in c.execute("select file_path, last_modified from session_log_sync where file_path like '%rollout-%'")]
    emit(r)


# ---------------------------------------------------------------- where to look
APPDATA = [p for p in (os.environ.get('APPDATA'), HOME + '/Library/Application Support', os.environ.get('XDG_CONFIG_HOME', HOME + '/.config')) if p]


def homes(variable, usual):
    seen = []
    for p in (os.environ.get(variable), f'{HOME}/{usual}'):
        if p and os.path.isdir(p) and not any(os.path.samefile(p, q) for q in seen):
            seen.append(p)
    return seen


def reader_for(path):
    """Told by content: Claude Code and Qwen Code write nearly the same lines, but only Qwen Code's messages consist of "parts"."""
    try:
        with open(path, 'rb') as h:
            head = h.read(60000)
    except OSError:
        return None
    if b'"sessionId"' in head and any(k in head for k in (b'"parentUuid"', b'"leafUuid"', b'"userType"')):
        return qwen if re.search(rb'"message":\{"(role":"\w+",")?parts"', head) else claude


def big_logs():
    """Codex, Claude Code and Qwen Code sessions, biggest first so that the shares take equally long."""
    known = [(p, 'codex') for h in homes('CODEX_HOME', '.codex') for p in (h + '/sessions', h + '/archived_sessions')]
    known += [(p, 'claude') for p in [h + '/projects' for h in homes('CLAUDE_CONFIG_DIR', '.claude')] + [HOME + '/.config/claude/projects']]
    known += [(p, 'qwen') for h in homes('QWEN_HOME', '.qwen') for p in (h + '/projects', h + '/tmp')]
    known += [(p, None) for p in [q + '/Claude/local-agent-mode-sessions' for q in APPDATA] + A.folders]
    found = {}
    for root, kind in known:
        for d, _, names in os.walk(os.path.expanduser(root)):
            for n in names:
                f = os.path.join(d, n)
                if n.startswith('rollout-') and '.jsonl' in n and kind in ('codex', None):
                    found[os.path.realpath(f)] = codex
                elif n.endswith('.jsonl') and kind != 'codex':
                    found[os.path.realpath(f)] = claude if kind == 'claude' else reader_for(f)
    return sorted(((f, reader) for f, reader in found.items() if reader), key=lambda x: (-os.path.getsize(x[0]), x[0]))


def guard(fn, *args):
    try:
        fn(*args)
    except Exception as e:
        emit(dict(machine=A.machine, tool=fn.__name__.replace('_chat', ''), file=os.path.basename(args[0]) if args else None, error=repr(e)[:200]))


def main():
    global A
    a = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    a.add_argument('--machine', required=True)
    a.add_argument('--since', required=True)
    a.add_argument('--until', required=True)
    a.add_argument('--part', default='0/1')
    a.add_argument('--idle', type=float, default=45)
    a.add_argument('--text', choices=('none', 'start', 'full'), default='start')
    a.add_argument('--skip', type=lambda x: re.compile(x, re.I) if x else None)
    a.add_argument('folders', nargs='*')
    A = a.parse_args(json.loads(bytes.fromhex(sys.argv[2])) if sys.argv[1:2] == ['--hex'] else None)
    A.since, A.until = A.since[:19], A.until[:19]
    sys.stdout.reconfigure(encoding='utf-8')
    i, n = map(int, A.part.split('/'))
    for f, reader in big_logs()[i::n]:
        guard(reader, f)
    if i == 0:
        for fn in (codex_index, trace, opencode, dsh, antigravity, gemini, kimi, openclaw, ccswitch):
            guard(fn)
    emit(dict(machine=A.machine, tool='done', part=A.part, **left_out))


main()
