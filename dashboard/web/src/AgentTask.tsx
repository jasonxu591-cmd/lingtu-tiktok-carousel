import { CoverDetailDialog } from "./CoverDetailDialog"
import type { Series } from "./data"

export function planningText(items: Series[]) {
  const remake = items.some(item => item.planningInput?.kind === "remake")
  return [
    "请按本项目工作流和 .agents/skills/lingtu-remake-planning/SKILL.md 为以下 " + items.length + " 套图文编写逐页策划，每页附可编辑的 sketch 图层和文案框。",
    "只接手列出的批次和系列，读取原档案中的 planningInput，沿用已登记的目录和编号。写回草案后停在待生成，不提交生图。",
    ...(remake ? ["爆款复刻系列优先复用 planningInput.sourceArchive 中的原案例或历史视频拆解记录，缺少图集档案时按原批次 source 拆解案例，结合商品实拍和 idea 分别设计不同角度。"] : []),
    ...items.map(item => `- 批次 ${item.batchId} / 系列 ${item.planningInput?.seriesId}：${item.name} · ${item.product}`),
  ].join("\n")
}

export async function copyTask(task: Promise<string>) {
  if (typeof ClipboardItem !== "undefined" && navigator.clipboard?.write) {
    const data = task.then((text) => new Blob([text], { type: "text/plain" }))
    // Clipboard permission can fail before the browser reads the item.
    void data.catch(() => {})
    try {
      await navigator.clipboard.write([new ClipboardItem({
        "text/plain": data,
      })])
      return
    } catch {
      // Fall back to the text-only clipboard API.
    }
  }
  await navigator.clipboard.writeText(await task)
}

export function ManualCopyDialog({ title, text, onClose }: { title: string; text: string; onClose: () => void }) {
  return <CoverDetailDialog title={title} onClose={onClose}>
    <div className="cover-prompt inspiration-content">
      <textarea aria-label="复制内容" readOnly rows={Math.min(12, text.split("\n").length + 2)}
        value={text} onFocus={(event) => event.currentTarget.select()} />
    </div>
  </CoverDetailDialog>
}
