import { useEffect, useMemo, useRef, useState } from "react"
import useSWR from "swr"
import { Box, ExternalLink, LoaderCircle, Plus, RefreshCw, Search } from "lucide-react"
import { Pagination } from "./Pagination"
import { Select } from "./Select"
import { displayPublishingTime, publishingTimeZoneOptions } from "./auto-publishing-time"
import "./auto-publishing.css"

export type PublishingAuthSource = "TIKTOK_SHOP_CREATOR" | "TIKTOK_BUSINESS_ACCOUNT_API"

export interface PublishingAccountInfo {
  creatorId: string
  username: string
  authSource: PublishingAuthSource
}

export interface PublishingAccountSetting {
  id: string
  account: PublishingAccountInfo
  timeZone: string
}

export type PublishingPermission =
  | "shopPhoto"
  | "shopVideo"
  | "live"
  | "selfSale"
  | "photo"
  | "video"
  | "readComments"
  | "manageComments"

export interface RemotePublishingAccount extends PublishingAccountInfo {
  permissions: PublishingPermission[]
}

export type PublicationStatus =
  | "queued"
  | "uploading"
  | "submitting"
  | "scheduled"
  | "processing"
  | "published"
  | "failed"
  | "cancelled"
  | "unknown"

export interface AutomaticPublicationRecord {
  id: string
  seriesId: string
  seriesName: string
  username: string
  caption: string
  productTitle: string
  status: PublicationStatus
  timeZone: string
  scheduledAt: string | null
  publishedAt: string | null
  createdAt: string
  workUrl: string | null
  issue: string | null
}

const PERMISSION_LABELS: Record<PublishingPermission, string> = {
  shopPhoto: "带货图文",
  shopVideo: "带货视频",
  live: "直播",
  selfSale: "自卖带货",
  photo: "非带货图文",
  video: "非带货视频",
  readComments: "查看评论",
  manageComments: "管理评论",
}

const STATUS_LABELS: Record<PublicationStatus, string> = {
  queued: "等待提交",
  uploading: "准备素材",
  submitting: "提交中",
  scheduled: "已排期",
  processing: "发布中",
  published: "已发布",
  failed: "发布失败",
  cancelled: "已取消",
  unknown: "待核对",
}

export function accountValue(account: PublishingAccountInfo) {
  return `${account.authSource}:${account.creatorId}`
}

export function accountName(account: PublishingAccountInfo) {
  return account.username ? `@${account.username.replace(/^@/, "")}` : account.creatorId
}

export function accountPlatform(account: PublishingAccountInfo) {
  return account.authSource === "TIKTOK_SHOP_CREATOR" ? "TikTok Shop" : "TikTok Business"
}

export function accountLabel(account: PublishingAccountInfo) {
  return `${accountName(account)} · ${accountPlatform(account)}`
}

export function PublicationStatusBadge({ status }: { status: PublicationStatus }) {
  const tone =
    status === "published"
      ? "green"
      : status === "failed"
        ? "red"
        : status === "unknown"
          ? "amber"
          : status === "cancelled"
            ? "neutral"
            : "blue"
  return <span className={`ap-badge ap-badge-${tone}`}>{STATUS_LABELS[status]}</span>
}

async function fetchJson<T>(url: string): Promise<T> {
  const response = await fetch(url, { cache: "no-store" })
  if (!response.ok) {
    const problem = await response.json().catch(() => null)
    throw new Error(typeof problem?.detail === "string" ? problem.detail : `请求失败（${response.status}）`)
  }
  return response.json()
}

export function AutoPublishing({
  initialTab = "accounts",
  onOpenAuthorizations,
  onOpenLibrary,
  onNotify,
}: {
  initialTab?: "accounts" | "records"
  onOpenAuthorizations: () => void
  onOpenLibrary: () => void
  onNotify: (message: string, tone?: "success" | "warning") => void
}) {
  const [tab, setTab] = useState<"accounts" | "records">(initialTab)
  const [editing, setEditing] = useState<"add" | PublishingAccountSetting | null>(null)
  const [removing, setRemoving] = useState<PublishingAccountSetting | null>(null)
  const timeZoneOptions = useMemo(() => publishingTimeZoneOptions(), [])

  useEffect(() => {
    setTab(initialTab)
  }, [initialTab])

  const {
    data: settingsData,
    error: settingsError,
    mutate: mutateSettings,
  } = useSWR<{ settings: PublishingAccountSetting[] }>("/api/auto-publishing/accounts", fetchJson, {
    shouldRetryOnError: false,
  })

  const { data: photoData, mutate: mutatePhoto } = useSWR<{ settingIds: string[] }>(
    settingsData?.settings.length ? "/api/auto-publishing/accounts/photo-permissions" : null,
    fetchJson,
    { shouldRetryOnError: false }
  )

  const photoSettingIds = useMemo(() => new Set(photoData?.settingIds ?? []), [photoData])

  const reloadAccounts = () => {
    void mutateSettings()
    void mutatePhoto()
  }

  return (
    <div className="main-inner ap-page">
      <header className="ap-header">
        <h1 className="sr-only">自动发布</h1>
        <nav className="tabs ap-tabs" aria-label="自动发布导航">
          <button
            type="button"
            className={tab === "accounts" ? "active" : ""}
            aria-current={tab === "accounts" ? "page" : undefined}
            onClick={() => setTab("accounts")}
          >
            发布帐号
          </button>
          <button
            type="button"
            className={tab === "records" ? "active" : ""}
            aria-current={tab === "records" ? "page" : undefined}
            onClick={() => setTab("records")}
          >
            发布记录
          </button>
        </nav>
        <div className="ap-header-actions">
          {tab === "accounts" && (
            <button type="button" className="soft-accent-btn" onClick={() => setEditing("add")}>
              <Plus size={15} aria-hidden="true" />
              添加帐号
            </button>
          )}
        </div>
      </header>

      {tab === "accounts" ? (
        settingsError ? (
          <div className="ap-empty">
            <p>{settingsError.message || "暂时无法读取自动发布设置"}</p>
            <button type="button" className="outline-btn" onClick={reloadAccounts}>
              重试
            </button>
          </div>
        ) : !settingsData ? (
          <div className="ap-empty">
            <LoaderCircle className="animate-spin" size={26} aria-hidden="true" />
            <p>正在读取发布帐号</p>
          </div>
        ) : settingsData.settings.length === 0 ? (
          <div className="ap-empty">
            <span className="ap-empty-icon" aria-hidden="true">
              <Box size={26} />
            </span>
            <h2>暂无发布帐号</h2>
            <p>自动复用本机灵途 CLI 的灵途 AI 授权，点击右上角「添加帐号」即可选择达人帐号并配置时区。</p>
          </div>
        ) : (
          <div className="ap-table-wrap">
            <table className="ap-table" aria-label="发布帐号">
              <thead>
                <tr>
                  <th scope="col">发布帐号</th>
                  <th scope="col">时区</th>
                  <th scope="col" className="ap-col-actions">
                    操作
                  </th>
                </tr>
              </thead>
              <tbody>
                {settingsData.settings.map((setting) => (
                  <tr key={setting.id}>
                    <td>
                      <div className="ap-account-name">
                        <strong>{accountName(setting.account)}</strong>
                        {photoSettingIds.has(setting.id) && (
                          <span className="ap-badge ap-badge-blue">图文</span>
                        )}
                      </div>
                      <div className="ap-subtext">{accountPlatform(setting.account)}</div>
                    </td>
                    <td>
                      {timeZoneOptions.find((zone) => zone.value === setting.timeZone)?.label ??
                        setting.timeZone}
                    </td>
                    <td className="ap-col-actions">
                      <div className="ap-row-actions">
                        <button
                          type="button"
                          className="ap-ghost-btn"
                          aria-label={`编辑 ${accountName(setting.account)}`}
                          onClick={() => setEditing(setting)}
                        >
                          编辑
                        </button>
                        <button
                          type="button"
                          className="ap-ghost-btn ap-danger-text"
                          aria-label={`移除 ${accountName(setting.account)}`}
                          onClick={() => setRemoving(setting)}
                        >
                          移除
                        </button>
                      </div>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )
      ) : (
        <AutoPublishingRecords onOpenLibrary={onOpenLibrary} onNotify={onNotify} />
      )}

      {editing && (
        <AccountFormDialog
          key={editing === "add" ? "add" : editing.id}
          editing={editing === "add" ? null : editing}
          existingSettings={settingsData?.settings ?? []}
          timeZoneOptions={timeZoneOptions}
          onOpenAuthorizations={onOpenAuthorizations}
          onClose={() => setEditing(null)}
          onSaved={(message) => {
            setEditing(null)
            reloadAccounts()
            onNotify(message)
          }}
        />
      )}

      {removing && (
        <RemoveAccountDialog
          setting={removing}
          onClose={() => setRemoving(null)}
          onRemoved={() => {
            setRemoving(null)
            reloadAccounts()
            onNotify("已移除发布帐号")
          }}
        />
      )}
    </div>
  )
}

function AccountFormDialog({
  editing,
  existingSettings,
  timeZoneOptions,
  onOpenAuthorizations,
  onClose,
  onSaved,
}: {
  editing: PublishingAccountSetting | null
  existingSettings: PublishingAccountSetting[]
  timeZoneOptions: { value: string; label: string }[]
  onOpenAuthorizations: () => void
  onClose: () => void
  onSaved: (message: string) => void
}) {
  const ref = useRef<HTMLDialogElement>(null)
  const [accounts, setAccounts] = useState<RemotePublishingAccount[] | null>(null)
  const [lookupError, setLookupError] = useState("")
  const [retry, setRetry] = useState(0)
  const [selectedAccount, setSelectedAccount] = useState(
    editing ? accountValue(editing.account) : ""
  )
  const [accountSearch, setAccountSearch] = useState("")
  const [timeZone, setTimeZone] = useState(editing?.timeZone ?? "America/Los_Angeles")
  const [busy, setBusy] = useState(false)
  const [saveError, setSaveError] = useState("")

  useEffect(() => {
    const dialog = ref.current
    if (!dialog) return
    dialog.showModal()
    return () => dialog.close()
  }, [])

  useEffect(() => {
    const controller = new AbortController()
    setAccounts(null)
    setLookupError("")
    fetch("/api/auto-publishing/remote-accounts", {
      cache: "no-store",
      signal: controller.signal,
    })
      .then(async (response) => {
        const body = await response.json().catch(() => null)
        if (!response.ok) {
          throw new Error(
            typeof body?.detail === "string" ? body.detail : "无法读取灵途 AI 授权帐号，请稍后重试。"
          )
        }
        if (!controller.signal.aborted) {
          setAccounts(Array.isArray(body?.accounts) ? body.accounts : [])
        }
      })
      .catch((error: unknown) => {
        if (controller.signal.aborted) return
        setLookupError(error instanceof Error ? error.message : "无法读取灵途 AI 授权帐号，请稍后重试。")
      })
    return () => controller.abort()
  }, [retry])

  const loading = accounts === null && !lookupError
  const boundKeys = useMemo(
    () =>
      new Set(
        existingSettings
          .filter((item) => item.id !== editing?.id)
          .map((item) => accountValue(item.account))
      ),
    [existingSettings, editing]
  )
  const availableAccounts = useMemo(
    () => (accounts ?? []).filter((item) => !boundKeys.has(accountValue(item))),
    [accounts, boundKeys]
  )
  const query = accountSearch.trim().replace(/^@/, "").toLowerCase()
  const filteredAccounts = useMemo(
    () =>
      availableAccounts.filter(
        ({ username, creatorId }) =>
          !query ||
          username.toLowerCase().includes(query) ||
          creatorId.toLowerCase().includes(query)
      ),
    [availableAccounts, query]
  )
  const chosen = availableAccounts.find((item) => accountValue(item) === selectedAccount)

  const selectOptions = filteredAccounts.map((item) => {
    const hasPhoto =
      item.permissions.includes("shopPhoto") || item.permissions.includes("photo")
    return {
      value: accountValue(item),
      label: hasPhoto ? `${accountLabel(item)}（图文）` : accountLabel(item),
    }
  })

  async function submit() {
    if (!chosen || !timeZone || busy) return
    setBusy(true)
    setSaveError("")
    try {
      const url = editing
        ? `/api/auto-publishing/accounts/${encodeURIComponent(editing.id)}`
        : "/api/auto-publishing/accounts"
      const response = await fetch(url, {
        method: editing ? "PATCH" : "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          creatorId: chosen.creatorId,
          authSource: chosen.authSource,
          timeZone,
        }),
      })
      const body = await response.json().catch(() => null)
      if (!response.ok) {
        setSaveError(
          typeof body?.detail === "string" ? body.detail : "保存失败，请重试。"
        )
        return
      }
      onSaved(editing ? "已保存发布帐号" : "已添加发布帐号")
    } catch {
      setSaveError("保存失败，请重试。")
    } finally {
      setBusy(false)
    }
  }

  return (
    <dialog
      ref={ref}
      className="ap-dialog"
      aria-labelledby="ap-account-dialog-title"
      onCancel={(event) => {
        event.preventDefault()
        if (!busy) onClose()
      }}
    >
      <h2 id="ap-account-dialog-title">{editing ? "编辑发布帐号" : "添加帐号"}</h2>
      <p className="ap-dialog-subtitle">
        直接复用本机灵途 CLI 的灵途 AI 授权，无需重复填写 API Key。
      </p>

      {lookupError && (
        <div className="ap-alert" role="alert">
          <span>{lookupError}</span>
          <div className="ap-alert-actions">
            <button
              type="button"
              className="ap-ghost-btn"
              onClick={() => setRetry((value) => value + 1)}
            >
              重试
            </button>
            <button
              type="button"
              className="ap-ghost-btn"
              onClick={() => {
                onClose()
                onOpenAuthorizations()
              }}
            >
              查看授权信息
            </button>
          </div>
        </div>
      )}

      <form
        className="ap-form"
        onSubmit={(event) => {
          event.preventDefault()
          void submit()
        }}
      >
        <div className="ap-field">
          <label htmlFor="ap-account-search">筛选帐号</label>
          <div className="ap-search-input">
            <Search size={15} aria-hidden="true" />
            <input
              id="ap-account-search"
              type="search"
              placeholder="搜索用户名或帐号 ID"
              value={accountSearch}
              disabled={busy || loading}
              onChange={(event) => setAccountSearch(event.target.value)}
            />
          </div>
        </div>

        <div className="ap-field">
          <label>发布帐号</label>
          <Select
            label={
              loading
                ? "正在从灵途 AI 读取帐号…"
                : selectOptions.length
                  ? "请选择发布帐号"
                  : "暂无可选帐号"
            }
            value={selectedAccount}
            selectedLabel={
              chosen
                ? accountLabel(chosen)
                : editing && selectedAccount === accountValue(editing.account)
                  ? accountLabel(editing.account)
                  : undefined
            }
            options={selectOptions}
            disabled={busy || loading || selectOptions.length === 0}
            onChange={setSelectedAccount}
          />
          {chosen && chosen.permissions.length > 0 && (
            <span className="ap-field-hint">
              授权权限 · {chosen.permissions.map((p) => PERMISSION_LABELS[p]).join("、")}
            </span>
          )}
          {accounts?.length === 0 && (
            <span className="ap-field-hint">
              当前灵途 AI 授权下暂无可发布的帐号，请先在灵途 AI 完成达人授权。
            </span>
          )}
          {accounts && accounts.length > 0 && availableAccounts.length === 0 && (
            <span className="ap-field-hint">当前灵途 AI 授权下的帐号已全部添加。</span>
          )}
        </div>

        <div className="ap-field">
          <label>时区</label>
          <Select
            label="请选择时区"
            value={timeZone}
            options={timeZoneOptions}
            disabled={busy}
            onChange={setTimeZone}
          />
        </div>

        {saveError && (
          <p className="ap-error" role="alert">
            {saveError}
          </p>
        )}

        <div className="ap-dialog-actions">
          <button type="button" className="outline-btn" disabled={busy} onClick={onClose}>
            取消
          </button>
          <button
            type="submit"
            className="ap-primary-btn"
            disabled={busy || !chosen || !timeZone}
          >
            {busy ? "保存中…" : editing ? "保存修改" : "确认添加"}
          </button>
        </div>
      </form>
    </dialog>
  )
}

function RemoveAccountDialog({
  setting,
  onClose,
  onRemoved,
}: {
  setting: PublishingAccountSetting
  onClose: () => void
  onRemoved: () => void
}) {
  const ref = useRef<HTMLDialogElement>(null)
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState("")

  useEffect(() => {
    const dialog = ref.current
    if (!dialog) return
    dialog.showModal()
    return () => dialog.close()
  }, [])

  async function confirm() {
    setBusy(true)
    setError("")
    try {
      const response = await fetch(
        `/api/auto-publishing/accounts/${encodeURIComponent(setting.id)}`,
        { method: "DELETE" }
      )
      if (!response.ok) {
        const body = await response.json().catch(() => null)
        setError(typeof body?.detail === "string" ? body.detail : "移除失败，请重试。")
        return
      }
      onRemoved()
    } catch {
      setError("移除失败，请重试。")
    } finally {
      setBusy(false)
    }
  }

  return (
    <dialog
      ref={ref}
      className="ap-dialog"
      aria-labelledby="ap-remove-title"
      onCancel={(event) => {
        event.preventDefault()
        if (!busy) onClose()
      }}
    >
      <h2 id="ap-remove-title">移除发布帐号</h2>
      <p className="ap-dialog-body">
        确认移除 {accountName(setting.account)}？已提交的发布任务会继续执行，发布记录仍可查看。
      </p>
      {error && (
        <p className="ap-error" role="alert">
          {error}
        </p>
      )}
      <div className="ap-dialog-actions">
        <button type="button" className="outline-btn" disabled={busy} onClick={onClose}>
          取消
        </button>
        <button type="button" className="ap-danger-btn" disabled={busy} onClick={() => void confirm()}>
          {busy ? "移除中…" : "确认移除"}
        </button>
      </div>
    </dialog>
  )
}

function AutoPublishingRecords({
  onOpenLibrary,
  onNotify,
}: {
  onOpenLibrary: () => void
  onNotify: (message: string, tone?: "success" | "warning") => void
}) {
  const [page, setPage] = useState(1)
  const [pageSize, setPageSize] = useState(20)
  const { data, error, isValidating, mutate } = useSWR<{
    items: AutomaticPublicationRecord[]
    total: number
    page: number
    pageSize: number
  }>(`/api/auto-publishing/records?page=${page}&pageSize=${pageSize}`, fetchJson, {
    shouldRetryOnError: false,
  })

  const hasActive = data?.items.some(({ status }) =>
    ["queued", "uploading", "submitting", "scheduled", "processing"].includes(status)
  )

  useEffect(() => {
    if (!hasActive) return
    const timer = window.setInterval(() => {
      void mutate()
    }, 10_000)
    return () => window.clearInterval(timer)
  }, [hasActive, mutate])

  if (error) {
    return (
      <div className="ap-empty">
        <p>{error.message || "暂时无法读取发布记录"}</p>
        <button type="button" className="outline-btn" onClick={() => void mutate()}>
          重试
        </button>
      </div>
    )
  }

  if (!data) {
    return (
      <div className="ap-empty">
        <LoaderCircle className="animate-spin" size={26} aria-hidden="true" />
        <p>正在读取发布记录</p>
      </div>
    )
  }

  if (!data.items.length) {
    return (
      <div className="ap-empty">
        <span className="ap-empty-icon" aria-hidden="true">
          <Box size={26} />
        </span>
        <h2>暂无自动发布记录</h2>
        <p>在「交付内容」勾选已交付图文，即可发起自动发布。</p>
        <button type="button" className="onboarding-primary-btn" onClick={onOpenLibrary}>
          前往交付内容
        </button>
      </div>
    )
  }

  const totalPages = Math.max(1, Math.ceil(data.total / data.pageSize))

  return (
    <div className="ap-records">
      <div className="ap-records-toolbar">
        <span className="ap-subtext">共 {data.total} 条发布记录</span>
        <button
          type="button"
          className="outline-btn"
          disabled={isValidating}
          onClick={() => void mutate()}
        >
          <RefreshCw size={14} className={isValidating ? "animate-spin" : ""} aria-hidden="true" />
          刷新记录
        </button>
      </div>

      <div className="ap-table-wrap">
        <table className="ap-table ap-records-table" aria-label="自动发布记录">
          <thead>
            <tr>
              <th scope="col">作品</th>
              <th scope="col">发布帐号</th>
              <th scope="col">商品</th>
              <th scope="col">发布时间</th>
              <th scope="col">状态</th>
            </tr>
          </thead>
          <tbody>
            {data.items.map((item) => (
              <tr key={item.id}>
                <td>
                  <div className="ap-record-title">{item.seriesName || "已交付图文"}</div>
                  <div className="ap-record-caption" title={item.caption}>
                    {item.caption}
                  </div>
                </td>
                <td>@{item.username.replace(/^@/, "")}</td>
                <td>{item.productTitle}</td>
                <td>
                  {item.publishedAt || item.scheduledAt ? (
                    <>
                      <div>
                        {displayPublishingTime(
                          (item.publishedAt ?? item.scheduledAt)!,
                          item.timeZone
                        )}
                      </div>
                      <div className="ap-subtext">{item.timeZone}</div>
                    </>
                  ) : (
                    "立即发布"
                  )}
                </td>
                <td>
                  <div className="ap-status-cell">
                    <PublicationStatusBadge status={item.status} />
                    {item.issue && <span className="ap-subtext ap-issue-text">{item.issue}</span>}
                    {item.workUrl && (
                      <a
                        className="ap-link"
                        href={item.workUrl}
                        target="_blank"
                        rel="noreferrer"
                      >
                        查看作品
                        <ExternalLink size={12} aria-hidden="true" />
                      </a>
                    )}
                    {item.status === "unknown" && (
                      <ReconcileButton
                        id={item.id}
                        onReconciled={() => {
                          onNotify("已找到发布任务，正在更新状态")
                          void mutate()
                        }}
                      />
                    )}
                    {item.status === "failed" && (
                      <button type="button" className="ap-link-btn" onClick={onOpenLibrary}>
                        返回交付内容
                      </button>
                    )}
                  </div>
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>

      <Pagination
        label="自动发布记录分页"
        page={data.page}
        pageCount={totalPages}
        total={data.total}
        pageSize={data.pageSize}
        pageSizes={[10, 20, 50]}
        onPageChange={setPage}
        onPageSizeChange={(nextSize) => {
          setPageSize(nextSize)
          setPage(1)
        }}
      />
    </div>
  )
}

function ReconcileButton({
  id,
  onReconciled,
}: {
  id: string
  onReconciled: () => void
}) {
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState("")

  async function reconcile() {
    setBusy(true)
    setError("")
    try {
      const response = await fetch(
        `/api/auto-publishing/records/${encodeURIComponent(id)}/reconcile`,
        { method: "POST" }
      )
      const body = await response.json().catch(() => null)
      if (!response.ok) {
        setError(typeof body?.detail === "string" ? body.detail : "核对失败，请稍后重试。")
        return
      }
      onReconciled()
    } catch {
      setError("核对失败，请稍后重试。")
    } finally {
      setBusy(false)
    }
  }

  return (
    <div className="ap-reconcile">
      <button
        type="button"
        className="ap-ghost-btn"
        disabled={busy}
        onClick={() => void reconcile()}
      >
        {busy ? "核对中…" : "核对发布记录"}
      </button>
      {error && (
        <span className="ap-subtext ap-danger-text" role="alert">
          {error}
        </span>
      )}
    </div>
  )
}
