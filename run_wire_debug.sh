#!/bin/bash

# Wire Server Debug Runner (方案2)
# This script demonstrates how to run the Wire server with stdin redirection
# in IDE debug environment.
#
# Usage:
#   bash run_wire_debug.sh [session_id]
#   bash run_wire_debug.sh [session_id] [input_file]
#
# Examples:
#   bash run_wire_debug.sh my-session
#   bash run_wire_debug.sh my-session custom_input.jsonl

set -e

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
cd "$SCRIPT_DIR"

# 配置
SESSION_ID="${1:-}"
INPUT_FILE="${2:-test_wire_input.jsonl}"
WORK_DIR="/Users/thosor/Desktop/kimi-cli"
PYTHON="${PYTHON:-python}"

# 颜色输出
RED='\033[0;31m'
GREEN='\033[0;32m'
YELLOW='\033[1;33m'
BLUE='\033[0;34m'
NC='\033[0m' # No Color

echo -e "${BLUE}=== Wire Server Debug Runner ===${NC}\n"

# 如果没有提供 session_id，创建一个新的
if [ -z "$SESSION_ID" ]; then
    echo -e "${YELLOW}[INFO] No session_id provided, creating a new session...${NC}"
    SESSION_ID=$($PYTHON -c "
import asyncio
from kimi_cli.session import Session
from kaos.path import KaosPath

async def main():
    work_dir = KaosPath('$WORK_DIR')
    session = await Session.create(work_dir)
    print(session.id)

asyncio.run(main())
")
    echo -e "${GREEN}[INFO] Created session_id: $SESSION_ID${NC}\n"
fi

# 检查输入文件
if [ ! -f "$INPUT_FILE" ]; then
    echo -e "${RED}[ERROR] Input file not found: $INPUT_FILE${NC}"
    echo -e "${YELLOW}[INFO] Creating default input file...${NC}"
    cat > "$INPUT_FILE" << 'EOF'
{"jsonrpc": "2.0", "id": "init-1", "method": "initialize", "params": {"client_name": "debug-shell", "capabilities": {"supports_question": true, "supports_approval": true}}}
{"jsonrpc": "2.0", "id": "run-1", "method": "run", "params": {"user_input": "你好，世界"}}
EOF
    echo -e "${GREEN}[INFO] Created: $INPUT_FILE${NC}\n"
fi

echo -e "${BLUE}Configuration:${NC}"
echo -e "  Session ID:   ${GREEN}$SESSION_ID${NC}"
echo -e "  Input File:   ${GREEN}$INPUT_FILE${NC}"
echo -e "  Work Dir:     ${GREEN}$WORK_DIR${NC}\n"

echo -e "${BLUE}Starting Wire Server with stdin redirection...${NC}\n"

# 运行 worker，使用 stdin 重定向
cat "$INPUT_FILE" | $PYTHON -m kimi_cli.web.runner.worker "$SESSION_ID"

echo -e "\n${GREEN}[INFO] Wire server exited${NC}"

