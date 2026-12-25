# 链接入库与图片复刻

仅在任务需要时读取本说明。运行前分别通过 `lingtu schema inspiration extract submit --json`、`lingtu schema inspiration images prepare --json` 确认新命令存在；缺少则用本 Skill 安装工具 `--ensure --capability inspiration --require-command inspiration extract submit`（或 images prepare）准备兼容版本。旧 quote/submit 远端两步协议已停用，不回退旧命令。安装成功不代表后端已部署，404/503 时如实说明，不直接调用上游或模拟网页 Cookie。

只使用同一系统 create 的灵途用户 API Key。用户无需提供 Anycap Key；任何服务端密钥都不能下发、复制或写入终端。完整平台接口说明为 https://create.ailingtu.cn/docs/content-extraction.md 和 /docs/image-generation.md。

## 工作区与计费预览

CLI preview.27 起可运行 `lingtu switch`（或 `lingtu workspace use`）选择工作区，不用复制 ID。只有一个 active 工作区时自动选中；多个时在交互终端显示编号菜单，输入 q 取消。首次生成尚未选择工作区时也使用此流程，已有选择保持不变。JSON/非终端模式仅在唯一工作区时自动选择；多个时用 `lingtu workspace list --json` 让用户按名称明确选择，再由 Agent 把该工作区 ID 传给 `lingtu workspace use <id> --json`，不要让用户手工复制 ID，也不代猜组织。

已有选择用 `lingtu workspace current --json` 核对名称和可用余额；不随网页切换。单次操作可用 `--organization <id>`，不会保存到本机配置。

提交前 CLI 从后端只读预览获取组织名称、可用算力及预计扣费，并在 stderr 输出；JSON 模式输出 `billing_preview` 事件，stdout 保持单结果，成功结果的 task.billingPreview 保留预览。不需要额外预算确认；用户主动指定的预算仍须遵守。取消选择、无可用组织、组织不匹配、余额不足、预览接口不可用时停止，不改扣其他工作区或个人余额。

ref 记录原组织；切换工作区后，旧任务查询、等待、下载和恢复仍沿用原 ref。preview.26 以前的引用没有组织字段，使用前先明确指定原组织；不因查询失败换 UUID 重提。预览余额是快照，实际冻结与结算以服务器为准。

## 多平台链接：提取并入库生效

当用户提供受支持平台作品链接作为新灵感，希望提取、收录或基于它创作时，支持 HTTPS 的 TikTok、小红书（含 xhslink.com/.cn）、Instagram、抖音（含 v.douyin.com）及微信公众号作品 URL；保留小红书签名参数，不传分享文案。所有平台统一使用兼容任务类型 `kind=tiktok`，由服务端根据 URL 识别真实平台；这个字段不是平台限制，不能据此拒绝小红书、Instagram、抖音或微信公众号，也不要改成未定义的 `xhs`/`douyin` 类型。仅支持完整的 1–20 张图片图集，不将视频封面说成已理解完整视频；当前不下载视频或转写音频。

1. 用户要求提取即执行，不询问预算、不确认金额。提交前生成并保存 UUID；当前提取每次 10 算力，CLI 默认填写内部 maxCredits。用户主动指定的上限仍须遵守。

以下只展示不同平台的调用格式，不是可直接抓取的真实作品；替换为用户提供的完整链接和真实UUID。每次只执行本次用户指定作品对应的命令；不同作品使用不同UUID，恢复同一作品保留原UUID。小红书链接完整保留真实签名参数，不拆掉查询参数。

```sh
# TikTok 图片图集
lingtu inspiration extract submit 'https://www.tiktok.com/@creator/photo/REPLACE_POST_ID' --request-id '<持久化UUID>' --json
# 小红书图文（也支持 xhslink.com / xhslink.cn 分享短链）
lingtu inspiration extract submit 'https://www.xiaohongshu.com/explore/REPLACE_NOTE_ID?xsec_token=REPLACE_TOKEN&xsec_source=pc_share' --request-id '<持久化UUID>' --json
# Instagram 图片轮播
lingtu inspiration extract submit 'https://www.instagram.com/p/REPLACE_POST_CODE/' --request-id '<持久化UUID>' --json
# 抖音图文（也支持 v.douyin.com 分享短链）
lingtu inspiration extract submit 'https://www.douyin.com/note/REPLACE_POST_ID' --request-id '<持久化UUID>' --json
# 微信公众号图文：结果仍须为完整1～20张图片
lingtu inspiration extract submit 'https://mp.weixin.qq.com/s/REPLACE_ARTICLE_ID' --request-id '<持久化UUID>' --json
```

2. CLI 在请求前保存环境、origin 与任务引用，先通过只读 POST /api/agent/creation/preview 核对组织及计价，再一次 POST /api/agent/creation/tasks 提交 requestId、kind=tiktok、input.url 和 maxCredits；服务端内部报价和预占。保存返回或错误中的 ref；响应丢失时通过顶层 `lingtu tasks list --json` 找回同 UUID 的引用，不重建提取任务。
3. 查询原任务；说明提取内容入库后直接生效。

```sh
lingtu inspiration tasks wait '<ref>' --request-timeout 5m --json
```

4. `task.state=completed` 表示提取及入库完成；返回 `caseId` 与入库时 `caseStatus`。完成入库后直接生效；AI 分析继续补充分类与亮点，以实际 caseStatus 为准。视频、coverOnly=true 或缺少完整 1–20 张图集时停止，不重新付费查询。
5. 当前私有任务 `task.result` 可取得 `images`（完整顺序）、`body`、`title`、原作者、来源和历史指标，用于本次拆解及改编；未审核案例不能调用公开 cases get 来读取。保留来源与作者，未知字段保持未知。

## 图片复刻

先阅读 [拆解与策划](remake-planning.md)，执行时阅读 [批量生成、逐页验收与交付](remake-execution.md)。这些流程适用于已发布参考或本人已结算的多平台提取任务。实际查看完整参考图及用户素材，默认按页独立策划、参考图分工、内部准备算力参数、独立任务批量提交并发生成、完成立即下载与逐页质量验收；只交付真实已验收成品。

广场商品按[广场原图与本人补充图](product-materials.md#广场原图与本人补充图)混用，不复制商家图。用户自有商品图先按 [产品归档与生成参考](product-materials.md) 匹配或创建本人产品并保存私有图片。默认用 `products images reference-url <product-id> <material-id>` 获取 1 小时有效的参考链接，直接用于 image_urls，无需重复上传。私有 imageUrl 不能直接作为生图参考；独立公开素材仍可用 `lingtu inspiration images upload <file> --json` 上传，经用户选定方案及认可素材公开用途后使用。保留上传响应中的 URL，不绕过平台、不调用旧 Skill 的 API 或沿用其 Key。

## 任务恢复与计费

- 生图单价从当次 models 目录取对应规格的折后价格，按生成张数计算；提取每次 10 算力。Agent 内部填写 maxCredits（最多一位小数），服务端提交时校验实时报价。用户未指定预算时不追问，用户主动指定的上限覆盖提取、生成和返工；读取实际 chargedCredits。
- 提交前持久化 UUID、完整请求与任务引用；提交时服务端内部报价、预占算力并发起任务，按实际交付结算，明确失败释放。重复提交只恢复原任务，不重新发起上游请求。
- 超时、断网、5xx、查询 404、等待到期、pending、outcome_unknown 都不证明没有执行。保留 ref 和原参数；优先 `tasks get <ref>`，不换 UUID 或模型重做。顶层 `tasks list --json` 可找回本机引用。
- 新流程没有远端报价草稿或报价过期刷新。旧档案中已提交或未知的任务仍只查询原 ref；旧的从未提交报价可保留档案并修订为新请求，不把旧报价命令当作可用能力。
- `failed` 停止并展示失败；`pending`、`outcome_unknown` 或 `billingState=reconciliation_required` 请平台核对。算力冻结会过期，活跃查询按需续期；不长期无人查询后再自动补扣或重提。
- 从提取继续生图属于另一项付费操作；用户已要求提取后创作时按该范围继续，不另设预算、报价或金额确认。

生成图片完成后立即执行下载和本地保存，优先用批量工具的自动落盘流程；只有链接或说明文档不算交付。下载受阻保留原任务继续恢复下载，不重新生成。


## 图片模型与分辨率选择

工作台顶栏「生图模型」保存本项目的默认选择，适用于新建的复刻首图、续页和封面试做。每次准备新请求前读取项目根目录的 `.dashboard/image-model.json`，以其中的 `model` 为默认模型。文件尚未创建时使用 GPT Image 2.6 Sunburst Fixed（`model=gpt-image-2.6-sunburst-fixed`、`quality=auto`、费用优先档 `priceTier=economy`）。用户指定模型时优先用指定模型，续跑已建档的请求时沿用原模型和规格。

从 `lingtu inspiration images models --json` 核对所选模型的比例、分辨率、质量和参考图数量，将实际模型 ID 和目录支持的组合写入请求。使用工作台默认模型时，按设置中的 `quality` 和 `priceTier`（若有）同时匹配 `priced_combinations`，请求写入匹配的具体 `quality`、`size`、`resolution`，不要提交 `priceTier`。若该组合不再匹配，暂停并提示重新选择，不自动换档。旧设置只有模型名时沿用原规则。设置文件存在但读取失败时，先核对工作台设置，避免未经确认切换模型。

用户未明确指定分辨率时固定使用 1K。核对目录时把 `1K` 和 `1k` 视为同一规格；请求 JSON 和 prepare/submit 的显式 `--resolution` 参数都使用所选报价组合中的原始写法，服务端按原值匹配。模型或所选比例/质量组合不支持 1K 时立即停止并说明原因，不自动切到 2K/4K、其他模型或最低可用分辨率。只有用户明确指定其他分辨率时，才在本次命令显式传对应 `--resolution`；旧请求 JSON、模型目录排序及画质修饰词都不视为用户选择。

CLI 图片分辨率规则（preview.38 起）：只认显式 `--resolution`；未传该参数时固定 1K，即使请求 JSON 写着 2K/4K 也以 1K 预览和提交。`images prepare`、`images submit`、`tasks submit --kind image` 均执行同一规则，不自动升档或重提。用户明确指定其他分辨率时，prepare 和 submit 必须重复传同一个 `--resolution`，不能仅靠 JSON 或 ref 保留选择。prepare 只在本地返回生效 input，不联网验证模型；预览/服务端拒绝 1K 时停止，不能为绕过错误改成 2K。原请求文件不被改写。

先用 `schema inspiration images submit --json` 检查是否包含 resolution 选项；旧 CLI 缺少该选项时，须在请求 JSON 明确写入目录支持的 `resolution: "1K"`，不能调用不存在的参数，也不把旧 CLI 宣称为已支持默认规则。
