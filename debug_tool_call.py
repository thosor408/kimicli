#!/usr/bin/env python
"""
Advanced debug script for testing tool calls in Kimi CLI
可以直接测试工具调用的详细流程

用法：
1. 在 PyCharm 中右键此文件 → Debug 'debug_tool_call'
2. 或在终端运行：python debug_tool_call.py
"""
import sys
import asyncio
from pathlib import Path
from io import StringIO

# 添加 src 到 Python 路径
src_path = Path(__file__).parent / "src"
sys.path.insert(0, str(src_path))

# 添加 packages 到 Python 路径（用于 kosong）
packages_path = Path(__file__).parent / "packages"
sys.path.insert(0, str(packages_path))


async def test_tool_calls_directly():
    """直接测试工具调用，绕过完整的 CLI 流程"""
    from kimi_cli.app import KimiCLI
    from kimi_cli.soul.kimisoul import KimiSoul
    from kosong.message import Message

    print("\n" + "="*80)
    print("直接工具调用测试 - Tool Call Testing")
    print("="*80 + "\n")

    # 创建 Kimi CLI 实例
    kimi = await KimiCLI.create()

    # 检查 LLM 配置
    if kimi.soul._runtime.llm is None:
        print("❌ Error: LLM 未配置")
        print("请设置 LLM_API_KEY 或配置文件")
        return

    print(f"✓ LLM 提供商: {kimi.soul._runtime.llm.chat_provider.name}")
    print(f"✓ 模型: {kimi.soul._runtime.llm.chat_provider.model_name}")
    print(f"✓ 工具数量: {len(kimi.soul._agent.toolset.tools)}")
    print()

    # 列出可用的工具
    print("可用工具列表:")
    for i, tool in enumerate(kimi.soul._agent.toolset.tools, 1):
        print(f"  {i}. {tool.name}")
    print()

    # 测试场景 1: 文件读取工具
    print("-" * 80)
    print("测试 1: 文件读取工具")
    print("-" * 80)
    user_input = "请读取 /Users/thosor/Desktop/kimi-cli/pyproject.toml 文件，告诉我项目名称"
    print(f"用户输入: {user_input}\n")

    try:
        result = await kimi.soul._turn(Message(role="user", content=user_input))
        print(f"\n✓ 测试完成")
        print(f"  停止原因: {result.stop_reason}")
        print(f"  步数: {result.step_count}")
        if result.final_message:
            text = result.final_message.extract_text()
            print(f"  最终回复: {text[:200]}...")
    except Exception as e:
        print(f"❌ 错误: {e}")
        import traceback
        traceback.print_exc()

    print()

    # 测试场景 2: Shell 命令工具
    print("-" * 80)
    print("测试 2: Shell 命令工具")
    print("-" * 80)
    user_input = "请执行 `uname -a` 命令，告诉我系统信息"
    print(f"用户输入: {user_input}\n")

    try:
        result = await kimi.soul._turn(Message(role="user", content=user_input))
        print(f"\n✓ 测试完成")
        print(f"  停止原因: {result.stop_reason}")
        print(f"  步数: {result.step_count}")
        if result.final_message:
            text = result.final_message.extract_text()
            print(f"  最终回复: {text[:200]}...")
    except Exception as e:
        print(f"❌ 错误: {e}")
        import traceback
        traceback.print_exc()

    print()

    # 测试场景 3: 多步工具调用链
    print("-" * 80)
    print("测试 3: 多步工具调用链")
    print("-" * 80)
    user_input = """请完成以下任务，这会触发多个工具调用：
1. 执行 `date` 命令获取当前日期
2. 在 /tmp/debug_test.txt 写入今天的日期
3. 读取 /tmp/debug_test.txt 验证内容
告诉我完成情况"""
    print(f"用户输入: {user_input}\n")

    try:
        result = await kimi.soul._turn(Message(role="user", content=user_input))
        print(f"\n✓ 测试完成")
        print(f"  停止原因: {result.stop_reason}")
        print(f"  步数: {result.step_count}")
        if result.final_message:
            text = result.final_message.extract_text()
            print(f"  最终回复: {text[:500]}...")
    except Exception as e:
        print(f"❌ 错误: {e}")
        import traceback
        traceback.print_exc()

    print()
    print("="*80)
    print("所有测试完成！")
    print("="*80)


async def test_kosong_step():
    """测试 Kosong 框架的单步执行"""
    import kosong
    from kimi_cli.llm import LLM
    from kimi_cli.config import Config

    print("\n" + "="*80)
    print("Kosong 框架单步测试 - Kosong Step Testing")
    print("="*80 + "\n")

    # 加载配置
    config = Config.load()

    if config.llm is None:
        print("❌ 错误: LLM 未配置")
        return

    # 创建 LLM
    llm = await LLM.create(config.llm)

    if llm is None:
        print("❌ 错误: 无法创建 LLM")
        return

    print(f"✓ 使用 LLM: {llm.chat_provider.model_name}")
    print()


def main():
    """主函数"""
    import argparse

    parser = argparse.ArgumentParser(description="Kimi CLI 工具调用测试脚本")
    parser.add_argument(
        "--mode",
        choices=["full", "direct", "step"],
        default="full",
        help="测试模式: full=完整CLI, direct=直接工具调用, step=Kosong框架步骤"
    )
    parser.add_argument(
        "--llm-only",
        action="store_true",
        help="仅测试 LLM 连接，不执行工具调用"
    )

    args = parser.parse_args()

    if args.mode == "direct":
        asyncio.run(test_tool_calls_directly())
    elif args.mode == "step":
        asyncio.run(test_kosong_step())
    else:
        # 完整 CLI 模式
        sys.argv = ["kimi", "--print"]
        sys.stdin = StringIO("""请完成以下任务：
1. 读取 /Users/thosor/Desktop/kimi-cli/pyproject.toml 文件
2. 告诉我项目名称和版本
这会触发工具调用
""")
        from kimi_cli.cli import cli
        sys.exit(cli())


if __name__ == "__main__":
    main()

