# 🐛 Kimi CLI Agent 调试指南

## 快速开始

### 方法 1: 命令行调试 (推荐新手)

```bash
# 1. 运行带断点的调试脚本
cd /Users/thosor/Desktop/kimi-cli
uv run python examples/custom-kimi-soul/debug_with_breakpoints.py

# 2. 在断点处按以下键操作:
# - n (next): 执行下一行
# - s (step): 进入函数内部
# - c (continue): 继续到下一个断点
# - p 变量名: 打印变量
# - l (list): 查看代码
# - q (quit): 退出
```

### 方法 2: VS Code 图形化调试 (推荐熟手)

1. 在 VS Code 中打开项目
2. 打开调试面板 (⌘+⇧+D 或 Ctrl+Shift+D)
3. 选择 "🔍 Debug Agent with Breakpoints"
4. 按 F5 启动调试
5. 在代码中点击行号左侧添加断点

---

## 核心调试点

### 1. Agent 入口 - `run()` 方法

**位置**: `src/kimi_cli/soul/kimisoul.py:237`

**关键变量**:
```python
user_input          # 用户输入
user_message        # 包装后的 Message 对象
text_input          # 提取的文本内容
```

**断点位置**:
```python
async def run(self, user_input: str | list[ContentPart]):
    # 🔴 在这里打断点
    await self._runtime.oauth.ensure_fresh(self._runtime)
    wire_send(TurnBegin(user_input=user_input))
```

---

### 2. Turn 准备 - `_turn()` 方法

**位置**: `src/kimi_cli/soul/kimisoul.py:265`

**关键变量**:
```python
user_message        # 用户消息
self._runtime.llm   # LLM 实例
self._context       # 对话上下文
```

**断点位置**:
```python
async def _turn(self, user_message: Message) -> TurnOutcome:
    # 🔴 检查 LLM 是否配置
    if self._runtime.llm is None:
        raise LLMNotSet()

    # 🔴 创建检查点
    await self._checkpoint()

    # 🔴 添加消息到上下文
    await self._context.append_message(user_message)
```

---

### 3. Agent 循环 - `_agent_loop()` 方法

**位置**: `src/kimi_cli/soul/kimisoul.py:357`

**关键变量**:
```python
step_no             # 当前步数
max_steps           # 最大步数限制
self._steer_queue   # Steer 消息队列
```

**断点位置**:
```python
async def _agent_loop(self) -> TurnOutcome:
    # 🔴 循环开始
    step_no = 0
    while step_no < max_steps:
        step_no += 1

        # 🔴 执行单步
        step_outcome = await self._step()

        # 🔴 检查是否完成
        if step_outcome is not None:
            break
```

---

### 4. 单步执行 - `_step()` 方法

**位置**: `src/kimi_cli/soul/kimisoul.py:478`

**关键变量**:
```python
result              # LLM 返回结果
result.tool_calls   # 工具调用列表
results             # 工具执行结果
```

**断点位置**:
```python
async def _step(self) -> StepOutcome | None:
    # 🔴 调用 LLM
    result = await kosong.step(
        chat_provider=self._runtime.llm.chat_provider,
        messages=self._context.messages,
        toolset=self._agent.toolset,
    )

    # 🔴 等待工具执行
    results = await result.tool_results()

    # 🔴 添加结果到上下文
    await self._grow_context(result, results)
```

---

### 5. 工具调用 - `KimiToolset.handle()`

**位置**: `src/kimi_cli/soul/toolset.py:200`

**关键变量**:
```python
tool_call           # 工具调用对象
tool                # 工具实例
arguments           # 工具参数
```

**断点位置**:
```python
def handle(self, tool_call: ToolCall) -> HandleResult:
    # 🔴 查找工具
    tool = self._tool_instances.get(tool_call.name)

    # 🔴 创建异步任务
    async def _call():
        ret = await tool.call(tool_call.arguments)
        return ToolResult(...)

    return asyncio.create_task(_call())
```

---

## 调试场景

### 场景 1: 查看 Agent 如何决定调用工具

```python
# 在 _step() 方法中打断点
async def _step(self):
    result = await kosong.step(...)  # 🔴 断点

    # 查看 LLM 返回的工具调用
    print(f"工具调用数量: {len(result.tool_calls)}")
    for tc in result.tool_calls:
        print(f"  - {tc.name}: {tc.arguments}")
```

### 场景 2: 查看工具执行过程

```python
# 在 toolset.py 的 handle() 中打断点
def handle(self, tool_call: ToolCall):
    tool = self._tool_instances.get(tool_call.name)  # 🔴 断点
    print(f"调用工具: {tool_call.name}")
    print(f"参数: {tool_call.arguments}")
```

### 场景 3: 查看 Context 增长

```python
# 在 _grow_context() 中打断点
async def _grow_context(self, result, tool_results):
    # 🔴 断点
    print(f"添加前消息数: {len(self._context.messages)}")
    await self._context.append_message(...)
    print(f"添加后消息数: {len(self._context.messages)}")
```

---

## 实用调试命令

### pdb/ipdb 命令速查

```bash
# 导航命令
n          # next - 执行下一行
s          # step - 进入函数
c          # continue - 继续执行
r          # return - 执行到函数返回
unt N      # until - 执行到第 N 行

# 查看命令
l          # list - 显示代码
ll         # longlist - 显示完整函数
w          # where - 显示调用栈
bt         # backtrace - 完整调用栈

# 变量命令
p expr     # print - 打印表达式
pp expr    # pretty print - 漂亮打印
a          # args - 显示函数参数
whatis var # 显示变量类型

# 断点命令
b N        # break - 在第 N 行设置断点
b func     # 在函数设置断点
cl         # clear - 清除断点
disable    # 禁用断点
enable     # 启用断点

# 其他
h          # help - 帮助
q          # quit - 退出
!stmt      # 执行 Python 语句
```

---

## 查看关键数据结构

### 查看 Runtime

```python
(Pdb) p soul._runtime.builtin_args
BuiltinSystemPromptArgs(
    KIMI_NOW='2026-03-09 ...',
    KIMI_WORK_DIR='/Users/thosor/Desktop/kimi-cli',
    ...
)

(Pdb) p soul._runtime.llm
LLM(provider=<Provider>, model='kimi-for-coding', ...)
```

### 查看 Context

```python
(Pdb) p len(soul._context.messages)
5

(Pdb) p [m.role for m in soul._context.messages]
['system', 'user', 'assistant', 'tool', 'assistant']

(Pdb) p soul._context.messages[-1].content
"我是 Kimi，一个由月之暗面科技开发的 AI 助手..."
```

### 查看工具列表

```python
(Pdb) p [t.name for t in soul._agent.toolset.tools]
['Think', 'ReadFile', 'WriteFile', 'Shell', ...]

(Pdb) p soul._agent.toolset.tools[0]
Think(name='Think', description='...', ...)
```

### 查看工具调用

```python
(Pdb) p result.tool_calls
[ToolCall(id='call_123', name='ReadFile', arguments={'path': 'README.md'})]

(Pdb) p tool_results[0].return_value
ToolOk(output='# Kimi CLI\n...', message='100 lines read...')
```

---

## 常见问题排查

### 问题 1: 为什么 Agent 没有调用工具?

**调试步骤**:
1. 在 `_step()` 中打断点
2. 检查 `result.tool_calls` 是否为空
3. 检查 LLM 的系统提示是否包含工具描述
4. 检查用户输入是否明确需要工具

```python
(Pdb) p len(result.tool_calls)
0  # 没有工具调用

(Pdb) p result.message.content
"根据我的知识，Python 是..."  # LLM 直接回答了
```

### 问题 2: 工具执行失败

**调试步骤**:
1. 在 `toolset.handle()` 中打断点
2. 检查工具参数是否正确
3. 单步进入 `tool.call()` 查看错误

```python
(Pdb) p tool_call.arguments
{'path': '/invalid/path'}  # 路径错误

(Pdb) s  # 进入 tool.call()
(Pdb) n  # 执行到错误行
```

### 问题 3: Context 增长过快

**调试步骤**:
1. 在 `_grow_context()` 中打断点
2. 检查每次添加的消息大小
3. 检查是否触发压缩

```python
(Pdb) p len(str(result.message.content))
5000  # 消息很长

(Pdb) p self._context.token_count
50000  # 接近上限
```

---

## 高级调试技巧

### 1. 条件断点

```python
# 只在特定条件下暂停
import pdb

if tool_call.name == "Shell":
    pdb.set_trace()  # 只在调用 Shell 工具时断点
```

### 2. 日志调试

```python
# 在关键位置添加日志
from loguru import logger

logger.debug(f"Step {step_no}: {len(result.tool_calls)} tool calls")
logger.info(f"Context size: {self._context.token_count} tokens")
```

### 3. 打印调试

```python
# 简单的打印调试
print(f"🔍 [DEBUG] tool_call: {tool_call.name}")
print(f"🔍 [DEBUG] arguments: {tool_call.arguments}")
```

---

## 完整调试流程示例

```bash
# 1. 启动调试
cd /Users/thosor/Desktop/kimi-cli
uv run python examples/custom-kimi-soul/debug_with_breakpoints.py

# 2. 在断点 1 (配置加载)
(Pdb) p config.default_model
'kimi-for-coding'
(Pdb) c  # 继续

# 3. 在断点 2 (KimiCLI 创建)
(Pdb) p [t.name for t in soul._agent.toolset.tools]
['Think', 'ReadFile', 'WriteFile', 'Shell', ...]
(Pdb) c  # 继续

# 4. 在断点 3 (用户输入)
(Pdb) p user_input
'请用一句话介绍你自己'
(Pdb) s  # 进入 soul.run()

# 5. 在 run() 内部
(Pdb) n  # 执行到 _turn()
(Pdb) s  # 进入 _turn()

# 6. 在 _turn() 内部
(Pdb) n  # 执行到 _agent_loop()
(Pdb) s  # 进入 _agent_loop()

# 7. 在循环中
(Pdb) p step_no
1
(Pdb) n  # 执行到 _step()
(Pdb) s  # 进入 _step()

# 8. 查看 LLM 调用结果
(Pdb) n  # 执行 kosong.step()
(Pdb) p len(result.tool_calls)
0  # 无工具调用
(Pdb) p result.message.content[:100]
'我是 Kimi，一个由月之暗面科技开发的 AI 助手...'
```

---

## 下一步

1. **运行调试脚本**: 熟悉断点和调试命令
2. **修改断点位置**: 在感兴趣的地方添加断点
3. **追踪执行流程**: 理解 Agent 的决策过程
4. **查看数据结构**: 理解 Context、Runtime、Agent 的关系

祝你调试顺利! 🚀

