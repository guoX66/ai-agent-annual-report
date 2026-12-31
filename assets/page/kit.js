// Everything the plates share. kit.data is report.json; every number on a page comes from there.
const kit = (() => {
  const data = JSON.parse(document.querySelector('#report').text);
  const lang = document.documentElement.lang, chinese = lang.startsWith('zh');
  const asked = new URL(location).searchParams;
  const effects = asked.has('effects') ? asked.get('effects') !== 'off' : !matchMedia('(prefers-reduced-motion: reduce)').matches;

  document.documentElement.dataset.effects = effects ? 'on' : 'off';

  // t`<p>${words}</p>` makes markup: words are escaped, other t`` pieces and lists of them go in as they are
  class Markup { constructor(s) { this.source = s; } toString() { return this.source; } }
  const safe = (v) => (Array.isArray(v) ? v.map(safe).join('') : v instanceof Markup ? v.source : v == null || v === false ? '' : String(v).replace(/[<>&"]/g, (c) => `&#${c.charCodeAt()};`));
  const t = (strings, ...values) => new Markup(strings.reduce((sum, s, i) => sum + safe(values[i - 1]) + s));

  // numbers and dates in the language of the page. An edition for others may leave a date out: that gives an empty string
  const short = new Intl.NumberFormat(lang, { notation: 'compact', maximumFractionDigits: 1 }), full = new Intl.NumberFormat(lang);
  const brief = (n) => short.format(n);
  const pieces = (n) => { const p = short.formatToParts(n), unit = p.find((x) => x.type === 'compact')?.value || ''; return { number: p.filter((x) => x.type !== 'compact' && x.type !== 'literal').map((x) => x.value).join(''), unit }; };
  const part = (share) => (share > 0 && share < 0.01 ? (chinese ? '不足 1%' : 'under 1%') : share < 1 && share > 0.99 ? (chinese ? '99% 以上' : 'over 99%') : `${Math.round(share * 100)}%`);
  const day = (iso) => { // 2026-03-05 or 2026-03
    if (!iso) return '';
    const whole = iso.length > 7, look = whole ? { month: 'long', day: 'numeric' } : { month: chinese ? 'numeric' : 'long' };
    return new Intl.DateTimeFormat(lang, { ...look, timeZone: 'UTC' }).format(new Date(`${iso.slice(0, 10)}${whole ? '' : '-01'}T00:00Z`));
  };
  const time = (iso) => { // about.precision tells how exact this edition may be
    const [h, m] = (iso || '').slice(11).split(':');
    return h && { minute: `${h}:${m}`, hour: chinese ? `${+h} 时许` : `around ${+h}:00` }[data.about.precision] || '';
  };

  // a tool's picture when pictures.svg has one, else a badge with its first letter, or two when tools share the first
  const tools = new Map(data.tools.map((x) => [x.id, x]));
  const hue = (id) => `var(--tool-${id}, var(--muted))`;
  const badge = (id, mood = '') => {
    const name = tools.get(id)?.name || id, twins = data.tools.filter((x) => x.name[0] === name[0]).length > 1, own = document.getElementById(`${id}${mood && `.${mood}`}`) || document.getElementById(id);
    return t`<svg class="badge" viewBox="0 0 48 48" role="img" aria-label="${name}">${own?.closest('#pictures') ? t`<use href="#${own.id}"/>` : t`<circle cx="24" cy="24" r="24" fill="${hue(id)}"/><text x="24" y="33">${name.slice(0, twins ? 2 : 1)}</text>`}</svg>`;
  };

  // roll(el, 420, brief): the number runs up to its value. Without effects it is simply there
  const roll = (el, value, write = full.format, ms = 1100) => {
    const show = (x) => { el.textContent = write(x); };
    if (!effects) { show(value); return; }
    const from = write === part ? Math.min(value, 0.01) : 0; // not by way of "under 1%"
    el.dataset.rolling = '';
    let begun;
    const frame = (now) => {
      begun ??= now;
      const done = Math.min((now - begun) / ms, 1);
      show(done < 1 ? from + (value - from) * Math.sin(done * Math.PI / 2) : value);
      if (done < 1) requestAnimationFrame(frame);
      else delete el.dataset.rolling;
    };
    requestAnimationFrame(frame);
  };

  // tag(el, () => t`...`): a small label that follows mouse, touch and keyboard focus. Give el a tabindex
  const tag = (el, what) => {
    const label = document.getElementById('tag');
    const place = (x, y) => {
      label.innerHTML = what();
      if (!label.matches(':popover-open')) label.showPopover();
      const { offsetWidth: w, offsetHeight: h } = label;
      label.style.left = `${Math.min(Math.max(x - w / 2, 6), document.documentElement.clientWidth - w - 6)}px`;
      label.style.top = `${y > h + 24 ? y - h - 12 : y + 24}px`;
    };
    const away = () => label.matches(':popover-open') && label.hidePopover();
    el.addEventListener('pointerover', (e) => place(e.clientX, e.clientY));
    el.addEventListener('focusin', () => { const box = el.getBoundingClientRect(); place(box.x + box.width / 2, box.y); });
    el.addEventListener('pointerout', away);
    el.addEventListener('focusout', away);
  };

  // fit(el, (width) => ...): draws once el has its width, and again whenever that changes
  const fit = (el, draw) => {
    let last = 0;
    new ResizeObserver(([change]) => {
      const width = Math.round(change.contentRect.width);
      if (width && width !== last) draw(last = width);
    }).observe(el);
  };

  // save(svg, 'name.png'): a drawing with a viewBox as a picture file, the way it looks right now. An SVG inside a picture knows nothing
  // of the page around it, so every part takes its present look along, and fonts and the tools' portraits go inside as well.
  // Gives back the picture's address, for browsers that cannot download: put it into an <img> to press and hold
  const looks = ['color', 'fill', 'fill-opacity', 'stroke', 'stroke-width', 'stroke-opacity', 'stroke-dasharray', 'stroke-dashoffset', 'stroke-linecap', 'stroke-linejoin', 'stop-color', 'stop-opacity', 'opacity', 'visibility', 'display',
    'font-family', 'font-size', 'font-weight', 'font-style', 'font-variant-numeric', 'letter-spacing', 'text-anchor', 'dominant-baseline', 'transform', 'transform-origin', 'transform-box', 'filter', 'clip-path', 'mix-blend-mode'];
  const save = async (svg, name, scale = 2) => {
    const copy = svg.cloneNode(true), box = svg.viewBox.baseVal, styles = document.createElementNS(svg.namespaceURI, 'style'), parts = [copy, ...copy.querySelectorAll('*')];
    [svg, ...svg.querySelectorAll('*')].forEach((el, i) => {
      const now = getComputedStyle(el);
      for (const look of looks) parts[i].style.setProperty(look, now.getPropertyValue(look));
      parts[i].style.animation = 'none'; // or it would start again inside the picture
    });
    styles.textContent = [...document.styleSheets].flatMap((sheet) => [...sheet.cssRules]).map((rule) => rule.cssText).join('\n');
    const portraits = new Set([...copy.querySelectorAll('use')].map((use) => document.querySelector(`[id="${use.getAttribute('href').slice(1)}"]`)));
    copy.prepend(styles, ...[...portraits].filter(Boolean).map((one) => one.cloneNode(true)));
    for (const side of ['width', 'height']) copy.setAttribute(side, box[side]);
    const picture = new Image(), paper = new OffscreenCanvas(box.width * scale, box.height * scale);
    picture.src = `data:image/svg+xml,${encodeURIComponent(new XMLSerializer().serializeToString(copy))}`;
    await picture.decode();
    paper.getContext('2d').drawImage(picture, 0, 0, paper.width, paper.height);
    const file = URL.createObjectURL(await paper.convertToBlob());
    Object.assign(document.createElement('a'), { href: file, download: name }).click();
    return file;
  };

  // when(3, (plate) => ...): once, as soon as plate 3 is on screen. Without kit.effects show the end result at once
  const plans = new Map(), when = (n, plan) => plans.set(`plate-${n}`, plan);
  const open = async () => {
    const single = asked.get('plate'), plates = [...document.querySelectorAll('.plate')];
    if (single) for (const p of plates) if (p.id !== `plate-${single}`) p.remove();
    await document.fonts.ready;
    const start = (p) => { const plan = plans.get(p.id); plans.delete(p.id); p.dataset.shown = ''; plan?.(p); };
    const watch = new IntersectionObserver((seen) => {
      for (const { target, intersectionRatio: share, intersectionRect: box } of seen) {
        if (share < 0.3 && box.height < innerHeight / 2) continue; // a plate can be much taller than a phone
        watch.unobserve(target);
        start(target);
      }
    }, { threshold: [0, 0.05, 0.1, 0.15, 0.2, 0.3] });
    for (const p of plates) if (p.isConnected) if (effects) watch.observe(p); else start(p);
    document.documentElement.dataset.state = 'open';
  };
  return { data, t, brief, pieces, part, day, time, tools, hue, badge, roll, tag, fit, save, when, open, effects };
})();
