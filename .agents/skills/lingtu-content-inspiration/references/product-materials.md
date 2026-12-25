# 用户图片：产品归档与生成参考

用户上传自己的商品图片用于创作时，先实际看图，创建或选择本人的产品档案并保存图片，再接入策划与生图。案例截图、版式参考、人物照或纯场景图不能仅因为是附件就当作用户商品归档；先区分其用途。归档与生成是两个阶段，私有归档不需要等生图方案确认，也不意味着同意公开图片或付费生成。

## 广场原图与本人补充图

广场任务优先按这里执行。用当前站点的任务绑定和素材索引识别来源，不能只凭「广场-」前缀、同名档案或 SH 序号判断。商家原图留在商家库，不复制到本人产品、不公开上传。先看完整图库，再按画面需要选不同角度、结构和细节。本人为同商品补拍或优化且可用于本次创作的参考图可以混用，以商家原图核对款式和结构。

- 本人补充图按下文 list/get 核对工作区与产品，复用已核实的本人档案。需要私有归档时仅保存有权保存的补充素材，按内容去重，保留各个有效角度，回读确认。没有补充图不建档。旧档案中的商家副本不作为补充图，不自动清理。不要将封面成稿、排版草图、案例或无关人物混入产品档案。
- 广场封面在项目根目录执行下方命令。按需重复或省略任一类参数，至少选一张。输出到本批内部新文件，Windows 使用工作台对应的 Python。按 images 顺序使用 url，记录来源和用途。链接一小时有效，过期仅为尚未提交的页面重新获取，不展示链接或写入交付物。授权失效、指纹不符或版本不支持时先核对账号、资料同步和版本，不改用公开上传或建个人副本。
- 待交付订单商家图按该篇快照编号传递，无需广场链接。models 返回 supportsProductReferences=true 时可在 references 内混入本人授权用于该订单的同商品补充图 `mine:<产品ID>:<图片ID>`，至少保留一个本篇原参考，合计不超过模型上限及 10 张。

```sh
.dashboard/venv/bin/python dashboard/creator_references.py "<商品原目录名>" --merchant SH01 --merchant SH03 --mine "<本人产品ID>" "<补充图片ID>" --output "<本批内部目录>/references-01.json"
```

## 确认产品归属

- 用户指定已有产品 ID 时读取详情核对；指定产品名称时先读本人产品列表，明确匹配才复用。同名但 SKU/包装不同、多个候选或新旧款混淆时简短请用户选择，不擅自合并。
- 没有指定时，查看图片外观、包装文字与现有产品，给出有依据的建议，例如“看起来是这款随行杯，建议归到已有的随行杯产品”。只有明确匹配才自动复用；推测的品牌、型号、功效不写成事实。
- 没有匹配项则直接新建；类别清楚时用可辨认的通用名称。不确定型号但不影响归档时用“待确认产品－蓝色瓶装”等中性暂名，说明识别待确认，无需阻断本地素材分析与策划。用户后续纠正时以用户为准，不自行调用未提供的修改命令。
- 多张同一商品的不同视角归入同一产品；明显不同商品分别建档，组合装与独立商品无法判断时再询问。只保存可见事实和用户提供的信息，不生成虚构卖点。

## CLI 准备与私有归档

先确认新命令存在；使用本 Skill 的实际安装目录与首次检测得到的 CLI 绝对路径：

```sh
lingtu schema inspiration products images upload --json
lingtu schema inspiration products images reference-url --json
# 缺少命令时才执行；发布版本仍缺命令则说明尚未可用，不无限升级。
python3 <Skill目录>/scripts/setup_cli.py --ensure --capability inspiration --require-command inspiration products images reference-url
```

以下命令复用灵途代做的现有登录和系统凭证库，不读取凭证内容、不索取明文 Key、不改用 Cookie。非生产须显式配置 origin，所有命令带同一 `--env development`；localhost 文档链接不是授权使用生产凭证。

```sh
lingtu inspiration products list --json
lingtu inspiration products get <product-id> --json
# 没有匹配产品时：
lingtu inspiration products create --name '<产品名称或中性暂名>' --json
# 使用创建返回的 data.id 或已核对的 product.id，逐张上传：
lingtu inspiration products images upload <product-id> <本地图片绝对路径> --request-timeout 60s --json
lingtu inspiration products get <product-id> --json
```

创建可选 `--description`、`--audience`、`--selling-points`，仅填已有依据的内容；自动建立初始 Markdown 文档。列表含 `items` 与 `storage`，详情含 `product`、`document`、`images`、`storage`。图片上传返回 `id`、`title`、`imageUrl`、`uploadedBy`、`uploadedAt`；最终重新读取详情确认图片确已关联，不能只凭调用开始就报告归档成功。

JPEG/PNG/WebP，每张不超过 10 MiB；其他格式先真实转换。保存到内部任务目录的 product-materials.json：环境、origin、产品 ID/名称、识别依据与待确认项、每张本地路径及 SHA-256、materialId、私有 imageUrl、后续生成用 referenceUrl、expiresIn 与 expiresAt（尚无则为空）。同一任务恢复先核对已有记录及产品详情，不重复创建或上传；文件内容变更不能沿用原映射。该文件是内部素材映射，不修改 remake_workflow.py 的 job.json 结构。

创建和图片上传均无幂等去重。超时、断连或无效响应后分别用 list/get 核对，不自动重放；不能确认归属或是否上传成功时报告待核对。容量不足（413）保留已有产品和成功图片，说明存储空间不足，不自动删除、归档或改用公开上传绕过。归档产品停止文件读写。产品操作不消耗 Agent 次数或共享算力，文档和图片占用会员存储，不能说成不占资源。

## 读取或更新现有档案

```sh
lingtu inspiration products document get <product-id>
lingtu inspiration products document save <product-id> --file <本地Markdown> --revision <文档版本> --json
lingtu inspiration products images download <product-id> <material-id> --output <本地目标路径> --json
```

保存提交全文。只在用户要求保存或更新档案时调用，从最新产品详情读取 `document.revision`；409 时重读并核对，再决定如何合并或保存。下载使用详情中的素材 ID，CLI 在已配置的灵途代做地址完成鉴权并保存原图。私有下载结果按用户本次素材授权使用，生成通常直接用临时参考链接。

## 将商品图接入生成

产品 `imageUrl` 是 `/api/products/<id>/images/<materialId>` 形式的私有地址，需要认证。即使拼成完整 HTTPS URL 也不能放入 `image_urls`，不能把 Bearer Key 拼进 URL 或交给生图服务。

用户选定方案（或明确直接生成）后，默认直接为已归档的产品图片取得限时链接，无需再次上传本地文件：

```sh
lingtu inspiration products images reference-url <product-id> <material-id> --json
```

接口为 `POST /api/products/{id}/images/{materialId}/reference-url`，无需请求体，不接受存储路径、有效期或 ACL 参数。返回 `data.url`、`data.expiresIn=3600`、`data.expiresAt`。`data.url` 可直接用于生图 `image_urls`，模型读取无需 Cookie 或 API Key；原图 ACL 保持私有，不增加存储用量、不消耗 Agent 次数或共享算力。

在 product-materials.json 中保存 materialId 与有效期映射，内部文件使用 0600；限时链接不是长期产品图片地址，不写入产品正文或成品发布计划，也不向用户展示完整签名参数。链接持有者在有效期内可读，归档产品或撤销 Key 不会立即撤销已签发链接，已下载副本不能撤回。用户允许素材用于本次 AI 参考即可继续，不再要求允许永久公开；用户明确禁止给外部模型读取时只归档、不签发或生成。

逐页 plan.json 的商品参考使用 `{"role":"product","url":"<实际返回的限时链接>"}`；`layout` 仍是案例版式参考。同一轮相关页面可共用仍有效的链接；有本地素材时保留路径和内容指纹用于追溯，但不再用 WORKFLOW asset 绑定临时链接为长期本地上传记录。只有远端产品图片、没有本地副本也能通过产品/图片 ID 直接取得参考链接；实际看图分析可使用此链接，下载时不附带业务 Key。

在每次 AI 调用前按需申请，先取得新链接再准备逐页 request/prepare，提交前检查参考链接 expiresAt，给排队及模型抓图留足有效时间。不要将 1 小时当作任务完成保证。链接过期或需要刷新时：

- 从未提交的页面：重新取得链接，将完整页面结构中的 product 参考 URL 更新到 revision.json，用 `WORKFLOW attempt --revise-unsubmitted --reason '更新产品参考临时链接' --revision-file <revision.json>`，然后重新 request/prepare，并遵守用户主动指定的限制。不是只改 plan.json 或请求文件：本地档案已绑定原请求。按 [执行指南](remake-execution.md) 保留旧档案；仍未提交的页面一起准备、批量执行。
- 已提交、超时或结果未知的页面：先用原 ref 查询，不因 URL 过期刷新请求或自动重提。明确失败且已释放后，才在本次创作范围及返工次数内处理后续任务。
- 签发失败或返回无效链接：停止该页生成，按实际权限/归档状态处理，不自动改用公开图床或重复上传。缺少本 CLI 命令先执行兼容检查；发布版本仍不支持就说明尚未可用。

`lingtu inspiration images upload` 仍适用于用户明确选择的独立公开参考素材，不作为产品档案的默认桥接方案。产品建立、私有图片归档、限时链接签发与生图完成分别记录实际状态；最终生成直接提交并由服务端内部报价、完成即保存和逐页验收，不增加人工金额确认。
