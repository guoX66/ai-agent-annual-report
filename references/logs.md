# 日志在哪，容易错在哪

`read_logs.py` 已经处理了下面这些。读这一份，是为了看懂它的输出，并在它读不懂的时候知道从哪改。各工具更新很快，和这里写的不一样时，以实际文件为准。

## 位置

| 工具 | 默认位置 | 格式 |
|---|---|---|
| Antigravity | `~/.gemini/antigravity*/conversations/*.db` | SQLite，里面是 protobuf。格式没有公开，字段号是推断的，最容易随版本失效 |
| Claude Code | `~/.claude/projects/<项目>/<会话>.jsonl`；设了 `CLAUDE_CONFIG_DIR` 就在那里。子代理在会话同名文件夹的 `subagents/` | 一行一条 JSON |
| Codex | `~/.codex/sessions/年/月/日/rollout-*.jsonl`，归档的在 `archived_sessions/`；`CODEX_HOME` 可以改位置 | 一行一条 JSON，旧的会压成 `.zst` |
| DSH（DeepSeek Harness） | `~/.dsh/sessions/<项目>/<会话>/session.v*.jsonl*` | 一行一条 JSON，可能压缩 |
| Gemini CLI | `~/.gemini/tmp/<项目>/chats/session-*`，子代理在下一层文件夹 | 旧版一份 JSON；新版 `.jsonl`，一行记一次改动，同一条消息会出现多次 |
| Kimi CLI | `~/.kimi/sessions/<文件夹的 md5>/<会话>/wire.jsonl`；`KIMI_SHARE_DIR` 可以改位置 | 一行一个事件，不记用的是哪个模型 |
| OpenClaw | `~/.openclaw/agents/*/sessions/*.jsonl` | 一行一条 JSON，不记在哪个文件夹 |
| OpenCode | `~/.local/share/opencode/opencode.db` | SQLite |
| Qwen Code | `~/.qwen/projects/<项目>/chats/<会话>.jsonl`，子代理在旁边的 `subagents/`；`QWEN_HOME` 可以改位置 | 一行一条 JSON，消息用 Gemini 的格式 |
| CC Switch | `~/.cc-switch/cc-switch.db` | 它是切换账号的工具，不是 agent。自己记着每天的用量，会话删了账还在 |

默认位置找不全，就按内容扫（认得出 Claude Code、Codex 和 Qwen Code 的会话），找到后填进 `config.json` 里那台机器的 `folders`。

各工具的格式变得很快，不能保证脚本和手上的版本完全对得上。第一次遇到某个工具，先挑一个会话手工核对条数和用量。

网页版和手机上的聊天不在电脑里，读不到，报告里要写明没算。

## 能找回多少

Claude Code 会自动清理旧会话，期限由设置里的 `cleanupPeriodDays` 决定，默认 30 天，最小 1，设成 0 会报错。没有的日志变不回来，但还有几处可以找：

- CC Switch 的账本：有用量，没有消息。脚本自动补，补了多少在 `sum.restored`。
- `~/.claude/stats-cache.json`：哪几天有过对话。原文没了的日子，在 `days` 里标成 `trace`。
- 旧电脑、备份，以及别的配置目录。

## 容易算错的地方

| 日志里的样子 | 照加会怎样 | 脚本的做法 |
|---|---|---|
| Claude Code 把一条回复拆成几行，编号相同，用量重复写 | 多出几倍 | 一个编号只算一次，以输出最多的那行为准 |
| 恢复会话时，旧内容整段抄进新文件 | 重复 | 回复和消息都按编号去重 |
| Codex 写的是累计用量，同一个数会写两遍 | 重复 | 只算比上一次多出来的部分 |
| 从一个会话分出新会话时，先把历史抄一遍（Codex、Kimi CLI、Qwen Code） | 原会话算两次 | 抄来的部分不算 |
| Codex 压缩上下文的那次请求没进累计 | 少算 | 从逐条记录里补上 |
| 同一份日志在归档、备份、几台电脑上都有 | 重复 | 只留最全的一份 |
| 各家说的「输入」，有的含缓存，有的不含 | 对不齐 | 统一拆成四样：输入、读缓存、写缓存、输出 |
| 日志里的时间是 UTC | 日期错一天 | 按 `timezone` 换算 |

总用量里，多数是反复读取的历史内容，不是新写的字。页面上写总数时，旁边要给出 `sum.cached` 占多少，免得让人以为全是产出。

## 读不懂的时候

坏掉的行、文件和会话会单独报出来，其余的照常读，`make_report.py` 最后列成清单。处理办法：

1. 挑那种文件里最小的一个，看有哪些键、什么类型，少看内容。
2. 改对应的读取函数。每个工具一个，都用 `Session` 收集：`say()` 记一条消息，`spend()` 记一次请求的用量。
3. 在 `selftest.py` 里加一份同样形状的假日志和正确答案，跑通之后再读真的。

要加新工具，也是写一个读取函数，加进 `main()` 的列表，再到 `make_report.py` 的 `TOOLS` 里登记名字。

## 其他电脑

给 `config.json` 里的机器加上 `"ssh": "主机别名"`。`collect.py` 把读取脚本从标准输入送过去运行，不在那边留文件。那边要有 Python 3.9 以上；命令不叫 `python3` 时填 `"python"`，Windows 上写全路径。

机器名常常带着单位和地点，页面上换成「笔记本」「服务器」这样的叫法。
