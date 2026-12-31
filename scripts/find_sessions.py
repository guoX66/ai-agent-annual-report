"""Find where AI coding agents keep their sessions. Read-only; ask the user before running it (references/before-you-start.md).

  python find_sessions.py                         only the usual places: do they exist, how many files, from when to when
  python find_sessions.py --scan ROOT [ROOT ...]  every folder under ROOT. Claude Code, Codex and Qwen Code sessions are told by content,
                                                  not by folder name, so moved, renamed and third-party profiles turn up too
  --minutes 8     stop after that long and say how much is left      --part 0/3   only this share of ROOT's top folders, to split a big disk
  ssh HOST python3 - --scan /home < find_sessions.py                 the same on another machine

Prints folders, counts, sizes and dates. Never prints what is inside a session.
"""
import argparse, collections, json, os, queue, re, sys, threading, time

HOME = os.path.expanduser('~')
APPDATA = [p for p in (os.environ.get('APPDATA'), os.environ.get('LOCALAPPDATA'), HOME + '/Library/Application Support', HOME + '/.config') if p]
USUAL = {'Antigravity': [HOME + '/.gemini/antigravity', HOME + '/.gemini/antigravity-cli'],
         'Claude Code': [os.environ.get('CLAUDE_CONFIG_DIR', HOME + '/.claude') + '/projects', HOME + '/.config/claude/projects', *(p + '/Claude/local-agent-mode-sessions' for p in APPDATA)],
         'Codex': [os.environ.get('CODEX_HOME', HOME + '/.codex') + s for s in ('/sessions', '/archived_sessions')],
         'DSH': [HOME + '/.dsh/sessions', *(p + '/dsh-desktop/harness/sessions' for p in APPDATA)], 'Gemini CLI': [HOME + '/.gemini/tmp'], 'Kimi CLI': [os.environ.get('KIMI_SHARE_DIR', HOME + '/.kimi') + '/sessions'],
         'OpenClaw': [HOME + '/.openclaw/agents'], 'OpenCode': [HOME + '/.local/share/opencode/opencode.db'], 'Qwen Code': [os.environ.get('QWEN_HOME', HOME + '/.qwen') + s for s in ('/projects', '/tmp')],
         'CC Switch 账本': [HOME + '/.cc-switch/cc-switch.db']}
SKIP = {'node_modules', 'windows', 'winsxs', '$recycle.bin', 'system volume information', 'site-packages', 'steamapps', 'windowsapps', 'windows.old', '__pycache__',
        'proc', 'sys', 'dev', 'run', 'snap', '.git', '.trash', 'time machine backups', 'volumes'}
SESSION = re.compile(r'\.jsonl(\.(gz|zst|zstd|bak|old|reset.*|deleted.*))?$', re.I)
STORES = {'opencode.db', 'cc-switch.db', 'stats-cache.json', '.claude.json'}
STAMP = re.compile(rb'"timestamp":\s*"(\d{4}-\d\d-\d\d)')

a = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
a.add_argument('--scan', nargs='+', default=[])
a.add_argument('--minutes', type=float, default=8)
a.add_argument('--part', default='0/1')
a = a.parse_args()
sys.stdout.reconfigure(encoding='utf-8')
deadline, (part, parts) = time.time() + a.minutes * 60, map(int, a.part.split('/'))
count, found, lock, todo = collections.Counter(), collections.defaultdict(lambda: [0, 0, '9999', '0000']), threading.Lock(), queue.Queue()


def kind_of(path, name):
    """(tool, day), or None for a file that is no session."""
    if name.startswith('rollout-20'):
        return 'Codex', name[8:18]
    if name.lower().endswith(('gz', 'zst', 'zstd')):
        return None
    with open(path, 'rb') as h:
        head = h.read(60000)
    m = STAMP.search(head)
    d = m.group(1).decode() if m else '?'
    if b'"sessionId"' in head and any(k in head for k in (b'"parentUuid"', b'"leafUuid"', b'"userType"')):
        return 'Qwen Code' if re.search(rb'"message":\{("role":"\w+",)?"parts"', head) else 'Claude Code', d
    if b'"type":"session_meta"' in head and b'"cli_version"' in head:
        return 'Codex', d


def group(folder, tool):
    """Sessions sit in dated or per-project folders: report the folder above them."""
    p = folder.replace('\\', '/')
    p = re.sub(r'/20\d\d(/\d\d){0,2}$', '', p) if tool == 'Codex' else re.sub(r'(/projects|/\.qwen/tmp)/.*', r'\1', p)
    return p


def when(path, tool):
    """The day a session began. For databases and other formats, the day the file was last changed."""
    try:
        got = kind_of(path, os.path.basename(path)) if tool in ('Claude Code', 'Codex', 'Qwen Code') else None
        if got:
            return got[1] if got[1][:2] == '20' else None
        return None if tool in ('Claude Code', 'Qwen Code') else time.strftime('%Y-%m-%d', time.localtime(os.path.getmtime(path)))
    except OSError:
        return None


def visit(folder, top=False):
    with os.scandir(folder) as it:
        entries = sorted(it, key=lambda e: e.name) if top else it
        for k, e in enumerate(entries):
            if top and k % parts != part:
                continue
            try:
                if e.is_dir(follow_symlinks=False):
                    junction = getattr(e.stat(follow_symlinks=False), 'st_file_attributes', 0) & 0x400  # Windows junctions run in circles
                    if e.name.lower() not in SKIP and not junction:
                        todo.put(e.path)
                    continue
                count['files'] += 1
                got = ('数据库或统计', '') if e.name in STORES else kind_of(e.path, e.name) if SESSION.search(e.name) else None
                if got:
                    with lock:
                        q = found[(got[0], e.path.replace('\\', '/') if e.name in STORES else group(folder, got[0]))]
                        q[0] += 1
                        q[1] += e.stat().st_size
                        if got[1][:2] == '20':
                            q[2], q[3] = min(q[2], got[1]), max(q[3], got[1])
            except OSError:
                count['unreadable'] += 1


def work():
    while True:
        try:
            folder = todo.get(timeout=1)
        except queue.Empty:
            return
        try:
            if time.time() > deadline:
                count['left'] += 1
            else:
                visit(folder)
        except OSError:
            count['refused'] += 1


if not a.scan:
    oldest = None
    for tool, places in USUAL.items():
        for p in dict.fromkeys(places):
            if not os.path.exists(p):
                continue
            files = [p] if os.path.isfile(p) else [os.path.join(d, f) for d, _, fs in os.walk(p) for f in fs if re.search(r'\.(jsonl|json|db)', f)]
            if not files:
                continue
            days = sorted(filter(None, (when(f, tool) for f in files)))
            if tool == 'Claude Code' and days:
                oldest = min(oldest or days[0], days[0])
            print(f"{tool:12} {len(files):6} 个文件  {sum(map(os.path.getsize, files)) / 1e6:9.1f} MB  {'，'.join((days[0], days[-1])) if days else '看不出日期':24}  {p.replace(chr(92), '/')}")
    settings = os.path.join(os.environ.get('CLAUDE_CONFIG_DIR', HOME + '/.claude'), 'settings.json')
    try:
        keep = json.load(open(settings, encoding='utf-8')).get('cleanupPeriodDays')
    except (OSError, ValueError):
        keep = None
    if oldest:
        limit = time.strftime('%Y-%m-%d', time.localtime(time.time() - ((keep or 30) + 3) * 86400))
        print(f"\nClaude Code 设的是保留 {keep or 30} 天{'' if keep else '（默认值）'}，这里最早的会话是 {oldest}。" + ('早于保留期的可能已经不全。' if oldest < limit else '更早的多半已经自动删除。'))
    print('日期：Claude Code、Codex、Qwen Code 看会话内容，是最早和最晚一个会话开始的日子；其他工具只看文件最后一次改动，仅供参考。')
    sys.exit()
for r in a.scan:
    try:
        visit(os.path.expanduser(r), top=True)
    except OSError as e:
        print('打不开', r, e)
threads = [threading.Thread(target=work, daemon=True) for _ in range(16)]
[t.start() for t in threads]
[t.join() for t in threads]
for (tool, folder), (n, size, lo, hi) in sorted(found.items(), key=lambda x: (x[0][0], -x[1][1])):
    print(f"{tool:12} {n:5} 个  {size / 1e6:9.1f} MB  {f'{lo} 到 {hi}' if hi > '0000' else '':24}  {folder}")
print(f"看了 {count['files']} 个文件；没权限的文件夹 {count['refused']} 个" + (f"；时间到了，还剩至少 {count['left']} 个文件夹没看，加 --minutes 或 --part 接着扫" if count['left'] else '，全部看完'))
