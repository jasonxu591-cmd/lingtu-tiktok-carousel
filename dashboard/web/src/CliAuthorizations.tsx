import { RefreshCw } from "lucide-react"
import useSWR from "swr"
import { localHall } from "./creator/environment"
import "./cli-authorizations.css"

const products = {
  create: "灵途代做",
  lingtuai: "灵途 AI",
  audio: "声音大师",
  link2: "灵途 AI 导航",
}

const authorizationLabels = {
  authorized: "已授权",
  unauthorized: "未授权",
  expired: "需重新授权",
  unavailable: "暂无法确认",
}

const balanceLabels = {
  ready: "暂不可查",
  workspace_required: "请选择工作区",
  permission_required: "未开通余额查询",
  unavailable: "暂不可查",
}

type Product = {
  system: keyof typeof products
  state: keyof typeof authorizationLabels
  account?: string
  workspace?: string
  balanceState?: keyof typeof balanceLabels
  available?: string
  unit?: string
  frozen?: string
  sharedAvailable?: string
  sharedState?: "permission_required"
}

type Authorizations = {
  state: "ready" | "missing" | "upgrade_required" | "unavailable"
  products: Product[]
}

async function fetchAuthorizations(url: string): Promise<Authorizations> {
  const response = await fetch(url, { cache: "no-store" })
  if (!response.ok) throw new Error("授权信息暂时无法读取")
  return response.json()
}

function formatAmount(value: string) {
  const [whole, fraction] = value.split(".")
  const grouped = whole.replace(/\B(?=(\d{3})+(?!\d))/g, ",")
  return fraction === undefined ? grouped : `${grouped}.${fraction}`
}

function ProductBalance({ product }: { product: Product }) {
  if (product.state !== "authorized") return <>—</>
  return (
    <>
      {product.available === undefined ? (
        <span className="authorization-secondary">{balanceLabels[product.balanceState ?? "unavailable"]}</span>
      ) : (
        <span className="authorization-amount">{formatAmount(product.available)} {product.unit}</span>
      )}
      {product.frozen !== undefined && (
        <div className="authorization-secondary">冻结 {formatAmount(product.frozen)} {product.unit}</div>
      )}
      {product.sharedAvailable !== undefined && (
        <div className="authorization-secondary">共享算力 {formatAmount(product.sharedAvailable)}</div>
      )}
      {product.sharedState === "permission_required" && (
        <div className="authorization-secondary">共享算力未授权</div>
      )}
    </>
  )
}

export function CliAuthorizations({ onRefresh }: { onRefresh: () => void }) {
  const { data, error, isValidating, mutate } = useSWR("/api/cli-authorizations", fetchAuthorizations, {
    focusThrottleInterval: 15000,
    shouldRetryOnError: false,
  })
  const { data: creator, mutate: refreshCreator } = useSWR(localHall ? "/api/creator-hall?page=1" : null, async url => {
    const response = await fetch(url, { cache: "no-store" })
    if (!response.ok) throw new Error()
    return response.json() as Promise<{ accountId?: number }>
  }, { shouldRetryOnError: false })
  const setup = data?.state === "missing" || data?.state === "upgrade_required"
  const issue = error || data?.state === "unavailable"
  const rows = data?.products
  return (
    <div className="main-inner authorization-page">
      <div className="authorization-heading">
        <h1>授权信息</h1>
        <button
          type="button"
          className="outline-btn"
          disabled={isValidating}
          onClick={() => {
            void mutate()
            if (localHall) void refreshCreator()
            onRefresh()
          }}
        >
          <RefreshCw size={15} className={isValidating ? "animate-spin motion-reduce:animate-none" : ""} aria-hidden="true" />
          {isValidating ? "读取中" : "刷新状态"}
        </button>
      </div>

      {localHall && <p className="authorization-notice">
        任务广场 · 本机测试{creator?.accountId ? " · 创作人账号 " + creator.accountId : ""}
      </p>}
      {setup && (
        <details className="authorization-notice">
          <summary>{data.state === "missing" ? "灵途 CLI 未安装" : "灵途 CLI 需要升级"} · 查看操作指引</summary>
          <p>在项目根目录运行以下命令。安装后，使用输出中的 CLI 路径运行 <code>login --system create</code> 完成灵途代做授权，再刷新状态。</p>
          <pre><code>python3 .agents/skills/lingtu-content-inspiration/scripts/setup_cli.py --ensure --capability inspiration --require-command auth status</code></pre>
        </details>
      )}
      {issue && (
        <p className="authorization-notice" role="alert">
          {rows ? "暂时无法更新授权信息，当前显示上次读取的结果。" : "暂时无法读取授权信息，请刷新重试。"}
        </p>
      )}

      <div className="authorization-list" aria-busy={isValidating}>
        <table aria-label="平台授权与余额">
          <thead>
            <tr>
              <th scope="col">平台</th>
              <th scope="col">授权状态</th>
              <th scope="col">账号 / 工作区</th>
              <th scope="col">可用余额</th>
            </tr>
          </thead>
          <tbody>
            {rows?.map((product) => (
              <tr key={product.system}>
                <th scope="row">{products[product.system]}</th>
                <td><span className="authorization-state" data-state={product.state}>{authorizationLabels[product.state]}</span></td>
                <td>
                  {product.account ?? (product.workspace ? null : "—")}
                  {product.workspace && <div className="authorization-secondary">{product.workspace}</div>}
                </td>
                <td><ProductBalance product={product} /></td>
              </tr>
            ))}
            {!rows && (
              <tr>
                <td colSpan={4} className="authorization-placeholder">
                  {error ? "授权信息暂不可用" : "正在读取各平台授权与余额"}
                </td>
              </tr>
            )}
          </tbody>
        </table>
      </div>
    </div>
  )
}
