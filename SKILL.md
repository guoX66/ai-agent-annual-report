---
name: ai-agent-annual-report
description: 把一个人一年里用 AI 编程 agent（Antigravity、Claude Code、Codex、DSH、Gemini CLI、Kimi CLI、OpenClaw、OpenCode、Qwen Code）留下的本地日志，做成「年度报告 / Wrapped」式的单文件网页。先向用户确认扫盘风险、可用的 SSH 主机、哪些内容不能碰、要不要隐藏敏感信息，再找日志、去重统计、找故事、定主题、分屏制作，默认用子智能体交叉审查、独立核对。用户想要 AI 使用年度总结、年终回顾、agent wrapped、year in review，问"我今年用了多少 token""今年和 Claude / Codex 一起干了多少活"，或者想把自己的 agent 使用记录做成好看的网页、海报时，就用这个 skill，哪怕他只说"帮我做个总结"。不用于团队计费报表，也不用于查单次会话的用量。
license: MIT
compatibility: Claude Code。Python 3.9 以上。截图和走查要 Node 22 以上和 Chrome 或 Edge。可选：zstandard（读压缩过的日志）、fonttools 和 brotli（嵌入字体）、Pillow、numpy、scipy（裁立绘）。
---

# AI agent 年度报告

成品是一个断网也能打开的 HTML 文件：每一屏像一张海报，讲这个人今年和 agent 之间的一件事，每个数字都能追到日志。

下面几条贯穿全程：

- **先问，再读。** 日志里是用户和 agent 的全部对话，可能夹着密码、公司代码和别人的聊天。读哪里、读多深、给谁看，都由他定。没得到答复之前，不扫描，不连主机。
- **日志只读。** 不改、不删、不移动，也不在别的电脑上留文件。
- **数字出自日志。** 同一段对话常常写在好几份文件里，直接相加会差出几倍。用自带脚本统计，再用另一种办法核对。
- **原话不上页面。** 页面只用 `report.json`，里面只有数字、日期和主题名。
- **说法从他的数据里来。** 页面上给人、给数字起的名字，都按这个人的情况现想。这里不提供现成的词，也不要去别的报告里搬，做法见 [page.md](references/page.md) 第 2 节。
- **做的人不验自己的活。** 默认派子智能体互审和终检。用户不想用，或者环境里没有，就自己换一种办法重算，并如实说明没有独立核对。

命令里的 `PROJECT` 是给这份报告新建的文件夹，`SKILL` 是本 skill 的文件夹：`${CLAUDE_SKILL_DIR}`。运行前都换成实际路径，参考文件里的也一样。

## 流程

| 阶段 | 产物 | 先读 |
|---|---|---|
| 0 确认 | 用户的答复 | [before-you-start.md](references/before-you-start.md) |
| 1 摸底 | 有哪些日志，缺了哪些 | [logs.md](references/logs.md) |
| 2 统计 | `report.json`、`detail.json` | [counting.md](references/counting.md) |
| 3 找故事 | 候选清单，每条带出处 | [page.md](references/page.md) 第 1、2 节 |
| 4 定方案 | 用户点头的主题、分屏和隐藏程度 | [page.md](references/page.md)、[privacy.md](references/privacy.md) |
| 5 制作 | 互审过的页面 | [page.md](references/page.md)、[review.md](references/review.md) |
| 6 终检 | 四份独立核对 | [review.md](references/review.md) |
| 7 交付 | HTML 文件和一段说明 | 本文最后一节 |

### 0 确认

照 [before-you-start.md](references/before-you-start.md)，先用几句话讲清风险，再用 AskUserQuestion 分两轮问，每轮 4 题。没有这个工具，就写成一条消息，等他回复。

在他答复之前，只能看三样东西：`~/.ssh/config` 里的 Host 名字（列给他选，不试连）、各工具的默认日志文件夹在不在、这台电脑设的是哪个时区。

### 1 摸底

```bash
python SKILL/scripts/selftest.py                                  # 用假日志跑一遍全流程，几秒钟，确认脚本在这台电脑上能用
python SKILL/scripts/find_sessions.py                             # 默认位置：有哪些工具，多少文件，从哪天到哪天
python SKILL/scripts/find_sessions.py --minutes 8 --scan D:/ E:/  # 他同意全盘找，才跑这一条
ssh HOST python3 - < SKILL/scripts/find_sessions.py               # 他点过名的主机
```

全盘找是按内容认会话的，改过名、挪过位置的也认得出。盘很大就用 `--part 0/3` 分几次，别让一条命令跑太久。

扫完告诉他找到了什么、最早到哪天、明显缺了什么。**Claude Code 默认只保留 30 天的会话**，更早的多半已经没了，这件事要早说，并建议他把 `cleanupPeriodDays` 调大，明年才有完整的一年。改不改由他决定。

### 2 统计

```bash
mkdir PROJECT && cp -r SKILL/assets/. PROJECT/       # 配置模板和页面骨架
python SKILL/scripts/collect.py PROJECT              # 读本机和各主机，写出 report.json 和 detail.json
python SKILL/scripts/make_report.py PROJECT          # 只改了归类规则、叫法或价格时，跑这一条就够
```

先填 `config.json` 里的年份、时区、机器和不能碰的文件夹，跑一遍。再看着 `detail.json` 补归类规则，把脚本和机器人的会话认出来。字段见 [counting.md](references/counting.md)。用户想看花了多少钱，就去各家官网查当天的价格填进 `prices.json`。

脚本报出的「没读懂」「没读成」都是缺数据，不能当没看见。看样本，改脚本，或者告诉用户缺了哪块。

### 3 找故事

先看几个大数合不合理，再找这一年里值得讲的事，写成清单：数字、出处、和什么比才特别、有没有可能是假象。

### 4 定方案，等他点头

给他看一页方案：

- 两三个主题，各配两三屏的画面设想，推荐其中一个。
- 分屏清单：每屏讲什么，用哪个数。
- 打算给他和这些数字起什么名字，依据是什么。
- 会公开什么，怎么隐藏，藏完还看得出什么。
- 哪些数算不出来。

他确认之后再做页面。返工最多的就是主题和隐私。

### 5 制作

照 [page.md](references/page.md) 的约定，在 `PROJECT/page` 里做。自带的三屏只用来证明流程走得通，正式报告全部换掉。

默认派 3 到 5 个子智能体，每个做 2 到 4 屏，做完交换审查，任务书见 [review.md](references/review.md)。他选了立绘，就先读 [portraits.md](references/portraits.md)：**那些角色有作者，只能非商业使用，页面上必须署名。**

```bash
python SKILL/scripts/build.py PROJECT --plates 3,4 --out draft/b.html                       # 只打包自己那几屏
node SKILL/scripts/browse.mjs snap PROJECT/draft/b.html 3 phone PROJECT/draft/3-phone.png   # 截一屏
```

截图要用 Read 打开看。脚本查得出溢出和报错，查不出难看。

### 6 终检

数据和文案都定稿之后，派四个没参与制作的子智能体，分别核对数据、归类、展示、隐私。有问题就改，改完请同一个人复核。两边说法冲突时回到原始日志看，不靠投票。

```bash
python SKILL/scripts/build.py PROJECT              # 自己看的版本
python SKILL/scripts/build.py PROJECT --share      # 给别人看的版本，按 config.json 的 share 收紧
python SKILL/scripts/check.py PROJECT              # 隐私、断网、署名、加总，必须全部通过
```

### 7 交付

告诉用户：

- 文件在哪，哪个能分享，哪个只给自己看。
- 三到五个最有意思的结论，用平常话说。
- 缺了哪些数据，对结果有什么影响；哪些检查没做，比如没在真手机上看过。
- 中途说错、后来改掉的数。他可能还记着旧的。
- 日志里发现的明文密码或密钥：只说在哪个工具的记录里，建议作废重发，不复述内容。

`logs/`、`detail.json` 里有他写过的话，按第 0 步的约定留下或删掉。年底之前做的，再留一句怎么补全：把 `config.json` 的 `until` 清空，重跑 `collect.py` 和 `build.py`。

到这里就结束。放不放到网上由他另外决定，要放只放分享版。
