#!/usr/bin/env python
"""
测试单个工具的调用
用法: python test_single_tool.py <tool_name> "<args_json>"

示例:
  python test_single_tool.py read_file '{"path": "/etc/hostname"}'
  python test_single_tool.py bash '{"command": "uname -a"}'
  python test_single_tool.py write_file '{"path": "/tmp/test.txt", "contents": "hello"}'
"""
import sys
import asyncio
import json
from pathlib import Path

# 添加 src 到 Python 路径
src_path = Path(__file__).parent / "src"
sys.path.insert(0, str(src_path))

# 添加 packages 到 Python 路径
packages_path = Path(__file__).parent / "packages"
sys.path.insert(0, str(packages_path))


async def test_tool(tool_name: str, args_json: str):
    """测试单个工具"""
    from kimi_cli.app import KimiCLI
    from kimi_cli.soul.toolset import KimiToolset
    import json

    print(f"\n{'='*80}")
    print(f"Testing Tool: {tool_name}")
    print(f"{'='*80}\n")

    # 创建 Kimi CLI 实例
    kimi = await KimiCLI.create()
    toolset = kimi.soul._agent.toolset

    # 找到工具
    tool = None
    for t in toolset.tools:
        if t.name == tool_name:
            tool = t
            break

    if tool is None:
        print(f"❌ 工具 '{tool_name}' 未找到")
        print(f"\n可用工具:")
        for t in toolset.tools:
            print(f"  - {t.name}")
        return

    print(f"✓ 找到工具: {tool_name}")
    print(f"  描述: {tool.description}")
    print(f"  参数: {tool.function.parameters}")
    print()

    # 解析参数
    try:
        args = json.loads(args_json)
    except json.JSONDecodeError as e:
        print(f"❌ JSON 解析失败: {e}")
        print(f"   输入: {args_json}")
        return

    print(f"📥 输入参数:")
    for key, value in args.items():
        if isinstance(value, str) and len(value) > 50:
            print(f"  {key}: {value[:50]}...")
        else:
            print(f"  {key}: {value}")
    print()

    # 调用工具
    print("🔄 执行工具...\n")
    try:
        # 直接调用工具实现
        handler = tool.function.handler
        if asyncio.iscoroutinefunction(handler):
            result = await handler(**args)
        else:
            result = handler(**args)

        print("✓ 工具执行成功")
        print(f"\n📤 返回结果:")

        if isinstance(result, str):
            # 打印字符串结果
            if len(result) > 500:
                print(result[:500])
                print(f"\n... (总共 {len(result)} 字符)")
            else:
                print(result)
        else:
            # 打印其他类型结果
            print(result)

    except Exception as e:
        print(f"❌ 工具执行失败:")
        print(f"  错误类型: {type(e).__name__}")
        print(f"  错误信息: {e}")
        import traceback
        traceback.print_exc()

    print(f"\n{'='*80}\n")


def main():
    if len(sys.argv) < 2:
        print(__doc__)
        print("\n可用工具:")

        # 快速列出可用工具
        sys.argv = ["test_single_tool.py", "help"]
        asyncio.run(show_tools())
        return

    tool_name = sys.argv[1]

    if tool_name == "help":
        asyncio.run(show_tools())
        return

    # 获取参数，如果没有提供则为空 JSON 对象
    args_json = sys.argv[2] if len(sys.argv) > 2 else "{}"

    asyncio.run(test_tool(tool_name, args_json))


async def show_tools():
    """列出所有可用工具"""
    from kimi_cli.app import KimiCLI

    kimi = await KimiCLI.create()
    toolset = kimi.soul._agent.toolset

    print("\n可用工具列表:")
    print(f"{'='*80}\n")

    for tool in toolset.tools:
        print(f"📌 {tool.name}")
        print(f"   {tool.description}")
        if tool.function.parameters:
            print(f"   参数: {json.dumps(tool.function.parameters, indent=6)}")
        print()


if __name__ == "__main__":
    main()

