"""Resolve a copied creator task against the local workbench when production starts."""
import argparse
import json
import sys
from urllib.error import HTTPError
from urllib.request import ProxyHandler, Request, build_opener
from uuid import UUID, uuid4


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("job", type=UUID)
    parser.add_argument("--account", type=int, required=True)
    parser.add_argument("--version", type=int, required=True)
    parser.add_argument("--development", action="store_true")
    parser.add_argument("--port", type=int, default=47321)
    parser.add_argument("--action", choices=["prepare", "models", "generate", "status", "ask"], default="prepare")
    args = parser.parse_args()
    origin = f"http://127.0.0.1:{args.port}"
    body = dict(id=str(args.job), accountId=args.account, version=args.version, development=args.development)
    action = args.action
    if action != "prepare":
        params = {} if action == "models" else json.load(sys.stdin)
        if action == "generate":
            params.setdefault("requestId", str(uuid4()))
            print("requestId", params["requestId"], file=sys.stderr, flush=True)
        body.update(action=action, params=params)
    endpoint = "prepare" if action == "prepare" else "production"
    req = Request(origin + "/api/creator-hall/job/" + endpoint, data=json.dumps(body).encode(),
                  headers={"Origin": origin, "Content-Type": "application/json"})
    try:
        with build_opener(ProxyHandler({})).open(req, timeout=950) as response:
            result = json.load(response)
    except HTTPError as error:
        if error.code == 402:
            sys.exit("商家预算不足或追加待审批，暂停制作。请申请商家追加，或本人到网页制作任务逐张确认自付。")
        if error.code == 503 or action != "prepare":
            sys.exit("请核对 CLI、订单版本和商家预算。生成结果不明时只用 status 查询原编号，禁止转用个人算力。")
        sys.exit("备料失败，请核对当前账号和任务版本后重新复制指令。" if error.code in (403, 409)
                 else "备料失败，请核对工作台连接及素材状态。")
    except (OSError, ValueError):
        sys.exit("无法连接本机工作台。若已提交生成，只用 status 查询原编号，不要重复提交。")
    if action != "prepare":
        print(json.dumps(result, ensure_ascii=False))
        return
    print(f"本地复用 {result['reused']} 张，补充下载 {result['downloaded']} 张。")
    if result.get("billing", {}).get("payer") != "merchant":
        sys.exit("请先更新并重启工作台，无法确认订单计费。")
    print(result["instruction"])
    env = " --development" if args.development else ""
    command = f"python3 dashboard/prepare_creator_job.py {args.job} --account {args.account} --version {args.version}{env} --port {args.port}"
    print("先查询规格。生成、查图、申请追加时分别将 models 替换为 generate、status、ask，并从标准输入传入 JSON。")
    print(command + " --action models")


if __name__ == "__main__":
    main()
