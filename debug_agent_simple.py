#!/usr/bin/env python
"""
最简单的 Agent 调试脚本
直接创建 KimiCLI 实例并运行一次对话
"""
import asyncio
import sys
from pathlib import Path

# 添加 src 到 Python 路径
src_path = Path(__file__).parent / "src"
sys.path.insert(0, str(src_path))


async def debug_agent():
    """调试 Agent 的异步函数"""
    from kimi_cli.app import KimiCLI
    from kimi_cli.config import load_config
    from kaos.path import KaosPath

    print("🔧 加载配置...")
    config = await load_config()

    print("🔧 创建 KimiCLI 实例...")
    work_dir = KaosPath.cwd()
    app = await KimiCLI.create(
        work_dir=work_dir,
        config=config,
    )

    print("✅ Agent 已创建，开始处理输入...")
    print("=" * 80)

    # 🔴 在 kimisoul.py:239 添加断点，程序会在这里停下
    user_input = "请用一句话介绍你自己"

    # 直接调用 soul.run() 处理输入
    await app.soul.run(user_input)

    print("=" * 80)
    print("✅ 处理完成！")


if __name__ == "__main__":
    asyncio.run(debug_agent())

