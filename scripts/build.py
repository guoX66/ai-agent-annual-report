"""Bundle PROJECT/page and PROJECT/report.json into one HTML file that works offline.

  python build.py PROJECT                      dist/report.html, for the owner
  python build.py PROJECT --share              dist/report-share.html: less exact, as set under "share" in config.json, and without code comments
  python build.py PROJECT --plates 3,4 --out draft/b.html      a few plates only, so that several people can build side by side
  --tight    embed only the characters each font really draws (goes through the page with browse.mjs first). Much smaller with Chinese fonts

page/  frame.html  kit.css  kit.js  pictures.svg (optional)  plates/NN-name.html, each with its own <style> and <script>;
       plates/00-*.html, for what several plates share, is always included
Fonts are embedded when config.json lists them: {"family": "Headline", "weight": 700, "file": "..."}. Needs fonttools and brotli, and a licence that allows it.
"""
import argparse, base64, concurrent.futures as cf, glob, gzip, hashlib, html, io, json, os, re, subprocess, sys, tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
TOURS = [('1440x900', 'off'), ('1440x900', 'on'), ('390x844m', 'off'), ('390x844m', 'on')]


def share(report, rules):
    """The edition for others: times rounded, no message counts per day, other names, and whatever else config.json leaves out."""
    names, flat = rules.get('rename') or {}, json.dumps(report, ensure_ascii=False)
    for old in names:
        if f'"{old}"' not in flat:
            sys.exit(f'config.json, share.rename: report.json has no "{old}"')
    for path in rules.get('leave_out') or []:
        at = report
        for k in path.split('.'):
            if not isinstance(at, dict) or k not in at:
                sys.exit(f'config.json, share.leave_out: report.json has no "{path}"')
            at = at[k]
    exact = rules.get('times', 'hour')
    cut = {'minute': lambda t: t, 'hour': lambda t: t[:14] + '00', 'day': lambda t: t[:11] + '00:00'}[exact]
    three = lambda n: int(float(f'{n:.3g}'))
    report['about']['precision'] = exact
    for day in report['days'].values():
        day['tokens'] = {k: three(n) for k, n in day['tokens'].items()}
        if not rules.get('messages_per_day'):
            day['messages'] = min(day['messages'], 1)
    if not rules.get('messages_per_day') and report['person']['busiest']:
        report['person']['busiest'][1] = None
    for topic in report['topics']:
        if rules.get('topic_dates', 'month') == 'month':
            topic.update(first=(topic['first'] or '')[:7], last=(topic['last'] or '')[:7])
        elif rules['topic_dates'] == 'none':
            topic.update(first=None, last=None)
    if not rules.get('money'):
        report.pop('cost', None)
        for m in report['models']:
            m.pop('cost', None)
    for path in rules.get('leave_out') or []:
        *way, last = path.split('.')
        at = report
        for k in way:
            at = at.get(k) or {}
        at.pop(last, None)

    def walk(x):
        if isinstance(x, dict):
            return {names.get(k, k): walk(v) for k, v in x.items()}
        if isinstance(x, list):
            return [walk(v) for v in x]
        if isinstance(x, str):
            return cut(x) if re.fullmatch(r'\d{4}-\d\d-\d\dT\d\d:\d\d', x) else names.get(x, x)
        return x

    report = walk(report)
    lines = {}
    for name, n in (report.get('code') or {}).get('languages', []):  # two languages may have the same name now
        lines[name] = lines.get(name, 0) + n
    if lines:
        report['code']['languages'] = [[name, n] for name, n in lines.items()]
    return report


def slim(source, kind):
    """Without comments and indentation. A // comment goes only where every quote before it is closed."""
    source = re.sub({'html': r'<!--.*?-->', 'css': r'/\*.*?\*/', 'js': r'^\s*/\*.*?\*/'}[kind], '', source, flags=re.S | re.M)
    kept = []
    for line in source.split('\n'):
        for m in re.finditer(r'(?:^|\s)//', line) if kind == 'js' else ():
            if all(line[:m.start()].count(q) % 2 == 0 for q in '\'"`'):
                line = line[:m.start()]
                break
        kept.append(line.strip())
    return '\n'.join(x for x in kept if x)


def embed(fonts, text, drawn, cache):
    if not fonts:
        return ''
    from fontTools import subset
    from fontTools.ttLib import TTFont
    from fontTools.varLib import instancer
    os.makedirs(cache, exist_ok=True)
    rules = []
    for f in fonts:
        chars = set(drawn.get(f"{f['family']} {f['weight']}", text) if drawn else text) | {chr(c) for c in range(32, 127)}
        pinned = os.path.join(cache, hashlib.sha1(f"{f['file']}{f['weight']}{os.path.getmtime(f['file'])}".encode()).hexdigest()[:12] + '.ttf')
        if not os.path.exists(pinned):  # a variable font is fixed to one weight, once
            print('第一次处理这个字体，可能要半分钟：', os.path.basename(f['file']), flush=True)
            font = TTFont(f['file'], fontNumber=0)
            if 'fvar' in font:
                instancer.instantiateVariableFont(font, {a.axisTag: f['weight'] if a.axisTag == 'wght' else a.defaultValue for a in font['fvar'].axes}, inplace=True)
            handle, fresh = tempfile.mkstemp(dir=cache)
            os.close(handle)
            font.save(fresh)
            try:
                os.replace(fresh, pinned)
            except PermissionError:  # Windows: somebody building at the same time has just made it and is reading it
                os.remove(fresh)
        options = subset.Options(flavor='woff2', layout_features=['kern', 'tnum', 'palt', 'liga'], hinting=False, desubroutinize=True)
        font, cutter, out = subset.load_font(pinned, options), subset.Subsetter(options), io.BytesIO()
        cutter.populate(text=''.join(c for c in chars if ord(c) >= 32))
        cutter.subset(font)
        font.flavor = 'woff2'
        font.save(out)
        rules.append(f'@font-face {{ font-family: "{f["family"]}"; font-weight: {f["weight"]}; font-display: block; src: url(data:font/woff2;base64,{base64.b64encode(out.getvalue()).decode()}) format("woff2"); }}')
    return '\n'.join(rules)


def build(a, drawn=None, out=None):
    P = lambda *x: os.path.join(a.project, *x)
    read = lambda *x: open(P(*x), encoding='utf-8').read()
    conf, report = json.loads(read('config.json')), json.loads(read('report.json'))
    only = {int(x) for x in a.plates.split(',')} if a.plates else None
    styles, scripts, plates = [read('page', 'kit.css')], [read('page', 'kit.js')], []
    for f in sorted(glob.glob(P('page', 'plates', '*.html'))):
        if only and int(re.match(r'\d+', os.path.basename(f)).group()) not in only | {0}:
            continue
        source = open(f, encoding='utf-8').read()
        for tag, into in (('style', styles), ('script', scripts)):
            for piece in re.findall(rf'<{tag}>(.*?)</{tag}>', source, re.S):
                into.append(piece if tag == 'style' else '{\n' + piece + '\n}')
            source = re.sub(rf'<{tag}>.*?</{tag}>', '', source, flags=re.S)
        plates.append(source)
    scripts.append('kit.open();')
    if a.share:
        report = share(report, conf.get('share') or {})
        styles, scripts, plates = ([slim(x, kind) for x in group] for group, kind in ((styles, 'css'), (scripts, 'js'), (plates, 'html')))
    parts = dict(lang=conf.get('language', 'zh-CN'), title=html.escape(conf.get('title') or str(conf['year'])), styles='\n'.join(styles), plates='\n'.join(plates),
                 pictures=read('page', 'pictures.svg') if os.path.exists(P('page', 'pictures.svg')) else '', scripts='\n'.join(scripts),
                 data=json.dumps(report, ensure_ascii=False, separators=(',', ':')).replace('</', '<\\/'))
    parts['fonts'] = embed(conf.get('fonts'), ''.join(v for k, v in parts.items() if k != 'pictures'), drawn, P('draft', 'fonts'))
    page = re.sub(r'\{\{(\w+)\}\}', lambda m: parts[m.group(1)], read('page', 'frame.html'))
    out = P(out or a.out or ('dist/report-share.html' if a.share else 'dist/report.html'))
    os.makedirs(os.path.dirname(out), exist_ok=True)
    open(out, 'w', encoding='utf-8', newline='\n').write(page)
    return out, conf


def main():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument('project')
    p.add_argument('--share', action='store_true')
    p.add_argument('--tight', action='store_true')
    p.add_argument('--plates')
    p.add_argument('--out')
    a = p.parse_args()
    sys.stdout.reconfigure(encoding='utf-8')
    drawn = None
    if a.tight:
        whole, _ = build(a, out=f'draft/whole-{os.getpid()}.html')
        with cf.ThreadPoolExecutor(4) as pool:
            tours = list(pool.map(lambda w: subprocess.run(['node', os.path.join(HERE, 'browse.mjs'), 'tour', whole, *w], capture_output=True), TOURS))
        drawn = {}
        for w in tours:
            if w.returncode:
                sys.exit(w.stderr.decode('utf-8', 'replace').strip())
            for k, v in json.loads(w.stdout.decode('utf-8'))['drawn'].items():
                drawn[k] = ''.join(set(drawn.get(k, '')) | set(v))
        os.remove(whole)
    out, conf = build(a, drawn)
    raw = open(out, 'rb').read()
    sent = len(gzip.compress(raw, 9))
    print(f'{out}  {len(raw) / 1e3:.0f} KB，网上传输约 {sent / 1e3:.0f} KB')
    limit = (conf.get('share') or {}).get('max_kb')
    if a.share and limit and sent > limit * 1000:
        sys.exit(f'超过上限 {limit} KB')


if __name__ == '__main__':
    main()
