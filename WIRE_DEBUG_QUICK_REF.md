# Wire 通信调试快速参考

## 🚀 一键启动调试

```bash
# 运行完整流程演示（带日志）
python debug_wire_flow.py

# 或在 PyCharm 中
# 右键 debug_wire_flow.py → Debug 'debug_wire_flow'
```

## 🔍 关键断点位置速查

### 1️⃣ CLI 启动
```
文件: src/kimi_cli/cli/__init__.py
行号: ~710 (main() 或 cli() 函数)
查看: sys.argv
```

### 2️⃣ KimiCLI 创建
```
文件: src/kimi_cli/app.py
行号: ~30-50 (KimiCLI.create())
查看: config, llm, soul, runtime
```

### 3️⃣ 会话和 Wire 文件
```
文件: src/kimi_cli/app.py
行号: ~60-70 (Session.create())
查看: session.wire_file 路径
输出: ~/.kimi/sessions/<hash>/<session-id>/wire.jsonl
```

### 4️⃣ Shell UI 创建
```
文件: src/kimi_cli/ui/shell/__init__.py
行号: ~35-50 (Shell.__init__())
查看: soul, available_slash_commands
```

### 5️⃣ 用户输入
```
文件: src/kimi_cli/ui/shell/__init__.py
行号: ~85-100 (Shell.run())
查看: user_input 值
```

### 6️⃣ 执行 Soul 命令
```
文件: src/kimi_cli/ui/shell/__init__.py
行号: ~218-250 (Shell.run_soul_command())
查看: cancel_event, run_soul() 参数
```

### 7️⃣ Wire 创建
```
文件: src/kimi_cli/soul/__init__.py
行号: ~176 (wire = Wire(...))
查看: wire 对象, file_backend
行号: ~177 (_current_wire.set(wire))
查看: ContextVar 设置
行号: ~180 (ui_task = create_task(...))
查看: UI 循环任务
```

### 8️⃣ Soul 执行和消息发送
```
文件: src/kimi_cli/soul/kimisoul.py
行号: ~241 (wire_send(TurnBegin(...)))
行号: ~261 (await self._turn(...))
行号: ~263 (wire_send(TurnEnd()))
查看: 消息内容
```

### 9️⃣ UI 消息接收
```
文件: src/kimi_cli/ui/shell/visualize.py
行号: ~80-150 (visualize())
查看: msg = await wire.receive()
```

### 🔟 Wire 关闭
```
文件: src/kimi_cli/soul/__init__.py
行号: ~208-209 (wire.shutdown(), await wire.join())
查看: 清理过程
```

---

## 📊 在调试器中观察这些变量

在 PyCharm 的 Variables 面板中查看：

```python
# Wire 对象结构
wire
├─ _raw_queue: WireMessageQueue
├─ _merged_queue: WireMessageQueue
├─ _soul_side: WireSoulSide
└─ _recorder: WireRecorder

# Soul 对象结构
soul
├─ _agent: Agent
├─ _runtime: Runtime
├─ _context: Context
└─ _steer_queue: asyncio.Queue

# 消息内容
msg
├─ type: str (消息类型)
└─ 根据类型有不同的字段
   ├─ TurnBegin: user_input
   ├─ StepBegin: n (步数)
   ├─ TextPart: text
   ├─ StatusUpdate: context_usage, token_usage
   └─ ...
```

---

## 📈 流程图速记

```
CLI 启动
  ↓
解析参数 (sys.argv)
  ↓
KimiCLI.create()
  ├─ config, llm, session, soul
  └─ wire_file = ~/.kimi/sessions/.../wire.jsonl
  ↓
Shell UI 创建
  ↓
交互循环 (prompt)
  ↓
用户输入
  ↓
Shell.run_soul_command()
  ↓
run_soul(soul, input, visualize_fn, cancel_event)
  ├─ wire = Wire(file_backend=wire_file)
  ├─ _current_wire.set(wire)
  ├─ ui_task = create_task(visualize_fn(wire))
  ├─ soul_task = create_task(soul.run(input))
  ├─ await asyncio.wait([soul_task, cancel_task])
  └─ wire.shutdown()
  ↓
Soul 和 UI 并行运行
  ├─ Soul: wire_send() 发送消息
  └─ UI: wire.receive() 接收并显示
  ↓
完成，返回结果
```

---

## 🎯 快速调试步骤

### 步骤 1: 查看日志
```bash
python debug_wire_flow.py 2>&1 | grep "Wire Message"
```

### 步骤 2: 设置单个关键断点
- 在 `src/kimi_cli/soul/__init__.py` 行 176 设置断点
- 这是 Wire 创建的地方

### 步骤 3: 逐步执行
- F9 (或 Fn+F9): 继续到下一个断点
- F10: 单步执行
- F11: 进入函数

### 步骤 4: 观察消息
- 在 Console 中查看 Wire 消息输出
- 在 Variables 面板观察 wire 对象

### 步骤 5: 查看持久化文件
```bash
# 查看 Wire 消息文件
cat ~/.kimi/sessions/*/*/wire.jsonl | jq '.'

# 或使用 grep 过滤
cat ~/.kimi/sessions/*/*/wire.jsonl | grep "TurnBegin"
```

---

## 💡 常用命令

### 追踪消息流
```bash
# 运行并保存日志
python debug_wire_flow.py > /tmp/wire_debug.log 2>&1

# 查看关键消息
grep "Wire Message" /tmp/wire_debug.log

# 统计消息类型
grep "Type:" /tmp/wire_debug.log | sort | uniq -c
```

### 分析 Wire 文件
```bash
# 查看所有消息
cat ~/.kimi/sessions/*/*/wire.jsonl | jq '.'

# 查看消息类型
cat ~/.kimi/sessions/*/*/wire.jsonl | jq '.type' | sort | uniq -c

# 查看 Turn 消息
cat ~/.kimi/sessions/*/*/wire.jsonl | jq 'select(.type == "TurnBegin")'
```

### 比对 Context 文件
```bash
# Context 文件位置
cat ~/.kimi/sessions/*/*/context.jsonl | jq '.'

# Wire 和 Context 都有消息记录
# Wire: 完整的事件流（包括 UI 事件）
# Context: 对话消息历史
```

---

## 🔧 在代码中添加调试点

### 方法 1: 使用 breakpoint()
```python
# 在源代码中添加
def wire_send(msg: WireMessage) -> None:
    breakpoint()  # 调试器会在这里停止
    wire.soul_side.send(msg)
```

### 方法 2: 添加日志
```python
import logging
logger = logging.getLogger(__name__)

def wire_send(msg: WireMessage) -> None:
    logger.debug(f"Sending Wire message: {type(msg).__name__}")
    wire.soul_side.send(msg)
```

### 方法 3: 使用条件断点
在 PyCharm 中右键断点 → Edit
```
Condition: isinstance(msg, TurnBegin)
```

---

## 📝 调试检查清单

- [ ] 理解 CLI 启动流程
- [ ] 找到 wire_file 的路径
- [ ] 在 Wire 创建处设置断点
- [ ] 观察 Soul 和 UI 任务创建
- [ ] 追踪第一条 Wire 消息（TurnBegin）
- [ ] 观察 Soul 中的 wire_send() 调用
- [ ] 观察 UI 中的 wire.receive() 调用
- [ ] 查看 Wire 消息文件的内容
- [ ] 验证消息顺序正确
- [ ] 理解 merge=False 的效果

---

## 🚨 常见问题

### Q: Wire 文件在哪里？
A: `~/.kimi/sessions/<work-dir-hash>/<session-id>/wire.jsonl`

### Q: 如何查看 Wire 消息？
A:
```bash
# 方法 1: 查看文件
cat ~/.kimi/sessions/*/*/wire.jsonl | jq '.'

# 方法 2: 运行调试脚本
python debug_wire_flow.py

# 方法 3: 在 Console 中查看日志输出
```

### Q: Soul 和 UI 是并行的吗？
A: 是的，都在 `asyncio.create_task()` 中运行，由事件循环调度

### Q: 怎样停止 Wire 通信？
A: Wire.shutdown() 会关闭所有队列，导致接收任务 QueueShutDown 异常

### Q: 消息顺序是什么？
A:
1. TurnBegin (turn 开始)
2. StepBegin (step 开始)
3. 各种内容和状态消息
4. TurnEnd (turn 结束)

---

## 📚 相关文件

- **Wire 核心**: `src/kimi_cli/wire/__init__.py`
- **Wire 类型**: `src/kimi_cli/wire/types.py`
- **Soul 端**: `src/kimi_cli/soul/__init__.py` (run_soul 函数)
- **UI 端**: `src/kimi_cli/ui/shell/visualize.py`
- **调试工具**: `debug_wire_flow.py` (本脚本)

---

## 🎓 学习资源

1. 首先读: `Wire 协议详解 - 从 Soul 到 UI 的通信机制`（前面的详细讲解）
2. 然后看: `debug_wire_flow.py` 中的断点列表
3. 最后练: 在 PyCharm 中设置断点并执行

祝你调试愉快！✨

