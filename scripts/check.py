"""Last gate before a report leaves the PC: privacy, offline use, credits and arithmetic.   python check.py PROJECT [file.html]

Without a file it checks everything in dist/. Exit code 0 only when all checks pass. It finds slips, it does not replace a person reading the page.
"""
import glob, json, os, re, shutil, socket, subprocess, sys

if len(sys.argv) < 2 or sys.argv[1].startswith('-'):
    sys.exit(__doc__)
project = sys.argv[1]
P = lambda *a: os.path.join(project, *a)
sys.stdout.reconfigure(encoding='utf-8')
conf, R = (json.load(open(P(n), encoding='utf-8')) for n in ('config.json', 'report.json'))
bad = 0


def check(name, problems):
    global bad
    problems = sorted(set(map(str, problems)))
    bad += len(problems)
    print('通过  ' if not problems else '不通过', name, '' if not problems else problems[:6])


def stands_in(word, text):
    """Is this name in the text? Latin names only as whole words, but also right next to Chinese characters."""
    if not word.isascii():
        return word in text
    return bool(re.search(rf'(?<![A-Za-z0-9_]){re.escape(word)}(?![A-Za-z0-9_])', text, re.I))


def own_names():
    """Names of this PC, its user, the other machines and the git identity: none of them belongs on the page."""
    git = [subprocess.run(['git', 'config', '--global', k], capture_output=True, text=True).stdout.strip() for k in ('user.name', 'user.email')] if any(os.path.exists(os.path.join(d, 'git' + x)) for d in os.environ['PATH'].split(os.pathsep) for x in ('', '.exe')) else []
    ssh = [x for m in conf['machines'] if m.get('ssh') for x in m['ssh'].split('@')]
    names = [os.environ.get('USERNAME') or os.environ.get('USER') or '', os.path.basename(os.path.expanduser('~')), socket.gethostname(), *git, *ssh]
    common = {'user', 'admin', 'root', 'home', 'local', 'localhost', 'mac', 'desktop', 'laptop', 'server', 'test', 'runner', 'ubuntu', 'codex', 'claude'}
    return {n for n in names if len(n) > (2 if n.isascii() else 1) and n.lower() not in common}


said = set()
for f in glob.glob(P('logs', '*.jsonl')):
    for line in open(f, encoding='utf-8'):
        r = json.loads(line)
        said |= {m[4].strip()[:22] for m in r.get('messages') or [] if len(m[4].strip()) >= 14}

for path in sys.argv[2:] or sorted(glob.glob(P('dist', '*.html'))):
    html = open(path, encoding='utf-8').read()
    text = re.sub(r'base64,[A-Za-z0-9+/=]+', 'base64,', html)
    share = 'share' in os.path.basename(path)
    print('\n' + path)
    for name, rx in {'没有 IP 地址': r'(?<![\d.])(?:\d{1,3}\.){3}\d{1,3}(?![\d.])', '没有邮箱': r'[\w.+-]+@[\w-]+\.[a-z]{2,}', '没有电脑上的路径': r'(?<![A-Za-z])[A-Za-z]:[\\/](?!/)[\w\u4e00-\u9fff]|/home/\w|/Users/\w',
                     '没有密钥': r'\b(?:sk-[\w-]{16,}|gh[pousr]_\w{20,}|AIza[\w-]{30,}|hf_\w{20,}|eyJ[\w-]{20,}\.)|(?:密码|password)\s*(?:是|为|[:：=])\s*\S'}.items():
        check(name, [m.group(0) for m in re.finditer(rx, text, re.I)])
    check('没有用户名、主机名、账号', [n for n in own_names() if stands_in(n, text)])
    check('没有 hide 里的词', [n for n in conf.get('hide') or [] if n and stands_in(n, text)])
    check(f'没有你写过的原话（对照 {len(said)} 条）', [t for t in said if t in text])
    if share:
        check('分享版没有换掉的旧名字', [n for n in (conf.get('share') or {}).get('rename') or {} if n in text])
        if (conf.get('share') or {}).get('times', 'hour') != 'minute':
            check('分享版的时间没有写到分钟', re.findall(r'\d{4}-\d\d-\d\dT\d\d:(?!00)\d\d', text))
        inside = json.loads(re.search(r'<script id="report" type="application/json">(.*?)</script>', html, re.S).group(1).replace('<\\/', '</')) if 'id="report"' in html else {}
        browse = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'browse.mjs')
        tours = [subprocess.Popen(['node', browse, 'tour', path, size, 'off'], stdout=subprocess.PIPE, stderr=subprocess.DEVNULL) for size in ('desktop', 'phone')] if inside and shutil.which('node') else []
        got = [t.communicate()[0] for t in tours]
        if got and all(t.returncode == 0 for t in tours):
            read = {k for g in got for k in json.loads(g.decode('utf-8'))['read']}
            idle = [k for k in inside if k not in read] + [f'{k}.{b}' for k, v in inside.items() if k in read and isinstance(v, dict) and k != 'days' for b in v if f'{k}.{b}' not in read]
            if idle:
                print('页面从来不读的字段，可以写进 leave_out：', '、'.join(idle))
    check('没有外部资源，断网能开', re.findall(r'(?<!<a )(?:src|href)\s*=\s*["\']?https?:[^"\'\s>]+|url\(\s*["\']?https?:[^)]+|@import[^;]+|fetch\(|XMLHttpRequest|<script[^>]+src=', text))
    need = re.findall(r'<!-- credit: (.*?) -->', html)  # written by portraits.py
    body = re.sub(r'<svg id="pictures".*?</svg>\s*<section|<!--.*?-->', '', text, flags=re.S)
    check('用了别人的画，页面上有署名', [w for c in need for w in c.split(' | ') if w not in body])

T, near = R['sum'], lambda a, b: abs(a - b) <= max(2, 1e-6 * b)
sums = {'各工具的 token 相加': (sum(t['tokens'] for t in R['tools']), T['tokens']), '各月相加': (sum(sum(m['tokens'].values()) for m in R['months']), T['tokens']),
        '各天相加': (sum(sum(d['tokens'].values()) for d in R['days'].values()), T['tokens']), '各机器相加': (sum(m['tokens'] for m in R['machines']), T['tokens']),
        '四种 token 相加': (T['input'] + T['cached'] + T['cache_write'] + T['output'], T['tokens']), '各工具的请求相加': (sum(t['requests'] for t in R['tools']), T['requests']),
        '各天的消息相加': (sum(d['messages'] for d in R['days'].values()), T['messages']), '各小时的消息相加': (sum(R['person']['by_hour']), T['messages']),
        '各主题的消息相加': (sum(q['messages'] for q in R['topics']), T['messages']), '各工具的消息相加': (sum(t['messages'] for t in R['tools']), T['messages'])}
print('\nreport.json')
for name, (a, b) in sums.items():
    check(name + '等于总数', [] if near(a, b) else [f'{a:,} 对 {b:,}'])
# for a person to decide
yours = [w for w, n in R['words'] + R['phrases'] if n]
if yours and not {'words', 'phrases'} <= set((conf.get('share') or {}).get('leave_out') or []):
    print('数据里有你常用的词句，确认可以给别人看：', '、'.join(yours[:12]))
typed = [f'{os.path.basename(f)}: {m.group(1).strip()[:40]}' for f in sorted(glob.glob(P('page', 'plates', '*.html'))) for m in re.finditer(r'>([^<>]*\d{2,}[^<>]*)<', re.sub(r'<svg.*?</svg>|<!--.*?-->|<style>.*?</style>|<script>.*?</script>', '', open(f, encoding='utf-8').read(), flags=re.S))]
if typed:
    print('写在 HTML 里的数字，请人工看一眼：', typed[:8])
print('\n' + ('全部通过' if not bad else f'{bad} 处问题'))
sys.exit(bool(bad))
