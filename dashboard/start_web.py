"""Start the local workbench. Double-click launchers also request --open."""

import argparse
import hashlib
from http.client import HTTPConnection, HTTPException
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import time

ROOT = Path(__file__).resolve().parents[1]
STATE = ROOT / ".dashboard"
ADDRESS = "http://127.0.0.1:47321/"
WINDOWS = sys.platform == "win32"


def ready():
    connection = HTTPConnection("127.0.0.1", 47321, timeout=2)
    try:
        connection.request("GET", "/api/health")
        response = connection.getresponse()
        expected = hashlib.sha256(os.fsencode(ROOT)).hexdigest()[:20]
        if response.status == 200 and json.loads(response.read(2048)).get("project") == expected:
            return True
        raise OSError("本机 47321 端口已被占用，请先关闭其他项目的工作台或占用该端口的服务。")
    except ConnectionRefusedError:
        return False
    except (ValueError, HTTPException, AttributeError, TimeoutError):
        raise OSError("本机 47321 端口未返回有效的工作台信息。") from None
    finally:
        connection.close()


def windows_setup():
    web = ROOT / "dashboard/web"
    venv = STATE / "venv"
    python = venv / "Scripts/python.exe"
    if not python.exists():
        subprocess.run([sys.executable, "-m", "venv", venv], check=True)
    requirements = ROOT / "dashboard/requirements.txt"
    for name, source, installed, command in [
        ("python-deps", requirements, venv / "Lib/site-packages/fastapi",
         [python, "-m", "pip", "install", "--disable-pip-version-check", "-r", requirements]),
        ("web-deps", web / "package-lock.json", web / "node_modules/.bin/vite.cmd",
         [shutil.which("npm.cmd"), "ci", "--no-audit", "--no-fund"]),
    ]:
        marker = STATE / name
        digest = hashlib.sha256(source.read_bytes()).hexdigest()
        if not installed.exists() or not marker.exists() or marker.read_text().strip() != digest:
            subprocess.run(command, cwd=web, check=True)
            marker.write_text(digest)


def ensure_running(wait=False):
    if ready():
        return
    if sys.version_info < (3, 9):
        raise OSError("请安装 Python 3.9 或更高版本。")
    if (WINDOWS or wait) and (not shutil.which("node") or not shutil.which("npm.cmd" if WINDOWS else "npm")):
        raise OSError("请安装 Node.js 22.12 或更高版本及 npm，然后重新启动。")
    STATE.mkdir(exist_ok=True)
    if WINDOWS:
        windows_setup()
        command = ["node", "dashboard/web/dev.mjs"]
        options = dict(creationflags=subprocess.CREATE_NO_WINDOW)
    else:
        command = ["/bin/zsh", str(ROOT / "dashboard/start.zsh")]
        options = dict(start_new_session=True)
    with (STATE / "web.log").open("ab") as log:
        process = subprocess.Popen(command, cwd=ROOT, stdin=subprocess.DEVNULL,
                                   stdout=log, stderr=log, **options)
    if wait:
        deadline = time.monotonic() + 300
        while not ready():
            if process.poll() is not None:
                raise OSError(f"请检查网络和运行环境，启动日志位于 {STATE / 'web.log'}")
            if time.monotonic() >= deadline:
                raise OSError(f"启动超过 5 分钟，请查看 {STATE / 'web.log'}")
            time.sleep(0.4)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--open", action="store_true", help="等待工作台就绪并打开默认浏览器")
    args = parser.parse_args()
    if args.open:
        print("正在打开灵途图文复刻，首次启动需要联网安装依赖，请稍候…", flush=True)
    if args.open:
        STATE.mkdir(exist_ok=True)
        # Serialize double-clicks through dependency installation and startup.
        with (STATE / "launcher.lock").open("a+b") as lock:
            if WINDOWS:
                import msvcrt
                deadline = time.monotonic() + 300
                while True:
                    try:
                        msvcrt.locking(lock.fileno(), msvcrt.LK_NBLCK, 1)
                        break
                    except OSError:
                        if time.monotonic() >= deadline:
                            raise OSError("另一启动窗口仍在准备工作台，请稍后重试。")
                        time.sleep(0.5)
            else:
                import fcntl
                fcntl.flock(lock.fileno(), fcntl.LOCK_EX)
            ensure_running(wait=True)
    else:
        ensure_running()
    print(ADDRESS)
    if args.open:
        try:
            if WINDOWS:
                os.startfile(ADDRESS)
            else:
                subprocess.run(["/usr/bin/open", ADDRESS], check=True)
        except (OSError, subprocess.CalledProcessError):
            raise OSError(f"请在浏览器中手动打开 {ADDRESS}") from None


if __name__ == "__main__":
    try:
        main()
    except (OSError, subprocess.CalledProcessError) as error:
        sys.exit(f"工作台启动失败：{error}")
