# 首图驱动的本地图文生产

项目根目录推荐以 `.work/v2-production` 作为资产根目录。用实际 Skill 路径调用：

```sh
python3 <Skill目录>/scripts/remake_v2.py <命令> --root <资产根目录> --input <本次输入.json>
```

`--input` 内容中的文件路径使用绝对路径。固定根目录与各 ID 后再继续原任务。数据分为 `patterns`、`products`、`covers`、`works`、`jobs`、`previews`；不要放入 Skill 代码目录。用户交付按项目规则选择输出目录。正式复刻仍按[项目工作流](../../../../工作流.md#看板批次登记)登记，选择首图后再登记作品。本地 V2 档案用于查询生产状态。

## 1. 提取范式

从已有案例或用户给出的完整图集开始。按[案例读取](case-access.md)和[平台提取](creation.md)获得图片与原帖；看完全部页面，按[策划说明](remake-planning.md)分出封面钩子、各页新增信息、风格和商品相关事实。AI 分析后将结构化结果交给 `extract` 保存。原帖文案只记来源，范式正文用跨商品可复用的描述。

`extract` 输入字段为 `id`、`version`、`name`、`categories[]`、`fit`、`angle`、`style`、`coverPrompt`、`structure[]`、`followupPrompts[]`、`quality[]`、`source`。其中 `source` 包含 `origin`、按原帖图序排列的本地 `images[]`，保留作者、正文和来源说明。首张自动归档为参考首图。更新范式提取为新版本。

`lifecycle` 用 `id`、`version`、`state` 记录人工决定。状态对应 `draft` 草稿、`testing` 测试中、`enabled` 已启用、`disabled` 已停用。

## 2. 商品首图池

逐张看商品实拍，按[商品素材规则](product-materials.md)整理事实与素材。`product` 接收 `id`、`version`、`name`、`facts[]`、`locks[]`、原图绝对路径 `images[]`。命令返回已归档原图的位置。供模型使用的原图始终来自私有产品档案签发的限时参考链接。

`covers` 接收 `batch`、`product`、`productVersion`、`patterns[]`、`targetLanguage`（默认 en）、可选 `study` 与 `test`。均分模式传 `total`，指定模式给每个范式传 `count`。每个范式同时给出 `id`、`version` 和按分配数量策划的 `variants[]`，每项含 `idea`、`purpose`、最终 `text`、画面 `prompt`，可指定 `productImages[]` 为已归档的相关商品原图。默认参考第一张商品原图。确有使用参考首图的权利，而且版式需要视觉参考时，可设 `usePatternCover`。同一范式的不同方案从构图、场景、钩子等方面具体区分。

按下节生成并逐张收集。给用户展示已通过逐页质检的候选和候选编号。候选未出齐时说明实际进度。出完后结束首图阶段。`select` 接收 `batch`、`candidates[]`、`decision`（`confirmed`、`rejected`、`unselected`）和可选 `reason`，根据客户的实际决定记录。确认后锁定该首图。`screen` 以 `batch` 和可选 `candidates[]` 记录用户已完成筛选、未点选的候选。不要把尚未查看的候选计入认可率。

## 3. 续写与逐页执行

人工确认和启动作品分别执行。`start` 接收 `id`（作品 ID）、`batch`、`candidate`、`name`、`total`（含首图）、`outline[]`、`outputDir`、`date`（上海当地交付日期）。根据已确认首图、范式和商品资料先定整体大纲。每个大纲项使用从 1 开始的 `number`、`purpose`，后续页还需 `text`、`prompt`。可用 `productImages[]` 选取已归档的相关原图，用 `previous[]` 指定确实需要的已完成前序页码。测试作品的正式导出目标必须位于资产根目录的 `test-deliveries/` 下。生产策略默认 `manual`；仅在业务明确启用自动验收时设 `automatic`，然后由 Skill 在整套质检通过后执行正式导出。

每张图执行以下操作，封面用 `{"batch":"…","candidate":"c001"}` 定位，续写用 `{"id":"…","page":2}` 定位：

1. `stage` 建立或恢复该图的独立生成档案，返回 `job` 和参考职责。旧执行器的内部页码固定为 1，实际页码和大纲由 V2 档案记录并写入提示词。
2. 按现有 CLI 工作区、模型目录和计费规则准备出图。给 `prepare` 传定位字段和 `cli`（绝对路径）、`env`（默认 production）、`model`、`size`、`quality`、`resolution`（默认 1K）、`maxCredits`，以及按 `stage` 参考文件路径映射的 `bindings`。每个绑定包含实际 `url`，保留可获取的 `expiresAt` 与 `mediaId`。产品素材、获准用作模型参考的成图走私有商品素材签发；仅对允许公开的参考资产走原有公开上传。局部生成需同时提供商品原图、确认首图及方案指定的前序参考。
3. 用 `render` 批量提交或查询。输入 `items[]`（多个已准备页面的定位字段）、`operation`（`submit`、`get` 或明确续跑的 `continue`）、`cli` 绝对路径，可选 `env` 和 `parallel`（默认 4）。需要查看单页原始诊断时，用[现有批量执行工具](remake-execution.md)针对对应 `job` 查询。提交不明先查询原任务。明确失败并结算取消后，可由旧执行器在同一 job 创建新的 attempt，再运行 V2 `prepare`。已准备但未提交且链接到期时，用旧执行器 `attempt --revise-unsubmitted --revision-file`，修订文件使用该 job 的第 1 页 spec，注明原因后刷新绑定。批次边界已记录的任务查询原批次。
4. 保存底图，实际看图后用旧执行器 `compose`、`review` 做本地叠字和 AI 逐页质检。底图问题按原流程只返工本张，叠字问题只改排版。通过后执行 `collect`，保存当前链接的本地结果、指纹、质检和生成信息。V2 状态用 `show` 查询；待复核前序页不能用作新参考。

## 4. 整套质检、返工与交付

- 用 `show` 取得作品 `revision`、图片指纹数组 `images` 和各页位置。逐张看实际图，再检查整套是否兑现首图承诺、商品真实、视觉一致、叙事连贯及事实有依据。向 `suite-review` 提交 `id`、`revision`、`images`、`decision`（`pass` 或 `rework`）、`notes` 及布尔 `checks`，字段为 `cover_promise`、`product_consistent`、`visual_consistent`、`narrative_coherent`、`facts_supported`。
- `preview` 用 `id` 导出待人工验收图片。人工完成验收后，`accept` 用 `works[]` 批量提交，每项含 `id`、`revision`、`images` 和 `decision`。驳回填写 `pages[]` 和 `reason`；包含首图时该作品终止，换图需重新确认并新建。
- `rework`、`retain`、`rollback` 输入 `id`、`pages[]`、`reason`。返工可用 `edits` 按页码覆盖构图、叠字或素材选择，页面职责沿用全局大纲。回退另外传 `versions`，以页码对应历史版本号。保留待复核页需要先实际看图，注明理由。变更后的全组要重新质检和验收。
- `deliver` 输入 `id` 和 `publication`（待发布计划 Markdown 的绝对路径），沿用已有交付格式。V2 预览绝不能用旧脚本的交付指令绕过作品验收。
- `metrics` 用 `study` 汇总已筛选首图的认可率、完整作品的验收率、可核实的单套交付算力、人工干预和提交次数。核对未知结算数。技术试验和后续业务测试分别用不同的 study ID。
