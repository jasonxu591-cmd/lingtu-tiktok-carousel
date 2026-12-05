# Lingtu TikTok Carousel · 灵途 TikTok 图文批量复刻

简体中文 · [English](README.en.md)

**当前版本 V1.0**

给 Codex 一条 TikTok 图文案例、自己的商品照片和目标套数，就能批量制作适合自家店铺的带货图文。你可以在本地工作台查看进度、挑选首图和确认成品。

![灵途复刻工作台，顶部显示封面灵感、封面示例、生成进度、成品库和产品库](docs/images/workbench-preview.png)

*最新版工作台界面预览，使用演示数据。V1.0 下载包提供生成进度和成品库。*

![成品库展示三套英文 TikTok 图文的竖版封面和页数](docs/images/library-preview.png)

截图里的商品照片和英文封面用于展示成品效果。示例照片由 [John Beans（My Friends Coffee）](https://myfriendscoffee.com/) 拍摄，按 [CC BY 2.0](https://creativecommons.org/licenses/by/2.0/) 使用，已裁切，成品库封面加了示例文案。 [早餐搭配](https://www.flickr.com/photos/147592390@N06/33766651878) · [蓝釉咖啡杯](https://www.flickr.com/photos/147592390@N06/33722985118) · [周末咖啡角](https://www.flickr.com/photos/147592390@N06/33722983548)

## 先看一套示例

下载包附了一套白瓷咖啡杯演示。打开 [商品原图](产品素材/示例-白瓷咖啡杯/来源素材/01-white-mug.jpg) 和 [英文图文成品](交付内容/示例-白瓷咖啡杯/2026-12-05/2026-12-05-Morning-Coffee-01/)，可以看到一套交付包含三张按顺序编号的 JPG 和一份发布计划。

<p>
  <img src="交付内容/示例-白瓷咖啡杯/2026-12-05/2026-12-05-Morning-Coffee-01/01.jpg" width="31%" alt="第 1 张封面：My go-to coffee mug">
  <img src="交付内容/示例-白瓷咖啡杯/2026-12-05/2026-12-05-Morning-Coffee-01/02.jpg" width="31%" alt="第 2 张细节页：A closer look">
  <img src="交付内容/示例-白瓷咖啡杯/2026-12-05/2026-12-05-Morning-Coffee-01/03.jpg" width="31%" alt="第 3 张搭配页：Make it a ritual">
</p>

制作自己的图文时，在 `产品素材/` 下新建一个以你的商品命名的文件夹，放入自己的照片。成品确认交付后会保存到 `交付内容/`。

## 快速开始

1. 下载项目，用 Codex 打开项目文件夹。请准备 Python 3.9+。在 macOS 上运行本地工作台还需要 Node.js 22.12+ 和 npm。
2. 把商品照片放到 `产品素材/商品名/`，再告诉 Codex「参考这条案例，给美国 TikTok 店铺做 3 套英文图文，商品照片在 `产品素材/商品名/`」，并附上案例链接。
3. 首次使用时，按 Codex 的提示安装灵途 CLI、登录自己的灵途账号，并选择有权限的创作工作区。
4. 在 Codex 里说「打开工作台」。首图生成后先挑选要用的版本，整套完成后点「确认交付」。每套成品包含按顺序编号的 JPG 和一份 `发布计划.md`，默认保存在 `交付内容/商品名/日期/`。

也可以在项目目录运行 `python3 dashboard/start_web.py`，启动后打开 [本地工作台](http://127.0.0.1:47321/)。商品照片和成品文件保存在本机。

## 开源许可证

本项目的源代码采用 [GNU Affero General Public License v3.0（AGPL-3.0）](LICENSE)。商家可以下载并在本地运行工作流，为自家店铺制作和发布 TikTok 带货图文。

分发原版或改版时，须保留原有版权声明和许可证声明，并依照 AGPL-3.0 提供对应源代码。分发改版时，还须显著标明修改及相关日期，并以相同许可证分发。如果提供可通过网络使用的改版，须向通过网络使用该改版的用户显著提供免费获取对应源代码的方式。

### 灵途品牌

AGPL-3.0 对本项目源代码的授权不包含对「灵途」名称、Logo 等品牌标识的商标授权。可以如实注明原项目来源。未经授权，第三方改版不得冒充灵途官方版本，也不得暗示获得灵途官方授权或背书。

## 联系我们

使用中遇到问题，欢迎添加微信 `yh8000m` 联系灵途 AI 团队。

<img src="docs/images/wechat-qr.png" width="220" alt="联系灵途 AI 团队的微信二维码">

- [灵途 AI 官网](https://ailingtu.com/)
- [灵途创作](https://create.ailingtu.cn/)
- [灵途 AI 导航（LINK2.cn）](https://link2.cn/) 汇集灵途自营跨境工具，帮助跨境从业者更快找到合适的 AI 工具，提高日常运营效率。
