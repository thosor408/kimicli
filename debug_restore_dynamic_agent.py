#!/usr/bin/env python3
"""
调试脚本：恢复动态 Agent 的代码流程

这个脚本模拟 load_agent() 中恢复动态 Agent 的部分。
你可以在这个脚本中设置断点来调试 324-332 行的逻辑。

前置条件：
- 已运行 debug_create_dynamic_agent.py 创建了 test_debugger Agent
- Session ID: 5d2e56f6-8ff8-4ea8-9d9f-588f9f245a0e

使用方法：
    uv run debug_restore_dynamic_agent.py
"""

import asyncio

from kimi_cli.config import load_config
from kimi_cli.metadata import load_metadata
from kimi_cli.session_state import load_session_state


async def main() -> None:
    """调试恢复动态 Agent 的流程。"""

    session_id = "5d2e56f6-8ff8-4ea8-9d9f-588f9f245a0e"

    # 1. 加载 session
    print("=" * 80)
    print("🔍 调试：恢复动态 Agent 的代码流程")
    print("=" * 80)

    metadata = load_metadata()

    # 查找 session
    session_dir = None
    for work_dir_meta in metadata.work_dirs:
        potential_dir = work_dir_meta.sessions_dir / session_id
        if potential_dir.exists():
            session_dir = potential_dir
            print(f"\n✅ Found session in: {work_dir_meta.path}")
            break

    if session_dir is None:
        print(f"❌ Session not found: {session_id}")
        return

    # 2. 加载 session state
    state = load_session_state(session_dir)
    print(f"\n📊 Session state loaded:")
    print(f"   - version: {state.version}")
    print(f"   - dynamic_subagents: {len(state.dynamic_subagents)} agents")
    for agent_spec in state.dynamic_subagents:
        print(f"     • {agent_spec.name}: {agent_spec.system_prompt[:40]}...")

    # 3. 创建 Runtime（这会调用 load_session_state）
    print(f"\n⏳ Creating Runtime...")
    config = load_config()

    # 这里会打印出来自 load_agent() 中 324-332 行的关键部分
    print(f"\n🔑 关键流程：恢复动态 Agent (load_agent 第 324-332 行)")
    print(f"   ┌─ runtime.session.state.dynamic_subagents 包含:")
    for subagent_spec in state.dynamic_subagents:
        print(f"   │  • {subagent_spec.name}")
        print(f"   │    system_prompt (first 60 chars): {subagent_spec.system_prompt[:60]}...")

    print(f"\n   这正是 load_agent() 中循环遍历的内容：")
    print(f"   ```python")
    print(f"   if _restore_dynamic_subagents:")
    print(f"       for subagent_spec in runtime.session.state.dynamic_subagents:")
    print(f"           if subagent_spec.name not in runtime.labor_market.subagents:")
    print(f"               # 创建 Agent 对象...")
    print(f"               # 添加到 labor_market...")
    print(f"   ```")

    # 4. 显示如何设置断点
    print(f"\n📍 断点设置位置:")
    print(f"   文件: src/kimi_cli/soul/agent.py")
    print(f"   行数: 324")
    print(f"   代码:")
    print(f"   ```python")
    print(f"   for subagent_spec in runtime.session.state.dynamic_subagents:  # 👈 在这里设置断点")
    print(f"   ```")

    print(f"\n💡 调试技巧:")
    print(f"   1. 在 PyCharm/VSCode 中打开 src/kimi_cli/soul/agent.py")
    print(f"   2. 点击第 324 行左侧设置断点（红点）")
    print(f"   3. 运行: python -m pdb debug_restore_dynamic_agent.py")
    print(f"   4. 或使用: kimi --session-id {session_id} (需要在 IDE 中配置调试)")

    print(f"\n✅ 现在你可以设置断点并调试了！")


if __name__ == "__main__":
    asyncio.run(main())

