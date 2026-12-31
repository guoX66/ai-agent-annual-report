"""Merge logs/*.jsonl into two files.   python make_report.py PROJECT

  report.json   what the page may see: numbers, dates and topic names. No wording, folder, host name or account
  detail.json   every session with its folder, topic and first lines, for finding stories and for checking. Stays on this PC

The counting rules and every field are explained in references/counting.md. Times are in the time zone of config.json.
PROJECT/extra.py may add figures of its own: a function extra(report, data) whose result becomes report.json's "extra".
"""
import collections, datetime as D, glob, json, os, re, runpy, sys

C, dd = collections.Counter, collections.defaultdict
TOOLS = {'antigravity': ('Antigravity', 'Google'), 'claude': ('Claude Code', 'Anthropic'), 'codex': ('Codex', 'OpenAI'), 'dsh': ('DSH', 'DeepSeek'), 'gemini': ('Gemini CLI', 'Google'),
         'kimi': ('Kimi CLI', 'Moonshot AI'), 'openclaw': ('OpenClaw', 'open source'), 'opencode': ('OpenCode', 'open source'), 'qwen': ('Qwen Code', 'Alibaba')}
LANGUAGES = {'.py': 'Python', '.ipynb': 'Python', '.js': 'JavaScript', '.mjs': 'JavaScript', '.cjs': 'JavaScript', '.jsx': 'JavaScript', '.ts': 'TypeScript', '.tsx': 'TypeScript',
             '.md': 'Markdown', '.html': 'HTML', '.css': 'CSS', '.scss': 'CSS', '.json': 'JSON', '.yml': 'YAML', '.yaml': 'YAML', '.sh': 'Shell', '.ps1': 'PowerShell', '.psm1': 'PowerShell',
             '.java': 'Java', '.kt': 'Kotlin', '.go': 'Go', '.rs': 'Rust', '.c': 'C', '.h': 'C', '.cpp': 'C++', '.hpp': 'C++', '.cc': 'C++', '.cs': 'C#', '.swift': 'Swift', '.rb': 'Ruby',
             '.php': 'PHP', '.vue': 'Vue', '.sql': 'SQL', '.tex': 'LaTeX', '.r': 'R', '.m': 'MATLAB', '.lua': 'Lua', '.dart': 'Dart'}
NOT_MODELS = re.compile(r'^(\?|none|auto|auto-.*|.*-auto-review)$')  # routers and stand-ins


def base(model):
    """A dated build counts as the model itself; other endings to ignore are listed in config.json."""
    return ENDINGS.sub('', model.split('@')[0].split('/')[-1].lower())


def time_zone(name):
    if isinstance(name, (int, float)):
        return D.timezone(D.timedelta(hours=name))
    try:
        from zoneinfo import ZoneInfo
        return ZoneInfo(name)
    except Exception:
        sys.exit(f'Python knows no time zone "{name}" here. Write the offset in hours in config.json instead, e.g. "timezone": 8')


if len(sys.argv) < 2 or sys.argv[1].startswith('-'):
    sys.exit(__doc__)
project = sys.argv[1]
P = lambda *a: os.path.join(project, *a)
conf = json.load(open(P('config.json'), encoding='utf-8'))
prices = json.load(open(P('prices.json'), encoding='utf-8')) if os.path.exists(P('prices.json')) else {'models': {}}
ZONE, YEAR = time_zone(conf['timezone']), str(conf['year'])
about = json.load(open(P('logs', 'about.json'), encoding='utf-8')) if os.path.exists(P('logs', 'about.json')) else {}
read_at = about.get('read_at')
ENDINGS = re.compile(r'(-20\d{6}|\[1m\]' + (f"|{conf['model_endings']}" if conf.get('model_endings') else '') + r')$', re.I)
sys.stdout.reconfigure(encoding='utf-8')


changed = [k for k, v in (about.get('settings') or {}).items() if conf.get(k) != v]
changed += [f"{m['id']} 这台机器" for m in conf['machines'] if 'machines' in about and about['machines'].get(m['id']) != [m.get('ssh'), m.get('folders') or []]]
if changed:
    sys.exit(f"config.json 的 {'、'.join(changed)} 改过了，要重读日志才生效。先重跑 collect.py")


def pattern(key):
    return re.compile(conf[key], re.I) if conf.get(key) else None


def local(ts):
    return D.datetime.fromisoformat((ts[:19] if len(ts) >= 19 else ts + ':00:00') + '+00:00').astimezone(ZONE)


day = lambda t: t.strftime('%Y-%m-%d')
folder_name = lambda p: re.sub(r'[\[\]"]', '', p or '?').replace('\\', '/').rstrip('/').split('/')[-1] or '?'

# ---------------------------------------------------------------- read, keep the fullest copy of every session
records, extra, problems, listed, unlisted = {}, dd(list), [], {m['id'] for m in conf['machines']}, set()
for f in sorted(glob.glob(P('logs', '*.jsonl'))):
    for line in open(f, encoding='utf-8'):
        r = json.loads(line)
        if r['machine'] not in listed:
            unlisted.add(r['machine'])  # read earlier, taken out of config.json since
        elif 'error' in r:
            problems.append(f"{r['machine']} {r['tool']} {r.get('file') or ''}: {r['error']}")
        elif 'origin' not in r:
            extra[r['tool']].append(r)
        else:  # backups, copies on other machines and compressed copies repeat whole sessions
            key = r['tool'], (r['file'] or '').split('.jsonl')[0] or r['id']
            size = sum(u[2] for u in r['usage']) + len(r['replies']), len(r['messages'])
            if key not in records or size > records[key][0]:
                records[key] = size, r
# smallest first: what a resumed session copied belongs to the session it was copied from
records = sorted((r for _, r in records.values()), key=lambda r: (len(r['messages']) + len(r['replies']), r['start'], r['id']))
bots, called, mine, ignored = pattern('bots'), pattern('called'), pattern('mine'), tuple(conf.get('ignore') or ())


def kind_of(r):
    """you: you typed in it. helper / review: started by the same agent. called: run by a script or another agent. bot: something that runs by itself. empty: opened, nothing said."""
    text = f"{r['tool']} {r['client'] or ''} {r['folder'] or ''}"
    if bots and bots.search(text):
        return 'bot'
    if r['origin'] in ('helper', 'review', 'empty'):
        return r['origin']
    if called and called.search(text):
        return 'called'
    if r['origin'] == 'called' and mine and mine.search(text):
        return 'you'
    return r['origin']


# ---------------------------------------------------------------- usage: (tool, machine, day, hour, model, requests, fresh, read, write, one-hour write, out, filled in)
use, sessions, messages, turns, seen, replies = [], [], {}, [], dd(C), {}
edits, languages, parent, logs_read = {}, C(), {}, dd(set)
tokens = lambda u: u[6] + u[7] + u[8] + u[10]


def awake(end, ms, gaps):
    """A turn's length without the long silences inside it (idle_minutes)."""
    b, lost = local(end), 0
    a = b - D.timedelta(milliseconds=ms)
    for start, sec in gaps:
        g = local(start)
        lost += max((min(b, g + D.timedelta(seconds=sec)) - max(a, g)).total_seconds(), 0)
    return max(ms - lost * 1000, 0)


for r in extra['codex-empty']:
    logs_read[r['machine']].add(r['file'].split('.jsonl')[0])
for r in records:
    tool, machine, kind = r['tool'], r['machine'], kind_of(r)
    if ignored and r['id'].startswith(ignored):
        kind = 'empty'
    if tool == 'codex':
        logs_read[machine].add(r['file'].split('.jsonl')[0])
    spent = 0
    for hour, model, n, *v in r['usage']:
        t = local(hour)
        row = (tool, machine, day(t), t.hour, model, n, *v, False)
        use.append(row)
        spent += tokens(row)
        seen[(machine, tool, day(t))][model] += tokens(row)
    for hour, model, n in r.get('unlisted') or []:  # CC Switch never saw these, so they must not hide what it did see
        seen[(machine, tool, day(local(hour)))][model] -= n
    for x in r['replies']:
        if x[0] not in replies or x[8] > replies[x[0]][0][8]:
            replies[x[0]] = x, machine, r['id']
    if kind != 'review':
        for uid, ext, add, rem in r['edits']:
            if (tool, uid) not in edits:
                edits[(tool, uid)] = add, rem
                languages[LANGUAGES.get(ext, '')] += add
    if r['parent'] and kind != 'you':
        parent[r['id']] = r['parent']
    yours = [m for m in r['messages'] if m[3]]
    if kind in ('helper', 'review', 'called') and not r['usage'] and not r['turns'] and not r['calls'] and len(r['replies']) < (2 if kind == 'helper' else 1):
        continue  # written down, but nothing came of it
    if kind == 'you':
        for m in yours:  # a resumed session repeats old messages: same id, or same moment and length
            key = m[5] or (tool, machine, m[0], m[1], m[2], m[4])
            if key not in messages or m[0] < messages[key][2]:
                messages[key] = tool, machine, m[0], m[1], m[2], m[4], r['id']
        turns += [(tool, machine, r['id'], t[0], t[1], awake(t[0], t[1], r['gaps'])) for t in r['turns']]
    sessions.append(dict(tool=tool, machine=machine, kind=kind, id=r['id'], start=r['start'], end=r['end'], folder=r['folder'], messages=len(yours) if kind == 'you' else 0,
                         tokens=spent, hint=' '.join(m[4][:300] for m in yours[:3])))
own = C()
for x, machine, sid in replies.values():
    t = local(x[1])
    row = ('claude', machine, day(t), t.hour, x[2], *x[3:], False)
    use.append(row)
    own[sid] += tokens(row)
    seen[(machine, 'claude', day(t))][x[2]] += tokens(row)
for s in sessions:
    if s['tool'] == 'claude':
        s['tokens'] += own[s['id']]  # every reply belongs to one session, also when a resumed session copied it
messages = sorted(messages.values(), key=lambda m: m[2])
said_in = C(m[6] for m in messages)
for s in sessions:
    s['messages'] = said_in[s['id']] if s['kind'] == 'you' else 0
    if s['kind'] == 'you' and not s['messages']:
        s['kind'] = 'empty'

# ---------------------------------------------------------------- sessions deleted since: CC Switch still has their totals
for r in extra['ccswitch'] if not conf.get('skip') else ():  # a ledger cannot tell the folders apart that you want left out
    book = dd(lambda: [0] * 5)
    app_of = lambda a: 'claude' if a.startswith('claude') else a
    for d, app, model, *v in r['days']:
        if d[:4] == YEAR and d <= (read_at or d)[:10]:
            book[(app_of(app), d, model)] = [a + (b or 0) for a, b in zip(book[(app_of(app), d, model)], v)]
    for hour, app, model, n, fresh, read, write, out in r['logs']:
        fresh = max((fresh or 0) - (read or 0), 0) if app == 'codex' else fresh  # its Codex rows count cached tokens inside input
        k = app_of(app), day(local(hour)), model
        book[k] = [a + (b or 0) for a, b in zip(book[k], (n, fresh, read, write, out))]
    for t, model, *v in r['twice']:
        k = 'codex', day(D.datetime.fromtimestamp(t, ZONE)), model
        if k in book:
            book[k] = [max(a - (b or 0), 0) for a, b in zip(book[k], v)]
    gone = [(f[8:18], day(D.datetime.fromtimestamp(t / (1e9 if t > 1e15 else 1e3 if t > 1e11 else 1), ZONE))) for f, t in r['files'] if f.split('.jsonl')[0] not in logs_read[r['machine']]]
    for (app, d, model), v in book.items():
        missing = sum(v[1:]) - seen[(r['machine'], app, d)][model]
        if missing > 0 and (app == 'claude' or app == 'codex' and any(a <= d <= b for a, b in gone)):  # Codex: only while a log that is gone now was running
            n, fresh, read, write, out = (round(x * missing / sum(v[1:])) for x in v)
            use.append((app, r['machine'], d, None, model, n, fresh, read, write, 0, out, True))

# ---------------------------------------------------------------- topics: a helper works on whatever its starter works on
titles = {}
for r in extra['codex-index']:
    titles.update(r['titles'])
    for up, down in r['started']:
        parent.setdefault(down, up)


def root(sid):
    path = set()
    while sid in parent and sid not in path:
        path.add(sid)
        sid = parent[sid]
    return sid


rules = [(t['name'], re.compile(t['folder'], re.I) if t.get('folder') else None, re.compile(t['words'], re.I) if t.get('words') else None) for t in conf.get('topics') or []]
first = {}
for s in sorted(sessions, key=lambda s: s['start']):
    first.setdefault(s['id'], s)
other = conf.get('other') or '其他'


def topic(s):
    top = root(s['id'])
    pin = next((n for k, n in (conf.get('pins') or {}).items() if top.startswith(k)), None)
    if pin:
        return pin
    a = first.get(top, s)
    text = f"{titles.get(top, '')} {a['hint']}"
    return next((n for n, f, w in rules if f and f.search((a['folder'] or '').replace('\\', '/')) or w and w.search(text)), other)


for s in sessions:
    s['topic'] = topic(s)
of = {s['id']: s['topic'] for s in sessions}
topics = dd(lambda: dict(tokens=0, messages=0, chats=set(), by=C(), days=[]))
for s in sessions:
    if s['kind'] == 'review':
        continue
    q = topics[s['topic']]
    q['tokens'] += s['tokens']
    q['by'][s['tool']] += s['tokens']
    q['days'] += [day(local(s['start'])), day(local(s['end']))]
    if s['kind'] == 'you':
        q['chats'].add(s['id'])
for m in messages:
    topics[of.get(m[6], other)]['messages'] += 1

# ---------------------------------------------------------------- numbers for the page
machine_name = {m['id']: m['name'] for m in conf['machines']}
machine_name.setdefault('local', 'this PC')
mt = [(local(m[2]), m) for m in messages]
yours, worked = {day(t) for t, _ in mt}, {u[2] for u in use if u[5] > 0}
traces = {d for r in extra['trace'] for d in r['days'] if d[:4] == YEAR and not conf.get('skip')}
faded = traces - yours  # Claude Code's own statistics show a conversation, its text is deleted


def run(days):
    """[length, first, last] of the longest stretch without a day missing."""
    best = now = []
    for d in sorted(days):
        now = now + [d] if now and D.date.fromisoformat(d) - D.date.fromisoformat(now[-1]) == D.timedelta(1) else [d]
        best = now if len(now) > len(best) else best
    return [len(best), best[0], best[-1]] if best else None


def away(days):
    best, days = None, sorted(days)
    for a, b in zip(days, days[1:]):
        n = (D.date.fromisoformat(b) - D.date.fromisoformat(a)).days - 1
        if n > (best[0] if best else 0):
            best = [n, str(D.date.fromisoformat(a) + D.timedelta(1)), str(D.date.fromisoformat(b) - D.timedelta(1))]
    return best


SHORT = conf.get('short_message', 8)
sums = dict(tokens=sum(map(tokens, use)), input=sum(u[6] for u in use), cached=sum(u[7] for u in use), cache_write=sum(u[8] for u in use), output=sum(u[10] for u in use),
            requests=sum(u[5] for u in use), messages=len(messages), characters=sum(m[3] for m in messages), images=sum(m[4] for m in messages),
            chats=len({s['id'] for s in sessions if s['kind'] == 'you'}), restored=sum(tokens(u) for u in use if u[11]))
days = dd(lambda: dict(messages=0, requests=0, tokens=C()))
by_hour = dict(person=[0] * 24, agents=[0] * 24)
for u in use:
    days[u[2]]['requests'] += u[5]
    days[u[2]]['tokens'][u[0]] += tokens(u)
    if u[3] is not None:
        by_hour['agents'][u[3]] += u[5]
for t, _ in mt:
    days[day(t)]['messages'] += 1
    by_hour['person'][t.hour] += 1
for d in faded:
    days[d]['trace'] = True
night = lambda t: ((t.hour - 5) % 24) * 60 + t.minute  # an evening ends at five in the morning
tools = []
for k in sorted({u[0] for u in use} | {m[0] for m in messages}):
    rows, said = [u for u in use if u[0] == k], [t for t, m in mt if m[0] == k]
    seen_on = sorted({u[2] for u in rows} | {day(t) for t in said})
    tools.append(dict(id=k, name=TOOLS.get(k, (k, ''))[0], maker=TOOLS.get(k, ('', ''))[1], first=seen_on[0], last=seen_on[-1], days=len({day(t) for t in said} | (faded if k == 'claude' else set())), working_days=len({u[2] for u in rows if u[5]} | (faded if k == 'claude' else set())),
                      tokens=sum(map(tokens, rows)), requests=sum(u[5] for u in rows), messages=len(said), chats=len({s['id'] for s in sessions if s['tool'] == k and s['kind'] == 'you'}),
                      machines=[machine_name.get(m, m) for m, _ in C(u[1] for u in rows).most_common()]))
tools.sort(key=lambda t: -t['tokens'])

# list prices per million tokens: [input, cached, cache write, output, one-hour cache write (optional)]
paid, covered, by_model = C(), 0, dd(lambda: [0, 0])
for u in use:
    m = base(u[4])
    by_model[m][0] += tokens(u)
    by_model[m][1] += u[5]
    if m in prices['models']:
        a, b, c, d, *e = prices['models'][m]
        paid[m] += (u[6] * a + u[7] * b + (u[8] - u[9]) * c + u[9] * (e[0] if e else c) + u[10] * d) / 1e6
        covered += tokens(u)
models = [dict(name=m, tokens=n, requests=q, cost=round(paid[m], 2) if m in paid else None) for m, (n, q) in sorted(by_model.items(), key=lambda x: -x[1][0]) if not NOT_MODELS.match(m)]
kinds = C((s['kind'], s['tool']) for s in {(s['tool'], s['id'], s['kind']): s for s in sessions}.values())
per_tool = lambda k: dict(C({t: n for (a, t), n in kinds.items() if a == k}).most_common())
langs = C({n or other: v for n, v in languages.items() if v > 0})
machines = dd(lambda: dict(tokens=0, requests=0, tools=C()))
for u in use:
    q = machines[machine_name.get(u[1], u[1])]
    q['tokens'] += tokens(u)
    q['requests'] += u[5]
    q['tools'][u[0]] += tokens(u)
said = [m[5].strip() for m in messages if m[5].strip()]
whole = C(re.sub(r'[\s。.!！~～]+$', '', t).lower() for t in said if len(t) <= 24)
clock = lambda t: t.strftime('%Y-%m-%dT%H:%M')
longest = max(turns, key=lambda t: t[5], default=None)
opening = mt[0] if mt else None
report = dict(
    about=dict(year=conf['year'], zone=str(conf['timezone']), first=min(days), last=max(days), read_at=read_at, precision='minute', machines=len({u[1] for u in use}), models=len(models),
               first_message=dict(at=clock(opening[0]), tool=opening[1][0]) if opening else None),
    sum=sums,
    person=dict(days=len(yours | faded), streak=run(yours | faded), absence=away(yours | faded), busiest=list(C(day(t) for t, _ in mt).most_common(1)[0]) if mt else None,
                latest=clock(max(mt, key=lambda x: night(x[0]))[0]) if mt else None, earliest=clock(min(mt, key=lambda x: night(x[0]))[0]) if mt else None,
                by_weekday=[C(t.weekday() for t, _ in mt)[i] for i in range(7)], by_hour=by_hour['person']),
    agents=dict(days=len(worked | faded), streak=run(worked | faded), by_hour=by_hour['agents'],
                longest_turn=dict(start=clock(local(longest[3]) - D.timedelta(milliseconds=longest[4])), end=clock(local(longest[3])), hours=round(longest[5] / 3.6e6, 1), tool=longest[0]) if longest else None),
    tools=tools, days={d: dict(v, tokens=dict(v['tokens'].most_common())) for d, v in sorted(days.items())},
    months=[dict(month=f'{i:02d}', messages=sum(t.month == i for t, _ in mt), tokens=dict(C({k: sum(tokens(u) for u in use if u[0] == k and u[2][5:7] == f'{i:02d}') for k in sorted({u[0] for u in use})}).most_common())) for i in range(1, 13)],
    models=models, topics=sorted((dict(name=n, tokens=q['tokens'], messages=q['messages'], chats=len(q['chats']), tools=dict(q['by'].most_common()), first=min(q['days'], default=None), last=max(q['days'], default=None)) for n, q in topics.items()), key=lambda q: -q['tokens']),
    started={k: per_tool(k) for k in ('helper', 'review', 'called', 'bot')},
    cost=dict(total=round(sum(paid.values())), covered=round(covered / sums['tokens'], 4) if sums['tokens'] else 0, checked=prices.get('checked'), currency=prices.get('currency', 'USD')),
    code=dict(edits=len(edits), added=sum(a for a, _ in edits.values()), removed=sum(b for _, b in edits.values()), languages=[[n, v] for n, v in langs.most_common()]),
    machines=sorted((dict(name=n, tokens=q['tokens'], requests=q['requests'], tools=dict(q['tools'].most_common())) for n, q in machines.items()), key=lambda q: -q['tokens']),
    words=[[w, sum(w.lower() in t.lower() for t in said)] for w in conf.get('words') or []], phrases=[[w, whole[w.lower()]] for w in conf.get('phrases') or []],
    lengths=dict(with_text=len(said), short=sum(m[3] <= SHORT for m in messages if m[3]), limit=SHORT))
for s in sessions:
    s.update(start=clock(local(s['start'])), end=clock(local(s['end'])), title=titles.get(s['id'], ''))
if os.path.exists(P('extra.py')):
    data = dict(config=conf, sessions=sessions, messages=[dict(at=t, tool=m[0], machine=m[1], session=m[6], length=m[3], images=m[4], text=m[5], topic=of.get(m[6], other)) for t, m in mt],
                turns=[dict(end=local(t[3]), tool=t[0], machine=t[1], session=t[2], minutes=t[4] / 6e4, busy_minutes=t[5] / 6e4) for t in turns],
                usage=[dict(zip(('tool', 'machine', 'day', 'hour', 'model', 'requests', 'input', 'cached', 'cache_write', 'cache_write_1h', 'output', 'restored'), u)) for u in use])
    report['extra'] = runpy.run_path(P('extra.py'))['extra'](report, data)
json.dump(report, open(P('report.json'), 'w', encoding='utf-8'), ensure_ascii=False, separators=(',', ':'))
json.dump(dict(sessions=sorted(sessions, key=lambda s: -s['tokens']), long_turns=[dict(tool=t[0], machine=t[1], id=t[2], end=clock(local(t[3])), clock_hours=round(t[4] / 3.6e6, 1), awake_hours=round(t[5] / 3.6e6, 1)) for t in sorted(turns, key=lambda t: -t[5])[:20]],
               short_messages=C(t for t in said if len(t) <= 12).most_common(30), folders=C(folder_name(s['folder']) for s in sessions if s['kind'] == 'you').most_common(60), problems=problems),
          open(P('detail.json'), 'w', encoding='utf-8'), ensure_ascii=False, indent=1)

B = lambda n: f'{n / 1e8:.2f}亿' if n >= 1e8 else f'{n / 1e4:.1f}万' if n >= 1e4 else str(n)
print('合计', B(sums['tokens']), 'token，', sums['requests'], '次请求，', sums['messages'], '条消息，', sums['chats'], '个会话；按账本补回', B(sums['restored']))
if conf.get('skip'):
    print('按 skip 没读的会话', sum(r['matched'] for r in extra['done']), '个；没写明文件夹、所以也没读的', sum(r['unplaced'] for r in extra['done']), '个。账本分不出项目，这次不用它补数')
if unlisted:
    print('logs 里还有', '、'.join(sorted(unlisted)), '的旧记录，config.json 里没有这台机器，没有算。里面有你写过的话，用不着就删掉')
print('按工具', {t['name']: B(t['tokens']) for t in tools})
who = report['person']
print('有记录', who['days'], '天，最长连续', who['streak'], '，最长间隔', who['absence'], '；消息最多', who['busiest'], '；最晚', who['latest'], '；最早', who['earliest'])
print('会话种类', dict(C(s['kind'] for s in sessions)), '| 主题', [(q['name'], B(q['tokens']), q['messages']) for q in report['topics']])
print('花费估算', report['cost'], '| 代码行', report['code']['added'], report['code']['removed'])
unpriced = [m['name'] for m in models if m['cost'] is None and m['tokens'] > sums['tokens'] * .002]
if unpriced:
    print('没查到价格的模型', unpriced)
if problems:
    print(len(problems), '处没读懂，对应的用量缺失：', *problems[:10], sep='\n  ')
