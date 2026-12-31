"""Run the whole pipeline on made-up logs and compare it with answers worked out beforehand.   python selftest.py [--keep FOLDER]

Run it once before touching real logs, and again after changing a script. It uses a temporary home folder and never looks at yours.
The made-up logs contain the traps that real ones have: replies written twice, resumed and forked sessions, copies, a session that is gone
but still in CC Switch's ledger, messages around New Year, helpers, scripts, a bot, passwords inside a message, damaged lines, files and sessions, and a folder that must be left alone.
"""
import argparse, atexit, hashlib, json, os, shutil, struct, zlib, sqlite3, subprocess, sys, tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
sys.stdout.reconfigure(encoding='utf-8')
p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
p.add_argument('--keep', help='leave the made-up home and project in this folder')
a = p.parse_args()
root = os.path.abspath(a.keep) if a.keep else tempfile.mkdtemp(prefix='report-test-')
if not a.keep:
    atexit.register(shutil.rmtree, root, ignore_errors=True)
home, far, project = (os.path.join(root, n) for n in ('home', 'far', 'project'))
want = dict(tokens={}, requests=0, messages=0)


def write(base, path, rows):
    f = os.path.join(base, path)
    os.makedirs(os.path.dirname(f), exist_ok=True)
    with open(f, 'w', encoding='utf-8', newline='\n') as h:
        h.writelines(json.dumps(r, ensure_ascii=False, separators=(',', ':')) + '\n' for r in rows)


def expect(tool, tokens=0, requests=0, messages=0):
    want['tokens'][tool] = want['tokens'].get(tool, 0) + tokens
    want['requests'] += requests
    want['messages'] += messages


# ---------------------------------------------------------------- Claude Code
def c_user(sid, ts, text, uid, **more):
    return dict(type='user', sessionId=sid, parentUuid=None, timestamp=ts, uuid=uid, cwd=more.pop('cwd', '/work/recipes'), entrypoint=more.pop('entrypoint', 'cli'), message=dict(role='user', content=text), **more)


def c_reply(sid, ts, mid, out, fresh=10, read=1000, write_=100, hour=0, model='claude-test-1', content=(), **more):
    return dict(type='assistant', sessionId=sid, parentUuid='x', timestamp=ts, uuid=mid + str(out), cwd=more.pop('cwd', '/work/recipes'), entrypoint=more.pop('entrypoint', 'cli'),
                message=dict(id=mid, role='assistant', model=model, content=list(content), usage=dict(input_tokens=fresh, cache_read_input_tokens=read, cache_creation_input_tokens=write_, output_tokens=out,
                                                                                                    cache_creation=dict(ephemeral_1h_input_tokens=hour))), **more)


one = [c_user('c1', '2025-12-31T16:30:00.000Z', '新年第一条：给菜谱加一个按食材查找的功能', 'u1'),       # half past midnight on New Year's Day at +8
       c_reply('c1', '2025-12-31T16:30:09.000Z', 'm1', 5), c_reply('c1', '2025-12-31T16:30:10.000Z', 'm1', 50),   # one reply on two lines
       c_user('c1', '2026-03-05T02:00:00.000Z', '测试库密码是 hunter2Secret!，key 是 sk-abcdefghijklmnop1234567890', 'u2'),
       c_reply('c1', '2026-03-05T02:00:30.000Z', 'm2', 40, hour=60, content=[dict(type='tool_use', id='t1', name='Edit', input={})]),
       dict(c_user('c1', '2026-03-05T02:00:31.000Z', [dict(type='tool_result', tool_use_id='t1', content='ok')], 'u3'), toolUseResult=dict(filePath='/work/recipes/search.js', structuredPatch=[dict(lines=['+a', '+b', '-c', ' d'])]))]
write(home, '.claude/projects/-work-recipes/c1.jsonl', one)
write(home, '.claude/projects/-work-recipes/c2.jsonl', one + [c_user('c2', '2026-03-05T03:00:00.000Z', '继续', 'u4'), c_reply('c2', '2026-03-05T03:00:05.000Z', 'm3', 30),
                                                           c_user('c2', '2026-12-31T17:00:00.000Z', '已经是明年了', 'u5'), c_reply('c2', '2026-12-31T17:00:05.000Z', 'm4', 30)])  # resumed; the end is next year at +8
expect('claude', 1160 + 1150 + 1140, 3, 3)
write(home, '.claude/projects/-work-recipes/c1/subagents/agent-a1.jsonl', [c_user('c1', '2026-03-05T02:01:00.000Z', 'look through the search code', 'u6'),
      c_reply('c1', '2026-03-05T02:01:05.000Z', 'm5', 20, content=[dict(type='tool_use', id='t2', name='Read', input={})]), c_reply('c1', '2026-03-05T02:01:09.000Z', 'm6', 20)])
expect('claude', 1130 * 2, 2)
write(home, '.claude/projects/-work-cron/c3.jsonl', [c_user('c3', '2026-04-01T00:00:00.000Z', 'nightly job', 'u7', cwd='/work/cron', entrypoint='sdk-cli'), c_reply('c3', '2026-04-01T00:00:05.000Z', 'm7', 10, cwd='/work/cron', entrypoint='sdk-cli')])
expect('claude', 1120, 1)
write(home, '.claude/projects/-work-daybot/c4.jsonl', [c_user('c4', '2026-04-02T00:00:00.000Z', '每日一句', 'u8', cwd='/work/daybot'), c_reply('c4', '2026-04-02T00:00:05.000Z', 'm8', 10, cwd='/work/daybot')])
expect('claude', 1120, 1)
with open(os.path.join(home, '.claude/projects/-work-cron/c3.jsonl'), 'a', encoding='utf-8') as h:
    h.write('{"type":"assistant","message":{"id":"broken\n')
with open(os.path.join(home, '.claude', 'stats-cache.json'), 'w') as h:
    json.dump(dict(dailyActivity=[dict(date='2026-02-20', messageCount=9, sessionCount=1), dict(date='2026-03-05', messageCount=2, sessionCount=1)]), h)


# ---------------------------------------------------------------- Codex
def x(ts, kind, **payload):
    return dict(timestamp=ts, type=kind, payload=payload)


def x_tokens(ts, total, last):
    u = lambda n: dict(input_tokens=n - 10, cached_input_tokens=n - 60, output_tokens=10, total_tokens=n)
    return x(ts, 'event_msg', type='token_count', info=dict(total_token_usage=u(total) if total == last else dict(input_tokens=total - 20, cached_input_tokens=total - 120, output_tokens=20, total_tokens=total), last_token_usage=u(last)))


meta = lambda i, ts, **m: x(ts, 'session_meta', id=i, timestamp=ts, cwd=m.pop('cwd', '/work/travel'), originator=m.pop('originator', 'codex-tui'), cli_version='1', source=m.pop('source', 'cli'), **m)
start = [meta('x1', '2026-03-06T01:00:00.000Z'), x('2026-03-06T01:00:01.000Z', 'turn_context', model='gpt-test-2'), x('2026-03-06T01:00:02.000Z', 'event_msg', type='user_message', message='把五天的行程排成一张表'),
         x_tokens('2026-03-06T01:01:00.000Z', 500, 500), x_tokens('2026-03-06T01:02:00.000Z', 1100, 600), x_tokens('2026-03-06T01:02:05.000Z', 1100, 600)]     # the last total is sent twice
rest = [x('2026-03-06T01:02:06.000Z', 'token_usage_record', model='gpt-test-2', usage=dict(input_tokens=490, cached_input_tokens=440, output_tokens=10, total_tokens=500)),
        x('2026-03-06T01:02:07.000Z', 'token_usage_record', model='gpt-test-2', usage=dict(input_tokens=590, cached_input_tokens=540, output_tokens=10, total_tokens=600)),
        x('2026-03-06T01:02:08.000Z', 'token_usage_record', model='gpt-test-2', usage=dict(input_tokens=690, cached_input_tokens=0, output_tokens=10, total_tokens=700)),    # compacting: in no running total
        x('2026-03-06T06:00:00.000Z', 'event_msg', type='task_complete', duration_ms=5 * 3600 * 1000)]                                                             # its clock ran on through a silence of nearly five hours
write(home, '.codex/sessions/2026/03/06/rollout-2026-03-06T09-00-00-x1.jsonl', start + rest)
write(home, '.codex/archived_sessions/rollout-2026-03-06T09-00-00-x1.jsonl', start + rest)          # the same file kept twice
expect('codex', 500 + 600 + 700, 3, 1)
write(home, '.codex/sessions/2026/03/06/rollout-2026-03-06T10-00-00-x2.jsonl', [meta('x2', '2026-03-06T02:00:00.000Z', source=dict(subagent='worker'), thread_source='subagent', forked_from_id='x1', parent_thread_id='x1')]
      + [dict(r, timestamp='2026-03-06T02:00:01.000Z') for r in start] + [x_tokens('2026-03-06T02:05:00.000Z', 1500, 400)])                                         # a fork writes its parent's history again
expect('codex', 400, 1)
write(home, '.codex/sessions/2026/03/07/rollout-2026-03-07T10-00-00-x3.jsonl', [meta('x3', '2026-03-07T02:00:00.000Z', source='exec', originator='codex_exec'), x('2026-03-07T02:00:01.000Z', 'turn_context', model='gpt-test-2'),
      x('2026-03-07T02:00:02.000Z', 'event_msg', type='user_message', message='called by a script'), x_tokens('2026-03-07T02:01:00.000Z', 300, 300)])
expect('codex', 300, 1)
with open(os.path.join(home, '.codex/sessions/2026/03/07/rollout-2026-03-07T10-00-00-x3.jsonl'), 'a', encoding='utf-8') as h:
    h.write('{"timestamp":"2026-03-07T02:01:30.000Z","type":"turn_context","payload":{"mod\n')

# ---------------------------------------------------------------- the others
os.makedirs(home + '/.local/share/opencode')
db = sqlite3.connect(home + '/.local/share/opencode/opencode.db')
db.executescript('create table session_v2(id, directory, parent_id); create table session_message(session_id, type, data); create table session_part(session_id, type, data);')
db.execute("insert into session_v2 values('o0','/work/recipes',null), ('o1','/work/recipes',null)")
db.execute("insert into session_message values('o0','user','{\"time\": ')")          # damaged: only this session is lost
db.execute('insert into session_message values(?,?,?)', ('o1', 'user', json.dumps(dict(time=dict(created=1773000000000), text='图片小一点'))))
db.execute('insert into session_message values(?,?,?)', ('o1', 'assistant', json.dumps(dict(time=dict(created=1773000060000), model=dict(id='some-model', providerID='router'), tokens=dict(input=100, output=20, reasoning=5, cache=dict(read=300, write=0))))))
db.commit()
db.close()
expect('opencode', 425, 1, 1)
os.makedirs(home + '/.gemini/tmp/p1/chats')
json.dump(dict(sessionId='g1', messages=[dict(type='user', timestamp='2026-05-01T04:00:00.000Z', content='你好'), dict(type='gemini', timestamp='2026-05-01T04:00:05.000Z', model='gemini-test-1', tokens=dict(input=200, cached=150, output=30, thoughts=20))]),
          open(home + '/.gemini/tmp/p1/chats/session-1.json', 'w', encoding='utf-8'), ensure_ascii=False)
open(home + '/.gemini/tmp/p1/chats/session-0.json', 'w').write('{"sessionId": ')
expect('gemini', 250, 1, 1)
g = lambda i, kind, at, **more: dict(id=i, timestamp=f'2026-05-03T04:00:{at}.000Z', type=kind, **more)
write(home, '.gemini/tmp/recipes/chats/session-2026-05-03T04-00-g2.jsonl', [dict(sessionId='g2', projectHash='h', kind='main'), g('a', 'user', '00', content=[dict(text='首页翻成英文')]), g('b', 'gemini', '05', content='', model='gemini-test-1'),
      g('b', 'gemini', '05', content='好', model='gemini-test-1', tokens=dict(input=300, cached=100, output=20, thoughts=10, tool=0, total=330)), {'$set': dict(lastUpdated='x')}, {'$rewindTo': 'b'}])   # one reply, written again when its tokens were known
write(home, '.gemini/tmp/recipes/chats/g2/g3.jsonl', [dict(sessionId='g3', projectHash='h', kind='subagent'), g('c', 'user', '02', content='check the links'), g('d', 'gemini', '03', content='ok', model='gemini-test-1', tokens=dict(input=50, cached=0, output=5, total=55))])
open(home + '/.gemini/tmp/recipes/.project_root', 'w').write('/work/recipes')
expect('gemini', 330 + 55, 2, 1)
q = lambda i, sid, at, kind, parts, **more: dict(uuid=i, parentUuid=None, sessionId=sid, timestamp=f'2026-05-04T04:00:{at}.000Z', type=kind, cwd='/work/recipes', version='1', message=dict(role='user' if kind == 'user' else 'model', parts=parts), **more)
first = [q('qa', 'q1', '00', 'user', [dict(text='加一个购物清单')]), q('qb', 'q1', '04', 'assistant', [dict(functionCall=dict(name='edit'))], model='qwen-test-1',
         usageMetadata=dict(promptTokenCount=400, cachedContentTokenCount=300, candidatesTokenCount=40, thoughtsTokenCount=15, totalTokenCount=440)), q('qc', 'q1', '09', 'user', [dict(text='scheduled')], subtype='cron')]
write(home, '.qwen/projects/-work-recipes/chats/q1.jsonl', first)
write(home, '.qwen/projects/-work-recipes/chats/q2.jsonl', [dict(r, sessionId='q2', forkedFrom=dict(sessionId='q1', messageUuid=r['uuid'])) for r in first] + [q('qd', 'q2', '20', 'user', [dict(text='换一种排法')]),    # a branch copies what came before it
      q('qe', 'q2', '25', 'assistant', [dict(text='好')], model='qwen-test-1', usageMetadata=dict(promptTokenCount=90, candidatesTokenCount=10, totalTokenCount=100))])
write(home, '.qwen/projects/-work-recipes/subagents/q1/agent-z.jsonl', [q('qf', 'q1', '03', 'user', [dict(text='look around')], isSidechain=True), q('qg', 'q1', '03', 'assistant', [dict(text='done')], isSidechain=True, model='qwen-test-1', usageMetadata=dict(promptTokenCount=50, candidatesTokenCount=10, totalTokenCount=60))])
expect('qwen', 440 + 100 + 60, 3, 2)
k = lambda at, kind, **body: dict(timestamp=1778500000.5 + at, message=dict(type=kind, payload=body))
spent = lambda other, out, cached=0, written=0: dict(token_usage=dict(input_other=other, output=out, input_cache_read=cached, input_cache_creation=written))
os.makedirs(home + '/.kimi')
json.dump(dict(work_dirs=[dict(path='/work/travel', kaos='local')]), open(home + '/.kimi/kimi.json', 'w'))
begun = [dict(type='metadata', protocol_version='1'), k(0, 'TurnBegin', user_input=[dict(type='text', text='订哪天的票便宜')]), k(5, 'StatusUpdate', **spent(30, 7, 500, 3)), k(8, 'SubagentEvent', agent_id='a', event=dict(type='StatusUpdate', payload=spent(10, 1)))]
place = '.kimi/sessions/' + hashlib.md5(b'/work/travel').hexdigest()
write(home, place + '/k1/wire.jsonl', begun)
write(home, place + '/k2/wire.jsonl', begun + [k(90, 'TurnBegin', user_input='那就周二'), k(95, 'StatusUpdate', **spent(15, 5))])                          # a fork: the old events once more, then its own
expect('kimi', 540 + 11 + 20, 3, 2)
write(home, '.openclaw/agents/main/sessions/w1.jsonl', [dict(timestamp=t, message=dict(role='user', content='提醒我浇花')) for t in ('2026-05-02T04:00:00.000Z', '2026-05-02T04:00:02.000Z')]                        # a retry, written twice
      + [dict(timestamp='2026-05-02T04:00:09.000Z', message=dict(role='assistant', model='gpt-test-2', content=[], usage=dict(input=50, cacheRead=0, cacheWrite=0, output=10, totalTokens=60)))])
expect('openclaw', 60, 1, 1)
write(home, '.dsh/sessions/recipes/d1/session.v2.jsonl', [dict(type='session'), dict(type='user/message', time=1778000000000, data=dict(message=dict(content='补一段说明'))),
      dict(type='assistant/message', time=1778000060000, data=dict(message=dict(source=dict(model='deepseek-test-1')), usage=dict(inputTokens=70, cacheReadTokens=700, cacheWriteTokens=0, outputTokens=30)))])
expect('dsh', 800, 1, 1)
os.makedirs(home + '/.cc-switch')
db = sqlite3.connect(home + '/.cc-switch/cc-switch.db')
db.executescript('create table usage_daily_rollups(date, app_type, model, request_count, input_tokens, cache_read_tokens, cache_creation_tokens, output_tokens); create table session_log_sync(file_path, last_modified);')
db.execute("insert into usage_daily_rollups values('2026-02-20','claude','claude-test-0',4,100,8000,900,1000)")          # its transcript is gone
db.execute("insert into usage_daily_rollups values('2026-03-05','claude','claude-test-1',4,40,4000,400,110)")            # still on disk: must not count twice
db.commit()
db.close()
expect('claude', 10000, 4)

# ---------------------------------------------------------------- another machine, reached through a stand-in for ssh
write(far, '.codex/sessions/2026/06/01/rollout-2026-06-01T10-00-00-y1.jsonl', [meta('y1', '2026-06-01T02:00:00.000Z'), x('2026-06-01T02:00:01.000Z', 'turn_context', model='gpt-test-1'),
      x('2026-06-01T02:00:02.000Z', 'event_msg', type='user_message', message='这趟火车几点到'), x_tokens('2026-06-01T02:01:00.000Z', 900, 900)])
expect('codex', 900, 1, 1)
fake = os.path.join(root, 'fake_ssh.py')
open(fake, 'w').write(f'import os, re, subprocess, sys\nenv = dict(os.environ, HOME={far!r}, USERPROFILE={far!r}, APPDATA={far!r}, LOCALAPPDATA={far!r})\nsys.exit(subprocess.run([a or b for a, b in re.findall(r\'"([^"]*)"|(\\S+)\', sys.argv[-1])], env=env, stdin=0, stdout=1).returncode)\n')

# ---------------------------------------------------------------- run
if os.path.exists(project):
    shutil.rmtree(project)
shutil.copytree(os.path.join(HERE, '..', 'assets'), project)
conf = json.load(open(project + '/config.json', encoding='utf-8'))
conf.update(year=2026, timezone=8, title='自测', bots='daybot', machines=[dict(id='local', name='我的电脑'), dict(id='far', name='服务器', ssh='nowhere', python=f'"{sys.executable}"')],
            topics=[dict(name='火车', words='火车'), dict(name='菜谱', folder='recipes'), dict(name='旅行', folder='travel')])
conf['share'].update(rename={'旅行': '计划'}, leave_out=['cost', 'person.by_weekday'])
json.dump(conf, open(project + '/config.json', 'w', encoding='utf-8'), ensure_ascii=False, indent=2)
json.dump(dict(checked='2026-07-01', currency='USD', models={'claude-test-1': [4, .2, 5, 20, 8], 'gpt-test-2': [2, .2, 2, 10]}), open(project + '/prices.json', 'w'))
open(project + '/extra.py', 'w').write("def extra(report, data):\n    return dict(first_hour=data['messages'][0]['at'].hour, topics=sorted({m['topic'] for m in data['messages']}), all=len(data['messages']))\n")
open(project + '/page/plates/00-shared.html', 'w', encoding='utf-8').write('<script>kit.doubled = (n) => n * 2;</script>')
open(project + '/page/plates/04-poster.html', 'w', encoding='utf-8').write("""<section class="plate" id="plate-4"><svg class="art" viewBox="0 0 60 80" width="60" height="80"></svg><button data-skip>save</button><p class="rolls"></p></section>
<style>@keyframes come { from { opacity: 0 } } #plate-4 { color: #0000ff } .art rect { fill: currentColor; animation: come .2s both }</style>
<script>const here = document.getElementById('plate-4'), art = here.querySelector('svg'); art.innerHTML = kit.t`<rect width="60" height="80"/>`; here.querySelector('button').onclick = () => kit.save(art, 'poster.png');
kit.when(4, () => kit.roll(here.querySelector('.rolls'), kit.doubled(kit.data.sum.requests)));</script>
""")
env = {k: v for k, v in os.environ.items() if k not in ('CLAUDE_CONFIG_DIR', 'CODEX_HOME', 'XDG_DATA_HOME', 'XDG_CONFIG_HOME')}
for d in ('Local', 'Roaming'):  # Chrome does not start without them
    os.makedirs(f'{home}/AppData/{d}', exist_ok=True)
env.update(HOME=home, USERPROFILE=home, APPDATA=home + '/AppData/Roaming', LOCALAPPDATA=home + '/AppData/Local', PYTHONIOENCODING='utf-8', REPORT_SSH=json.dumps([sys.executable, fake]))
fails = 0


def step(*cmd):
    r = subprocess.run([str(c) for c in cmd], env=env, capture_output=True, text=True, encoding='utf-8')
    if r.returncode:
        print('出错：', *cmd[1:3], '\n', r.stdout[-1500:], r.stderr[-1500:])
        sys.exit(1)
    return r.stdout


def same(what, got, should):
    global fails
    fails += got != should
    print('通过  ' if got == should else '不通过', what, '' if got == should else f'得到 {got}，应为 {should}')


step(sys.executable, HERE + '/collect.py', project)
R, D = (json.load(open(f'{project}/{n}.json', encoding='utf-8')) for n in ('report', 'detail'))
same('各工具的 token', {t['id']: t['tokens'] for t in R['tools']}, want['tokens'])
same('请求次数', R['sum']['requests'], want['requests'])
same('你发的消息，不算脚本、机器人和子代理', R['sum']['messages'], want['messages'])
same('每个工具用了几天，脚本和机器人的日子另算', [(t['days'], t['working_days']) for t in R['tools'] if t['id'] == 'claude'], [(3, 5)])
same('按账本补回已删除的会话', R['sum']['restored'], 10000)
same('按时区算的头尾两天', (R['about']['first'], R['about']['last']), ('2026-01-01', '2026-06-01'))
same('会话种类', {k: sum(s['kind'] == k for s in D['sessions']) for k in ('you', 'helper', 'called', 'bot')}, dict(you=13, helper=4, called=2, bot=1))
by_topic = {q['name']: q['tokens'] for q in R['topics']}
same('归类按规则的先后，子代理和叫它的会话在一起', (by_topic['火车'], by_topic['旅行']), (900, 1800 + 400 + 300 + 571))
same('项目自己的统计 extra.py', R['extra'], dict(first_hour=0, topics=sorted(['其他', '旅行', '火车', '菜谱']), all=want['messages']))
same('长时间没动静的空档从时长里扣掉', R['agents']['longest_turn']['hours'], round(5 - (3600 * 5 - 128 - 0) / 3600, 1))
same('改动的行数', (R['code']['added'], R['code']['removed']), (2, 1))
same('只剩痕迹的日子', [d for d, v in R['days'].items() if v.get('trace')], ['2026-02-20'])
same('坏掉的两行、一个文件和一个会话都报出来了', sorted(x.split(':')[0] for x in D['problems']), ['local claude c3.jsonl', 'local codex rollout-2026-03-07T10-00-00-x3.jsonl', 'local gemini session-0.json', 'local opencode o0'])
logs = ''.join(open(os.path.join(project, 'logs', f), encoding='utf-8').read() for f in os.listdir(project + '/logs'))
same('密码和密钥已打码', [s for s in ('hunter2Secret', 'sk-abcdefghij') if s in logs], [])
step(sys.executable, HERE + '/build.py', project)
step(sys.executable, HERE + '/build.py', project, '--share')
checked = step(sys.executable, HERE + '/check.py', project)
same('隐私、离线和加总检查', '全部通过' in checked, True)
if shutil.which('node') and '页面从来不读的字段' in checked:
    idle = checked.split('页面从来不读的字段，可以写进 leave_out：', 1)[1].split('\n')[0].strip().split('、')
    same('列得出页面没用到的字段', ('days' in idle, 'agents' in idle, 'cost' in idle, 'sum.requests' in idle), (True, True, False, False))
page = open(project + '/dist/report-share.html', encoding='utf-8').read()
same('分享版：换名、去掉金额和每天的条数、时间到小时', ('旅行' in page, '"cost"' in page, '"busiest":["2026-03-05",null]' in page, '"at":"2026-01-01T00:00"' in page), (False, False, True, True))
if shutil.which('node'):
    r = subprocess.run(['node', HERE + '/browse.mjs', 'tour', project + '/dist/report.html', 'desktop', 'on'], capture_output=True)
    if r.returncode:
        print('跳过  ' if r.returncode == 3 else '不通过', '浏览器检查：', r.stderr.decode('utf-8', 'replace').strip()[-600:])
        fails += r.returncode != 3
    else:
        w = json.loads(r.stdout.decode('utf-8'))
        same('在浏览器里走一遍，没有报错和外部请求', (w['errors'], w['requests'], len(w['words']) > 15), ([], [], True))
        same('走一遍时不把滚动中的数字当成最终的数字', [x for x in w['words'] if x.startswith('plate-4') and 'save' not in x], [f"plate-4: {want['requests'] * 2:,}"])
        same('看得出页面读了哪些字段', ('sum.requests' in w['read'], 'agents' in w['read'], 'days' in w['read']), (True, False, False))
        shot = json.loads(step('node', HERE + '/browse.mjs', 'snap', project + '/dist/report.html', 4, 'desktop', project + '/draft/p.png', '--moving', 600, '--do', "document.querySelector('#plate-4 button').click()", '--then', 1500))
        png = open(shot['saved'], 'rb').read()
        rows, at = b'', 8
        while at < len(png):
            size, kind = struct.unpack('>I4s', png[at:at + 8])
            rows += png[at + 8:at + 8 + size] if kind == b'IDAT' else b''
            at += size + 12
        same('存成的图片：两倍大小，动画放完的样子，颜色对', (struct.unpack('>II', png[16:24]), tuple(zlib.decompress(rows)[1:4])), ((120, 160), (0, 0, 255)))
else:
    print('跳过   浏览器检查：没装 Node')

# ---------------------------------------------------------------- once more, with a folder that must be left alone
def refused(*cmd):
    return subprocess.run([str(c) for c in cmd], env=env, capture_output=True).returncode != 0


def keep(**more):
    conf.update(more)
    json.dump(conf, open(project + '/config.json', 'w', encoding='utf-8'), ensure_ascii=False, indent=2)


conf['share']['leave_out'] = ['person.nonsense']
keep()
same('leave_out 写错名字会报错', refused(sys.executable, HERE + '/build.py', project, '--share'), True)
total = lambda: json.load(open(project + '/report.json', encoding='utf-8'))['sum']['tokens']
keep(hide=['王小明', 'Ann'])
found = []
for text in ('由王小明制作', '给Ann的', 'Anna 的'):
    open(project + '/dist/named.html', 'w', encoding='utf-8').write(text)
    found.append(refused(sys.executable, HERE + '/check.py', project, project + '/dist/named.html'))
same('hide 里的中文名、挨着汉字的英文名都查得到', found, [True, True, False])
write(home, '.claude/projects/-work-secret/c5.jsonl', [c_user('c5', '2026-05-03T00:00:00.000Z', '内部报价单', 'u9', cwd='/work/secret'), c_reply('c5', '2026-05-03T00:00:05.000Z', 'm9', 10, cwd='/work/secret')])
keep(skip='/secret')
same('改了 skip 却没有重读日志，统计会拒绝', refused(sys.executable, HERE + '/make_report.py', project), True)
step(sys.executable, HERE + '/collect.py', project)
left = ''.join(open(os.path.join(d, f), encoding='utf-8').read() for d in (project, project + '/logs') for f in os.listdir(d) if f.endswith(('.json', '.jsonl')) and f not in ('config.json', 'about.json'))
known = sum(want['tokens'].values()) - 10000 - want['tokens']['openclaw']          # without the ledger, and without sessions that do not say where they ran
same('不能碰的文件夹：没有文字，也没有用量', ('内部报价' in left, 'secret' in left, total()), (False, False, known))
keep(machines=[dict(conf['machines'][0], folders=['/somewhere']), conf['machines'][1]])
same('加了日志文件夹却没有重读，统计也会拒绝', refused(sys.executable, HERE + '/make_report.py', project), True)
keep(machines=[dict(conf['machines'][0], folders=[])])
step(sys.executable, HERE + '/make_report.py', project)
same('从配置里拿掉的电脑不再计入', total(), known - 900)
print('\n' + ('自测全部通过' if not fails else f'{fails} 处不对') + (f'，留在 {root}' if a.keep else ''))
sys.exit(bool(fails))
