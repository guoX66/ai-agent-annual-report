// See a built report the way a visitor does, in headless Chrome or Edge. Needs Node 22 or newer, no packages.
//   node browse.mjs snap <file.html> <plate> <size> <out.png> [--moving ms] [--do code] [--then ms] [--view]
//        one plate as a picture, plus problems found on it: script errors, sideways overflow, text that is tiny or cut off
//        --moving ms: with effects, taken after that long   --view: only what fits the window
//        --do: run this in the page first (a click, a scroll), then wait --then ms (400). A file the page saves meanwhile is written
//        next to the picture: x.png gives x-saved.png
//   node browse.mjs tour <file.html | address> <size> <off | on>
//        goes through all plates and presses everything, with effects off or on. Prints JSON: characters every font face draws,
//        all text a visitor can read, script errors, requests that left the page, and which fields of report.json the page has read
// In the page: data-allow="small" or "outside" excuses text from those two complaints, data-repeat="6" on a button presses it six
// times, data-skip leaves a button alone (one that saves a file, for example).
// Ends with code 3 when there is no browser, or when it does not start; its own words are printed then.
// Sizes: desktop laptop wide phone small, or 1440x900, or 390x844m (m = phone).   Another browser: set CHROME to its path.
import { spawn } from 'node:child_process';
import { existsSync, mkdirSync, mkdtempSync, readFileSync, rmSync, writeFileSync } from 'node:fs';
import { tmpdir } from 'node:os';
import { dirname, join, resolve } from 'node:path';
import { pathToFileURL } from 'node:url';

const [what, file, ...args] = process.argv.slice(2), online = /^https?:/.test(file);
if (!['snap', 'tour'].includes(what) || !file) { console.log(readFileSync(new URL(import.meta.url), 'utf8').split('\nimport ')[0].replace(/^\/\/ ?/gm, '')); process.exit(what && !/^-?-h/.test(what) ? 1 : 0); }
if (!online && !existsSync(file)) { console.error('no such file: ' + file); process.exit(1); }
const SIZES = { desktop: '1440x900', laptop: '1280x720', wide: '1920x1080', phone: '390x844m', small: '360x740m' };
const [, w, h, phone] = (SIZES[args[what === 'snap' ? 1 : 0]] || args[what === 'snap' ? 1 : 0]).match(/^(\d+)x(\d+)(m?)$/);
const flag = (k, other) => { const i = args.indexOf(k); return i < 0 ? other : args[i + 1]; };
const app = [process.env.CHROME, 'C:/Program Files/Google/Chrome/Application/chrome.exe', 'C:/Program Files (x86)/Google/Chrome/Application/chrome.exe', 'C:/Program Files (x86)/Microsoft/Edge/Application/msedge.exe',
  '/Applications/Google Chrome.app/Contents/MacOS/Google Chrome', '/Applications/Microsoft Edge.app/Contents/MacOS/Microsoft Edge', '/usr/bin/google-chrome', '/usr/bin/chromium', '/usr/bin/chromium-browser', '/snap/bin/chromium', '/usr/bin/microsoft-edge'].find((p) => p && existsSync(p));
if (!app) { console.error('No Chrome or Edge found. Set CHROME to its path.'); process.exit(3); }

const profile = mkdtempSync(join(tmpdir(), 'report-')), errors = new Set(), requests = new Set();
const browser = spawn(app, ['--headless=new', '--remote-debugging-port=0', `--user-data-dir=${profile}`, '--no-first-run', '--no-default-browser-check', '--disable-extensions', '--hide-scrollbars', '--force-color-profile=srgb', 'about:blank'], { stdio: ['ignore', 'ignore', 'pipe'] });
let said = '';
const leave = async (code) => { // without the browser's profile staying behind
  browser.removeAllListeners('exit');
  browser.kill();
  await new Promise((r) => setTimeout(r, 300));
  try { rmSync(profile, { recursive: true, force: true, maxRetries: 5, retryDelay: 200 }); } catch {}
  process.exit(code);
};
const fail = (why) => { console.error(`The browser did not start: ${why}. ${said.trim().slice(-500)}`); leave(3); };
const slow = setTimeout(fail, 15000, 'no answer in 15 seconds');
browser.on('error', (e) => fail(e.message)).on('exit', (code) => fail(`it ended with code ${code}`));
const address = await new Promise((ok) => { browser.stderr.on('data', (d) => { said += d; const m = said.match(/ws:\/\/\S+/); if (m) ok(m[0]); }); });
clearTimeout(slow);
browser.removeAllListeners('exit');
const limit = setTimeout(() => { console.error('timed out'); leave(2); }, 100000);
const socket = new WebSocket(address);
await new Promise((ok) => { socket.onopen = ok; });
let id = 0, session;
const open = new Map(), pause = (ms) => new Promise((r) => setTimeout(r, ms));
socket.onmessage = (e) => {
  const m = JSON.parse(e.data), p = m.params;
  if (m.id) { const q = open.get(m.id); open.delete(m.id); m.error ? q.no(new Error(m.error.message)) : q.ok(m.result); }
  if (m.method === 'Runtime.exceptionThrown') errors.add((p.exceptionDetails.exception?.description || p.exceptionDetails.text).slice(0, 300));
  if (m.method === 'Runtime.consoleAPICalled' && p.type === 'error') errors.add(p.args.map((a) => a.value || a.description).join(' ').slice(0, 300));
  if (m.method === 'Network.requestWillBeSent' && /^https?:/.test(p.request.url)) requests.add(p.request.url.slice(0, 200));
};
const send = (method, params = {}) => new Promise((ok, no) => { open.set(++id, { ok, no }); socket.send(JSON.stringify({ id, method, params, sessionId: session })); });
const run = async (expression) => { const r = await send('Runtime.evaluate', { expression, awaitPromise: true, returnByValue: true }); if (r.exceptionDetails) errors.add('script given: ' + (r.exceptionDetails.exception?.description || r.exceptionDetails.text).slice(0, 300)); return r.result.value; };
const { targetId } = await send('Target.createTarget', { url: 'about:blank' });
session = (await send('Target.attachToTarget', { targetId, flatten: true })).sessionId;
for (const d of ['Runtime', 'Page', 'Network']) await send(`${d}.enable`);
await send('Emulation.setDeviceMetricsOverride', { width: +w, height: +h, deviceScaleFactor: phone ? 2 : 1, mobile: !!phone });
await send('Emulation.setEmulatedMedia', { features: [{ name: 'prefers-reduced-motion', value: 'no-preference' }] });
const visit = async (query) => {
  await send('Page.navigate', { url: (online ? file : pathToFileURL(resolve(file)).href) + query });
  for (let i = 0; i < 400; i++) {
    if ((await run('document.documentElement?.dataset.state')) === 'open') return;
    await pause(50);
  }
  console.error('the page did not open in 20 seconds. ' + [...errors].join(' | '));
  await leave(1);
};

if (what === 'snap') {
  const n = args[0], out = args[2], moving = flag('--moving', null);
  await send('Page.addScriptToEvaluateOnNewDocument', { source: `
    const press = HTMLAnchorElement.prototype.click;
    HTMLAnchorElement.prototype.click = function () {
      if (!this.download) { press.call(this); return; }
      window.kept = fetch(this.href).then((r) => r.blob()).then((b) => new Promise((ok) => { const f = new FileReader(); f.onload = () => ok({ name: this.download, data: f.result.split(',')[1] }); f.readAsDataURL(b); }));
    };` });
  await visit(`?plate=${n}&effects=${moving === null ? 'off' : 'on'}`);
  await pause(moving === null ? 250 : +moving);
  if (flag('--do')) { await run(flag('--do')); await pause(+flag('--then', 400)); }
  const found = await run(`(() => {
    const plate = document.getElementById('plate-${n}'), remarks = new Set(), excused = (e, what) => e.closest('[data-allow~="' + what + '"]');
    if (!plate) return { missing: true };
    const texts = document.createTreeWalker(plate, NodeFilter.SHOW_TEXT);
    while (texts.nextNode()) {
      const e = texts.currentNode.parentElement, words = texts.currentNode.data.trim();
      if (!words || !e.checkVisibility({ opacityProperty: true, visibilityProperty: true })) continue;
      const look = getComputedStyle(e), box = e.getBoundingClientRect(), quote = words.slice(0, 20);
      if (parseFloat(look.fontSize) < 13 && !(e instanceof SVGElement) && !excused(e, 'small')) remarks.add(look.fontSize + ' is small: ' + quote);
      if ((box.left < -1 || box.right > innerWidth + 1) && !excused(e, 'outside')) remarks.add('outside the window: ' + quote);
      if (look.overflowX !== 'visible' && e.clientWidth && e.scrollWidth > e.clientWidth + 2) remarks.add('cut off: ' + quote);
    }
    return { sideways: document.documentElement.scrollWidth > innerWidth, height: plate.offsetHeight, window: innerHeight, remarks: [...remarks].slice(0, 12) };
  })()`);
  if (found.missing) { console.error('no plate ' + n + ' in this file'); await leave(1); }
  const picture = await send('Page.captureScreenshot', args.includes('--view') || found.height <= +h ? {} : { captureBeyondViewport: true, clip: { x: 0, y: 0, width: +w, height: Math.min(found.height, 8000), scale: 1 } });
  mkdirSync(dirname(resolve(out)), { recursive: true });
  writeFileSync(out, Buffer.from(picture.data, 'base64'));
  const kept = await run('window.kept || null');
  if (kept) { found.saved = out.replace(/\.png$/i, '') + '-saved.' + (kept.name.split('.').pop() || 'png'); writeFileSync(found.saved, Buffer.from(kept.data, 'base64')); }
  console.log(JSON.stringify({ out, ...found, errors: [...errors], requests: [...requests] }));
} else {
  const on = args[1] === 'on';
  // from before the page's own scripts: which characters are painted on canvas, and in which font
  await send('Page.addScriptToEvaluateOnNewDocument', { source: `
    window.walked = { drawn: {}, words: new Set(), read: new Set() };
    const parse = JSON.parse;
    JSON.parse = (...given) => { // the first thing parsed is report.json: note what is read of it, two levels deep
      JSON.parse = parse;
      const watch = (thing, path) => new Proxy(thing, { get: (own, key) => {
        const value = own[key], here = path + String(key);
        if (!Object.hasOwn(own, key)) return value;
        walked.read.add(here);
        return !path && value && typeof value === 'object' && !Array.isArray(value) && key !== 'days' ? watch(value, here + '.') : value;
      } });
      return watch(parse(...given), '');
    };
    walked.ink = (font, weight, words) => { const face = font.split(',')[0].replace(/['"]/g, '').trim() + ' ' + weight; const set = walked.drawn[face] ||= new Set(); for (const c of words) set.add(c); };
    for (const way of ['fillText', 'strokeText']) {
      const real = CanvasRenderingContext2D.prototype[way];
      CanvasRenderingContext2D.prototype[way] = function (words, ...rest) { const [, weight = '400', family] = this.font.match(/^(\\d{3}|bold)? ?[\\d.]+px (.+)$/) || []; if (family) walked.ink(family, weight.replace('bold', '700'), String(words)); walked.words.add('canvas: ' + words); return real.call(this, words, ...rest); };
    }` });
  await visit(`?effects=${on ? 'on' : 'off'}`);
  await run(`(async () => {
    const rest = (ms) => new Promise((go) => setTimeout(go, ms));
    const read = (part) => {
      const place = part.closest('.plate')?.id || part.id || 'page', texts = document.createTreeWalker(part, NodeFilter.SHOW_TEXT);
      while (texts.nextNode()) {
        const e = texts.currentNode.parentElement;
        if (!texts.currentNode.data.trim() || !e.checkVisibility() || e.closest('script,style')) continue;
        const look = getComputedStyle(e);
        walked.ink(look.fontFamily, look.fontWeight, texts.currentNode.data);
        if (!e.closest('[data-rolling]')) walked.words.add(place + ': ' + (e.closest('p,li,td,h1,h2,h3,button,summary,text,figcaption') || e).textContent.replace(/\\s+/g, ' ').trim().slice(0, 400));
      }
      for (const e of part.querySelectorAll('*')) for (const side of ['::before', '::after']) { const look = getComputedStyle(e, side); if (look.content.startsWith('"')) walked.ink(look.fontFamily, look.fontWeight, look.content.slice(1, -1)); }
    };
    const label = document.getElementById('tag');
    for (const plate of document.querySelectorAll('.plate')) {
      const from = plate.offsetTop;
      for (let y = from; y <= from + Math.max(0, plate.offsetHeight - innerHeight); y += 240) { scrollTo({ top: y, behavior: 'instant' }); await rest(${on ? 60 : 5}); read(plate); }
      scrollTo({ top: from, behavior: 'instant' });
      await rest(${on ? 1300 : 20});
      for (const fold of plate.querySelectorAll('details')) fold.open = true;
      read(plate);
      for (const e of plate.querySelectorAll('[tabindex], button')) {
        if (e.matches('[data-skip]')) continue;
        e.dispatchEvent(new PointerEvent('pointerover', { bubbles: true, clientX: 200, clientY: 200 }));
        if (label.matches(':popover-open')) read(label);
        if (e.matches('button')) for (let i = +(e.dataset.repeat || 1); i > 0; i--) { e.click(); await rest(${on ? 80 : 10}); read(plate); }
        e.dispatchEvent(new PointerEvent('pointerout', { bubbles: true }));
      }
      for (const slider of plate.querySelectorAll('input[type=range]')) for (let v = +slider.min; v <= +slider.max; v += +slider.step || 1) { slider.value = v; slider.dispatchEvent(new Event('input', { bubbles: true })); read(plate); }
    }
    for (const e of document.querySelectorAll('[aria-label]')) walked.words.add('label: ' + e.getAttribute('aria-label'));
  })()`);
  const got = JSON.parse(await run('JSON.stringify({ drawn: Object.fromEntries(Object.entries(walked.drawn).map(([face, set]) => [face, [...set].join("")])), words: [...walked.words], read: [...walked.read] })'));
  process.stdout.write(JSON.stringify({ ...got, errors: [...errors], requests: [...requests].filter((u) => u !== file) }));
}
clearTimeout(limit);
socket.close();
await leave(what === 'snap' && errors.size ? 1 : 0);
