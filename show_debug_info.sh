#!/bin/bash
# 显示调试相关的文件信息

SESSION_ID="5d2e56f6-8ff8-4ea8-9d9f-588f9f245a0e"
SESSIONS_DIR="/Users/thosor/.kimi/sessions/add8f6150a9b63ea920f743a069bce36"
SESSION_DIR="$SESSIONS_DIR/$SESSION_ID"

echo "🔍 动态 Agent 调试信息"
echo "=" | awk '{for(i=0;i<80;i++)printf "="}END{print ""}'

echo ""
echo "📁 文件位置:"
echo "   Session dir: $SESSION_DIR"
echo "   State file:  $SESSION_DIR/state.json"

echo ""
if [ -f "$SESSION_DIR/state.json" ]; then
    echo "📄 state.json 内容:"
    echo "   ─────────────────────────────────────"
    cat "$SESSION_DIR/state.json" | jq . | sed 's/^/   /'
    echo "   ─────────────────────────────────────"
else
    echo "❌ state.json 不存在"
fi

echo ""
echo "🔧 可用脚本:"
echo "   1. debug_create_dynamic_agent.py"
echo "      → 在 session 中创建测试动态 Agent"
echo "      → 用法: uv run debug_create_dynamic_agent.py --session-id $SESSION_ID"
echo ""
echo "   2. debug_restore_dynamic_agent.py"
echo "      → 调试动态 Agent 恢复流程"
echo "      → 用法: uv run debug_restore_dynamic_agent.py"
echo ""
echo "   3. show_debug_info.sh (本脚本)"
echo "      → 显示所有调试信息"
echo ""

echo "📚 相关文件:"
echo "   代码位置: src/kimi_cli/soul/agent.py (第 324-332 行)"
echo "   文档位置: DEBUG_DYNAMIC_AGENT.md"

echo ""
echo "✅ 准备就绪！开始调试吧"

