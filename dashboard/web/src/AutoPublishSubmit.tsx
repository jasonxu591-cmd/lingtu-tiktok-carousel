import { useEffect, useId, useMemo, useRef, useState } from "react"
import useSWR from "swr"
import {
  AlertCircle,
  ChevronDown,
  Clock,
  Images,
  LoaderCircle,
  Music,
  Send,
} from "lucide-react"
import {
  accountName,
  PublicationStatusBadge,
  type AutomaticPublicationRecord,
  type PublishingAccountSetting,
} from "./AutoPublishing"
import { Select } from "./Select"
import {
  publishingInstant,
  publishingTimeZoneOffset,
  recommendedPublishingTime,
  shuffledPublishingMinutes,
  validAutomaticProductTitle,
  validPublishingSchedule,
} from "./auto-publishing-time"
import { seriesUrl } from "./data"
import "./auto-publishing.css"

interface PreviewItem {
  seriesId: string
  title: string
  plan: string
  reviewStatus: "missing" | "tooLong" | "pending" | "failed" | "ready"
  product: string
  caption: string
  productTitle: string
  imageCount: number
  coverPage: number | null
  updatedAt: string
  issue: string | null
}

interface MusicTrack {
  id: string
  title: string
  author: string
  duration: string
  previewUrl: string | null
}

type PublishingMusic = Omit<MusicTrack, "previewUrl">

interface Draft {
  accountId: string
  productId: string
  productTitle: string
  caption: string
  localTime: string
  isAiGenerated: boolean
  music?: { accountId?: string; track: PublishingMusic }
}

type Submission = { publication: AutomaticPublicationRecord } | { error: string }

function draftWithAccount(draft: Partial<Draft> | undefined, accountId: string) {
  const music = draft?.music
  return {
    ...draft,
    accountId,
    music: music?.accountId && music.accountId !== accountId ? undefined : music,
  }
}

function draftMusic(draft: Draft): PublishingMusic | undefined {
  const music = draft.music
  return !music?.accountId || music.accountId === draft.accountId ? music?.track : undefined
}

async function fetchJson<T>(url: string): Promise<T> {
  const response = await fetch(url, { cache: "no-store" })
  if (!response.ok) {
    const body = await response.json().catch(() => null)
    throw new Error(typeof body?.detail === "string" ? body.detail : `请求失败（${response.status}）`)
  }
  return response.json()
}

export function AutoPublishSubmit({
  seriesIds,
  onBack,
  onOpenSettings,
  onOpenRecords,
  onSubmitted,
}: {
  seriesIds: string[]
  onBack: () => void
  onOpenSettings: () => void
  onOpenRecords: () => void
  onSubmitted: () => void
}) {
  const { data: settingsData, error: settingsError, mutate: reloadSettings } = useSWR<{
    settings: PublishingAccountSetting[]
  }>("/api/auto-publishing/accounts", fetchJson, { shouldRetryOnError: false })

  const [preview, setPreview] = useState<PreviewItem[] | null>(null)
  const [previewError, setPreviewError] = useState("")
  const [previewRetry, setPreviewRetry] = useState(0)
  const [busy, setBusy] = useState(false)
  const [result, setResult] = useState<AutomaticPublicationRecord[] | null>(null)

  useEffect(() => {
    if (!seriesIds.length) return
    const controller = new AbortController()
    setPreview(null)
    setPreviewError("")
    async function load(ids: string[], review: boolean): Promise<PreviewItem[]> {
      const response = await fetch("/api/auto-publishing/preview", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ seriesIds: ids, review }),
        signal: controller.signal,
      })
      const body = await response.json().catch(() => null)
      if (!response.ok || !Array.isArray(body?.items)) {
        throw new Error(typeof body?.detail === "string" ? body.detail : "无法读取待发布成品。")
      }
      return body.items
    }
    load(seriesIds, false)
      .then(async (items) => {
        if (controller.signal.aborted) return
        setPreview(items)
        const pending = items.filter((item) => item.reviewStatus === "pending")
        // Keep the form editable while independent batches finish.
        async function reviewNext() {
          while (pending.length && !controller.signal.aborted) {
            const ids = pending.splice(0, 6).map((item) => item.seriesId)
            const drafts = await load(ids, true).catch(() => [])
            if (controller.signal.aborted) return
            setPreview((previous) => previous && previous.map((item) => {
              if (!ids.includes(item.seriesId)) return item
              return drafts.find((draft) => draft.seriesId === item.seriesId)
                ?? { ...item, reviewStatus: "failed" as const }
            }))
          }
        }
        await Promise.all([reviewNext(), reviewNext(), reviewNext()])
      })
      .catch((error: unknown) => {
        if (controller.signal.aborted) return
        setPreviewError(error instanceof Error ? error.message : "无法读取待发布成品。")
      })
    return () => controller.abort()
  }, [seriesIds, previewRetry])

  const boundAccounts = settingsData?.settings ?? []
  const shopAccounts = useMemo(
    () => boundAccounts.filter(({ account }) => account.authSource === "TIKTOK_SHOP_CREATOR"),
    [boundAccounts]
  )

  return (
    <div className="main-inner ap-submit-page">
      {result ? (
        <div className="ap-result-card">
          <div className="ap-result-list" role="status">
            {result.map((item) => (
              <div key={item.id} className="ap-result-item">
                <span>{item.seriesName || item.caption}</span>
                <PublicationStatusBadge status={item.status} />
              </div>
            ))}
          </div>
          <div className="ap-dialog-actions">
            <button type="button" className="outline-btn" onClick={onBack}>
              返回交付内容
            </button>
            <button type="button" className="ap-primary-btn" onClick={onOpenRecords}>
              查看发布记录
            </button>
          </div>
        </div>
      ) : !seriesIds.length ? (
        <div className="ap-empty">
          <h2>尚未选择发布任务</h2>
          <p>请在「交付内容」勾选已交付图文后进入自动发布。</p>
          <button type="button" className="outline-btn" onClick={onBack}>
            前往交付内容
          </button>
        </div>
      ) : settingsError ? (
        <div className="ap-empty">
          <p>{settingsError.message || "暂时无法读取发布帐号"}</p>
          <button type="button" className="outline-btn" onClick={() => void reloadSettings()}>
            重试
          </button>
        </div>
      ) : previewError ? (
        <div className="ap-empty">
          <p>{previewError}</p>
          <button
            type="button"
            className="outline-btn"
            onClick={() => setPreviewRetry((value) => value + 1)}
          >
            重试
          </button>
        </div>
      ) : !settingsData || !preview ? (
        <div className="ap-empty">
          <LoaderCircle className="animate-spin" size={26} aria-hidden="true" />
          <p>正在准备发布任务</p>
        </div>
      ) : (
        <PublishConfirmation
          accounts={shopAccounts}
          boundAccounts={boundAccounts}
          preview={preview}
          busy={busy}
          setBusy={setBusy}
          onOpenSettings={onOpenSettings}
          onSubmitted={(items) => {
            onSubmitted()
            setResult(items)
            window.scrollTo(0, 0)
          }}
        />
      )}
    </div>
  )
}

function PublishConfirmation({
  accounts,
  boundAccounts,
  preview,
  busy,
  setBusy,
  onOpenSettings,
  onSubmitted,
}: {
  accounts: PublishingAccountSetting[]
  boundAccounts: PublishingAccountSetting[]
  preview: PreviewItem[]
  busy: boolean
  setBusy: (value: boolean) => void
  onOpenSettings: () => void
  onSubmitted: (items: AutomaticPublicationRecord[]) => void
}) {
  const [overrides, setOverrides] = useState<Record<string, Partial<Draft>>>({})
  const [submissions, setSubmissions] = useState<Record<string, Submission>>({})
  const [defaultAccountId, setDefaultAccountId] = useState(
    accounts.length === 1 ? accounts[0].id : ""
  )
  const [batchMusicOpen, setBatchMusicOpen] = useState(false)
  const [batchScheduleOpen, setBatchScheduleOpen] = useState(false)
  const [recommendationTime] = useState(() => Date.now())
  const [recommendationMinutes] = useState(shuffledPublishingMinutes)
  const requestKeys = useRef(new Map<string, { payload: string; id: string }>())

  useEffect(() => {
    if (accounts.length === 1 && !defaultAccountId) {
      setDefaultAccountId(accounts[0].id)
    }
  }, [accounts, defaultAccountId])

  const accountOptions = useMemo(
    () =>
      accounts.map((item) => ({
        value: item.id,
        label: accountName(item.account),
      })),
    [accounts]
  )

  const now = Date.now()
  const rows = preview.map((item, index) => {
    const key = item.seriesId
    const chosenId =
      overrides[key]?.accountId ??
      (accounts.length === 1 ? accounts[0].id : defaultAccountId)
    const selectedAccount = accounts.find(({ id }) => id === chosenId)
    const recommendation =
      selectedAccount && !item.issue
        ? recommendedPublishingTime(
            recommendationTime,
            selectedAccount.timeZone,
            recommendationMinutes[index % recommendationMinutes.length]
          )
        : ""
    const draft: Draft = {
      accountId: "",
      productId: "",
      productTitle: item.productTitle,
      caption: item.caption,
      localTime: recommendation,
      isAiGenerated: true,
      ...overrides[key],
    }
    draft.accountId = selectedAccount?.id ?? ""

    const scheduledAt = selectedAccount
      ? publishingInstant(draft.localTime, selectedAccount.timeZone)
      : null
    const scheduleIssue =
      selectedAccount && !validPublishingSchedule(Date.parse(scheduledAt ?? ""), now)
        ? "请选择帐号时区内有效且唯一的未来时间，最远可选 30 天。"
        : null
    const issue =
      item.issue ??
      (!draft.accountId
        ? "请选择发布帐号。"
        : !draft.productId.trim()
          ? "请输入商品 PID。"
          : !validAutomaticProductTitle(draft.productTitle.trim())
            ? "购物车标题须为 1–30 个文字、数字或空格。"
            : !draft.caption.trim() || draft.caption.trim().length > 4000
              ? "请输入 1–4000 个字符的发布文案。"
              : scheduleIssue)
    const submission = submissions[key]
    return {
      item,
      key,
      number: index + 1,
      publication:
        submission && "publication" in submission ? submission.publication : undefined,
      submitError: submission && "error" in submission ? submission.error : undefined,
      draft,
      scheduledAt,
      issue,
      selectedAccount,
      scheduleIssue,
    }
  })

  const included = rows.filter(({ item, publication }) => !item.issue && !publication)
  const ready = included.filter(({ issue }) => !issue)
  const submitted = rows.flatMap(({ publication }) => (publication ? [publication] : []))
  const failedCount = included.filter(({ submitError }) => submitError).length
  const issueCount = included.filter(({ issue }) => issue !== null).length
  const selectedAccountIds = [
    ...new Set(included.map(({ draft }) => draft.accountId).filter(Boolean)),
  ]
  const musicAccountId = selectedAccountIds[0] ?? accounts[0]?.id

  async function submit() {
    if (busy || !ready.length) return
    setBusy(true)
    const successes: AutomaticPublicationRecord[] = []
    try {
      for (const { key, draft, scheduledAt, number } of ready) {
        const input = {
          accountId: draft.accountId,
          tasks: [
            {
              seriesId: key,
              caption: draft.caption.trim(),
              productId: draft.productId.trim(),
              productTitle: draft.productTitle.trim(),
              isAiGenerated: draft.isAiGenerated,
              music: draftMusic(draft),
              scheduledAt,
            },
          ],
        }
        const payload = JSON.stringify(input)
        const current = requestKeys.current.get(key)
        const requestId =
          current?.payload === payload ? current.id : crypto.randomUUID()
        requestKeys.current.set(key, { payload, id: requestId })

        let outcome: Submission
        try {
          const response = await fetch("/api/auto-publishing/submit", {
            method: "POST",
            headers: { "Content-Type": "application/json" },
            body: JSON.stringify({ ...input, requestId }),
          })
          const body = await response.json().catch(() => null)
          if (!response.ok) {
            throw new Error(
              typeof body?.detail === "string" ? body.detail : "提交失败，请稍后重试。"
            )
          }
          const publication = body?.items?.[0] as AutomaticPublicationRecord | undefined
          if (!publication) throw new Error("未收到发布任务，请重试。")
          successes.push(publication)
          outcome = { publication }
        } catch (error) {
          const msg = error instanceof Error ? error.message : "提交失败，请重试。"
          outcome = { error: msg.replace(/第 1 条/g, `第 ${number} 条`) }
        }
        setSubmissions((previous) => ({ ...previous, [key]: outcome }))
      }
      if (successes.length === included.length) {
        onSubmitted([...submitted, ...successes])
      }
    } finally {
      setBusy(false)
    }
  }

  return (
    <div>
      {!accounts.length && (
        <div className="ap-notice-banner">
          <span>
            {boundAccounts.length > 0
              ? "已绑定非带货帐号；带货图文需要 TikTok Shop 授权帐号。"
              : "尚未添加 TikTok Shop 发布帐号，请先在「自动发布」中添加帐号。"}
          </span>
          <button type="button" className="outline-btn" onClick={onOpenSettings}>
            前往自动发布设置
          </button>
        </div>
      )}

      {included.length > 1 && musicAccountId && (
        <div className="ap-batch-bar">
          <button
            type="button"
            className="outline-btn"
            disabled={busy}
            onClick={() => setBatchMusicOpen(true)}
          >
            <Music size={14} aria-hidden="true" />
            批量设置音乐
          </button>
          <button
            type="button"
            className="outline-btn"
            disabled={busy}
            onClick={() => setBatchScheduleOpen(true)}
          >
            <Clock size={14} aria-hidden="true" />
            批量设置时间
          </button>
        </div>
      )}

      <div className="ap-rows">
        {rows.map(
          ({
            item,
            key,
            number,
            publication,
            submitError,
            draft,
            issue,
            selectedAccount,
            scheduleIssue,
          }) => {
            const hasIssue = Boolean(
              item.issue || submitError || (issue && issue !== scheduleIssue)
            )
            const coverSrc =
              item.coverPage !== null
                ? `${seriesUrl(item.seriesId)}/pages/${item.coverPage}/image?${new URLSearchParams({
                    thumb: "1",
                    v: item.updatedAt,
                  }).toString()}`
                : null

            return (
              <article
                key={key}
                className={`ap-row-card${hasIssue ? " is-issue" : ""}`}
                aria-label={`${item.title} · 第 ${number} 条`}
              >
                {item.issue || publication ? (
                  <div className="ap-row-split">
                    <div className="ap-cover-box">
                      {coverSrc ? <img src={coverSrc} alt="" /> : <Images size={22} />}
                      {item.imageCount > 0 && (
                        <span className="ap-cover-count">{item.imageCount} 张</span>
                      )}
                    </div>
                    <div>
                      <div className="ap-row-head">
                        <strong>
                          {item.title} · 第 {number} 条
                        </strong>
                        {publication && (
                          <PublicationStatusBadge status={publication.status} />
                        )}
                      </div>
                      {publication && <p className="ap-subtext">{publication.caption}</p>}
                      {item.issue && (
                        <div className="ap-alert" role="alert">
                          {item.issue}
                        </div>
                      )}
                    </div>
                  </div>
                ) : (
                  <DraftRow
                    item={item}
                    number={number}
                    coverSrc={coverSrc}
                    draft={draft}
                    accountOptions={accountOptions}
                    hasAccounts={accounts.length > 0}
                    timeZone={selectedAccount?.timeZone ?? ""}
                    scheduleHint={scheduleIssue ?? ""}
                    disabled={busy}
                    onAccount={(value) =>
                      setOverrides((prev) => ({
                        ...prev,
                        [key]: draftWithAccount(prev[key], value),
                      }))
                    }
                    onChange={(patch) =>
                      setOverrides((prev) => ({
                        ...prev,
                        [key]: { ...prev[key], ...patch },
                      }))
                    }
                  />
                )}
                {!item.issue && !publication && issue && issue !== scheduleIssue && (
                  <p className="ap-row-issue">
                    <AlertCircle size={15} aria-hidden="true" />
                    {issue}
                  </p>
                )}
                {submitError && (
                  <div className="ap-alert" role="alert">
                    {/第 \d+ 条/.test(submitError)
                      ? submitError
                      : `第 ${number} 条提交失败，${submitError}`}
                  </div>
                )}
              </article>
            )
          }
        )}
      </div>

      <div className="ap-submit-bar-wrap">
        <div className="ap-submit-bar">
          <div className="ap-submit-summary" role="status">
            <span>
              共 <strong>{rows.length}</strong> 条任务
            </span>
            {submitted.length > 0 && <span>· 已提交 {submitted.length} 条</span>}
            {failedCount > 0 && (
              <span className="ap-badge ap-badge-red">{failedCount} 条提交失败</span>
            )}
            {issueCount > 0 && (
              <span className="ap-badge ap-badge-amber">
                {issueCount === included.length
                  ? "请先完善必填项"
                  : `还有 ${issueCount} 条未完善`}
              </span>
            )}
          </div>
          <button
            type="button"
            className="ap-primary-btn"
            disabled={busy || !ready.length}
            onClick={() => void submit()}
          >
            {busy ? (
              <LoaderCircle className="animate-spin" size={15} aria-hidden="true" />
            ) : (
              <Send size={15} aria-hidden="true" />
            )}
            {busy ? "正在提交…" : failedCount ? "重试未提交任务" : "提交发布"}
          </button>
        </div>
      </div>

      {batchMusicOpen && musicAccountId && (
        <MusicSearchDialog
          accountId={musicAccountId}
          batchCount={included.length}
          onSelect={(track) => {
            if (!track) return
            setOverrides((prev) => ({
              ...prev,
              ...Object.fromEntries(
                included.map(({ key }) => [key, { ...prev[key], music: { track } }])
              ),
            }))
            setBatchMusicOpen(false)
          }}
          onClose={() => setBatchMusicOpen(false)}
        />
      )}

      {batchScheduleOpen && (
        <BatchScheduleDialog
          tasks={included.map(({ key, draft }) => ({
            key,
            accountId: draft.accountId,
            localTime: draft.localTime,
          }))}
          accounts={accounts}
          onApply={(schedule) => {
            setOverrides((prev) => ({
              ...prev,
              ...Object.fromEntries(
                schedule.map(({ key, accountId, localTime }) => [
                  key,
                  { ...draftWithAccount(prev[key], accountId), localTime },
                ])
              ),
            }))
            setBatchScheduleOpen(false)
          }}
          onClose={() => setBatchScheduleOpen(false)}
        />
      )}
    </div>
  )
}

function DraftRow({
  item,
  number,
  coverSrc,
  draft,
  accountOptions,
  hasAccounts,
  timeZone,
  scheduleHint,
  disabled,
  onAccount,
  onChange,
}: {
  item: PreviewItem
  number: number
  coverSrc: string | null
  draft: Draft
  accountOptions: { value: string; label: string }[]
  hasAccounts: boolean
  timeZone: string
  scheduleHint: string
  disabled: boolean
  onAccount: (accountId: string) => void
  onChange: (patch: Partial<Draft>) => void
}) {
  const id = useId()
  const [musicOpen, setMusicOpen] = useState(false)
  const music = draftMusic(draft)
  const musicLabel = music ? music.title || "未命名音乐" : "选择音乐（可选）"
  const offset = timeZone
    ? publishingTimeZoneOffset(timeZone, publishingInstant(draft.localTime, timeZone))
    : ""

  return (
    <div className="ap-row-split">
      <div className="ap-cover-box">
        {coverSrc ? <img src={coverSrc} alt="作品封面" /> : <Images size={22} />}
        {item.imageCount > 0 && (
          <span className="ap-cover-count">{item.imageCount} 张</span>
        )}
      </div>

      <div className="ap-form" style={{ marginBlockStart: 0 }}>
        <div className="ap-row-head" style={{ marginBlockEnd: 0 }}>
          <strong>
            {item.title} · 第 {number} 条
          </strong>
          {item.product && <span className="ap-subtext">{item.product}</span>}
        </div>

        <div className="ap-grid-2">
          <div className="ap-field">
            <label>发布帐号</label>
            <Select
              label={hasAccounts ? "选择 TikTok Shop 帐号" : "未绑定 TikTok Shop 帐号"}
              value={draft.accountId}
              options={accountOptions}
              disabled={disabled || !hasAccounts}
              onChange={onAccount}
            />
          </div>

          <div className="ap-field">
            <label htmlFor={`${id}-pid`}>商品 PID</label>
            <input
              id={`${id}-pid`}
              maxLength={128}
              value={draft.productId}
              placeholder="输入商品 PID"
              disabled={disabled}
              onChange={(event) => onChange({ productId: event.target.value })}
            />
          </div>

          <div className="ap-field">
            <label htmlFor={`${id}-title`}>购物车标题</label>
            <input
              id={`${id}-title`}
              maxLength={30}
              value={draft.productTitle}
              placeholder="输入商品短标题，最多 30 个字符"
              disabled={disabled}
              onChange={(event) => onChange({ productTitle: event.target.value })}
            />
          </div>

          <div className="ap-field">
            <label htmlFor={`${id}-music`}>背景音乐</label>
            <button
              id={`${id}-music`}
              type="button"
              className="ap-music-trigger"
              data-placeholder={music ? "false" : "true"}
              disabled={disabled || !draft.accountId}
              onClick={() => setMusicOpen(true)}
            >
              <span>{musicLabel}</span>
              <ChevronDown size={15} aria-hidden="true" />
            </button>
          </div>
        </div>

        <div className="ap-field">
          <label htmlFor={`${id}-time`}>
            发布时间{timeZone ? `（${timeZone}${offset ? ` · ${offset}` : ""}）` : ""}
          </label>
          <input
            id={`${id}-time`}
            type="datetime-local"
            value={draft.localTime}
            disabled={disabled || !timeZone}
            onChange={(event) => onChange({ localTime: event.target.value })}
          />
          {scheduleHint && <span className="ap-error">{scheduleHint}</span>}
        </div>

        <div className="ap-field">
          <label htmlFor={`${id}-caption`}>发布文案</label>
          <span className="ap-subtext" role="status">
            {{
              pending: "AI 正在整理发布计划，已手填的字段会保留。",
              ready: "已读取草稿，请核对文案和购物车标题。",
              missing: "未读到发布计划，请手动填写。",
              tooLong: "发布计划超过 24000 字，请对照原文手动填写。",
              failed: "AI 未能完整整理，请对照原文补充空缺字段。",
            }[item.reviewStatus]}
          </span>
          {item.plan && (
            <details className="ap-subtext">
              <summary>查看发布计划原文</summary>
              <div style={{ whiteSpace: "pre-wrap", overflowWrap: "anywhere" }}>{item.plan}</div>
            </details>
          )}
          <textarea
            id={`${id}-caption`}
            rows={3}
            maxLength={4000}
            value={draft.caption}
            disabled={disabled}
            placeholder="输入发布文案与话题标签"
            onChange={(event) => onChange({ caption: event.target.value })}
          />
        </div>

        <label className="ap-checkbox-row">
          <input
            type="checkbox"
            checked={draft.isAiGenerated}
            disabled={disabled}
            onChange={(event) => onChange({ isAiGenerated: event.target.checked })}
          />
          标记为 AI 生成内容
        </label>
      </div>

      {musicOpen && draft.accountId && (
        <MusicSearchDialog
          accountId={draft.accountId}
          selected={music}
          onSelect={(track) => {
            onChange({
              music: track ? { accountId: draft.accountId, track } : undefined,
            })
            setMusicOpen(false)
          }}
          onClose={() => setMusicOpen(false)}
        />
      )}
    </div>
  )
}

function MusicSearchDialog({
  accountId,
  batchCount,
  selected,
  onSelect,
  onClose,
}: {
  accountId: string
  batchCount?: number
  selected?: PublishingMusic
  onSelect: (music: PublishingMusic | undefined) => void
  onClose: () => void
}) {
  const ref = useRef<HTMLDialogElement>(null)
  const [keyword, setKeyword] = useState("")
  const [results, setResults] = useState<{
    keyword: string
    items: MusicTrack[]
    nextPageToken: string | null
    searchId: string | null
  } | null>(null)
  const [playing, setPlaying] = useState<string | null>(null)
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState("")

  useEffect(() => {
    const dialog = ref.current
    if (!dialog) return
    dialog.showModal()
    return () => dialog.close()
  }, [])

  async function search(term: string, next?: { pageToken: string; searchId: string }) {
    if (!term || busy) return
    setBusy(true)
    setError("")
    if (!next) {
      setPlaying(null)
      setResults(null)
    }
    try {
      const params = new URLSearchParams({ accountId, keyword: term })
      if (next) {
        params.set("pageToken", next.pageToken)
        params.set("searchId", next.searchId)
      }
      const response = await fetch(`/api/auto-publishing/music?${params.toString()}`, {
        cache: "no-store",
      })
      const body = await response.json().catch(() => null)
      if (!response.ok) {
        throw new Error(typeof body?.detail === "string" ? body.detail : "暂时无法搜索音乐。")
      }
      setResults((previous) => {
        const incoming: MusicTrack[] = Array.isArray(body?.items) ? body.items : []
        const merged =
          next && previous
            ? [
                ...new Map(
                  [...previous.items, ...incoming].map((track) => [track.id, track])
                ).values(),
              ]
            : incoming
        return {
          keyword: term,
          items: merged,
          nextPageToken: body?.nextPageToken ?? null,
          searchId: body?.searchId ?? null,
        }
      })
    } catch (err) {
      setError(err instanceof Error ? err.message : "暂时无法搜索音乐。")
    } finally {
      setBusy(false)
    }
  }

  return (
    <dialog
      ref={ref}
      className="ap-dialog ap-music-dialog"
      aria-labelledby="ap-music-title"
      onCancel={(event) => {
        event.preventDefault()
        onClose()
      }}
    >
      <h2 id="ap-music-title">{batchCount ? "批量设置音乐" : "选择音乐"}</h2>
      <form
        className="ap-music-search-row"
        onSubmit={(event) => {
          event.preventDefault()
          void search(keyword.trim())
        }}
      >
        <input
          aria-label="搜索音乐"
          placeholder="输入曲名或歌手"
          maxLength={100}
          value={keyword}
          onChange={(event) => setKeyword(event.target.value)}
        />
        <button
          type="submit"
          className="ap-primary-btn"
          disabled={busy || !keyword.trim()}
        >
          {busy && !results ? "搜索中…" : "搜索"}
        </button>
      </form>

      {error && (
        <div className="ap-alert" role="alert">
          {error}
        </div>
      )}

      {results && !results.items.length && (
        <p className="ap-subtext" style={{ marginBlockStart: 12 }} role="status">
          没有找到匹配的音乐
        </p>
      )}

      {results && results.items.length > 0 && (
        <div className="ap-music-list">
          {results.items.map(({ previewUrl, ...track }) => (
            <div key={track.id} className="ap-music-track">
              <div>
                <strong>{track.title || "未命名音乐"}</strong>
                {track.author && <div className="ap-subtext">{track.author}</div>}
              </div>
              {previewUrl && (
                <button
                  type="button"
                  className="outline-btn"
                  onClick={() => setPlaying(playing === track.id ? null : track.id)}
                >
                  {playing === track.id ? "停止" : "试听"}
                </button>
              )}
              <button
                type="button"
                className="outline-btn"
                disabled={selected?.id === track.id}
                onClick={() => onSelect(track)}
              >
                {selected?.id === track.id ? "已选" : batchCount ? "应用到本批" : "选择"}
              </button>
              {playing === track.id && previewUrl && (
                <audio controls autoPlay src={previewUrl} />
              )}
            </div>
          ))}
          {results.nextPageToken && results.searchId && (
            <button
              type="button"
              className="outline-btn"
              disabled={busy}
              onClick={() =>
                void search(results.keyword, {
                  pageToken: results.nextPageToken!,
                  searchId: results.searchId!,
                })
              }
            >
              {busy ? "加载中…" : "加载更多"}
            </button>
          )}
        </div>
      )}

      <div className="ap-dialog-actions">
        {selected && (
          <button
            type="button"
            className="outline-btn"
            onClick={() => onSelect(undefined)}
          >
            移除音乐
          </button>
        )}
        <button type="button" className="outline-btn" onClick={onClose}>
          关闭
        </button>
      </div>
    </dialog>
  )
}

function BatchScheduleDialog({
  tasks,
  accounts,
  onApply,
  onClose,
}: {
  tasks: { key: string; accountId: string; localTime: string }[]
  accounts: PublishingAccountSetting[]
  onApply: (schedule: { key: string; accountId: string; localTime: string }[]) => void
  onClose: () => void
}) {
  const ref = useRef<HTMLDialogElement>(null)
  const handle = (username: string) => username.replace(/^@/, "").toLowerCase()
  const [text, setText] = useState(() => {
    if (tasks.every((task) => !task.accountId && !task.localTime)) return ""
    return tasks
      .map(({ accountId, localTime }) => {
        const account = accounts.find(({ id }) => id === accountId)
        const time = localTime.replaceAll("-", "/").replace("T", " ")
        if (!account) return `｜${time}`
        const h = handle(account.account.username)
        const unique =
          h && accounts.filter((a) => handle(a.account.username) === h).length === 1
        return `${unique ? `@${h}` : account.account.creatorId}｜${time}`
      })
      .join("\n")
  })
  const [error, setError] = useState("")

  useEffect(() => {
    const dialog = ref.current
    if (!dialog) return
    dialog.showModal()
    return () => dialog.close()
  }, [])

  function apply() {
    const lines = text
      .split(/\r?\n/)
      .map((line) => line.trim())
      .filter(Boolean)
    if (lines.length !== tasks.length) {
      setError(`请输入 ${tasks.length} 行，每行对应一条任务。`)
      return
    }
    const schedule: { key: string; accountId: string; localTime: string }[] = []
    const now = Date.now()
    for (const [index, line] of lines.entries()) {
      const [label, time, extra] = line.split(/[｜|]/).map((part) => part.trim())
      if (!label || !time || extra !== undefined) {
        setError(`第 ${index + 1} 行请按「帐号｜YYYY/MM/DD HH:mm」填写。`)
        return
      }
      const byId = accounts.find((a) => a.account.creatorId === label)
      const matching = byId
        ? [byId]
        : accounts.filter(
            (a) => a.account.username && handle(a.account.username) === handle(label)
          )
      const account = matching[0]
      if (!account || matching.length !== 1) {
        setError(
          account
            ? `第 ${index + 1} 行帐号名称重复，请填写帐号 ID。`
            : `第 ${index + 1} 行请填写已绑定的 TikTok Shop 帐号。`
        )
        return
      }
      const localTime = time.replaceAll("/", "-").replace(/\s+/, "T")
      const instant = publishingInstant(localTime, account.timeZone)
      if (!instant || !validPublishingSchedule(Date.parse(instant), now)) {
        setError(
          `第 ${index + 1} 行请输入该帐号时区内有效且唯一的未来时间，最远可选 30 天。`
        )
        return
      }
      schedule.push({ key: tasks[index].key, accountId: account.id, localTime })
    }
    onApply(schedule)
  }

  return (
    <dialog
      ref={ref}
      className="ap-dialog"
      aria-labelledby="ap-batch-schedule-title"
      onCancel={(event) => {
        event.preventDefault()
        onClose()
      }}
    >
      <h2 id="ap-batch-schedule-title">批量设置时间</h2>
      <p className="ap-dialog-subtitle">
        每行一条（共 {tasks.length} 条），格式：@帐号｜YYYY/MM/DD HH:mm
      </p>
      <div className="ap-form">
        <div className="ap-field">
          <textarea
            aria-label="批量排期"
            rows={Math.min(12, Math.max(4, tasks.length))}
            spellCheck={false}
            value={text}
            onChange={(event) => {
              setText(event.target.value)
              setError("")
            }}
          />
        </div>
        {error && (
          <div className="ap-alert" role="alert">
            {error}
          </div>
        )}
        <div className="ap-dialog-actions">
          <button type="button" className="outline-btn" onClick={onClose}>
            取消
          </button>
          <button type="button" className="ap-primary-btn" onClick={apply}>
            应用到本批
          </button>
        </div>
      </div>
    </dialog>
  )
}
