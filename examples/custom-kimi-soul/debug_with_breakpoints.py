#!/usr/bin/env python
"""
带断点的 Kimi CLI Agent 调试脚本

这个脚本会在关键位置暂停,让你可以检查变量和执行流程

使用方法:
    uv run python examples/custom-kimi-soul/debug_with_breakpoints.py

调试技巧:
    - 按 'n' (next) 执行下一行
    - 按 's' (step) 进入函数内部
    - 按 'c' (continue) 继续执行到下一个断点
    - 按 'p 变量名' 打印变量值
    - 按 'l' (list) 查看当前代码
    - 按 'q' (quit) 退出调试
"""
import asyncio
import sys
from pathlib import Path

# 添加项目路径
sys.path.insert(0, str(Path(__file__).parent.parent.parent / "src"))

# 导入调试工具
try:
    import ipdb as pdb  # 推荐使用 ipdb (更友好)
    print("✅ 使用 ipdb 调试器")
except ImportError:
    import pdb  # 如果没有 ipdb,使用标准 pdb
    print("✅ 使用 pdb 调试器")


async def debug_agent_with_breakpoints():
    """带断点的 Agent 调试"""
    from kimi_cli.app import KimiCLI
    from kimi_cli.config import load_config

    print("=" * 80)
    print("🐛 Kimi CLI Agent 调试模式")
    print("=" * 80)

    # === 断点 1: 配置加载 ===
    print("\n📋 断点 1: 配置加载")
    config = await load_config()
    print(f"✓ 配置: default_model={config.default_model}")
    print("  提示: 输入 'p config' 查看完整配置")
    pdb.set_trace()  # 🔴 断点 1

    # === 断点 2: KimiCLI 创建 ===
    print("\n🔧 断点 2: 创建 KimiCLI 实例")
    app = await KimiCLI.create(
        work_dir=Path.cwd(),
        config=config,
    )
    soul = app.soul
    print(f"✓ Soul 创建完成")
    print(f"  - Runtime: {soul._runtime}")
    print(f"  - LLM: {soul._runtime.llm}")
    print(f"  - Agent: {soul._agent}")
    print(f"  - Tools: {[t.name for t in soul._agent.toolset.tools]}")
    print("\n  提示: 输入以下命令查看详情:")
    print("    p soul._runtime.builtin_args")
    print("    p soul._agent.toolset.tools")
    print("    p soul._context")
    pdb.set_trace()  # 🔴 断点 2

    # === 断点 3: 用户输入处理 ===
    print("\n💬 断点 3: 准备处理用户输入")
    user_input = "请用一句话介绍你自己"
    print(f"✓ 用户输入: {user_input}")
    print("\n  提示: 即将调用 soul.run(user_input)")
    print("  建议: 输入 's' 进入 run() 方法内部")
    pdb.set_trace()  # 🔴 断点 3

    # === 进入核心循环 ===
    print("\n🤖 开始执行 Agent 循环...")
    print("-" * 80)

    # 这里会依次经过:
    # 1. run() -> 发送 TurnBegin 事件
    # 2. _turn() -> 检查 LLM、创建检查点
    # 3. _agent_loop() -> 主循环
    # 4. _step() -> 调用 LLM、执行工具
    await soul.run(user_input)

    print("-" * 80)
    print("✅ Agent 执行完成")

    # === 断点 4: 查看结果 ===
    print("\n📊 断点 4: 查看执行结果")
    print(f"✓ Context 消息数: {len(soul._context.messages)}")
    print(f"✓ 最后消息角色: {soul._context.messages[-1].role}")
    print(f"✓ Step 计数: {soul._step_count}")
    print("\n  提示: 查看完整对话历史:")
    print("    p [m.role for m in soul._context.messages]")
    print("    p soul._context.messages[-1].content")
    pdb.set_trace()  # 🔴 断点 4


if __name__ == "__main__":
    try:
        asyncio.run(debug_agent_with_breakpoints())
    except KeyboardInterrupt:
        print("\n\n❌ 调试被用户中断")
    except Exception as e:
        print(f"\n\n❌ 调试出错: {e}")
        import traceback
        traceback.print_exc()

