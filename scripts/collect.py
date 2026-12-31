"""Read every machine in config.json into logs/, then rebuild report.json.   python collect.py PROJECT [machine id ...]

This PC is read by several processes side by side; other machines over SSH, with read_logs.py sent through standard input,
so nothing is installed or left there. SSH runs in batch mode: it never asks for a password, a host without key login simply fails.
A file in logs/ is replaced only when its new version was read completely.
"""
import concurrent.futures as cf, datetime as D, glob, json, os, re, runpy, subprocess, sys

HERE = os.path.dirname(os.path.abspath(__file__))
READER = os.path.join(HERE, 'read_logs.py')
if len(sys.argv) < 2 or sys.argv[1].startswith('-'):
    sys.exit(__doc__)
project, only = sys.argv[1], sys.argv[2:]
P = lambda *a: os.path.join(project, *a)
conf = json.load(open(P('config.json'), encoding='utf-8'))
sys.stdout.reconfigure(encoding='utf-8')

zone = conf['timezone']
if isinstance(zone, (int, float)):
    zone = D.timezone(D.timedelta(hours=zone))
else:
    from zoneinfo import ZoneInfo
    try:
        zone = ZoneInfo(zone)
    except Exception:
        sys.exit(f'Python knows no time zone "{zone}" here. Write the offset in hours in config.json instead, e.g. "timezone": 8')
utc = lambda t: t.astimezone(D.timezone.utc).strftime('%Y-%m-%dT%H:%M:%S')
start, end = (D.datetime(conf['year'] + k, 1, 1, tzinfo=zone) for k in (0, 1))
if conf.get('until'):
    end = min(end, D.datetime.fromisoformat(conf['until']).replace(tzinfo=zone))
now = D.datetime.now(zone)
SSH = json.loads(os.environ.get('REPORT_SSH', '["ssh"]'))  # another client, or the self-test's stand-in
common = ['--since', utc(start), '--until', utc(end), '--text', conf.get('read_text', 'start'), '--idle', str(conf.get('idle_minutes', 45)), '--skip', conf.get('skip') or '']
gentle = dict(creationflags=0x4000) if os.name == 'nt' else dict(preexec_fn=lambda: os.nice(10))  # leave the PC usable meanwhile


def read(machine, part, parts):
    name = f"{machine['id']}-{part}.jsonl"
    args = ['--machine', machine['id'], '--part', f'{part}/{parts}', *common, *machine.get('folders', [])]
    with open(P('logs', name + '.new'), 'wb') as out, open(READER, 'rb') as script:
        if machine.get('ssh'):
            r = subprocess.run([*SSH, '-o', 'BatchMode=yes', '-o', 'ConnectTimeout=10', '-o', 'LogLevel=ERROR', machine['ssh'], f"{machine.get('python', 'python3')} - --hex {json.dumps(args).encode().hex()}"],
                               stdin=script, stdout=out, stderr=subprocess.PIPE)
        else:
            r = subprocess.run([sys.executable, READER, *args], stdout=out, stderr=subprocess.PIPE, **gentle)
    with open(P('logs', name + '.new'), 'rb') as h:  # a wrong Python on the other side can end quietly with nothing done
        h.seek(max(0, os.path.getsize(h.name) - 300))
        finished = b'"tool": "done"' in h.read()
    if r.returncode or not finished:
        os.remove(P('logs', name + '.new'))
        return f"{machine['id']} 第 {part + 1} 份没读成，旧的保留：{r.stderr.decode('utf-8', 'replace').strip()[-300:] or '没有任何输出，检查那台机器上的 Python'}"
    os.replace(P('logs', name + '.new'), P('logs', name))


settings = {k: conf.get(k) for k in ('year', 'until', 'timezone', 'read_text', 'skip', 'idle_minutes')}  # they work while logs are being read
os.makedirs(P('logs'), exist_ok=True)
about = json.load(open(P('logs', 'about.json'), encoding='utf-8')) if os.path.exists(P('logs', 'about.json')) else {}
moved = about.get('settings') not in (None, settings)
if only and moved:
    sys.exit('config.json 里影响读取的设置改过了，要全部重读，不能只读一台：python collect.py ' + project)
jobs = []
for m in conf['machines']:
    if not only or m['id'] in only:
        parts = 1 if m.get('ssh') else max(1, min(8, (os.cpu_count() or 2) // 2))
        jobs += [(m, i, parts) for i in range(parts)]
with cf.ThreadPoolExecutor(12) as pool:
    failed = [x for x in pool.map(lambda j: read(*j), jobs) if x]
print('读完', len(jobs) - len(failed), '份，', len(failed), '份失败')
for x in failed:
    print('  ', x)
if failed and moved:
    sys.exit('影响读取的设置改过了，没读成的机器只剩旧记录，不能混在一起用。修好再跑，或者先把它从 config.json 的 machines 里去掉')
json.dump(dict(read_at=min(now, end).strftime('%Y-%m-%dT%H:%M'), settings=settings,
               machines={m['id']: [m.get('ssh'), m.get('folders') or []] if not only or m['id'] in only else (about.get('machines') or {}).get(m['id']) for m in conf['machines']}),
          open(P('logs', 'about.json'), 'w', encoding='utf-8'), ensure_ascii=False)
shares = {m['id']: parts for m, _, parts in jobs}
for f in glob.glob(P('logs', '*.jsonl')) if not failed else ():  # left from a time with more shares
    m = re.fullmatch(r'(.+)-(\d+)\.jsonl', os.path.basename(f))
    if m and int(m.group(2)) >= shares.get(m.group(1), 99):
        os.remove(f)
sys.argv = ['make_report.py', project]
runpy.run_path(os.path.join(HERE, 'make_report.py'), run_name='__main__')
sys.exit(bool(failed))
