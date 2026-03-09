#!/usr/bin/env python
"""
调试 Kimi CLI Agent 的脚本

使用方法:
    uv run python examples/custom-kimi-soul/debug_agent.py
"""
import asyncio
import sys
from pathlib import Path

# 添加项目路径
sys.path.insert(0, str(Path(__file__).parent.parent.parent / "src"))


async def debug_agent():
    """调试 Agent 运行流程"""
    from kimi_cli.app import KimiCLI
    from kimi_cli.config import load_config

    # 1. 加载配置
    print("📋 步骤 1: 加载配置...")
    config = await load_config()
    print(f"✅ 配置加载完成: default_model={config.default_model}")

    # 2. 创建 KimiCLI 实例
    print("\n🔧 步骤 2: 创建 KimiCLI 实例...")
    app = await KimiCLI.create(
        work_dir=Path.cwd(),
        config=config,
    )
    print(f"✅ KimiCLI 创建完成")
    print(f"   - LLM: {app.soul._runtime.llm}")
    print(f"   - Agent: {app.soul._agent}")
    print(f"   - Tools: {len(app.soul._agent.toolset.tools)} 个工具")

    # 3. 查看可用工具
    print("\n🔨 步骤 3: 可用工具列表:")
    for i, tool in enumerate(app.soul._agent.toolset.tools, 1):
        print(f"   {i}. {tool.name}")

    # 4. 模拟用户输入 - 在这里添加断点!
    print("\n💬 步骤 4: 模拟用户输入...")
    user_input = "请介绍一下你自己"

    # === 在这里添加断点！===
    # import pdb; pdb.set_trace()
    # 或者使用 ipdb (更友好):
    # import ipdb; ipdb.set_trace()

    print(f"   用户输入: {user_input}")

    # 5. 运行 Agent
    print("\n🤖 步骤 5: 运行 Agent...")
    print("=" * 60)

    # 这里会进入 Agent 的核心循环
    await app.soul.run(user_input)

    print("=" * 60)
    print("✅ Agent 运行完成")

    # 6. 查看 Context
    print("\n📚 步骤 6: 查看 Context...")
    context = app.soul._context
    print(f"   消息数量: {len(context.messages)}")
    print(f"   最后一条消息: {context.messages[-1].role if context.messages else 'None'}")


if __name__ == "__main__":
    # 运行调试
    asyncio.run(debug_agent())

