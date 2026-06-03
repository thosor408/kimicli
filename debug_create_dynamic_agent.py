#!/usr/bin/env python3
"""
脚本：在指定 session 中创建动态 Agent 并保存到 state.json
目的：方便调试恢复动态 Agent 的代码部分

使用方法：
    uv run debug_create_dynamic_agent.py --session-id 5d2e56f6-8ff8-4ea8-9d9f-588f9f245a0e
"""

import json
from pathlib import Path

from kimi_cli.metadata import load_metadata
from kimi_cli.session_state import DynamicSubagentSpec, load_session_state, save_session_state


def main(session_id: str) -> None:
    """在指定 session 中创建动态 Agent。"""

    # 1. 获取 kimi 配置目录
    kimi_dir = Path.home() / ".kimi"
    print(f"✅ Kimi 目录: {kimi_dir}")

    if not kimi_dir.exists():
        print(f"❌ Kimi 目录不存在: {kimi_dir}")
        return

    # 2. 加载全局元数据，找到所有 work_dir 的 sessions
    metadata = load_metadata()

    # 查找包含这个 session_id 的 work_dir
    session_dir = None
    for work_dir_meta in metadata.work_dirs:
        potential_dir = work_dir_meta.sessions_dir / session_id
        if potential_dir.exists():
            session_dir = potential_dir
            print(f"✅ Found session in work_dir: {work_dir_meta.path}")
            print(f"✅ Sessions dir: {work_dir_meta.sessions_dir}")
            break

    # 3. 检查 session 是否存在
    if session_dir is None:
        print(f"❌ Session 不存在: {session_id}")
        print(f"\n📋 Available sessions:")
        for work_dir_meta in metadata.work_dirs:
            sessions_dir = work_dir_meta.sessions_dir
            if sessions_dir.exists():
                for s in sessions_dir.iterdir():
                    if s.is_dir():
                        print(f"   - {s.name} (in {work_dir_meta.path})")
        return

    print(f"✅ Session dir: {session_dir}")

    # 4. 加载当前 session state
    state = load_session_state(session_dir)
    print(f"\n📊 当前 session 状态:")
    print(f"   - 已有动态 Agent: {len(state.dynamic_subagents)} 个")
    for agent in state.dynamic_subagents:
        print(f"     • {agent.name}")

    # 5. 创建新的动态 Agent
    test_agent_spec = DynamicSubagentSpec(
        name="test_debugger",
        system_prompt="""You are a test debugger agent for kimi-cli development.
Your role is to help debug and understand the dynamic agent restoration flow.
You have access to all the same tools as the parent agent.
Please provide detailed analysis and debugging information."""
    )

    # 检查是否已存在
    if any(agent.name == test_agent_spec.name for agent in state.dynamic_subagents):
        print(f"\n⚠️  Agent '{test_agent_spec.name}' 已存在，将覆盖...")
        state.dynamic_subagents = [
            agent for agent in state.dynamic_subagents
            if agent.name != test_agent_spec.name
        ]

    # 6. 添加新 Agent
    state.dynamic_subagents.append(test_agent_spec)
    print(f"\n✨ 新增动态 Agent:")
    print(f"   - name: {test_agent_spec.name}")
    print(f"   - system_prompt: {test_agent_spec.system_prompt[:50]}...")

    # 7. 保存到磁盘
    save_session_state(state, session_dir)
    state_file = session_dir / "state.json"
    print(f"\n✅ 已保存到: {state_file}")

    # 8. 验证文件内容
    with open(state_file) as f:
        saved_state = json.load(f)

    print(f"\n📝 state.json 内容:")
    print(f"   - version: {saved_state['version']}")
    print(f"   - dynamic_subagents: {len(saved_state['dynamic_subagents'])} 个")
    for agent in saved_state['dynamic_subagents']:
        print(f"     • {agent['name']}")

    # 9. 打印调试提示
    print(f"\n🔍 调试提示:")
    print(f"   1. 编辑 src/kimi_cli/soul/agent.py")
    print(f"   2. 在 load_agent() 函数的第 324-332 行添加断点:")
    print(f"      ```")
    print(f"      for subagent_spec in runtime.session.state.dynamic_subagents:")
    print(f"          # 在这里设置断点 👈")
    print(f"      ```")
    print(f"   3. 运行: kimi --session-id {session_id}")
    print(f"   4. 调试器将在恢复动态 Agent 时暂停")
    print(f"\n✅ 准备完毕！现在你可以调试恢复动态 Agent 的代码了。")


if __name__ == "__main__":
    import argparse

    parser = argparse.ArgumentParser(
        description="在指定 session 中创建动态 Agent 并保存到 state.json"
    )
    parser.add_argument(
        "--session-id",
        required=True,
        help="Session ID (例如: 5d2e56f6-8ff8-4ea8-9d9f-588f9f245a0e)",
    )

    args = parser.parse_args()
    main(args.session_id)

