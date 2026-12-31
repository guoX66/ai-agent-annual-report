# ai-agent-annual-report

一个 [Claude Code](https://code.claude.com/docs/en/skills) skill：读你电脑上各个 AI 编程 agent 的本地日志，做一份「年度报告」式的单文件网页。

*A Claude Code skill that turns a year of local coding-agent logs (Antigravity, Claude Code, Codex, DSH, Gemini CLI, Kimi CLI, OpenClaw, OpenCode, Qwen Code) into an offline, single-file "Wrapped"-style report. It asks before it scans, never modifies your logs, and has separate subagents check the numbers, the topics, the page and the privacy. The instructions are in Chinese; the report can be in any language.*

## 它会做什么

1. **先问你**：去哪里找日志，连不连别的电脑，哪些项目不能碰，它能看多少你写过的话，报告给谁看、要藏多少。你答复之前不扫描。
2. **统计**：找日志、去重，算出 token、请求、消息、作息、主题、代码行数。想看花费，可以按各家官网的价格估算。
3. **找故事、定主题**：从你的数据里挑值得讲的事，提几个主题让你选。页面上的说法都按你的情况现写，没有固定模板。
4. **制作和核对**：默认派几个子智能体分屏制作、互相审查，再由没参与制作的几个分别核对数据、归类、展示和隐私。
5. **交给你一个 HTML 文件**，断网能开。要给别人看，可以另出一份隐私收得更紧的分享版。

## 安装

macOS、Linux、Git Bash：

```bash
git clone https://github.com/guoX66/ai-agent-annual-report ~/.claude/skills/ai-agent-annual-report
```

Windows PowerShell：

```powershell
git clone https://github.com/guoX66/ai-agent-annual-report "$HOME\.claude\skills\ai-agent-annual-report"
```

然后在 Claude Code 里说「帮我做一份今年的 AI agent 年度报告」，或者输入 `/ai-agent-annual-report`。

需要 Python 3.9 以上。截图检查要 Node 22 以上和 Chrome 或 Edge。其余依赖都是可选的，用到时会先问你。

## 隐私

- 对日志只读，统计在你的电脑上完成。
- 脚本只在两种情况下联网：你点了名的电脑，用 SSH 去读；你选了立绘，去下载图片。
- 抽取出来的日志留在报告文件夹里，**里面有你写过的话**，别外传，别提交到仓库。
- Claude 读到的内容会发给模型服务商。默认它只看统计数字、文件夹名和每条消息的前 300 个字（已打码），可以改成一句都不看，也可以指定整个跳过的文件夹。

## 自测

```bash
python scripts/selftest.py
```

用一套假日志跑完整个流程，和事先算好的答案对账，几秒钟，不碰你的真实日志。

目前只在 Windows 11 上跑过，macOS 和 Linux 是按各工具的默认路径写的。各工具的日志格式变得很快，自测用的又是假日志，所以不能保证和你手上的版本完全对得上：每个工具第一次用时，先挑一个会话手工核对。读不懂的地方脚本会报出来，不会悄悄跳过。

## 立绘的版权

仓库里没有任何图片。如果你选择用「AI 娘」立绘：

- 角色和原始立绘的版权归 [ZipZipPipe](https://space.bilibili.com/4168597)。
- 设定图来自 [lmy414/ai-chan-sheets](https://github.com/lmy414/ai-chan-sheets)，仓库作者补全的部分以 [CC BY-NC-SA 4.0](https://creativecommons.org/licenses/by-nc-sa/4.0/deed.zh-hans) 授权，不代表原画师授权。
- **只能非商业使用，必须署名。** 细则见 [references/portraits.md](references/portraits.md)。

## 许可证

本仓库的代码和文档用 [MIT](LICENSE) 许可证。立绘不在授权范围内，按上一节的规定使用。

## 文件

| | |
|---|---|
| `SKILL.md` | 流程 |
| `references/` | 开工前的确认、日志格式、计数规则、隐私、页面、立绘、分工核对 |
| `scripts/` | 找日志、读日志、统计、打包、检查、截图、自测 |
| `assets/` | 配置模板和页面骨架 |
