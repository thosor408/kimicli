# Wire Server 调试指南

本指南介绍如何在 IDE 调试环境中测试 WireServer 的 stdio 通信。

## 两种方案对比

| 方案 | 文件 | 优点 | 使用场景 |
|------|------|------|---------|
| **方案1：Debug客户端** | `debug_wire_client.py` | 完全可控，支持交互 | 功能测试，协议调试 |
| **方案2：stdin重定向** | `run_wire_debug.sh/.bat` | 简单快速，类似生产 | 快速验证，集成测试 |

---

## 方案1：Debug 客户端（推荐用于开发）

### 特点
- ✅ 完全模拟 JSON-RPC 客户端
- ✅ 实时显示消息收发
- ✅ 支持自定义输入
- ✅ 完整的错误日志

### 使用方法

#### 1. 创建新 session 并运行

```bash
cd /Users/thosor/Desktop/kimi-cli
python debug_wire_client.py
```

输出示例：
```
[INFO] Creating new session...
[INFO] Created session_id: 550e56f6-8ff8-4ea8-9d9f-588f9f245a0e

[DEBUG] Starting worker subprocess with session_id=550e56f6-8ff8-4ea8-9d9f-588f9f245a0e
[DEBUG] User input: 你好，请帮我分析一下当前文件夹的结构

[→ SEND] Initialize message
         {"jsonrpc": "2.0", "id": "msg-1", "method": "initialize", "params": {...}}

[← RECV #1] initialize
            {...}

[→ SEND] Run message
         {"jsonrpc": "2.0", "id": "msg-2", "method": "run", "params": {...}}

[← RECV #2] TurnBegin
            {...}
...
```

#### 2. 使用指定的 session ID

```bash
python debug_wire_client.py 550e56f6-8ff8-4ea8-9d9f-588f9f245a0e
```

#### 3. 自定义用户输入

```bash
python debug_wire_client.py -i "写一个快速排序算法"
```

#### 4. 完整的命令参数

```bash
python debug_wire_client.py --help

# 输出：
# usage: debug_wire_client.py [-h] [-i INPUT] [-d WORK_DIR] [session_id]
#
# Debug Wire server with simulated client
#
# positional arguments:
#   session_id            Session ID (will create new if not provided)
#
# optional arguments:
#   -h, --help            show this help message and exit
#   -i INPUT, --input INPUT
#                         User input to send
#   -d WORK_DIR, --work-dir WORK_DIR
#                         Work directory
```

### 在 IDE 中配置调试

#### PyCharm/WebStorm 配置

1. **创建 Python Run Configuration**
   - 名称：`Debug Wire Client`
   - Script path：`debug_wire_client.py`
   - Parameters：`-i "你的问题"`
   - Working directory：`/Users/thosor/Desktop/kimi-cli`

2. **运行调试**
   - 按 `Shift+F10` 或点击 Run 按钮
   - 在 Run 窗口看到实时日志

3. **设置断点**
   - 在 `debug_wire_client.py` 的关键行设置断点
   - 在 IDE 中调试消息发送和接收逻辑

#### VSCode 配置

在 `.vscode/launch.json` 中添加：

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

---

## 方案2：stdin 重定向（快速验证）

### 特点
- ✅ 模拟真实的管道通信
- ✅ 快速简单
- ✅ 更接近生产环境
- ✅ 支持批量测试

### 使用方法

#### 1. Linux/macOS - 使用 bash 脚本

```bash
cd /Users/thosor/Desktop/kimi-cli

# 默认使用 test_wire_input.jsonl 创建新 session
bash run_wire_debug.sh

# 指定 session ID
bash run_wire_debug.sh 550e56f6-8ff8-4ea8-9d9f-588f9f245a0e

# 使用自定义输入文件
bash run_wire_debug.sh 550e56f6-8ff8-4ea8-9d9f-588f9f245a0e my_input.jsonl
```

#### 2. Windows - 使用 bat 脚本

```cmd
cd C:\Users\thosor\Desktop\kimi-cli

REM 默认使用 test_wire_input.jsonl 创建新 session
run_wire_debug.bat

REM 指定 session ID
run_wire_debug.bat 550e56f6-8ff8-4ea8-9d9f-588f9f245a0e

REM 使用自定义输入文件
run_wire_debug.bat 550e56f6-8ff8-4ea8-9d9f-588f9f245a0e my_input.jsonl
```

#### 3. 直接使用 Python 和 stdin 重定向

```bash
cat test_wire_input.jsonl | python -m kimi_cli.web.runner.worker 550e56f6-8ff8-4ea8-9d9f-588f9f245a0e
```

### 自定义输入文件

编辑 `test_wire_input.jsonl`（或创建新文件）：

```jsonl
{"jsonrpc": "2.0", "id": "init-1", "method": "initialize", "params": {"client_name": "debug", "capabilities": {"supports_question": true}}}
{"jsonrpc": "2.0", "id": "run-1", "method": "run", "params": {"user_input": "写一个Python程序"}}
```

**注意**：每行必须是一个完整的 JSON 对象

### 在 IDE 中配置调试

#### PyCharm/WebStorm 配置

1. **创建 Shell Script Run Configuration**
   - 名称：`Debug Wire Stdin`
   - Script text：
     ```bash
     bash run_wire_debug.sh
     ```
   - Working directory：`/Users/thosor/Desktop/kimi-cli`

2. **运行**
   - 按 `Shift+F10` 运行

#### 或者使用 Python 配置

在 `.vscode/launch.json` 中：

```json
{
    "name": "Debug Wire Stdin",
    "type": "python",
    "request": "launch",
    "module": "kimi_cli.web.runner.worker",
    "console": "integratedTerminal",
    "args": ["550e56f6-8ff8-4ea8-9d9f-588f9f245a0e"],
    "cwd": "${workspaceFolder}",
    "preLaunchTask": "prepare_input_file"
}
```

---

## JSON-RPC 消息格式

### Initialize 消息（必需）

```json
{
    "jsonrpc": "2.0",
    "id": "unique-id",
    "method": "initialize",
    "params": {
        "client_name": "my-client",
        "capabilities": {
            "supports_question": true,
            "supports_approval": true
        }
    }
}
```

### Run 消息

```json
{
    "jsonrpc": "2.0",
    "id": "unique-id",
    "method": "run",
    "params": {
        "user_input": "你的问题或任务"
    }
}
```

### Cancel 消息

```json
{
    "jsonrpc": "2.0",
    "id": "unique-id",
    "method": "cancel",
    "params": {}
}
```

### 更多消息类型

参考 `src/kimi_cli/wire/jsonrpc.py` 中的消息定义

---

## 常见问题

### Q1: 怎么看到详细的调试日志？

**方案1：**
```bash
python debug_wire_client.py -i "问题" 2>&1 | tee debug.log
```

**方案2：**
日志会输出到 `~/.kimi/logs/kimi.log`

### Q2: 子进程输出丢失了怎么办？

**方案1：**
- 输出应该实时显示在控制台
- 如果看不到，检查 stderr task 是否正常运行

**方案2：**
- 检查输入文件格式是否正确（必须是 JSONL）
- 检查 session ID 是否存在

### Q3: 怎么单步调试 wire server？

1. 在 `src/kimi_cli/wire/server.py` 中设置断点
2. 使用方案1运行 debug 客户端
3. IDE 会在断点处暂停
4. 查看变量和调用栈

### Q4: 怎么测试超时和错误情况？

编辑 `test_wire_input.jsonl`，添加无效消息：

```jsonl
{"invalid": "json"}
{"jsonrpc": "2.0", "id": "bad", "method": "invalid_method"}
{"jsonrpc": "2.0", "id": "init", "method": "initialize", "params": {}}
```

### Q5: 怎么持续交互而不是一次性输入？

使用方案1，它支持持续的消息交互。或者使用 netcat：

```bash
nc localhost 5000 < test_wire_input.jsonl
```

---

## 性能分析和故障排除

### 用方案1测试响应时间

```python
import time

# 在 debug_wire_client.py 中修改
start = time.time()
proc.stdin.write(...)
# ... 等待响应 ...
elapsed = time.time() - start
print(f"Response time: {elapsed:.2f}s")
```

### 用方案2测试大量消息

创建包含 1000 条消息的输入文件：

```bash
python -c "
import json
for i in range(1000):
    msg = {
        'jsonrpc': '2.0',
        'id': f'msg-{i}',
        'method': 'run',
        'params': {'user_input': f'任务{i}'}
    }
    print(json.dumps(msg, ensure_ascii=False))
" > large_input.jsonl

bash run_wire_debug.sh session_id large_input.jsonl
```

---

## 进阶用法

### 与 pytest 集成

```python
import pytest
import asyncio
from debug_wire_client import run_debug_client

@pytest.mark.asyncio
async def test_wire_server():
    await run_debug_client("test-session", "test input")
```

### 记录回放

```bash
# 方案1会自动保存到 wire.jsonl
# 之后可以用 replay 功能查看
python debug_wire_client.py replay session_id
```

---

## 快速参考

### 方案1：快速开始

```bash
python debug_wire_client.py -i "你的问题"
```

### 方案2：快速开始

```bash
bash run_wire_debug.sh
```

### 调试技巧

1. 在 `src/kimi_cli/wire/server.py::_read_loop` 设置断点
2. 在 `src/kimi_cli/soul/kimisoul.py::_agent_loop` 设置断点
3. 观察 Wire 消息的流向

---

更多信息请参考：
- `src/kimi_cli/wire/server.py` - WireServer 实现
- `src/kimi_cli/soul/__init__.py` - run_soul 逻辑
- `src/kimi_cli/wire/jsonrpc.py` - JSON-RPC 消息定义

