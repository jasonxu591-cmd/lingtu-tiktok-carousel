#!/bin/zsh
cd -- "${0:A:h}" || exit 1
export PATH="$PATH:/opt/homebrew/bin:/usr/local/bin"
if [[ ! -f dashboard/start_web.py ]]; then
  echo "请完整解压项目，并将启动文件保留在项目根目录。"
elif ! command -v python3 >/dev/null; then
  echo "请安装 Python 3.9 或更高版本。"
elif python3 dashboard/start_web.py --open; then
  exit 0
fi
read -r "?按回车键关闭…"
exit 1
