@echo off
chcp 65001 >nul
echo ========================================
echo   反诈卫士 · GitHub 推送脚本
echo ========================================
echo.

set "GIT_EXE=C:\Program Files\Git\bin\git.exe"
set "PROJECT_DIR=C:\Users\Shin\.cline\data\workspaces\chat\anti-fraud-agent"

if not exist "%GIT_EXE%" (
    echo [错误] 未找到 Git，请先安装 Git。
    pause
    exit /b 1
)

cd /d "%PROJECT_DIR%"

echo [1/4] 检查本地仓库状态...
"%GIT_EXE%" status --short

echo.
echo [2/4] 配置分支...
"%GIT_EXE%" branch -M main

echo.
echo [3/4] 准备推送到 GitHub...
echo    远程仓库: https://github.com/zhengxinjava-cpu/anti-fraud-agent.git

echo.
echo [4/4] 正在推送...
echo    提示：弹出窗口后输入：
echo    用户名：zhengxinjava-cpu
echo    密码：你的 GitHub Personal Access Token (不是登录密码)
echo.
"%GIT_EXE%" push -u origin main

if errorlevel 1 (
    echo.
    echo [失败] 推送未完成，请检查上面的错误信息。
    pause
    exit /b 1
) else (
    echo.
    echo [成功] 代码已推送到 GitHub！
    echo    访问: https://github.com/zhengxinjava-cpu/anti-fraud-agent
    pause
)
