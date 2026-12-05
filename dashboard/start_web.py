"""Start the project website in the background from the generating Mac."""

import hashlib
import json
import os
from http.client import HTTPConnection, HTTPException
from pathlib import Path
import subprocess
import sys


ROOT = Path(__file__).resolve().parents[1]
ADDRESS = "http://127.0.0.1:47321/"


def ensure_running():
    connection = HTTPConnection("127.0.0.1", 47321, timeout=1)
    try:
        connection.request("GET", "/api/health")
        response = connection.getresponse()
        expected = hashlib.sha256(os.fsencode(ROOT)).hexdigest()[:20]
        if response.status == 200 and json.loads(response.read(2048)).get("project") == expected:
            return
        raise OSError("本机 47321 端口正由其他服务使用")
    except ConnectionRefusedError:
        pass
    except (ValueError, HTTPException, AttributeError):
        raise OSError("本机 47321 端口返回了其他服务的响应") from None
    finally:
        connection.close()

    state = ROOT / ".dashboard"
    state.mkdir(exist_ok=True)
    with (state / "web.log").open("ab") as log:
        subprocess.Popen(
            ["/bin/zsh", str(ROOT / "dashboard/start.zsh")],
            cwd=ROOT, stdin=subprocess.DEVNULL, stdout=log, stderr=log,
            start_new_session=True,
        )


if __name__ == "__main__":
    try:
        ensure_running()
        print(ADDRESS)
    except OSError as error:
        sys.exit(f"工作台启动失败：{error}")
