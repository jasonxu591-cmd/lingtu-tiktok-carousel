# Lingtu TikTok Carousel

[简体中文](README.md) · English

**Current version V1.14** · [Download V1.14 ZIP (includes demo)](https://github.com/jasonxu591-cmd/lingtu-tiktok-carousel/releases/download/V1.14/lingtu-tiktok-carousel-V1.14.zip) · [Overview and tutorial (Chinese)](https://link2.cn/t/image-remake-workflow)

V1.14 adds the creator task hall. Run `lingtu update` to install preview.68 or later. Creators fund sample submissions. For accepted work and revisions, copy the instructions from 待交付 to use the merchant’s reserved budget for that post. Generation pauses if funds run short. Request a top-up or explicitly approve a one-image contribution in the web app. Preview the images and copy before submitting for review.

Select saved examples in 爆款复刻 and click 批量复刻. Choose one product and set the number of carousels per example. With three examples and two carousels each, one request gives your agent six storyboards to plan. In 灵感创作, you can also select covers across collections and request one storyboard per cover.

Open 创作中心 → 爆款复刻 and select 新建复刻. Paste a TikTok photo post link, select a product and the number of carousels, then copy the request to your agent. Review and edit each storyboard in 任务中心 → 待生成 before generating images. Starting with V1.11, a badge beside the workbench name appears when a newer stable release is available.

Repeated outline text is shortened to fit the 1,000-character limit on affected requests. See per-page errors in the dashboard. Use recover on the original device after checking the saved single-page request and its history. Do not recreate accepted pages.

Run `lingtu update` to install preview.63 or newer. Batch generation waits after confirmed rate limits and resumes with the same request IDs. Progress cards distinguish queued pages, rate limits and unconfirmed submissions. Check the original request if submission is uncertain.

Search for “咖啡” in the product library to find the demo. On desktop, the directory shows a thumbnail when available, the material count and an orange dot for pending questions. On narrow screens, use the dropdown to switch products. Refreshing the same tab keeps your last selection.

Give Codex, WorkBuddy, Antigravity, or another coding agent a reference TikTok photo post, your own product photos, and the number of carousels you want. You can create shoppable photo posts in batches for your own TikTok Shop, track generation in the local workbench, choose covers, approve finished carousels, and schedule or auto-publish them to TikTok accounts.

![The public workbench showing generation progress, the finished carousel library, and the product library](docs/images/workbench-preview.png)

The demo photo is by John Beans (My Friends Coffee). It was cropped and annotated for the demo. [Original photo](https://www.flickr.com/photos/147592390@N06/33766651878) · [CC BY 2.0](https://creativecommons.org/licenses/by/2.0/)

## See a sample carousel

The download includes a white ceramic mug demo. Open the [original product photo](产品素材/示例-白瓷咖啡杯/来源素材/01-white-mug.jpg) and the [finished English carousel](交付内容/示例-白瓷咖啡杯/2026-12-05/2026-12-05-Morning-Coffee-01/) to see the three numbered JPGs and the posting plan.

<p>
  <img src="交付内容/示例-白瓷咖啡杯/2026-12-05/2026-12-05-Morning-Coffee-01/01.jpg" width="31%" alt="Slide 1 cover: My go-to coffee mug">
  <img src="交付内容/示例-白瓷咖啡杯/2026-12-05/2026-12-05-Morning-Coffee-01/02.jpg" width="31%" alt="Slide 2 details: A closer look">
  <img src="交付内容/示例-白瓷咖啡杯/2026-12-05/2026-12-05-Morning-Coffee-01/03.jpg" width="31%" alt="Slide 3 pairing: Make it a ritual">
</p>

To make your own carousel, place copies in `产品素材/<product-name>/来源素材/`. Keep originals elsewhere because intake may compress standalone photos over 2 MiB. Ask Codex to organize the product materials to start a library or add new photos. Open **产品库** (Product library) to see the selected photos and how they can be used on each slide. Confirmed exports are saved under `交付内容/`.

For a new batch of detail shots, put them in `产品素材/商品名/来源素材/第二批/` and ask Codex to process just that folder. The workflow checks for duplicate files by content and preserves existing IDs. Codex reviews both the originals and the processed references before updating the library.

## Quick start

1. Download the project and open its folder in Codex. You’ll need Python 3.9 or later. The local workbench also requires Node.js 22.12 or later and npm.
2. Put your product photos in `产品素材/<product-name>/来源素材/`. Paste the reference link into Codex and say, for example, “Use this post as a reference to make three English photo carousels for my US TikTok Shop. My product photos are in `产品素材/<product-name>/来源素材/`.”
3. On first use, follow Codex’s prompts to install the Lingtu CLI, sign in with your Lingtu account, and select a creation workspace you have access to.
4. Ask Codex to open the workbench. Choose a cover once the options are ready. When the whole carousel is complete, select **确认交付** (Confirm delivery). Each set includes sequentially numbered JPGs and a posting plan (`发布计划.md`). By default, exports are saved under `交付内容/<product-name>/<date>/`.

### Open the workbench without Codex

After extracting the entire project and installing the prerequisites above, double-click `启动灵途图文复刻.command` on macOS or `启动灵途图文复刻.cmd` on Windows. Keep the launcher in the project folder. The first launch needs an internet connection to install dependencies. Your default browser opens when the workbench is ready. Opening it again reuses the running service. Checking progress and browsing completed work uses no Codex quota.

You can also run `python3 dashboard/start_web.py` from the project folder and open the [local workbench](http://127.0.0.1:47321/). Your product photos and exported files are stored on your computer.

In **封面策划** (Cover planning), select a product and copy the task to Codex. Select covers from the 16 candidates and add them to **待策划** (Ready to plan). Copy the planning instructions from Progress. Once Codex saves the drafts, review or edit them in **待生成** (Ready to generate), then copy the generation instructions.

If a merchant sends you a 灵途代做 product share code, give it to Codex and ask it to add the product to the product library. Review the imported product document and reference images in **产品库** (Product library), then select the product in **封面策划** (Cover planning).

## Install the Lingtu CLI

The workbench checks for the CLI when the page opens. If the top-right status shows **未安装** (Not installed) or **需升级** (Update required), select **安装指引** (Installation guide).

1. With Python 3.9+ and OpenSSL 3+ available, run the bundled installer from the project folder.

   ```sh
   python3 .agents/skills/lingtu-content-inspiration/scripts/setup_cli.py --ensure --capability inspiration --require-command auth status
   ```

2. Replace `<CLI path>` with the value of the `cli` field from the installer output. Run the command and follow the browser prompts to authorize 灵途代做.

   ```sh
   "<CLI path>" login --system create
   ```

3. Return to the workbench and select **重新检测** (Check again), or click the CLI status to refresh.

## Send covers to Lingtu

[Cover Push](.agents/skills/lingtu-cover-push/SKILL.md) supports offline previews and open submissions in the task hall. Check the creator account, product and available quota before submitting. The client defaults to local development. Select production explicitly for live submissions. Sign in to the same creator account to view My Submissions.

## Update the bundled skill

Run the following command from the project folder to fetch the latest signed CLI release in a temporary directory and import compatible files from its bundled skill.

```sh
python3 scripts/upgrade_project_skill.py
```

Add `--dry-run` to preview changes, or pass `--cli /absolute/path/to/lingtu` to export from a particular CLI. The command preserves the project’s skill entry point, cover selection, continuation, and workbench integration. It lists upstream changes that need to be merged manually and stops before writing if a file it would update has uncommitted changes.

## Open-source license

The source code is available under the [GNU Affero General Public License v3.0 (AGPL-3.0)](LICENSE). Merchants can download and run the workflow locally to create and publish shoppable TikTok photo posts for their own stores.

When distributing the original or a modified version, keep the existing copyright and license notices and provide the corresponding source code as required by AGPL-3.0. When distributing a modified version, clearly mark the changes and their dates and distribute it under the same license. If users interact with a modified version over a network, prominently offer them free access to the corresponding source code.

### Lingtu branding

Trademark rights in the Lingtu name, logo, and other brand identifiers are reserved. You may credit the original project. Obtain authorization before presenting a modified version as an official Lingtu release or implying official endorsement.

## Contact

For help, contact the Lingtu AI team on WeChat at `yh8000m`.

<img src="docs/images/wechat-qr.png" width="220" alt="WeChat QR code for the Lingtu AI team">

1. [Lingtu AI Directory (LINK2.cn)](https://link2.cn/) brings together Lingtu’s own tools to help cross-border sellers find useful AI tools and work more efficiently.
2. [Lingtu AI](https://ailingtu.com/)
3. [灵途代做](https://create.ailingtu.cn/)
4. [Pass Go - GPT Subscription Service](https://passgo.me/)
