================================================================================
                    Wire Server 调试环境 - 安装完成！
================================================================================

你现在有一套完整的调试工具可用于测试 WireServer stdio 通信。

📦 已为你创建的文件：
================================================================================

1. debug_wire_client.py (6.6K)
   - 方案1：完整的 Debug 客户端
   - 支持：消息交互、自定义输入、实时日志显示
   - 推荐用于：功能开发和单步调试

2. run_wire_debug.sh (2.2K)
   - 方案2：Linux/macOS 启动脚本
   - 支持：stdin 重定向、自动 session 创建
   - 推荐用于：快速验证、集成测试

3. run_wire_debug.bat (2.1K)
   - 方案2：Windows 启动脚本
   - 支持：stdin 重定向、自动 session 创建
   - 推荐用于：Windows 用户快速验证

4. quick_debug.py (2.0K)
   - 统一启动器
   - 用法：python quick_debug.py [client|stdin|both]

5. test_wire_input.jsonl (321B)
   - 测试输入数据模板
   - 包含：initialize 消息、run 消息示例

6. DEBUG_WIRE_GUIDE.md (8.3K)
   - 完整的调试文档
   - 包含：详细说明、配置方法、常见问题

7. WIRE_DEBUG_QUICK_START.md (6.3K)
   - 快速开始指南
   - 包含：3 秒开始、IDE 配置、技巧

8. .idea_launch_config_template.json (2.2K)
   - PyCharm/WebStorm IDE 配置模板

================================================================================
🚀 快速开始（选一个运行）
================================================================================

【方案1：Debug 客户端】（推荐开发时使用）
  cd /Users/thosor/Desktop/kimi-cli
  python debug_wire_client.py -i "你的问题"

【方案2：stdin 重定向】（推荐测试时使用）
  cd /Users/thosor/Desktop/kimi-cli
  bash run_wire_debug.sh              # macOS/Linux
  run_wire_debug.bat                  # Windows

【快速启动】
  python quick_debug.py client -i "问题"
  python quick_debug.py stdin

================================================================================
🔧 IDE 配置（5 分钟）
================================================================================

PyCharm/WebStorm:
  1. 打开 Run → Edit Configurations
  2. 点击 + 添加新配置
  3. 选择 Python
  4. 名称：Debug Wire Client
     Script: debug_wire_client.py
     Parameters: -i "你的问题"
     Working dir: /Users/thosor/Desktop/kimi-cli
  5. 点击 Apply 和 OK
  6. 按 Shift+F10 运行

VSCode:
  1. 打开 .vscode/launch.json
  2. 添加以下配置：
  {
      "name": "Debug Wire Client",
      "type": "python",
      "request": "launch",
      "program": "${workspaceFolder}/debug_wire_client.py",
      "console": "integratedTerminal",
      "args": ["-i", "你的问题"],
      "cwd": "${workspaceFolder}"
  }
  3. 按 F5 运行

================================================================================
📚 文件说明
================================================================================

快速开始指南：
  开始这里 → WIRE_DEBUG_QUICK_START.md

完整文档：
  详细内容 → DEBUG_WIRE_GUIDE.md

文件位置：
  /Users/thosor/Desktop/kimi-cli/

测试数据：
  编辑 → test_wire_input.jsonl

================================================================================
✨ 主要特性
================================================================================

【方案1：Debug 客户端】
  ✓ 完全可控的消息交互
  ✓ 实时显示所有收发消息
  ✓ 自动 session 创建
  ✓ 支持单步调试
  ✓ 详细的错误日志

【方案2：stdin 重定向】
  ✓ 模拟真实的管道通信
  ✓ 快速简单
  ✓ 接近生产环境
  ✓ 支持批量测试
  ✓ Windows/macOS/Linux 兼容

================================================================================
🎯 常见用法
================================================================================

1. 快速测试
   python debug_wire_client.py -i "hello"

2. 使用指定 session
   python debug_wire_client.py 550e56f6-8ff8-4ea8-9d9f-588f9f245a0e

3. 自定义输入文件
   # 编辑 my_input.jsonl
   bash run_wire_debug.sh session_id my_input.jsonl

4. 在 IDE 中调试
   - 设置断点
   - 运行 Debug Wire Client
   - 按需单步执行

5. 查看日志
   tail -f ~/.kimi/logs/kimi.log

================================================================================
🐛 故障排除
================================================================================

问题：找不到 session
解决：不提供 session_id，脚本会自动创建

问题：stdin 无法读取
解决：确保 test_wire_input.jsonl 文件存在且为有效 JSONL

问题：IDE 看不到输出
解决：勾选"启动时打开运行/调试工具窗口"

问题：Windows 脚本失败
解决：使用 PowerShell 而不是 cmd.exe

详细问题排除：
  见 DEBUG_WIRE_GUIDE.md 中的"常见问题"部分

================================================================================
📖 下一步
================================================================================

1. 阅读：WIRE_DEBUG_QUICK_START.md（3 分钟）
2. 运行：python debug_wire_client.py（1 分钟）
3. 配置：在 IDE 中添加 Run Configuration（5 分钟）
4. 调试：设置断点并单步执行（开始开发！）

================================================================================
💡 建议
================================================================================

• 先用方案1探索：更灵活，支持交互
• 再用方案2验证：更接近生产
• 保存成功配置：为每个场景创建 jsonl 文件
• 查看实时日志：用 tail -f 命令

================================================================================
📞 需要帮助？
================================================================================

完整文档：
  → 打开 DEBUG_WIRE_GUIDE.md

快速开始：
  → 打开 WIRE_DEBUG_QUICK_START.md

代码位置：
  → src/kimi_cli/wire/server.py
  → src/kimi_cli/soul/kimisoul.py

================================================================================

                            祝你调试愉快！🎉

================================================================================

