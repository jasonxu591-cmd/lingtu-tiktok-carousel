@echo off
setlocal
chcp 65001 >nul
pushd "%~dp0" || goto fail
if not exist "dashboard\start_web.py" (
    echo 请完整解压项目，并将启动文件保留在项目根目录。
    goto fail
)
py -3 -V >nul 2>&1
if errorlevel 1 (
    python -V >nul 2>&1
    if errorlevel 1 (
        echo 请安装 Python 3.9 或更高版本并添加到 PATH。
        goto fail
    )
    python dashboard\start_web.py --open
) else (
    py -3 dashboard\start_web.py --open
)
if errorlevel 1 goto fail
popd
exit /b 0
:fail
pause
exit /b 1
