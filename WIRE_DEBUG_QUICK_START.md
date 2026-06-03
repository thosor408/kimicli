# Wire Server 调试 - 快速开始

你现在有两种完整的调试方案可用！

## 📦 已创建的文件

```
/Users/thosor/Desktop/kimi-cli/
├── debug_wire_client.py          ← 方案1：Debug客户端
├── run_wire_debug.sh             ← 方案2：shell脚本 (Linux/macOS)
├── run_wire_debug.bat            ← 方案2：batch脚本 (Windows)
├── quick_debug.py                ← 统一启动器
├── test_wire_input.jsonl         ← 测试输入数据
├── DEBUG_WIRE_GUIDE.md           ← 详细文档
└── WIRE_DEBUG_QUICK_START.md     ← 本文件
```

---

## 🚀 快速开始（3 秒开始调试）

### 方案1：Debug 客户端（完全可控）

```bash
cd /Users/thosor/Desktop/kimi-cli
python debug_wire_client.py -i "你的问题"
```

**输出示例：**
```
[INFO] Creating new session...
[INFO] Created session_id: 550e56f6-8ff8-4ea8-9d9f-588f9f245a0e

[DEBUG] Starting worker subprocess...

[→ SEND] Initialize message
[← RECV #1] initialize response

[→ SEND] Run message
[← RECV #2] TurnBegin
[← RECV #3] MessagePartEvent
...
```

### 方案2：stdin 重定向（模拟真实）

#### Linux/macOS：
```bash
cd /Users/thosor/Desktop/kimi-cli
bash run_wire_debug.sh
```

#### Windows：
```cmd
cd C:\Users\thosor\Desktop\kimi-cli
run_wire_debug.bat
```

### 统一启动器：

```bash
# 启动 Debug 客户端
python quick_debug.py client -i "问题"

# 启动 stdin 模式
python quick_debug.py stdin

# 查看帮助
python quick_debug.py help
```

---

## 🔧 在 IDE 中配置调试

### PyCharm/WebStorm

1. 打开 **Run → Edit Configurations**

2. 点击 **+** 添加新配置

3. **方案1 配置（Debug客户端）：**
   ```
   Name: Debug Wire Client
   Script path: debug_wire_client.py
   Parameters: -i "你的问题"
   Working directory: /Users/thosor/Desktop/kimi-cli
   ```

4. **方案2 配置（stdin模式）：**
   ```
   Name: Debug Wire Stdin
   Module name: kimi_cli.web.runner.worker
   Parameters: 550e56f6-8ff8-4ea8-9d9f-588f9f245a0e
   Working directory: /Users/thosor/Desktop/kimi-cli
   ```

5. 点击 **Apply** 和 **OK**

6. 按 `Shift+F10` 运行调试

### VSCode

1. 打开 `.vscode/launch.json`

2. 添加配置：
```json
{
    "name": "Debug Wire Client",
    "type": "python",
    "request": "launch",
    "program": "${workspaceFolder}/debug_wire_client.py",
    "console": "integratedTerminal",
    "args": ["-i", "你的问题"],
    "cwd": "${workspaceFolder}"
}
```

3. 按 `F5` 运行

---

## 📊 对比选择

| 需求 | 推荐 | 命令 |
|------|------|------|
| **快速测试功能** | 方案1 | `python debug_wire_client.py` |
| **模拟生产环境** | 方案2 | `bash run_wire_debug.sh` |
| **单步调试代码** | 方案1 | 在IDE中运行+设置断点 |
| **批量测试** | 方案2 | 准备多个 jsonl 文件 |
| **交互式调试** | 方案1 | 自定义 user_input 参数 |
| **性能测试** | 方案2 | 创建大量测试数据 |

---

## 🎯 常见用法

### 1. 测试特定功能

```bash
# 测试 approval 流程
python debug_wire_client.py -i "请执行一个需要批准的操作"

# 测试工具调用
python debug_wire_client.py -i "写一个Python程序"

# 测试上下文
python debug_wire_client.py -i "前面的对话中我说了什么"
```

### 2. 使用特定的 session

```bash
# 继续上次的对话
python debug_wire_client.py 550e56f6-8ff8-4ea8-9d9f-588f9f245a0e
```

### 3. 自定义输入数据

编辑 `test_wire_input.jsonl`：

```jsonl
{"jsonrpc": "2.0", "id": "1", "method": "initialize", "params": {"client_name": "debug"}}
{"jsonrpc": "2.0", "id": "2", "method": "run", "params": {"user_input": "你的问题"}}
```

然后运行：
```bash
bash run_wire_debug.sh session_id test_wire_input.jsonl
```

---

## 🐛 调试技巧

### 设置断点

1. 在代码中设置断点：
   - `src/kimi_cli/wire/server.py::_read_loop()` - 读取消息
   - `src/kimi_cli/wire/server.py::_dispatch_msg()` - 分发消息
   - `src/kimi_cli/soul/kimisoul.py::_agent_loop()` - agent 循环

2. 运行方案1 client
3. IDE 会在断点处暂停
4. 查看变量和堆栈跟踪

### 观察实时日志

日志文件位置：`~/.kimi/logs/kimi.log`

```bash
# 实时查看日志
tail -f ~/.kimi/logs/kimi.log

# 或者在另一个终端运行
while true; do clear && tail -20 ~/.kimi/logs/kimi.log; sleep 1; done
```

### 追踪消息流

方案1会自动打印所有消息：

```
[→ SEND] Initialize message  ← agent 发送初始化请求
[← RECV #1] initialize       ← 服务器返回初始化响应
[← RECV #2] TurnBegin        ← 开始一个 turn
[← RECV #3] MessagePartEvent ← LLM生成的文本
...
```

---

## ✅ 验证清单

运行此命令验证一切正常：

```bash
# 1. 检查文件是否存在
ls -lh debug_wire_client.py run_wire_debug.sh test_wire_input.jsonl

# 2. 测试方案1
python debug_wire_client.py -i "测试" 2>&1 | head -20

# 3. 测试方案2（需要Ctrl+C停止）
timeout 5 bash run_wire_debug.sh || true
```

预期输出：
- ✅ 文件都存在
- ✅ 看到 `[→ SEND]` 和 `[← RECV]` 消息
- ✅ 没有错误异常

---

## 📚 更多资源

详细文档：
- [`DEBUG_WIRE_GUIDE.md`](./DEBUG_WIRE_GUIDE.md) - 完整使用指南
- [`src/kimi_cli/wire/server.py`](./src/kimi_cli/wire/server.py) - WireServer 实现
- [`src/kimi_cli/wire/jsonrpc.py`](./src/kimi_cli/wire/jsonrpc.py) - JSON-RPC 消息定义

---

## 🆘 问题排查

| 问题 | 解决方案 |
|------|---------|
| **找不到 session** | 运行时不提供 session_id，脚本会自动创建 |
| **stdin 无法读取** | 确保 `test_wire_input.jsonl` 文件存在且格式正确 |
| **IDE 看不到输出** | 勾选 "启动时打开运行/调试工具窗口" |
| **超时错误** | 增加 `asyncio.wait_for()` 的超时时间 |
| **Windows 脚本失败** | 使用 PowerShell 而不是 cmd.exe |

---

## 💡 建议

1. **先用方案1探索**：Debug 客户端更灵活，支持交互
2. **后用方案2验证**：stdin 模式更接近生产
3. **设置IDE快捷键**：在 IDE 中配置快捷运行
4. **保存成功的输入**：为每个测试场景创建 jsonl 文件

---

## 下一步

✨ 现在你可以：

- ✅ 调试 WireServer 的 stdio 通信
- ✅ 单步执行代码
- ✅ 查看消息流
- ✅ 测试各种场景
- ✅ 记录交互过程

**祝你调试愉快！** 🎉

如有问题，查看 [`DEBUG_WIRE_GUIDE.md`](./DEBUG_WIRE_GUIDE.md) 获取详细帮助。

