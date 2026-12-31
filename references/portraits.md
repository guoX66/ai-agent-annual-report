# 用「AI 娘」立绘当 agent 的形象

可选。用户在第 0 步选了立绘，才读这一份。不选就用首字母徽章，没有任何限制。

## 版权，先讲清楚

**本 skill 不带任何一张图，下面说的图也不属于本 skill。**

- 角色形象和原始立绘的版权归画师 **ZipZipPipe**：<https://space.bilibili.com/4168597>。
- 有人把这些立绘整理、补全成了设定图：<https://github.com/lmy414/ai-chan-sheets>。仓库作者对自己补全的部分用 **CC BY-NC-SA 4.0** 授权，**不代表原画师授权**，仓库里的 `LICENSE` 和 `版权与授权.md` 写得很清楚。
- 画师本人对转载和二次创作有什么要求，写这份说明时没有找到公开的文字。

所以按最保守的来：

| 可以 | 不可以 |
|---|---|
| 自己看，给朋友看，非商业的个人分享 | 任何商业用途：广告、付费内容、公司宣传、周边 |
| 裁切、去掉背景后放进页面，并写明改动过 | 去掉署名，或者让人以为是你画的 |
| 做出来的图片按同样的条件共享 | 拿去训练模型，或者让图像模型仿画 |

- 先把这几条告诉用户，**他确认是非商业用途才用**。
- 要公开发布，建议他先看画师主页有没有新的说明。拿不准就去问画师，或者换成徽章。
- 权利人提出异议，就撤下来。

**页面上必须署名**，最后一屏和每一张能保存的图上都要有：

> 角色与原画：ZipZipPipe。头像裁自 lmy414/ai-chan-sheets（CC BY-NC-SA 4.0），经过裁切和去背景，仅限非商业使用。

直接写在最后一屏的 HTML 里，画师、仓库和许可（<https://creativecommons.org/licenses/by-nc-sa/4.0/deed.zh-hans>）都加上链接。`check.py` 会查：用了图却没署名，就不通过。

## 谁配谁

按工具背后的模型配，由用户定：`gpt`、`claude`、`deepseek`、`qwen`、`gemini`、`kimi`、`glm`、`doubao`、`minimax`、`grok`、`wenxin`、`mistral`。

想让同一个角色出现两次，就换个表情，如 `codex=gpt opencode=gpt:calm`。表情有 `smile`、`calm`、`surprised`、`shy`、`sulky`、`happy`、`serious`、`hurt`。没有对应角色的工具继续用徽章。

那个仓库里还有其他作者的、作者不明的角色，授权不清楚，**不要用**，脚本里也没有收。

## 去哪里拿

按顺序试，拿到就停。

**1. 原仓库。** 整个仓库超过 1 GB，只取需要的。每个角色一张表情图，十几到二十几 MB，下载前告诉用户一共多大。

```bash
python SKILL/scripts/portraits.py get gpt claude --to PROJECT/draft/sheets
python SKILL/scripts/portraits.py add codex=gpt claude=claude --from PROJECT/draft/sheets --to PROJECT/page/pictures.svg
```

`get` 先连 GitHub，不通再换 jsDelivr 镜像。`add` 自己找到头的位置，裁下来，去掉白底，每个工具两张：平时的和笑的。

**2. 两边都连不上，去别处找 ZipZipPipe 画的原图。**

- 图库站「蓝色大肥鱼」<https://xn--pssy23gqgbz2d718b.com/>：爱好者整理的 AI 娘作品，作品页可以下载原图。它自己写着「可下载不代表可以任意转载、改编或商用」。**只取写明作者是 ZipZipPipe 的**，把作品页的网址记进署名。
- 画师的 B 站图文 <https://space.bilibili.com/4168597/upload/opus>：自动访问会遇到验证码，请用户自己打开、保存，再把文件给你。不要绕过验证码。
- 联网搜「ZipZipPipe AI 娘 立绘」。转载站的图要追到写明作者的原帖。

这样拿到的一般是全身图，先用 Read 看一眼，自己定头部的方框（左、上、边长，单位像素）：

```bash
python SKILL/scripts/portraits.py add codex=图.png --square 420,60,800 --credit "ZipZipPipe | 作品页网址" --to PROJECT/page/pictures.svg
```

**3. 还是拿不到**，就用首字母徽章，并告诉用户原因。不引用外链图片，也不拿来路不明的图凑数。

## 用的时候

- 页面里用 `kit.badge('codex')`，笑的那张是 `kit.badge('codex', 'happy')`。
- 头像下沿是平的。让它从桌子、窗口、纸张后面露出来，或者套一个圆形，不要悬在空中。
- 裁完放在浅色和深色底上各看一次，浅色头发的边缘最容易出问题。
- 要用到 Pillow、numpy、scipy，没装就先问用户。
