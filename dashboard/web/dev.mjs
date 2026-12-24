import { spawn } from "node:child_process"
import { once } from "node:events"
import { existsSync } from "node:fs"
import { join } from "node:path"
import { createInterface } from "node:readline"
import { fileURLToPath } from "node:url"
import { parseArgs } from "node:util"
import { createServer, loadEnv } from "vite"

const { values } = parseArgs({
  options: {
    port: { type: "string", default: "47321" },
    open: { type: "boolean" },
    "no-open": { type: "boolean" },
  },
})
const port = Number(values.port)
if (!Number.isInteger(port) || port < 1 || port > 65535) {
  throw new Error("请选择有效端口")
}

const root = fileURLToPath(new URL("../../", import.meta.url))
const web = join(root, "dashboard", "web")
const windows = process.platform === "win32"
const venv = join(root, ".dashboard", "venv", windows ? "Scripts/python.exe" : "bin/python")
const python = existsSync(venv) ? venv : windows ? "python" : "python3"
const api = spawn(python, [join(root, "dashboard", "server.py"), "--api-only", "--port", "0"], {
  cwd: root,
  env: { ...process.env, ...loadEnv("development", web, "LINGTU_LOCAL_DELIVERY_CLI") },
  stdio: ["ignore", "pipe", "inherit"],
  windowsHide: true,
})
const stopApi = () => api.kill()
process.once("exit", stopApi)
process.once("SIGINT", stopApi)
process.once("SIGTERM", stopApi)

const exited = new Promise((resolve) => {
  api.once("error", (error) => resolve(error.message))
  api.once("exit", (code, signal) => resolve(signal || String(code)))
})
const output = createInterface({ input: api.stdout })
let vite
try {
  const [line] = await Promise.race([
    once(output, "line"),
    exited.then((reason) => { throw new Error("看板数据服务启动失败：" + reason) }),
  ])
  const { apiUrl } = JSON.parse(line)
  if (typeof apiUrl !== "string" || !/^http:\/\/127\.0\.0\.1:\d+$/.test(apiUrl)) {
    throw new Error("看板数据服务返回了无效的本机地址")
  }
  vite = await createServer({
    root: web,
    server: {
      host: "127.0.0.1",
      port,
      strictPort: true,
      cors: false,
      fs: { allow: [web] },
      open: Boolean(values.open && !values["no-open"]),
      proxy: { "/api/": { target: apiUrl, changeOrigin: false } },
    },
  })
  await vite.listen()
  vite.printUrls()
  const reason = await exited
  if (reason !== "0" && reason !== "SIGTERM" && reason !== "SIGINT") {
    throw new Error("看板数据服务已退出：" + reason)
  }
} catch (error) {
  console.error(error.message)
  process.exitCode = 1
} finally {
  stopApi()
  output.close()
  await vite?.close()
}
