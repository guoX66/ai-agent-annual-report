# 怎么数，数出来放在哪

## 规则

- **消息**：你发给 agent 的一条。程序代你发的不算。
- **会话**：里面至少有你的一条消息。
- **请求**：向模型要一次回答。子代理和自动审查的也计入。
- **补回的用量**：日志没了，但 CC Switch 的账本还在，就补上两者的差额。
- **最晚和最早**：一晚算到早上 5 点，零点以后发的算在前一天晚上。其他按天的统计仍以零点为界。
- **时长**：没有任何输出的长空档要扣掉，多久算长由 `idle_minutes` 定。

会话分六种，写在 `detail.json` 的 `kind` 里：

| | |
|---|---|
| `you` | 你开的，也说了话 |
| `helper` | agent 自己派出去的子代理 |
| `review` | 自动审查 |
| `called` | 脚本，或者另一个 agent 用命令行叫起来的 |
| `bot` | 自动运行的机器人，靠 `bots` 识别 |
| `empty` | 打开过，没说话 |

## config.json

标了 ★ 的在读日志时才生效，改过要重跑 `collect.py`；其余的跑 `make_report.py` 就够。改了 ★ 却没重读，统计会拒绝运行。

| 字段 | 说明 |
|---|---|
| `year`、`until` ★ | 年份；截止时间（当地），如 `2026-12-20T00:00`，留空就到年底或现在 |
| `timezone` ★ | `Asia/Shanghai` 这样的名字，或者小时数，如 `8`。Windows 上的 Python 常缺时区数据，写小时数最稳 |
| `read_text` ★ | `none`、`start`（每条前 300 字）、`full`（每条最多 6000 字） |
| `skip` ★ | 正则，匹配文件夹。命中的会话整个不读。没写明文件夹的会话（OpenClaw 就不写）判断不了，也不读。填了它就不用账本补数，因为账本分不出项目 |
| `idle_minutes` ★ | 多少分钟没动静算空档 |
| `machines` | `id`、`name`（页面上的叫法）、`folders` ★（额外的日志文件夹）。远程的再加 `ssh` ★，需要时加 `python`。新加的机器要先读，拿掉的不再计入 |
| `title`、`language` | 网页标题；`zh-CN`、`en` 这样的语言代码，数字和日期的写法跟着它变 |
| `topics`、`other` | `[{"name": 主题, "folder": 正则, "words": 正则}]`，见下；哪条都没命中的归到 `other` 这个名字下 |
| `pins` | 单独指定：`{"会话编号的开头": "主题"}` |
| `bots`、`called`、`mine` | 正则，匹配「工具 客户端 文件夹」：哪些是机器人；哪些是被叫起来的；哪些看着像脚本、其实是你在用 |
| `ignore` | 会话编号的开头。测试用的会话，不当成你说的话 |
| `words`、`phrases` | 数某个词出现在多少条消息里；数某句话单独发过多少次。先看 `detail.json` 的 `short_messages` 再定 |
| `hide` | 绝不能出现在页面上的词：真名、单位、项目代号。`check.py` 会查 |
| `short_message` | 多少字以内算短消息 |
| `model_endings` | 正则。模型名里要忽略的后缀，比如量化版本号，免得同一个模型拆成几行 |
| `fonts`、`share` | 见 [page.md](page.md) 和 [privacy.md](privacy.md) |

### 归类

打开 `detail.json`，从用量大的会话看起，归成几个主题。做的事少，三四个就够；多的可以有十来个。名字要让外人看得懂。

规则从上往下看，文件夹或文字有一样命中就算，先命中的说了算。文件夹名可靠，就把按文件夹的规则写在前面；某个文件夹里混着好几件事，就把认字的规则写在它上面。同一个主题可以写好几条。子代理算进主会话的主题。

落进「其他」的消息超过一成，就再补几条。

## prices.json

`{"checked": "查价日期", "models": {"模型名": [输入, 读缓存, 写缓存, 输出, 写一小时缓存]}}`，单位是每百万 token 的美元，最后一项可以不写。

价格变得很快，每次都去官网查，不凭记忆填。模型名照抄 `report.json` 里 `models` 的写法。有的厂商分时段或按长度加价，在页面的说明里写清按哪一档算的。`cost.covered` 是查到价格的用量占多少，不到九成就要在页面上说。

## report.json

| 字段 | 内容 |
|---|---|
| `about` | `year`、`zone`、`first`、`last`、`read_at` 数据截止时间、`precision` 时间写到多细、`machines` 台数、`models` 个数、`first_message` 第一条消息的 `at` 和 `tool` |
| `sum` | `tokens`，由 `input`、`cached`、`cache_write`、`output` 四样相加；`requests`、`messages`、`characters`（点选的答案不计字数）、`images`、`chats`、`restored` |
| `person` | `days` 说过话的天数，`streak` 最长连续、`absence` 最长间隔（都是 `[天数, 起, 止]`），`busiest` `[日期, 条数]`，`latest`、`earliest`，`by_weekday` 周一到周日，`by_hour` |
| `agents` | `days`、`streak`、`by_hour` 每小时的请求数，`longest_turn` 单独一轮最久（`start`、`end`、`hours`、`tool`） |
| `tools[]` | `id`、`name`、`maker`、`first`、`last`、`days` 你和它说过话的天数、`working_days` 它有活干的天数（包括脚本叫的）、`tokens`、`requests`、`messages`、`chats`、`machines` |
| `days` | `{日期: {messages, requests, tokens: {工具: 用量}, trace}}`。`trace` 表示日志没了，只知道那天有过对话 |
| `months[]` | `month`、`messages`、`tokens` |
| `models[]` | `name`、`tokens`、`requests`、`cost`，没查到价格的是空 |
| `topics[]` | `name`、`tokens`、`messages`、`chats`、`tools`、`first`、`last` |
| `started` | `helper`、`review`、`called`、`bot` 各工具的会话数 |
| `cost` | `total`、`covered`、`checked`、`currency` |
| `code` | `edits`、`added`、`removed`、`languages`。只算用编辑工具改的。整份重写一个文件，每一行都算新增，所以常常偏高 |
| `machines[]` | `name`、`tokens`、`requests`、`tools` |
| `words`、`phrases`、`lengths` | 词和短句的次数；`with_text` 有文字的消息，`short` 短消息，`limit` 短消息的字数上限 |
| `extra` | 你自己加的数 |

### 还要别的数

写在 `PROJECT/extra.py` 里，每次统计完会自动运行，结果进 `extra`。不要在网页里临时推算，那样没人核对得了。

```python
def extra(report, data):
    weekend = sum(m['at'].weekday() >= 5 for m in data['messages'])
    return {'weekend': weekend}
```

`data` 里有 `config` 和四张表，每行一个字典，时间都是当地时间：

| 表 | 列 |
|---|---|
| `messages` | `at`（datetime）、`tool`、`machine`、`session`、`topic`、`length`、`images`、`text` |
| `sessions` | `id`、`tool`、`machine`、`kind`、`topic`、`folder`、`title`、`hint`、`start`、`end`（都是 `2026-03-05T14:20` 这样的文字）、`messages`、`tokens` |
| `turns` | `end`（datetime）、`tool`、`machine`、`session`、`minutes`、`busy_minutes` 扣掉空档之后。别的工具不写每轮时长，所以这张表里只有 Codex |
| `usage` | `day`、`hour`、`tool`、`machine`、`model`、`requests`、`input`、`cached`、`cache_write`、`cache_write_1h`、`output`、`restored`。`hour` 为空的是从账本补的 |

`extra` 的结果会写进页面，不要把 `text`、`folder`、`title` 放进去。

`detail.json` 记着每个会话在哪个文件夹、叫什么标题、开头说了什么，用来归类、找故事、核对。**它不进页面，也不外传。**

## 先怀疑大数

统计完，逐条过一遍：

- 总用量和他的感觉差得远吗？和工具自带的用量页面、账单对得上吗？
- 用量最大的一天、最久的一轮，点开看是真的在干活吗？
- 有没有哪个月突然是零？是没用，还是日志没了？
- 他的消息里混进了模板或程序代发的吗？翻一遍 `short_messages`，再看发得最多的那几天。
