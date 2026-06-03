@echo off
REM Wire Server Debug Runner (方案2) - Windows版本
REM This script demonstrates how to run the Wire server with stdin redirection
REM in IDE debug environment.
REM
REM Usage:
REM   run_wire_debug.bat [session_id]
REM   run_wire_debug.bat [session_id] [input_file]
REM
REM Examples:
REM   run_wire_debug.bat my-session
REM   run_wire_debug.bat my-session custom_input.jsonl

setlocal enabledelayedexpansion

REM 配置
set "SCRIPT_DIR=%~dp0"
cd /d "%SCRIPT_DIR%"

set "SESSION_ID=%~1"
set "INPUT_FILE=%~2"
if "!INPUT_FILE!"=="" set "INPUT_FILE=test_wire_input.jsonl"
set "WORK_DIR=/Users/thosor/Desktop/kimi-cli"
if not defined PYTHON set "PYTHON=python"

echo ============================================================
echo  Wire Server Debug Runner (Windows)
echo ============================================================
echo.

REM 检查输入文件
if not exist "!INPUT_FILE!" (
    echo [INFO] Input file not found: !INPUT_FILE!
    echo [INFO] Creating default input file...
    (
        echo {"jsonrpc": "2.0", "id": "init-1", "method": "initialize", "params": {"client_name": "debug-shell", "capabilities": {"supports_question": true, "supports_approval": true}}}
        echo {"jsonrpc": "2.0", "id": "run-1", "method": "run", "params": {"user_input": "你好，世界"}}
    ) > "!INPUT_FILE!"
    echo [INFO] Created: !INPUT_FILE!
    echo.
)

if "!SESSION_ID!"=="" (
    echo [INFO] No session_id provided, creating a new session...
    for /f "delims=" %%i in ('!PYTHON! -c "
import asyncio
from kimi_cli.session import Session
from kaos.path import KaosPath

async def main():
    work_dir = KaosPath('!WORK_DIR!')
    session = await Session.create(work_dir)
    print(session.id)

asyncio.run(main())
"') do set "SESSION_ID=%%i"
    echo [INFO] Created session_id: !SESSION_ID!
    echo.
)

echo Configuration:
echo   Session ID:   !SESSION_ID!
echo   Input File:   !INPUT_FILE!
echo   Work Dir:     !WORK_DIR!
echo.

echo Starting Wire Server with stdin redirection...
echo.

REM 运行 worker，使用 stdin 重定向
type "!INPUT_FILE!" | !PYTHON! -m kimi_cli.web.runner.worker "!SESSION_ID!"

echo.
echo [INFO] Wire server exited
pause

