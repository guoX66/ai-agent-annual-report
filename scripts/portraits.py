"""Heads of the "AI 娘" characters as pictures for a report. Read references/portraits.md first: this art may not be used for everything.

Characters and drawings: ZipZipPipe, https://space.bilibili.com/4168597
Sheets of expressions: https://github.com/lmy414/ai-chan-sheets (its CC BY-NC-SA 4.0 covers what the author of the sheets added)
No picture comes with this script.

  python portraits.py get gpt claude --to PROJECT/draft/sheets                 one sheet per character, 13 to 25 MB each
  python portraits.py add codex=gpt opencode=gpt:calm --from PROJECT/draft/sheets --to PROJECT/page/pictures.svg
  python portraits.py add codex=drawing.png --square 420,60,800 --credit "ZipZipPipe | the page it came from" --to PROJECT/page/pictures.svg
        a drawing from elsewhere, on white or transparent. --square: left, top and side of the head, in pixels of that drawing

Every tool gets two pictures from a sheet, <symbol id="TOOL"> and the laughing one <symbol id="TOOL.happy">; from a drawing only the first.
Needs Pillow, numpy and scipy.
"""
import argparse, base64, io, os, re, sys, urllib.parse, urllib.request

SOURCES = ('https://raw.githubusercontent.com/lmy414/ai-chan-sheets/main/', 'https://cdn.jsdelivr.net/gh/lmy414/ai-chan-sheets@main/')
SHEET = '设定图/{}/原图切片/横版完整设定图_02_表情_原图.png'
CREDIT = 'ZipZipPipe | lmy414/ai-chan-sheets | CC BY-NC-SA 4.0'
# Only characters drawn by ZipZipPipe. The repository holds others too, whose author or licence is not clear.
FOLDERS = dict(glm='01_智谱GLM娘_阔耳狐娘', gpt='02_GPT娘_白龙娘', deepseek='03_DeepSeek娘_鲸鱼娘', wenxin='04_文心一言娘', qwen='05_通义千问娘_Qwen', kimi='06_Kimi娘_Moonshot',
               doubao='07_豆包Seed娘', minimax='08_MiniMax娘_海螺AI', grok='09_Grok娘_xAI', gemini='10_Gemini娘', claude='11_Claude娘_Anthropic', mistral='18_Mistral娘_法棍猫猫')
MOODS = ('smile', 'calm', 'surprised', 'shy', 'sulky', 'happy', 'serious', 'hurt')  # the eight cells of a sheet, left to right
PALE = {'gpt', 'kimi'}  # hair as white as the paper: gaps between strands stay as they are
SIZE = 320


def get(names, folder):
    os.makedirs(folder, exist_ok=True)
    missing = []
    for name in names:
        target = os.path.join(folder, f'{name}.png')
        for source in () if os.path.exists(target) else SOURCES:
            host = source.split('/')[2]
            try:
                request = urllib.request.Request(source + urllib.parse.quote(SHEET.format(FOLDERS[name])), headers={'User-Agent': 'python'})
                with urllib.request.urlopen(request, timeout=90) as answer:
                    data = answer.read()
            except OSError as problem:
                print(f'{name}: {host} 取不到（{problem}）')
                continue
            if data.startswith(b'\x89PNG') and data.rstrip().endswith(b'IEND\xaeB`\x82'):
                with open(target, 'wb') as h:
                    h.write(data)
                print(f'{name}: {host}，{len(data) / 1e6:.0f} MB')
                break
            print(f'{name}: {host} 给的不是完整图片')
        if not os.path.exists(target):
            missing.append(name)
    if missing:
        sys.exit(f"没拿到：{'、'.join(missing)}。别的来源见 references/portraits.md，都不行就用首字母徽章")


def find_head(cell):
    """The square around the head in one cell of a sheet: from the top of the figure down, as wide as what she wears on her head."""
    import numpy as np
    from scipy import ndimage as nd

    def widest_gap(marks):
        at = np.flatnonzero(marks)
        i = np.argmax(np.diff(at))
        return at[i] + 1, at[i + 1]

    shade = np.asarray(cell).min(axis=2)
    card = shade == 250  # the card with the title; the drawing on it has whiter paper
    left, right = widest_gap(card.mean(axis=0) > .8)
    top, bottom = widest_gap(card[:, left:right].mean(axis=1) > .5)
    drawing = nd.zoom((shade[top:bottom, left:right] < 243).astype('f4'), .25, order=1) > .3
    drawing = nd.binary_closing(np.pad(drawing, 4), iterations=4)[4:-4, 4:-4]  # pale hair is drawn in thin, broken lines
    parts, n = nd.label(drawing)
    figure = parts == 1 + np.argmax(nd.sum_labels(drawing, parts, range(1, n + 1)))
    rows = np.flatnonzero(figure.any(axis=1))
    tall, first = rows[-1] - rows[0], max(rows[0] - 2, 0)
    columns = np.flatnonzero(figure[rows[0]:rows[0] + int(tall * .42)].any(axis=0))
    side = min(max(tall * .7, columns[-1] - columns[0] + 6), figure.shape[1], figure.shape[0] - first)
    start = min(max((columns[0] + columns[-1] - side) / 2, 0), figure.shape[1] - side)
    return [round(v) for v in (left + start * 4, top + first * 4, left + (start + side) * 4, top + (first + side) * 4)]


def lift(square, pale=False):
    """Take the figure off its white paper. Colours at the rim come from further inside, so no white fringe stays."""
    import numpy as np
    from PIL import Image
    from scipy import ndimage as nd
    big = np.asarray(square.convert('RGB').resize((SIZE * 3, SIZE * 3), Image.LANCZOS))
    shade = big.min(axis=2)
    areas, n = nd.label(shade > (251 if pale else 245))
    outside = set(areas[0]) | set(areas[:, 0]) | set(areas[:, -1])
    if not pale:  # paper that shows between strands of hair is closed in, but just as white as the paper around her
        paper, size = np.median(shade[np.isin(areas, list(outside - {0}))]), np.bincount(areas.ravel())
        gaps = [i for i in range(1, n + 1) if size[i] > 150 and i not in outside]
        outside |= {i for i, level in zip(gaps, nd.median(shade, areas, gaps)) if level >= paper - 1}
    figure = ~np.isin(areas, list(outside - {0}))
    parts, n = nd.label(figure)
    if not n or figure.mean() < .05:
        return None
    figure = parts == 1 + np.argmax(nd.sum_labels(figure, parts, range(1, n + 1)))
    deep = nd.binary_erosion(figure, iterations=3, border_value=1)
    nearest = nd.distance_transform_edt(~deep, return_distances=False, return_indices=True)
    colour = big[nearest[0], nearest[1]]
    keep = nd.binary_erosion(figure, iterations=1, border_value=1)
    colour = np.where((keep & (shade < 225))[..., None], big, colour)  # thin dark strands keep their own colour
    alpha = nd.gaussian_filter(np.where(keep, 255., 0), 1.2, mode='nearest')
    return Image.fromarray(np.dstack([colour, alpha.round().astype('uint8')]), 'RGBA').resize((SIZE, SIZE), Image.LANCZOS)


def symbol(name, picture):
    out = io.BytesIO()
    picture.save(out, 'WEBP', quality=80, method=6)
    return f'<symbol id="{name}" viewBox="0 0 48 48"><image width="48" height="48" href="data:image/webp;base64,{base64.b64encode(out.getvalue()).decode()}"/></symbol>'


def add(a):
    from PIL import Image
    Image.MAX_IMAGE_PIXELS = None
    made = {}
    for pair in a.pairs:
        tool, _, what = pair.partition('=')
        who, _, mood = what.partition(':')
        if who in FOLDERS:
            if not a.folder:
                sys.exit('要用设定图里的角色，得用 --from 指明图放在哪')
            sheet = Image.open(os.path.join(a.folder, who + '.png')).convert('RGB')
            for name, m in ((tool, mood or 'smile'), (f'{tool}.happy', 'happy')):
                i, wide = MOODS.index(m), sheet.width / len(MOODS)
                cell = sheet.crop((round(i * wide), 0, round((i + 1) * wide), sheet.height))
                made[name] = lift(cell.crop(find_head(cell)), who in PALE)
            continue
        if not (a.square and a.credit):
            sys.exit('自己找来的图要写 --square 和 --credit')
        drawing = Image.open(what).convert('RGBA')
        left, top, side = map(int, a.square.split(','))
        made[tool] = lift(Image.alpha_composite(Image.new('RGBA', drawing.size, 'white'), drawing).crop((left, top, left + side, top + side)))
        if made[tool] is None:
            sys.exit(f'方框里几乎是空白。这张图是 {drawing.width}×{drawing.height} 像素，按这个尺寸重新定')
    old = open(a.to, encoding='utf-8').read().split('\n') if os.path.exists(a.to) else []
    credit = f'<!-- credit: {a.credit or CREDIT} -->'
    kept = [x for x in old if x and x != credit and not any(x.startswith(f'<symbol id="{name}"') for name in made)]
    os.makedirs(os.path.dirname(os.path.abspath(a.to)), exist_ok=True)
    with open(a.to, 'w', encoding='utf-8', newline='\n') as h:
        h.write('\n'.join([credit, *kept, *(symbol(name, picture) for name, picture in made.items())]) + '\n')
    print(f"{a.to}：{'、'.join(made)}，共 {os.path.getsize(a.to) / 1e3:.0f} KB。页面上要署名：{a.credit or CREDIT}")


if __name__ == '__main__':
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    jobs = p.add_subparsers(dest='job', required=True)
    g = jobs.add_parser('get')
    g.add_argument('names', nargs='+', choices=sorted(FOLDERS))
    g.add_argument('--to', required=True)
    d = jobs.add_parser('add')
    d.add_argument('pairs', nargs='+', help='tool=character, tool=character:mood or tool=picture file')
    d.add_argument('--from', dest='folder')
    d.add_argument('--to', required=True)
    d.add_argument('--square')
    d.add_argument('--credit')
    a = p.parse_args()
    sys.stdout.reconfigure(encoding='utf-8')
    get(a.names, a.to) if a.job == 'get' else add(a)
