# 灵途 TikTok 图文批量复刻

[English](README.en.md)

把一条参考案例和自己的商品照片交给 Codex、WorkBuddy 或 Antigravity 等 Agent，告诉它想做几套，就能批量制作适合自家 TikTok 店铺的带货图文。在本地工作台可以管理商品素材、查看生成进度、挑选首图、确认成品，并支持将成品一键自动发布或定时排期到 TikTok 账号。

**当前版本 V1.11** · [下载 V1.11 ZIP（含演示）](https://github.com/jasonxu591-cmd/lingtu-tiktok-carousel/releases/download/V1.11/lingtu-tiktok-carousel-V1.11.zip) · [项目介绍与使用教程](https://link2.cn/t/image-remake-workflow)

在「创作中心 → 爆款复刻」点「新建复刻」，粘贴 TikTok 图文链接，选择商品和套数，复制复刻指令发给 Agent。策划完成后，在「任务中心 → 待生成」打开草案，逐页检查分镜、调整构图，再复制生成指令。

提示词超限时自动精简重复的大纲说明，进度卡片和详情页显示具体失败原因。旧单页批次可在原机核对原档后用 [recover 恢复](.agents/skills/lingtu-content-inspiration/references/remake-v2.md#旧批次安全恢复)。已完成或已受理页面不要重建。

批量复刻遇到明确限流会自动等待，沿用原批次续跑。进度卡片会显示「等待提交」「限流暂停」或「提交待确认」。请先运行 `lingtu update` 升级至 preview.63 或更高版本。遇到提交待确认时请查原任务，避免重新创建同一批次。

在工作台的「产品库」搜索「咖啡」，就能找到示例商品。电脑端左侧目录会显示已登记的参考图缩略图和素材数量，橙点表示有待确认事项。窄屏下用下拉菜单切换商品。同一标签页刷新后会记住上次点选的商品。

![公开版工作台导航包含生成进度、成品库和产品库](docs/images/workbench-preview.png)

演示照片由 John Beans（My Friends Coffee）拍摄，已裁切并叠加示例文案。 [原始照片](https://www.flickr.com/photos/147592390@N06/33766651878) · [CC BY 2.0](https://creativecommons.org/licenses/by/2.0/)

## 先看一套示例

下载包附了一套白瓷咖啡杯演示。打开 [商品原图](产品素材/示例-白瓷咖啡杯/来源素材/01-white-mug.jpg) 和 [英文图文成品](交付内容/示例-白瓷咖啡杯/2026-12-05/2026-12-05-Morning-Coffee-01/)，可以看到一套交付包含三张按顺序编号的 JPG 和一份发布计划。

<p>
  <img src="交付内容/示例-白瓷咖啡杯/2026-12-05/2026-12-05-Morning-Coffee-01/01.jpg" width="31%" alt="第 1 张封面：My go-to coffee mug">
  <img src="交付内容/示例-白瓷咖啡杯/2026-12-05/2026-12-05-Morning-Coffee-01/02.jpg" width="31%" alt="第 2 张细节页：A closer look">
  <img src="交付内容/示例-白瓷咖啡杯/2026-12-05/2026-12-05-Morning-Coffee-01/03.jpg" width="31%" alt="第 3 张搭配页：Make it a ritual">
</p>

制作自己的图文时，把照片副本放进 `产品素材/商品名/来源素材/`。请另存原件，整理时可能会压缩超过 2 MiB 的独立照片。对 Codex 说「整理产品素材」，即可初始化图库或给现有图库补图，在工作台的「产品库」查看选图和页面用途。成品确认交付后会保存到 `交付内容/`。

补拍了商品细节时，把新照片单独放进 `产品素材/商品名/来源素材/第二批/`，告诉 Codex「只整理这个商品第二批的照片」。整理时会按文件内容去重，保留已有编号。Codex 先看原图，再核对处理后的参考图，验收通过后才更新图库。

## 快速开始

1. 下载项目，用 Codex 打开项目文件夹。请准备 Python 3.9+。运行本地工作台还需要 Node.js 22.12+ 和 npm。
2. 把商品照片放到 `产品素材/商品名/来源素材/`，再告诉 Codex「参考这条案例，给美国 TikTok 店铺做 3 套英文图文，商品照片在 `产品素材/商品名/来源素材/`」，并附上案例链接。
3. 首次使用时，按 Codex 的提示安装灵途 CLI、登录自己的灵途账号，并选择有权限的「灵途代做」工作区。
4. 双击下方对应系统的启动文件，或在 Codex 里说「打开工作台」。首图生成后先挑选要用的版本，整套完成后点「确认交付」。每套成品包含按顺序编号的 JPG 和一份 `发布计划.md`，默认保存在 `交付内容/商品名/日期/`。

### 双击打开工作台

完整解压项目，安装 Python 3.9+、Node.js 22.12+ 和 npm 后，在项目根目录双击对应文件。请将启动文件留在原处。

- macOS 用 `启动灵途图文复刻.command`
- Windows 用 `启动灵途图文复刻.cmd`

首次启动需要联网安装依赖。工作台就绪后会自动打开默认浏览器。以后双击可再次打开同一工作台，查看进度和成品无需启动 Codex，也不消耗 Codex 额度。

在「封面策划」点「新建一组」，选商品并复制任务给 Codex。收到 16 张候选后，勾选喜欢的封面并加入「待策划」。在「生成进度」复制策划指令给 Codex，草案写回后在「待生成」查看、编辑，再复制生成指令。

也可以在项目目录运行 `python3 dashboard/start_web.py`，启动后打开 [本地工作台](http://127.0.0.1:47321/)。商品照片和成品文件保存在本机。

拿到灵途代做的商家分享码后，可以在 Codex 里说「把这个商家分享码对应的产品加到产品库」，并附上分享码。导入后，在「产品库」核对商品文档和参考图，再到「封面策划」选择该商品。

工作台每六小时检查一次正式版。有更新时，点击名称旁的「发现新版本」查看更新摘要，复制升级指令交给 Agent。升级前请备份本机资料。

## 安装灵途 CLI

工作台页面打开后会检测灵途 CLI。右上角显示「未安装」或「需升级」时，可点击「安装指引」。也可以请 Codex 协助安装，或在 macOS 终端按以下步骤操作。

1. 准备 Python 3.9+ 和 OpenSSL 3+，进入项目根目录，运行随仓库提供的安装器。

   ```sh
   python3 .agents/skills/lingtu-content-inspiration/scripts/setup_cli.py --ensure --capability inspiration --require-command auth status
   ```

2. 安装成功后，把下面的 `<CLI 路径>` 换成输出中 `cli` 字段的值，运行命令并按网页提示完成灵途代做授权。

   ```sh
   "<CLI 路径>" login --system create
   ```

3. 回到工作台，点击「重新检测」或点击右上角的 CLI 状态刷新。

## 项目内技能

工作台和 Codex 使用仓库随附的[灵途图文复刻](.agents/skills/lingtu-content-inspiration/SKILL.md)、[封面合集](.agents/skills/lingtu-cover-grid/SKILL.md)和[灵途图文策划](.agents/skills/lingtu-remake-planning/SKILL.md)技能。

### 通过 CLI 更新项目内技能

在项目根目录运行以下命令。它会把最新正式版 CLI 验签安装到临时目录，从中导出灵途图文复刻技能，并同步可直接采用的文件。

```sh
python3 scripts/upgrade_project_skill.py
```

加 `--dry-run` 预览变更。可选 `--cli /绝对路径/lingtu` 使用指定 CLI 的随附版本。

命令保留项目内的 `SKILL.md`、首图筛选、续写、看板接入及相关约定，列出需要人工合入的上游变更。待同步文件存在未提交改动时，命令会停止写入并列出文件。确认兼容性后，可将技能更新随项目提交分发。

## 开源许可证

本项目的源代码采用 [GNU Affero General Public License v3.0（AGPL-3.0）](LICENSE)。商家可以下载并在本地运行工作流，为自家店铺制作和发布 TikTok 带货图文。

分发原版或改版时，须保留原有版权声明和许可证声明，并依照 AGPL-3.0 提供对应源代码。分发改版时，还须显著标明修改及相关日期，并以相同许可证分发。如果提供可通过网络使用的改版，须向通过网络使用该改版的用户显著提供免费获取对应源代码的方式。

### 灵途品牌

AGPL-3.0 对本项目源代码的授权不包含对「灵途」名称、Logo 等品牌标识的商标授权。可以如实注明原项目来源。未经授权，第三方改版不得冒充灵途官方版本，也不得暗示获得灵途官方授权或背书。

## 联系我们

使用中遇到问题，欢迎添加微信 `yh8000m` 联系灵途 AI 团队。

<img src="docs/images/wechat-qr.png" width="220" alt="联系灵途 AI 团队的微信二维码">

1. [灵途 AI 导航（LINK2.cn）](https://link2.cn/) 汇集灵途自营跨境工具，帮助跨境从业者更快找到合适的 AI 工具，提高日常运营效率。
2. [灵途 AI](https://ailingtu.com/)
3. [灵途代做](https://create.ailingtu.cn/)
4. [Pass Go - GPT 订阅服务](https://passgo.me/)
