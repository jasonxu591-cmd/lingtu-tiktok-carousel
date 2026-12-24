import { useId, useState } from "react"
import { BadgeCheck, ChevronDown, CircleAlert } from "lucide-react"
import { Medal } from "./medal"
import css from "./level.module.css"

const benefitsNote = [
  "预计收益按每篇验收通过的图文计算，实际收益以接单约定为准。",
  "默认单次上限为新锐 4 张、资深 8 张、精英及以上 32 张。个人额度以「我的等级」为准，投稿受商家剩余容量限制。",
].join("\n")

function BenefitsNote() {
  const id = useId()
  return (
    <span className={css.noteTip}>
      <button type="button" className={css.noteTrigger} aria-label="等级权益说明" aria-describedby={id}>
        <CircleAlert size={15} aria-hidden="true" />
      </button>
      <span id={id} role="tooltip" className={css.noteTooltip}>{benefitsNote}</span>
    </span>
  )
}

// Display guide shared with 灵途代做. Individual limits and totals come from the account.
const levels = [
  { id: 1, name: "新锐", productLimit: 4, estimatedYuan: "1.00", milestone: 0 },
  { id: 2, name: "资深", productLimit: 8, estimatedYuan: "1.125", milestone: 30 },
  { id: 3, name: "精英", productLimit: null, estimatedYuan: "1.25", milestone: 150 },
  { id: 4, name: "大师", productLimit: null, estimatedYuan: "1.375", milestone: 400 },
  { id: 5, name: "钻石", productLimit: null, estimatedYuan: "1.50", milestone: 1000 },
] as const

const maxCreatorCovers = 32

export function CreatorLevel({ tier, submissionLimit, productLimit, acceptedCount = 0 }: {
  tier: number, submissionLimit: number, productLimit?: number | null, acceptedCount?: number
}) {
  const [expanded, toggle] = useState(false)
  const id = useId()
  const current = levels.find(t => t.id === tier)
  const next = levels.find(t => t.id === tier + 1)
  if (!current) return null
  const resolvedProductLimit = productLimit !== undefined
    ? productLimit
    : (current.productLimit === null && submissionLimit === maxCreatorCovers ? null : submissionLimit)
  const amount = (limit: number | null) => limit === null ? "不限" : `${limit} 张`
  return <aside className={css.sidebar} aria-label="我的等级">
    <section className={css.profile}>
      <div className={css.intro}>
        <div>
          <h2>我的等级</h2>
          <div className={css.name}>{current.name}创作人<span>Lv.{tier}</span></div>
          <div className={css.verified}><BadgeCheck size={15} aria-hidden />灵途认证创作人</div>
        </div>
        <Medal tier={current.id} size={94} />
      </div>
      <dl className={css.stats}>
        <div><dt>单次投稿</dt><dd>{amount(submissionLimit)}</dd></div>
        <div><dt>每产品保留</dt><dd>{amount(resolvedProductLimit)}</dd></div>
        <div><dt>图文预计收益</dt><dd>¥{current.estimatedYuan}<small> / 篇</small></dd></div>
      </dl>
      <div className={css.progress}>
        <div><span>累计验收</span><span><b>{acceptedCount}</b>{next && " / " + next.milestone} 篇</span></div>
        {next && <>
          <progress aria-label="下一等级晋级进度" value={Math.min(acceptedCount, next.milestone)} max={next.milestone} />
          <p>{acceptedCount < next.milestone
            ? `距自动升至「${next.name}」还差 ${next.milestone - acceptedCount} 篇`
            : `已达「${next.name}」晋级标准，下次验收将自动升级`}</p>
          <p>升至「{next.name}」后，每篇图文预计收益 ¥{next.estimatedYuan}</p>
        </>}
      </div>
    </section>
    <section className={css.benefits}>
      <div className={css.benefitsHead}>
        <h3>等级权益</h3>
        <BenefitsNote />
      </div>
      <div className={css.disclosure}>
        <button type="button" className="flex items-center p-2" aria-expanded={expanded} aria-controls={id}
          onClick={() => toggle(!expanded)}>等级权益<ChevronDown size={16} aria-hidden /></button>
        <BenefitsNote />
      </div>
      <div id={id} className={css.comparison} data-expanded={expanded}>
        <table>
          <thead><tr><th scope="col">等级</th><th scope="col">每产品</th><th scope="col">预计收益</th><th scope="col">晋级条件</th></tr></thead>
          <tbody>{levels.map(t => <tr key={t.id} aria-current={t.id === tier || undefined}>
            <th scope="row"><div><Medal tier={t.id} size={33} />{t.name}</div></th>
            <td>{amount(t.productLimit)}</td><td>¥{t.estimatedYuan}</td><td>{t.milestone ? t.milestone + " 篇" : "审核通过"}</td>
          </tr>)}</tbody>
        </table>
      </div>
    </section>
  </aside>
}
