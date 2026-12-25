# 首图驱动的本地图文生产

项目根目录推荐以 `.work/v2-production` 作为资产根目录。用实际 Skill 路径调用：

```sh
python3 <Skill目录>/scripts/remake_v2.py <命令> --root <资产根目录> --input <本次输入.json>
```

`--input` 内容中的文件路径使用绝对路径。固定根目录与各 ID 后再继续原任务。数据分为 `patterns`、`products`、`covers`、`works`、`jobs`、`previews`；不要放入 Skill 代码目录。用户交付按项目规则选择输出目录。正式复刻仍按[项目工作流](../../../../工作流.md#看板批次登记)登记。已[先策划登记](../../../../工作流.md#先策划选中后生成)的系列沿用其作品 ID 和首图任务目录。其他系列在选择首图后登记作品。本地 V2 档案用于查询生产状态。

## 1. 提取范式

简版范式正文只有 `name`、`pages`、`direction`。每页用一个简短角色描述作用。优先复用钩子、场景、共鸣、痛点、卖点、对比、证明、教程、清单、种草、转化，确有需要可提出新角色。具体文案、提示词、构图和商品出镜安排在生产时按目标商品确定。

```json
{
  "id": "sun-shade-selfie-wearable",
  "version": "v1",
  "spec": {
    "name": "场景种草型",
    "pages": ["钩子", "种草", "证明"],
    "direction": "从夏日场景引出商品，再用实拍证明一项卖点。"
  },
  "pageSequenceSource": "suggested",
  "source": {"origin": "来源图文或归档链接", "images": ["/absolute/reference.jpg"]}
}
```

用 `extract` 保存。单张图的已观察角色记为 `observed_page`，只填一个角色。完整图文按原帖页序提供素材和角色，记为 `observed_post`。从首图推演的后续页另存为 `suggested`。范式的三字段正文可直接作为 `spec`，首张来源图归档为参考样例。原帖查找见[案例读取](case-access.md)与[平台提取](creation.md)。老任务可以继续沿用含 `coverPrompt`、`structure` 和 `followupPrompts` 的既有范式记录。

`lifecycle` 用 `id`、`version`、`state` 记录人工决定。状态对应 `draft` 草稿、`testing` 测试中、`enabled` 已启用、`disabled` 已停用。

## 2. 商品首图池

在本项目内，提交首图和续页前按[生图质量与返工控制](../../../../工作流.md#生图质量与返工控制)定位需要先验证的画法。对新款式、不同机位等已验样片未覆盖的高风险画面，先核对样片再扩大同类页面的提交。

首图候选和续写页有人物时，先按[出镜人物与目标市场](remake-planning.md#出镜人物与目标市场)在各页的 `prompt` 里落实本套角色设定，背影和局部也适用。生成可见人脸时，另按[人脸真实感](remake-planning.md#人脸真实感)写拍法并逐页质检。续写前逐一核对确认首图的选角、人数和年龄是否符合本次设定，再用于连续性参考。选角缺失或图中人物不符时先重做首图。续页实际请求复用已经验收的角色设定，无人页不传含人物的连续性图。

逐张看商品实拍，按[商品素材规则](product-materials.md)整理事实与素材。`product` 接收 `id`、`version`、`name`、`facts[]`、`locks[]`、原图绝对路径 `images[]`，可另附证明素材 `evidence[]`，逐张填写 `path`、其能支持的 `claim` 和 `source`。命令返回已归档原图和证明素材的位置。供模型使用的商品原图走私有产品档案签发的限时参考链接。

`covers` 接收 `batch`、`product`、`productVersion`、`patterns[]`、`targetLanguage`（默认 en）、可选 `study` 与 `test`。均分模式传 `total`，指定模式给每个范式传 `count`。每个范式同时给出 `id`、`version` 和按分配数量策划的 `variants[]`，每项含 `idea`、`purpose`、最终 `text`、画面 `prompt`。简版范式的候选要明确 `productVisible`。无商品首图用 `false`，可省略 `productImages` 或填 `[]`，生成请求也没有商品参考和商品外观信息。首图无需叠字时 `text` 填空字符串。首图出商品时可指定已归档的相关原图，省略则用第一张。确有使用参考首图的权利且版式需要视觉参考时，可设 `usePatternCover`，成品首图使用本次新生成图。

按下节生成并逐张收集。给用户展示已通过逐页质检的候选和候选编号。候选未出齐时说明实际进度。出完后结束首图阶段。`select` 接收 `batch`、`candidates[]`、`decision`（`confirmed`、`rejected`、`unselected`）和可选 `reason`，根据客户的实际决定记录。确认后锁定该首图。`screen` 以 `batch` 和可选 `candidates[]` 记录用户已完成筛选、未点选的候选。不要把尚未查看的候选计入认可率。

### 已选封面重生成

系列已有 `planningInput.reference` 时，用户在封面挑选阶段已确定构图方向。沿用批次预登记的首图任务目录与候选编号。向 `covers` 的首图 `variant` 传入 `selectedCover`，取该无字切片的本机绝对路径。填写 `idea`、`purpose`、从草案第一页画面整理的 `prompt`、明确的 `productVisible` 和最终 `text`；无字填空字符串。商品出镜时先从最新素材清单核对事实、外观和参考图，用对应 `productVersion` 和相关的 `productImages`；需要更新时登记新版本。无商品首图设 `productVisible: false`，提示词也省略商品描述。范式沿用策划的主范式，实际页角色按已保存的逐页方案填写。

1. `stage` 返回 `generate`，将归档切片作为 `selected-cover` 参考。商品出镜时也返回 `product` 参考，提示词带入已核实商品信息和特征，以实拍重绘商品。按逐页执行步骤准备和提交生图，再下载、叠字和质检。按实际无字成图的留白和视觉动线重新决定首图文案的位置、对齐、字号和断行。先避开主体、商品关键结构和手机界面遮挡区，再并排检查同批首图，避免机械沿用旧位置或统一放在左上角。已建档但还没执行 `stage` 的旧候选缺少 `prompt` 时，可向 `stage` 传 `variant`，补齐 `prompt`、`productVisible` 和所需的 `productImages`。
2. `collect` 归档参考切片、通过质检的无字生成底图和叠字成图，锁定为首图。已提前建档的作品再次运行 `schedule` 接入首图，未建档的旧流程再 `start`。大纲页数及 `role` 取当前草案，页角色按 `patternRole` 填写。若某页需要首图作为连续性参考，脚本使用无字底图。整套出齐后沿用原验收流程。

## 按依赖调度

适用于明确要求生成整套的已登记草案或已选封面，策划阶段不提交。另行试做候选首图仍先人工选定。页序是阅读顺序，执行顺序由直接依赖决定。

1. 核对 `track.py show` 和已有作品、候选、任务引用。新草案每页都有 `dependsOn`，独立页和封面填 `[]`，依赖页列前页编号，如 `[1,2]`。只等样片通过、不把图片作为输入时，在 `waitOnly` 也列出该编号。共用商品实拍、构图草图和文字设定不必互等。无依赖时提示词须独立说明选角、场景和外观，不要写“参考上一页”。已保存但未建作品的旧草案，按 `references` 和画面需要逐页补判，在 `outline` 全部填入。已建作品直接恢复，不重建。
2. 新作品先 `covers`，随即 `start`，不要等封面出图。按下节准备整套 `outline`，复制每页依赖。工作台已保存的依赖优先；执行器自动转换为 `useCoverReference` 和 `previous`，不用重复填。旧作品未记录依赖时用原有参考字段。未选定的普通候选仍须按原流程确认。封面未确认时不可用作参考或整套交付。
3. 执行 `schedule`，输入 `{"id":"作品ID","stageReady":true}`。它只为当前可开工的页建本地档案，`staged` 每项含 `item` 定位、`job`、`mode` 和参考。省略 `stageReady` 可只查询调度并同步已确认首图。`blocked` 指出正在等哪些页，`done` 不再提交。`review` 的首图按原流程选择，续页复核后再保留或返工。
4. 对所有就绪生成页按下节绑定参考和 `prepare`，然后一次 `render` 传 `{"id":"作品ID","operation":"submit","cli":"CLI绝对路径","parallel":4}`，自动并行提交该作品全部已准备且尚未提交的生成页（含就绪封面）。多套可合并对应的 `items`。实拍页走本地排字和质检。不要先等待其中一张出图。默认并发 4，遵守工作区限制。
5. 中断恢复看 `resume` 的 `next`。`prepare` 用同一 `item` 重新 `stage` 获取原档和参考后准备，`submit` 进入上述并发提交，`recover` 先查原任务或已有文件，`source-photo` 继续本地处理。用 `render` 的 `get` 和明确的在途 `items` 轮询。每完成一页立即看图、排字、质检并 `collect`，再运行 `schedule`，不用等待其他独立任务。失败只阻塞依赖分支，保留已通过的独立页。全部通过后按原流程整套验收。
6. 返工修改参考时在 `edits` 同步更新 `dependsOn` 和 `waitOnly`，例如移除所有参考时两项都填 `[]`。正在引用旧版本的任务先恢复处理，已完成的下游按依赖复核。

## 3. 续写与逐页执行

普通首图候选由用户确认后启动作品。有依赖计划的作品按上节提前启动。`start` 接收 `id`（作品 ID）、`batch`、`candidate`、`name`、`total`（含首图）、`outline[]`、`outputDir`、`date`（上海当地交付日期）。根据已确认首图、范式和商品资料先定整体大纲。每页用从 1 开始的 `number`、`purpose`，后续页填写 `text`，生成页另填 `prompt`。简版范式的大纲继承页面角色并核对顺序。可用 `productImages[]` 选取商品原图，用 `previous[]` 指定需要的前序页。测试作品的正式交付目录须位于 `test-deliveries/` 下，正式生产默认人工验收。

只有用户明确指定某页直接展示实拍凭证时，才用 `evidenceClaim` 或 `sourcePhoto` 选择能证明该事实的已归档实拍。其余页面在方案中填写 `prompt` 并走生成流程，「证明」角色也遵循这一规则。缺对应证据时用可核实的资料说明，生成图里的演示结果、评价或功效不作真实证明。

仅未填写依赖的旧大纲默认使用确认首图作连续性参考。无人页遇到有人首图、首图选角待复核或返工需要避开重复人物姿态时，在该页设 `useCoverReference: false`，并从 `previous` 移除相关的成图。用实际提示词说明要延续的角色和场景，以及本页的新动作和拍摄机位。商品出镜页继续使用商品原图。

每张图执行以下操作，封面用 `{"batch":"…","candidate":"c001"}` 定位，续写用 `{"id":"…","page":2}` 定位：

1. `stage` 建立或恢复页面档案，返回 `job`、参考职责和 `mode`。生成页的旧执行器内部页码为 1，成品页码由 V2 记录。实拍页的 `mode` 为 `source-photo`，直接执行本地 `compose` 和 `review`，然后 `collect`。
2. 按现有 CLI 工作区、[图片模型与分辨率选择](creation.md#图片模型与分辨率选择)和计费规则准备出图。给 `prepare` 传定位字段和 `cli`（绝对路径）、`env`（默认 production）、`model`、`size`、`quality`、`resolution`（默认 1K）、`maxCredits`，以及按 `stage` 参考文件路径映射的 `bindings`。每个绑定包含实际 `url`，保留可获取的 `expiresAt` 与 `mediaId`。广场商品按[广场原图与本人补充图](product-materials.md#广场原图与本人补充图)分别取链接。本人产品素材走私有商品素材签发；仅对允许公开的参考资产走原有公开上传。局部生成需同时提供商品原图、确认首图及方案指定的前序参考。
3. 用 `render` 批量提交或查询。输入 `items[]`（多个已准备页面的定位字段）、`operation`（`submit`、`get` 或明确续跑的 `continue`）、`cli` 绝对路径，可选 `env` 和 `parallel`（默认 4）。需要查看单页原始诊断时，用[现有批量执行工具](remake-execution.md)针对对应 `job` 查询。批量提交遇到明确限流时按[原批次恢复规则](remake-execution.md)自动等待续跑，保留相同引用和算力上限。提交不明先查询原任务。明确失败并结算取消后，可由旧执行器在同一 job 创建新的 attempt，再运行 V2 `prepare`。已准备但未提交且链接到期时，用旧执行器 `attempt --revise-unsubmitted --revision-file`，修订文件使用该 job 的第 1 页 spec，注明原因后刷新绑定。批次边界已记录的任务查询原批次。
4. 保存底图，实际看图后用旧执行器 `compose`、`review` 做本地叠字和 AI 逐页质检，无字页用 `{"blocks":[]}`。底图问题只返工本张，叠字问题只改排版。通过后执行 `collect`，记录结果、指纹、质检、生成信息或实拍卖点与来源。V2 状态用 `show` 查询，待复核前序页须先复核。

## 4. 整套质检、返工与交付

- 用 `show` 取得作品 `revision`、图片指纹数组 `images` 和各页位置。逐张看实际图，再检查整套是否兑现首图承诺、商品真实、视觉一致、叙事连贯及事实有依据。向 `suite-review` 提交 `id`、`revision`、`images`、`decision`（`pass` 或 `rework`）、`notes` 及布尔 `checks`，字段为 `cover_promise`、`product_consistent`、`visual_consistent`、`narrative_coherent`、`facts_supported`。
- `preview` 用 `id` 导出待人工验收图片。已登记作品在工作台完成验收。独立运行时，人工完成验收后，`accept` 用 `works[]` 批量提交，每项含 `id`、`revision`、`images` 和 `decision`。驳回填写 `pages[]` 和 `reason`；包含首图时该作品终止，换图需重新确认并新建。
- `rework`、`retain`、`rollback` 输入 `id`、`pages[]`、`reason`。返工可用 `edits` 按页码覆盖构图、叠字或素材选择，页面职责沿用全局大纲。回退另外传 `versions`，以页码对应历史版本号。保留待复核页需要先实际看图，注明理由。变更后的全组要重新质检和验收。
- 已登记作品把 `发布计划.md` 保存到作品档案。发布计划有非空白内容即可，格式不限。保存后执行 `check-publication`，输入 `{"id":"<作品 ID>"}`。检查通过后，由用户在「待确认」中点击「确认交付」后导出。独立运行且未登记的作品由人工验收后使用 `deliver`，传入 `id` 和 `publication`（待发布计划 Markdown 的绝对路径）。
- `metrics` 用 `study` 汇总已筛选首图的认可率、完整作品的验收率、可核实的单套交付算力、人工干预和提交次数。核对未知结算数。技术试验和后续业务测试分别用不同的 study ID。

## 可视化策划交接

读取[分镜指南](../../../../dashboard/分镜指南.md#给生成和验收-agent)。用 storyboard_tools.py check 查看最新整套草图、检查结果和文件指纹。核对 stage 的 storyboardChecks 以及实际无字参考，按 scene、镜头、分格、姿态和接触关系审阅程序追加的构图描述。已提交任务按原回执续跑。

从任务中心接到生成指令后，按批次最新草案核对每页。带 `sketch` 的生成页沿用登记的 `.work/v2-production` 路径，首图 batch、candidate 和续页 id 分别对应 coverJob 和 job，用工作台虚拟环境的 Python 运行。按 visual 整理场景、动作与选角，删去与最新图层冲突的位置描述。商品是否出镜及实拍选择仍需核对。原封面仅供场景和风格参考。

`stage` 读取关联草案并生成无字 PNG，检查返回的参考图中有 `sketch`，按已有私有参考图流程绑定；如有原封面，其角色为 `style`。缺少草图时先核对登记目录，勿跳过。prepare 的 size 使用 sketch.ratio，已有提交引用先恢复原请求。真实照片凭证页不重绘。

有字页优先使用 `{"storyboard":true}` 自动套用分镜字体和换行。每页 review 添加指南里的 storyboard 对照结果。手动调整叠字时用一个文字块，文案与保存的 copy 一致，可为排版换行；compose 自动套用 textBox 并居中，按框选取实际字体和字号。无字页用空 blocks。逐页对照无字草图核对主体、位置、占比、遮挡和排字，明显偏离时记录返工。人物身份和商品细节以验收素材为准。

### 旧批次安全恢复

升级到 CLI preview.63 或更高版本，使用原机、原账号、原工作区和原任务目录。先按原 items 用 render 的 get 查询，对照已完成文件和历史记录排除已出图、已扣费及其他已提交尝试。用户授权继续生成后，只对未完成的原单页 items 执行 render，operation 设为 recover。不要重建批次、删除 started 或替换原图链接。recover 先核对原档，未找到批次时只补登记，核对子任务和预算后才继续生成。发现记录冲突、缺少原档、已冻结或结果不明时停止并核对。独立 CLI 的 images batches recover 只查询或补登记，不启动出图。

遇到 1000 字符限制时服务端会精简重复的整套大纲等辅助说明，保留原档、单页要求与商品约束。仍超限时查看进度卡片中的具体原因，不要重复提交。
