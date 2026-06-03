#!/usr/bin/env python
"""
Debug script for Kimi CLI
直接在 PyCharm 中右键此文件 → Debug 'debug_kimi' 即可调试

模式选项：
1. 修改 USER_INPUT 来改变测试内容
2. 设置 TEST_MODE 来选择测试场景
"""
import sys
from pathlib import Path
from io import StringIO

# 添加 src 到 Python 路径
src_path = Path(__file__).parent / "src"
sys.path.insert(0, str(src_path))

# ============== 测试配置 ==============
# 可选的测试场景
class TestMode:
    # 基础功能测试
    INTRO = "请用一句话介绍你自己"

    # 文件操作测试
    READ_FILE = "请读取 /Users/thosor/Desktop/kimi-cli/debug_kimi.py 文件的前 20 行，告诉我文件的用途"

    # Shell 命令测试
    SHELL_CMD = "请执行 `ls -la /Users/thosor/Desktop/kimi-cli | head -10` 命令，告诉我目录结构"

    # 工具调用链式测试（这会触发多步推理）
    TOOL_CHAIN = """请完成以下任务：
1. 读取 /Users/thosor/Desktop/kimi-cli/pyproject.toml 文件
2. 告诉我项目名称和版本
3. 在 /tmp/test_result.txt 写入你的发现
4. 读取 /tmp/test_result.txt 验证写入成功
这会触发多个工具调用和多步推理"""

    # 多工具并行测试
    MULTI_TOOLS = """请同时：
1. 执行 `uname -a` 命令
2. 读取 /etc/os-release 文件（如果存在）
帮助我了解系统信息"""

# 选择要测试的模式（修改这里改变测试内容）
TEST_MODE = TestMode.TOOL_CHAIN

# ============== 命令行配置 ==============
sys.argv = [
    "kimi",
    "--print",           # 使用 print 模式（非交互式）
]

# 模拟 stdin 输入
sys.stdin = StringIO(TEST_MODE + "\n")

# 导入并运行 CLI
from kimi_cli.cli import cli

if __name__ == "__main__":
    print("=" * 80)
    print("测试模式:", TEST_MODE[:50] + "..." if len(TEST_MODE) > 50 else TEST_MODE)
    print("=" * 80)
    print()
    sys.exit(cli())

