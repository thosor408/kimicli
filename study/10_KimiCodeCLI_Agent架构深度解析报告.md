# Kimi Code CLI — Agent 架构深度解析报告

> 本报告对照"Agent 项目深挖"文章的五大维度，逐一分析 kimi-cli 是如何在工程实践中实现这些概念的。

---

## 一、整体架构：Planner → Executor → Memory → Tool 在 kimi-cli 中的对应

文章描述的四层架构在 kimi-cli 中有清晰的映射关系：

| 通用概念 | kimi-cli 中的对应 | 核心文件 |
| --- | --- | --- |
| **Planner** | `KimiSoul._turn` + LLM（Kimi/Moonshot）自身负责任务理解与拆解 | `src/kimi_cli/soul/kimisoul.py` |
| **Executor** | `KimiSoul._agent_loop` + `kosong.step()` 循环调用工具 | `packages/kosong/src/kosong/__init__.py` |
| **Memory** | `Context`（带文件持久化的对话历史 + 检查点机制） | `src/kimi_cli/soul/context.py` |
| **Tool** | `KimiToolset` + 15 个内置工具 + MCP 动态工具 | `src/kimi_cli/soul/toolset.py`, `src/kimi_cli/tools/` |

### 1.1 核心执行流程

kimi-cli 的核心执行流程是一个典型的 **ReAct 循环**（Reason → Act → Observe → Repeat）：

```Shell
用户输入 (KimiSoul.run)
     ↓
[Planner] _turn → 系统提示 + 用户消息 追加到 Context
     ↓
[Executor] _agent_loop → 进入循环
     ↓
   _step:
    ├── 1. kosong.step() → 调用 LLM（Reason）
    ├── 2. toolset.handle(tool_call) → 执行工具（Act）
    ├── 3. tool_results() → 等待结果（Observe）
    ├── 4. _grow_context() → 更新 Memory（记忆）
    └── 5. 判断是否继续（no_tool_calls → 停止）
     ↓
最终输出（wire_send → UI 展示）
```

核心代码在 `kimisoul.py` 的 `_step` 方法中体现得最为完整：

```Python
async def _step(self) -> StepOutcome | None:
    result = await kosong.step(
        chat_provider,
        self._agent.system_prompt,
        self._agent.toolset,
        self._context.history,
        on_message_part=wire_send,
        on_tool_result=wire_send,
    )
    results = await result.tool_results()
    await self._grow_context(result, results)
```

### 1.2 Planner：任务理解不在代码侧，而是在 Prompt 侧

kimi-cli **没有单独的 Planner 模块**，这是其架构特色。Planner 的职责完全交给了 LLM 本身，通过精心设计的系统提示（`src/kimi_cli/agents/default/system.md`）来引导模型自主拆解任务。内置的 `SetTodoList` 工具则让 LLM 的规划过程可见化：

```Python
# SetTodoList 工具让 LLM 的规划状态持久化并展示给用户
class SetTodoList(CallableTool2[Params]):
    """LLM 通过调用此工具来显式管理任务列表，实现 Planner 职责"""
```

同样，`Think` 工具也是 Planner 功能的体现——允许 LLM 在调用前显式"思考"，对应 Chain-of-Thought 思维链：

```Python
# Think 工具：让 LLM 有一个"思考"槽，不产生输出但支持推理过程
class Think(CallableTool2[Params]):
    async def __call__(self, params: Params) -> ToolReturnValue:
        return ToolOk(output="", message="Thought logged.")
```

### 1.3 Memory：双层持久化设计

`Context` 实现了文章中描述的"短期记忆"，并通过文件后端实现了跨会话的"中期记忆"：

```Shell
┌─────────────────────────────────────────────┐
│  短期记忆（内存）                              │
│  self._history: list[Message]                │
│  当前对话的完整消息序列                         │
└──────────────────┬──────────────────────────┘
                   │ 追加写入
                   ▼
┌─────────────────────────────────────────────┐
│  中期记忆（文件持久化）                         │
│  self._file_backend: Path (JSONL)            │
│  每条消息序列化为一行 JSON                      │
│  支持跨会话恢复                                │
└──────────────────┬──────────────────────────┘
                   │ Token 超限触发
                   ▼
┌─────────────────────────────────────────────┐
│  压缩机制 (SimpleCompaction)                  │
│  LLM 生成历史摘要 → 替换旧消息                  │
│  保留最近 max_preserved_messages 条           │
└─────────────────────────────────────────────┘
```

---

## 一（续）、整体架构 — Planner/Memory/Tool 详解

### 1.4 Tool：依赖注入 + 动态加载的扩展体系

工具系统采用了**依赖注入**模式，通过分析构造函数参数自动注入依赖：

```Python
@staticmethod
def _load_tool(tool_path: str, dependencies: dict[type, Any]) -> ToolType:
    module_name, class_name = tool_path.rsplit(":", 1)
    module = importlib.import_module(module_name)
    tool_cls = getattr(module, class_name)
    args = []
    for param in inspect.signature(tool_cls).parameters.values():
        if param.kind == inspect.Parameter.KEYWORD_ONLY:
            break
        args.append(dependencies[param.annotation])
    return tool_cls(*args)
```

**依赖字典**（在 `load_agent` 中构建）：

```Python
tool_deps = {
    KimiToolset: toolset,
    Runtime: runtime,
    Config: runtime.config,
    Approval: runtime.approval,
    LaborMarket: runtime.labor_market,
    Environment: runtime.environment,
    # ... 等 8 种依赖类型
}
```

例如 `Shell` 只需声明 `__init__(self, approval: Approval, env: Environment)`，框架自动注入。

---

## 二、多 Agent 交互：三种模式的实现

文章描述了三种多 Agent 交互模式，kimi-cli 对它们有不同程度的实现：

### 2.1 模式一：Orchestrator + Sub-agent ✅ 主要模式

kimi-cli 的 `LaborMarket` + `Task` 工具正是这种模式的工程实现：

```Shell
           [KimiSoul (Orchestrator)]
          /           |            \
   [Fixed Sub-A]  [Fixed Sub-B]  [Dynamic Sub-C]
   (YAML 定义)    (YAML 定义)    (运行时创建)
```

**LaborMarket — 子 Agent 注册中心**：

```Python
class LaborMarket:
    def __init__(self):
        self.fixed_subagents: dict[str, Agent] = {}
        self.fixed_subagent_descs: dict[str, str] = {}
        self.dynamic_subagents: dict[str, Agent] = {}
    
    @property
    def subagents(self) -> Mapping[str, Agent]:
        return {**self.fixed_subagents, **self.dynamic_subagents}
```

**Task 工具 — 调度子 Agent 执行任务**：

```Python
class Task(CallableTool2[Params]):
    async def __call__(self, params: Params) -> ToolReturnValue:
        agent = self._labor_market.subagents[params.subagent_name]
        return await self._run_subagent(agent, params.prompt)
```

**固定 vs 动态子 Agent 的关键区别**：

| 维度 | 固定子 Agent | 动态子 Agent |
| --- | --- | --- |
| 定义方式 | YAML `subagents` 字段 | `CreateSubagent` 工具运行时创建 |
| LaborMarket | **独立**（`copy_for_fixed_subagent()`） | **共享**父级（`copy_for_dynamic_subagent()`） |
| 上下文 | 完全隔离 | 完全隔离 |
| 持久化 | 每次启动自动加载 | 保存在 session state 中跨会话恢复 |
| 工具集 | 独立加载 | 共享父级 Toolset |

### 2.2 模式二：共享 Memory ✅ 部分实现

kimi-cli 的上下文管理策略是**隔离为主、通信为辅**：

子 Agent 执行完成后，只有**最终文本摘要**返回给父 Agent，而非完整对话历史。这有效避免了上下文膨胀：

```Python
async def _run_subagent(self, agent, prompt):
    final_response = context.history[-1].extract_text(sep="\n")
    # 如果回复太短(<200字符)，自动续写
    if len(final_response) < 200 and n_attempts_remaining > 0:
        await run_soul(soul, CONTINUE_PROMPT, ...)
    return ToolOk(output=final_response)
```

### 2.3 模式三：消息总线 ⚠️ 部分实现

kimi-cli **没有独立的消息总线**，但通过 **Wire** 架构实现了类似的事件流。关键设计：**审批消息直接穿透到根层级**，不被子 Agent 阻塞：

```Python
def _super_wire_send(msg: WireMessage) -> None:
    if isinstance(msg, ApprovalRequest | ApprovalResponse | ToolCallRequest | QuestionRequest):
        # 审批请求直接发到根 Wire（绕过子 Agent 层级）
        super_wire.soul_side.send(msg)
        return
    # 其他消息包装为 SubagentEvent
    event = SubagentEvent(task_tool_call_id=current_tool_call_id, event=msg)
    super_wire.soul_side.send(event)
```

---

## 三、Skill 生成：三种方式的体现

### 3.1 预定义技能库 ✅ 完整实现

kimi-cli 的 **Standard Skill** 就是预定义技能库。每个 Skill 是一个包含 `SKILL.md` 的目录：

```Markdown
---
name: my-skill
description: Does something useful
type: standard
---
技能指令内容（作为用户消息注入给 LLM）...
```

Skill 的发现和加载路径（按优先级叠加）：

```Shell
1. 内置 Skills     → src/kimi_cli/skills/           (随产品发布)
2. 用户级 Skills   → ~/.config/agents/skills/        (个人技能)
3. 项目级 Skills   → <workdir>/.agents/skills/       (团队共享)
```

### 3.2 LLM 动态生成代码 ✅ 通过 CreateSubagent 实现

文章描述的"LLM 根据任务需求动态生成并执行代码"在 kimi-cli 中通过 `CreateSubagent` 工具实现——LLM 根据任务需要"生成"一个专业化的 Agent 角色，然后委托给它：

```Python
# 创建专业化子 Agent
CreateSubagent(
    name="data-analyst",
    system_prompt="You are a data analysis expert. Use shell and file tools to process data."
)
# 调度执行
Task(subagent_name="data-analyst", prompt="分析 /data/sales.csv 中的趋势")
```

此外，`Shell` 工具直接支持 LLM 动态生成并执行代码（通过 bash/python 命令），但有**审批机制保障安全**。

### 3.3 Voyager 风格的 Skill 自动提炼 ❌ 未实现

kimi-cli **没有实现** Voyager 风格的"执行成功后自动抽象为可复用 Skill"机制。但架构上已具备基础：动态 Subagent 可跨会话持久化、Skill 系统支持多层目录发现。

理论上的扩展方向：**LLM 完成复杂任务后，自动将成功路径提炼为 Skill 并写入 **`**.agents/skills/**`** 目录**。

---

## 四、检索机制

### 4.1 代码搜索 — Grep 工具

kimi-cli 的 `Grep` 工具本质上是 **ripgrep (rg)** 的封装，对应文章中 BM25 的关键词精确匹配：

```Python
class Grep(CallableTool2[Params]):
    """
    参数:
    - pattern: 正则表达式
    - path: 搜索路径
    - output_mode: content | files_with_matches | count_matches
    """
    # 底层引擎: ripgrep (rg)，首次使用时自动从 CDN 下载二进制文件
```

### 4.2 语义搜索 ⚠️ 有限实现

kimi-cli **没有**内置向量检索或 Rerank 机制。替代方案：

- **SearchWeb 工具** — 使用 Moonshot Search API 进行网络语义搜索
- **FetchURL 工具** — 抓取网页内容，支持 trafilatura 正文提取

### 4.3 对照文章的"混合检索 + Rerank 三段式"

| 文章描述 | kimi-cli 对应 | 实现程度 |
| --- | --- | --- |
| 向量检索（语义相似） | SearchWeb（外部 API） |  |
| BM25（关键词匹配） | Grep（ripgrep 正则） | ✅ 本地实现 |
| Rerank 精排 | 无 | ❌ 未实现 |
| RAG 注入 Prompt | LLM 上下文窗口 | ✅ 隐式（Context 自身） |

**差异分析**：kimi-cli 定位为**代码工程 Agent** 而非知识问答 Agent，因此不需要向量知识库。代码搜索场景中，ripgrep 的精确匹配远比向量检索有效。

---

## 五、多 Agent vs 单 Agent：kimi-cli 的实践验证

### 5.1 上下文隔离 — 解决 Token 窗口限制

文章说"各 Agent 独立上下文，整体可扩展"，kimi-cli 的实现完美印证：

```Python
async def _run_subagent(self, agent, prompt):
    # 子 Agent 使用全新的 Context 文件
    subagent_context_file = await self._get_subagent_context_file()
    context = Context(file_backend=subagent_context_file)  # 空白历史！
    soul = KimiSoul(agent, context=context)
    await run_soul(soul, prompt, _ui_loop_fn, asyncio.Event())
```

主 Agent 只需要维护一个简短的"子任务结果摘要"，而不是子 Agent 的完整对话历史。这**成倍扩展了有效上下文空间**。

### 5.2 并行分解 — 当前为串行，架构支持并行

kimi-cli 目前通过 `kosong.step()` 串行处理工具调用，但 **kosong 框架本身支持并行工具调用**：

```Python
async def step(...) -> StepResult:
    async def on_tool_call(tool_call: ToolCall):
        tool_calls.append(tool_call)
        result = toolset.handle(tool_call)  # 立即返回 Future，不阻塞
        tool_result_futures[tool_call.id] = result
    
    # LLM 一次返回多个 tool_calls → 全部并行启动
    # 最后 await tool_results() 统一等待
```

### 5.3 专业分工 — Agent Spec 继承体系

kimi-cli 通过 YAML Spec 的 `extend` 机制实现角色专业化，继承机制允许子 Agent 专注特定领域：

```Python
class AgentSpec(BaseModel):
    extend: str | None = None    # 继承基础 Agent
    tools: list[str] | Inherit   # 可覆盖或沿用工具集
    exclude_tools: list[str]     # 可排除特定工具
```

### 5.4 容错性 — 多层保护机制

| 保护层 | 实现 | 对应代码 |
| --- | --- | --- |
| 工具审批 | 用户可拒绝任何工具调用 | `approval.py` |
| 最大步数限制 | 防止无限循环 | `MaxStepsReached` 异常 |
| 上下文压缩 | 自动防止 Token 溢出 | `compaction.py` |
| D-Mail 回滚 | 可回退到任意检查点 | `context.revert_to()` |
| 工具调用拒绝 | 返回 `ToolRejectedError` | `toolset.py` |

---

## 六、kimi-cli 独有的创新设计

文章未涉及但 kimi-cli 独有的架构创新：

### 6.1 D-Mail — "来自未来的消息"

借鉴《命运石之门》概念，允许 Agent 向过去的自己发消息并回滚时间线：

```Shell
当前状态 (checkpoint 5)
    ↓
Agent 发现方向错误
    ↓
SendDMail(checkpoint_id=3, message="不要用方案A，用方案B")
    ↓
BackToTheFuture 异常
    ↓
Context 回滚到 checkpoint 3
    ↓
注入 D-Mail 消息："来自未来：不要用方案A，用方案B"
    ↓
Agent 从 checkpoint 3 重新出发
```

这是文章中"容错性"的高级实现——不仅能在失败时重试，还能**携带经验回滚**。

### 6.2 Flow Skill — 声明式工作流

Skill 系统支持 `flow` 类型，通过 Mermaid 流程图定义多步骤工作流。Flow 运行时由 `FlowRunner` 执行，支持 `task`（执行 Agent 循环）和 `decision`（LLM 选择分支）两种节点类型。这对应文章中 LangGraph 的"有向图状态机"思路，但更加轻量。

### 6.3 依赖注入工具加载

所有工具通过构造函数参数类型自动注入依赖，无需手动装配：

```Python
# 声明即配置：Shell 需要 Approval 和 Environment
class Shell(CallableTool2[Params]):
    def __init__(self, approval: Approval, env: Environment):
        # 框架自动注入

# Think 不需要任何依赖
class Think(CallableTool2[Params]):
    # 无 __init__，无注入
```

---

## 七、system.md 的 Planner 设计深度解析

前面六章从整体架构视角看了 kimi-cli 如何实现 Planner/Executor/Memory/Tool 的分层。这一章专门深入 `src/kimi_cli/agents/default/system.md`，解读它作为"隐式 Planner"的完整设计逻辑。

### 7.1 整体思路：System Prompt 即"隐式 Planner"

传统 Agent 框架（如 LangGraph）会有一个单独的 Planner 模块负责任务分解。kimi-cli 的设计哲学是：把 Planner 逻辑直接"烤进"系统提示，让 LLM 的 Reasoning 能力本身就扮演 Planner 角色。

`system.md` 是一个 Jinja2 模板，每次启动时由 `_load_system_prompt()` 渲染成最终系统提示：

```Python
def _load_system_prompt(
    path: Path, args: dict[str, str], builtin_args: BuiltinSystemPromptArgs
) -> str:
    system_prompt = path.read_text(encoding="utf-8").strip()
    env = JinjaEnvironment(
        variable_start_string="${",
        variable_end_string="}",
        undefined=StrictUndefined,
    )
    template = env.from_string(system_prompt)
    return template.render(asdict(builtin_args), **args)
```

渲染后注入的变量（`BuiltinSystemPromptArgs`）：

```Python
@dataclass(frozen=True, slots=True, kw_only=True)
class BuiltinSystemPromptArgs:
    KIMI_NOW: str              # 当前时间
    KIMI_WORK_DIR: KaosPath    # 工作目录
    KIMI_WORK_DIR_LS: str      # 目录文件列表
    KIMI_AGENTS_MD: str        # AGENTS.md 全文
    KIMI_SKILLS: str           # 可用 Skill 列表
    KIMI_ADDITIONAL_DIRS_INFO: str  # 额外目录信息
```

### 7.2 六大 Planner 模块拆解

#### 模块 1：身份定义 + 总目标

系统提示开头两句话就确立了全局约束："safely and efficiently"——这是后续所有规划行为的边界条件。`${ROLE_ADDITIONAL}` 是一个可扩展插槽，子 Agent（`sub.yaml`）通过这里注入角色差异化描述，告知子 Agent"你是被调度的，主控看不到你的过程，只看你最后的总结"，从而改变子 Agent 的输出规划策略。

#### 模块 2：工具使用策略——最关键的 Executor 指令

这段直接定义了 ReAct 循环的决策逻辑："多个不干涉的工具调用 → 并行"对应任务拆解后并行执行；"根据工具结果决定下一步"对应 Observe → Plan 循环；三选一决策（继续/完成/问用户）对应终止条件判断。

#### 模块 3：代码任务的差异化规划策略

这是针对编码场景的差异化任务分解模板。对于从零构建，步骤是需求理解 → 架构设计 → 制定计划 → 编写代码；对于 Bug 修复，步骤是查日志/测试 → 扫描代码 → 定位根因 → 修复；对于新功能，步骤是架构设计 → 最小侵入实现 → 新增测试；对于代码重构，步骤是找到所有调用点 → 仅修改接口变更处。关键约束 `Make MINIMAL changes` 是防止 Planner 过度规划的护栏。

#### 模块 4：研究任务的规划

对研究类任务注入"先规划再行动"的元指令。"Make plans before doing deep or wide research" 就是显式要求 LLM 在开始前输出规划步骤，可配合 `SetTodoList` 工具可视化。

#### 模块 5：运行时上下文注入——动态 World Model

这是 system.md 设计中最精妙的部分。`KIMI_WORK_DIR_LS` 在 `Runtime.create()` 中实时生成目录列表，`KIMI_AGENTS_MD` 将项目 `AGENTS.md` 全文嵌入系统提示，`KIMI_NOW` 提供当前时间。在规划之前，LLM 已经知道当前时间（用于时效性判断）、项目目录结构（用于决定去哪读文件）、项目编码规范（约束规划方向）——这构成了一个完整的动态 World Model。

```Python
ls_output, agents_md, environment = await asyncio.gather(
    list_directory(session.work_dir),   # 实时获取目录列表
    load_agents_md(session.work_dir),    # 读取 AGENTS.md
    Environment.detect(),               # 检测 OS/Shell/Python 环境
)
```

#### 模块 6：Skill 感知——能力目录

`KIMI_SKILLS` 在启动时扫描所有 Skill 并格式化注入，LLM 规划时知道"自己有哪些工具包可以用"，可以在任务拆解阶段主动选择 Skill。例如收到"帮我发 PR"时，规划步骤会变成：先读 `pull-request/SKILL.md` 了解流程，再按步骤执行。

### 7.3 Ultimate Reminders——规划质量护栏

系统提示最后 7 条 Ultimate Reminders 是防止规划出现典型失误的反模式约束。"Stay on track"防止任务漂移；"Never give more than wanted"防止过度规划；"Fact checking"防止基于幻觉做出错误规划；"Think twice before act"防止冲动执行；"Do not give up too early"防止遇到障碍就停；"Keep it stupidly simple"防止过度设计。

### 7.4 Sub-Agent 的差异化：sub.yaml 的巧妙设计

子 Agent 通过 `sub.yaml` 中的 `ROLE_ADDITIONAL` 参数注入到同一个 `system.md` 的插槽，同时通过 `exclude_tools` 排除了 `Task`、`CreateSubagent`、`SendDMail`、`SetTodoList`，防止子 Agent 再次分包或创建孙子 Agent，保持层级清晰。这个设计用同一套模板、通过参数差异同时支持主 Agent 和子 Agent 两种角色，极为优雅。

```YAML
version: 1
agent:
  extend: ./agent.yaml
  system_prompt_args:
    ROLE_ADDITIONAL: |
      You are now running as a subagent. All the `user` messages are sent by the main agent.
      The main agent cannot see your context, it can only see your last message when you finish
      the task. You need to provide a comprehensive summary on what you have done and learned
      in your final message.
  exclude_tools:
    - "kimi_cli.tools.multiagent:Task"
    - "kimi_cli.tools.multiagent:CreateSubagent"
    - "kimi_cli.tools.dmail:SendDMail"
    - "kimi_cli.tools.todo:SetTodoList"
```

### 7.5 整体 Planner 设计总结

```Shell
system.md 的层次化 Planner 结构:

┌─────────────────────────────────────────────────────────┐
│  Layer 1: 全局目标约束                                    │
│  "safely and efficiently" + Ultimate Reminders           │
│  → 所有规划行为的边界条件                                  │
├─────────────────────────────────────────────────────────┤
│  Layer 2: 动态世界模型（运行时注入）                        │
│  ${KIMI_NOW} + ${KIMI_WORK_DIR_LS} + ${KIMI_AGENTS_MD}  │
│  → 规划的"现实依据"，LLM 知道在什么环境里操作               │
├─────────────────────────────────────────────────────────┤
│  Layer 3: 任务类型差异化规划模板                           │
│  Coding (scratch/bugfix/feature/refactor)                │
│  Research (计划→搜索→处理→验证)                           │
│  → 不同任务类型的标准规划步骤                              │
├─────────────────────────────────────────────────────────┤
│  Layer 4: 工具使用与并行策略                              │
│  "parallel tool calls" + "3-outcome decision"            │
│  → Executor 的调度策略                                    │
├─────────────────────────────────────────────────────────┤
│  Layer 5: 能力扩展目录                                    │
│  ${KIMI_SKILLS} → 规划时可调用的额外 Skill                │
└─────────────────────────────────────────────────────────┘
```

核心设计理念：传统框架把 Planner 写成代码（if-else 决策树、图节点），kimi-cli 把 Planner 写成自然语言约束集合，然后把规划执行能力完全委托给 LLM 的推理引擎。这使得 Planner 逻辑极其灵活——修改一行 Markdown 就能改变规划行为，同时也依赖 LLM 的质量来保证规划效果。

---

## 八、两个关键实现细节的代码溯源

前面的分析都基于架构层面的推断。这一章直接从源码出发，精确回答两个具体问题。

### 8.1 工具结果是给 LLM 完整 context，还是仅告诉大模型 tool 结果？

答案：给 LLM 的是完整 context（包含历史所有消息 + 新的 tool 结果消息）。

代码链路分两步。第一步，`_grow_context` 把工具结果追加进 Context：

```Python
# src/kimi_cli/soul/kimisoul.py  544-565
async def _grow_context(self, result: StepResult, tool_results: list[ToolResult]):
    # 把工具结果转成 role="tool" 的 Message
    tool_messages = [tool_result_to_message(tr) for tr in tool_results]

    # 1. 先把本次 assistant 消息（含 tool_calls）写入历史
    await self._context.append_message(result.message)

    # 2. 再把所有 tool 结果消息写入历史
    await self._context.append_message(tool_messages)
```

第二步，下一轮 `_step` 调用 `kosong.step` 时，把完整历史全部传入：

```Python
# src/kimi_cli/soul/kimisoul.py  465-474
async def _run_step_once() -> StepResult:
    return await kosong.step(
        chat_provider,
        self._agent.system_prompt,
        self._agent.toolset,
        self._context.history,   # ← 完整历史！包含所有消息
        on_message_part=wire_send,
        on_tool_result=wire_send,
    )
```

`kosong.step` 内部注释也明确说明：`The message history will NOT be modified in this function.`（`packages/kosong/src/kosong/__init__.py:120`）。`kosong.step` 不修改历史，只负责这一轮调用；历史维护完全由上层的 `_grow_context` 负责。

最终发给 LLM 的完整消息序列结构如下：

```Shell
system_prompt（系统提示，每次都传，不在 history 里）
  ↓
[user]      "帮我写一个函数"
[assistant] <tool_call: ReadFile(path=xxx)>
[tool]      "文件内容: ..."          ← tool 结果消息（role="tool"）
[assistant] <tool_call: WriteFile(...)>
[tool]      "写入成功"
[assistant] "我已经完成了，以下是..."  ← 最终回复（无 tool_calls）
```

每次调用 LLM，system_prompt + 完整 history 全部发过去，LLM 看到的是完整对话上下文。

### 8.2 "继续/完成/问用户" 三选一，代码逻辑是什么？

这三个选项不是代码里的 if-else 判断，而是完全由 LLM 的输出隐式决定。代码只关心一件事：这次 LLM 有没有返回 `tool_calls`。

```Python
# src/kimi_cli/soul/kimisoul.py  459-542
async def _step(self) -> StepOutcome | None:
    result = await _kosong_step_with_retry()      # 调用 LLM
    results = await result.tool_results()          # 等待工具执行完
    await asyncio.shield(self._grow_context(result, results))  # 追加到 context

    # 情况A：有工具被拒绝 → 停止
    rejected = any(isinstance(r.return_value, ToolRejectedError) for r in results)
    if rejected:
        return StepOutcome(stop_reason="tool_rejected", ...)

    # 情况B：D-Mail 时间回滚 → 特殊处理
    if dmail := self._denwa_renji.fetch_pending_dmail():
        raise BackToTheFuture(...)

    # ★ 核心判断 ★
    if result.tool_calls:
        return None          # ← 有工具调用 → 返回 None → 外层循环 continue
    return StepOutcome(stop_reason="no_tool_calls", ...)  # ← 没工具调用 → 停止
```

外层循环根据 `_step` 的返回值决定是否继续：

```Python
# src/kimi_cli/soul/kimisoul.py  397-449
while True:
    step_no += 1
    if step_no > self._loop_control.max_steps_per_turn:
        raise MaxStepsReached(...)      # 步数超限强制停止

    step_outcome = await self._step()

    if step_outcome is not None:        # _step 返回了 StepOutcome → 停止循环
        has_steers = await self._consume_pending_steers()
        if step_outcome.stop_reason == "no_tool_calls" and has_steers:
            continue                    # 有实时指令注入，强制再跑一轮
        return TurnOutcome(
            stop_reason=step_outcome.stop_reason,
            ...
        )
    # step_outcome is None → 继续下一轮（LLM 还在调用工具）
```

三种情况的真实代码逻辑对应如下：system.md 里说的"继续处理任务"，对应 `result.tool_calls` 不为空，`_step` 返回 `None`，`while True` 继续下一轮；"告知用户完成/失败"，对应 `result.tool_calls` 为空（LLM 直接输出文字），`_step` 返回 `StepOutcome(stop_reason="no_tool_calls")`，退出循环；"向用户询问信息"，同样是 LLM 输出文字不调用工具，退出循环，最终文字由 UI 展示给用户。

值得注意的是："继续"还是"完成/问用户"，代码里判断的是同一个条件——`result.tool_calls` 是否为空。LLM "询问用户"和"告知完成"从代码视角看是完全一样的，都是没有 tool_calls 的纯文本输出，区别只在于 LLM 输出的文字内容。

```Shell
LLM 这一轮输出了 tool_calls？
        ├── YES → 执行工具 → grow_context → 下一轮 → 循环
        └── NO  → stop_reason="no_tool_calls" → 退出
                        │
                        └── LLM 输出的文字是"任务完成"还是"请问您想要..."？
                            → 代码不关心，全部 wire_send 给 UI 展示
```

---

## 九、"先规划再行动"在代码中的完整体现

这个机制由两层共同实现，缺一不可。

### 9.1 第一层：system.md 第 41-50 行——元指令层

```Markdown
# General Guidelines for Research and Data Processing

The user may ask you to research on certain topics, process or generate certain multimedia files. When doing such tasks, you must:

- Understand the user's requirements thoroughly, ask for clarification before you start if needed.
- Make plans before doing deep or wide research, to ensure you are always on track.
- Search on the Internet if possible, with carefully-designed search queries...
```

这里的 `Make plans before doing deep or wide research` 是一条纯自然语言约束，告诉 LLM "研究类任务开始前必须先规划"。但它只是一句话，LLM 如何"规划"？规划结果输出到哪里？这就需要第二层。

### 9.2 第二层：SetTodoList 工具——规划可视化载体

工具的描述文件 `set_todo_list.md` 就是 LLM 调用时看到的 `description`：

```Markdown
Update the whole todo list.

Todo list is a simple yet powerful tool to help you get things done. You typically want to use
this tool when the given task involves multiple subtasks/milestones, or, multiple tasks are given
in a single request. This tool can help you to break down the task and track the progress.

...

Abusing this tool to track too small steps will just waste your time and make your context messy.
For example, here are some cases you should not use this tool:

- When the user just simply ask you a question.
- When it only takes a few steps/tool calls to complete the task.
- When the user prompt is very specific and the only thing you need to do is brainlessly following
  the instructions.
```

工具实现本身极其简单：

```Python
# src/kimi_cli/tools/todo/__init__.py  20-33
class SetTodoList(CallableTool2[Params]):
    name: str = "SetTodoList"
    description: str = load_desc(Path(__file__).parent / "set_todo_list.md")

    async def __call__(self, params: Params) -> ToolReturnValue:
        items = [TodoDisplayItem(title=todo.title, status=todo.status) for todo in params.todos]
        return ToolReturnValue(
            is_error=False,
            output="",          # ← 给 LLM 的返回是空字符串！
            message="Todo list updated",
            display=[TodoDisplayBlock(items=items)]  # ← 只给 UI 展示
        )
```

关键细节：`output=""` — 工具对 LLM 的返回值是空的。`display` 字段只给 UI 渲染，不进入 LLM 的 context。这意味着 SetTodoList 是一个单向输出工具：LLM 写入规划状态 → UI 展示给用户看，但 LLM 自身下一轮并不会从工具返回值里"看到"任务列表，它对任务进度的感知完全依赖自身的推理和上下文历史。

### 9.3 两层协同工作的完整流程

```Shell
用户："帮我调研一下 Python 异步框架的现状并写报告"
          ↓
LLM 读到 system.md 中的规划指令
          ↓
LLM 第一步调用 SetTodoList:
  todos = [
    {title: "搜索主流异步框架", status: "pending"},
    {title: "对比各框架特性",   status: "pending"},
    {title: "撰写分析报告",    status: "pending"},
  ]
          ↓
工具执行 → output="" (LLM 收到空回复)
         → display=TodoDisplayBlock → UI 展示给用户看到任务列表
          ↓
LLM 继续执行任务，完成一项后再次调用 SetTodoList 更新状态:
  todos = [
    {title: "搜索主流异步框架", status: "done"},        ← 完成
    {title: "对比各框架特性",   status: "in_progress"},  ← 进行中
    {title: "撰写分析报告",    status: "pending"},
  ]
```

### 9.4 set_todo_list.md 的反滥用约束

工具描述里专门列出了不该用的场景（简单问答、只需几步就能完成的任务、指令非常具体只需照做的任务）。这是在工具描述层面限制 LLM 的规划行为——防止 LLM 对所有任务都走规划流程，避免过度规划浪费 context。这与 system.md 末尾 Ultimate Reminders 里的 "ALWAYS, keep it stupidly simple" 形成呼应：从两个不同层面（系统提示 + 工具描述）双重约束过度规划行为。

### 9.5 小结

"先规划再行动"不是一行代码控制的，而是 system.md（告诉 LLM 要规划）+ set_todo_list.md（告诉 LLM 怎么规划、什么时候不该规划）+ 工具实现（把规划结果展示给用户，output="" 不污染 LLM context）三者配合完成的。这是 kimi-cli "Planner 即 Prompt"设计哲学的最典型体现：把原本需要写成代码逻辑的规划控制，全部转化为自然语言约束和工具描述。

---

## 十、Tool 的 .md 与 Skill 的 .md：两种完全不同的加载机制

这两类 `.md` 文件都用 Markdown 格式书写，但加载时机、使用方式、在 context 中的位置完全不同。

### 10.1 Tool 的 .md：Python 启动时一次性读入内存

Tool 的 `.md`（如 `set_todo_list.md`）根本不是给 LLM "运行时读取"的，而是 Python 启动时就读进内存变成工具描述字符串。关键是 `load_desc` 这个函数：

```Python
# src/kimi_cli/tools/utils.py  18-30
def load_desc(path: Path, context: dict[str, object] | None = None) -> str:
    """Load a tool description from a file, rendered via Jinja2."""
    description = path.read_text(encoding="utf-8")
    env = Environment(...)
    template = env.from_string(description)
    return template.render(context or {})
```

它只是读文件、渲染模板、返回字符串，然后赋值给工具类的 `description` 字段：

```Python
# src/kimi_cli/tools/todo/__init__.py  20-22
class SetTodoList(CallableTool2[Params]):
    name: str = "SetTodoList"
    description: str = load_desc(Path(__file__).parent / "set_todo_list.md")
```

这行代码在类定义时（Python import 阶段）就执行了。`set_todo_list.md` 的内容早已经变成了 `description` 这个字符串，文件本身之后再也不会被碰。

### 10.2 description 字符串何时到 LLM 手里

每次调用 `kosong.step()` 时，`toolset.tools` 会把所有工具的 `name + description + parameters` 打包成 JSON Schema 发给 LLM——LLM 是在收到"工具列表"的时候读到这段描述的，而不是主动去读文件。发给 LLM 的工具定义格式如下：

```JSON
{
    "type": "function",
    "function": {
        "name": "SetTodoList",
        "description": "Update the whole todo list.\n\nTodo list is...",
        "parameters": {
            "type": "object",
            "properties": {
                "todos": { "..." : "..." }
            }
        }
    }
}
```

### 10.3 Skill 的 SKILL.md：LLM 运行时按需读取

与 Tool 的 `.md` 完全相反，Skill 的 `SKILL.md` 是按需延迟加载的详细指南。system.md 中的 `${KIMI_SKILLS}` 只注入了 Skill 的名称、路径和一句话描述，不包含全文。LLM 判断某个 Skill 可能有用时，会主动调用 `ReadFile` 工具去读 `SKILL.md` 的完整内容，读完后这些内容以 tool 消息的形式进入对话 context，LLM 才能看到详细操作指南。

### 10.4 两种 .md 的对比

| 对比维度 | Skill 的 SKILL.md | Tool 的 .md（如 set_todo_list.md） |
| --- | --- | --- |
| 内容作用 | 技能的详细操作指南 | 工具的 description 字段 |
| 何时被读 | LLM 主动调用 ReadFile 工具读取 | Python 启动时 load_desc() 一次性读入内存 |
| 谁来读 | LLM 运行时按需读 | Python 解释器，import 阶段 |
| 在 context 里的位置 | 用户消息里（LLM 读完后内容进 context） | 每次 LLM 调用的 tools 参数里（工具定义） |
| 大小限制 | 无硬限制（但会占 context） | 应尽量简短（每次 LLM 调用都要携带） |

### 10.5 小结

Tool 的 `.md` 是工具定义的一部分（description），程序启动时就加载好，LLM 每次调用都能看到它；Skill 的 `SKILL.md` 是按需延迟加载的详细指南，LLM 需要时才主动去读。两个 `.md` 碰巧都用了 Markdown 格式，但用途、加载时机、在系统中的角色完全不同——一个是"工具说明书随时携带"，另一个是"操作手册放在书架上用时去取"。

---

## 十一、Think 工具完整解析：故意为空的"思考槽"

### 11.1 完整代码只有 22 行

```Python
# src/kimi_cli/tools/think/__init__.py
from pathlib import Path
from typing import override

from kosong.tooling import CallableTool2, ToolOk, ToolReturnValue
from pydantic import BaseModel, Field

from kimi_cli.tools.utils import load_desc

class Params(BaseModel):
    thought: str = Field(description=("A thought to think about."))

class Think(CallableTool2[Params]):
    name: str = "Think"
    description: str = load_desc(Path(__file__).parent / "think.md", {})
    params: type[Params] = Params

    @override
    async def __call__(self, params: Params) -> ToolReturnValue:
        return ToolOk(output="", message="Thought logged")
```

工具描述（LLM 看到的 `description`，来自 `think.md`）只有一句话：`Use the tool to think about something. It will not obtain new information or change the database, but just append the thought to the log. Use it when complex reasoning or some cache memory is needed.`

### 11.2 Think 工具做了什么——答案是"什么都没做"

`__call__` 的实现只有一行：`return ToolOk(output="", message="Thought logged")`。`output=""` 返回给 LLM 的内容是空字符串；`message="Thought logged"` 是一条固定说明，包装进 `<system>` 标签后进入 context。没有任何 IO、没有存储、没有网络请求，传进来的 `thought` 参数甚至完全被丢弃。

### 11.3 那它有什么用？理解关键在这里

LLM 调用工具时，`thought` 参数本身会进入 context。来看调用一次 Think 工具后 context 里实际产生的消息：

```Shell
[assistant]
  content: ""
  tool_calls: [
    {
      id: "call_xxx",
      function: {
        name: "Think",
        arguments: '{"thought": "用户要求的是重构而非重写，我应该先读懂现有代码
                    再动手，否则可能破坏原有逻辑..."}'
      }
    }
  ]

[tool]
  tool_call_id: "call_xxx"
  content: "<system>Thought logged</system>"
```

LLM 的推理过程（`thought` 字符串）进入了 `assistant` 消息的 `tool_calls.arguments` 里，这部分在下一轮调用 LLM 时随完整 context 一起发回去。LLM 相当于把自己的"草稿纸"写进了消息历史。

### 11.4 对应 Chain-of-Thought 的哪个环节

标准 CoT 有两种实现方式。原生 CoT 让 LLM 直接输出 `<thinking>...</thinking>` 文本块，依赖模型支持，不一定所有模型都有；而 Think 工具 CoT 让 LLM 通过调用工具把推理写进 `arguments`，任何支持 function call 的模型都能用。Think 工具是工具调用形式的 CoT，核心是利用 LLM 生成工具调用参数这一过程来承载推理内容，让"思考"落进可追溯的消息历史里。

`think.md` 里的描述也点明了两个使用场景：`when complex reasoning or some cache memory is needed`——复杂推理（需要分步推理时让 LLM 先想清楚）和 cache memory（中间结论太重要、怕后续被遗忘，先用 Think 工具"钉"进 context）。

### 11.5 一句话总结

Think 工具是一个故意为空的"思考槽"：LLM 把推理过程写进工具参数，框架不处理这个参数，直接返回空结果——但推理内容已经通过 `tool_calls.arguments` 永久写入 context，下一轮 LLM 调用时可以看到自己之前想了什么。这是在不依赖模型原生 reasoning 能力的前提下，用工具调用机制模拟 Chain-of-Thought 的一种工程实现。

---

## 十二、Task 工具完整解析：多 Agent 调度的核心实现

### 12.1 Task 工具是什么

Task 是 kimi-cli 里的多 Agent 调度工具，让主 Agent（Orchestrator）把一个子任务委派给专门的子 Agent（Sub-agent）去执行，然后把子 Agent 的最终回复作为工具返回值拿回来继续用。

### 12.2 参数设计：3 个字段，每个都有深意

```Python
# src/kimi_cli/tools/multiagent/task.py  39-50
class Params(BaseModel):
    description: str = Field(description="A short (3-5 word) description of the task")
    subagent_name: str = Field(
        description="The name of the specialized subagent to use for this task"
    )
    prompt: str = Field(
        description=(
            "The task for the subagent to perform. "
            "You must provide a detailed prompt with all necessary background information "
            "because the subagent cannot see anything in your context."
        )
    )
```

三个字段的设计意图：`description`（3-5 词的任务描述）让 UI 展示"当前在做什么"，不进入子 Agent；`subagent_name` 从 `LaborMarket` 里按名字查找对应的子 Agent；`prompt` 是给子 Agent 的完整任务，字段描述里特别强调 "the subagent cannot see anything in your context"——提醒主 Agent 不能偷懒，必须把所有背景信息写进去，因为子 Agent 上下文完全隔离。

### 12.3 task.md——动态渲染的工具描述

Task 的 `description` 是运行时动态生成的，不是固定字符串：

```Python
# src/kimi_cli/tools/multiagent/task.py  57-68
def __init__(self, runtime: Runtime):
    super().__init__(
        description=load_desc(
            Path(__file__).parent / "task.md",
            {
                "SUBAGENTS_MD": "\n".join(
                    f"- `{name}`: {desc}"
                    for name, desc in runtime.labor_market.fixed_subagent_descs.items()
                ),
            },
        ),
    )
```

`task.md` 末尾有一个 `${SUBAGENTS_MD}` 占位符，启动时渲染成类似这样的内容：

```Shell
**Available Subagents:**

- `coder`: Good at general software engineering tasks.
```

效果：LLM 在工具描述里就能直接看到"有哪些子 Agent 可用及其能力"，不需要额外查询。

### 12.4 __call__ 核心执行逻辑

```Python
# src/kimi_cli/tools/multiagent/task.py  84-100
async def __call__(self, params: Params) -> ToolReturnValue:
    subagents = self._labor_market.subagents

    # 1. 查找子 Agent（固定 + 动态都在这里）
    if params.subagent_name not in subagents:
        return ToolError(
            message=f"Subagent not found: {params.subagent_name}",
            brief="Subagent not found",
        )
    agent = subagents[params.subagent_name]

    # 2. 运行子 Agent，捕获所有异常
    try:
        result = await self._run_subagent(agent, params.prompt)
        return result
    except Exception as e:
        return ToolError(message=f"Failed to run subagent: {e}", ...)
```

### 12.5 _run_subagent——最复杂的部分逐行拆解

```Python
# src/kimi_cli/tools/multiagent/task.py  102-165
async def _run_subagent(self, agent: Agent, prompt: str) -> ToolReturnValue:
    # ① 拿到父 Agent 的 Wire（用于消息桥接）
    super_wire = get_wire_or_none()
    current_tool_call_id = current_tool_call.id   # 记住当前工具调用的 ID

    # ② 定义消息转发函数
    def _super_wire_send(msg: WireMessage) -> None:
        if isinstance(msg, ApprovalRequest | ApprovalResponse | ToolCallRequest | QuestionRequest):
            # 审批/提问类消息：直接穿透到根 Wire（不包装）
            super_wire.soul_side.send(msg)
            return
        # 其他消息：包装为 SubagentEvent 再发
        event = SubagentEvent(task_tool_call_id=current_tool_call_id, event=msg)
        super_wire.soul_side.send(event)

    # ③ 定义子 Agent 的 UI 循环（把子 Agent 所有 Wire 消息转发出去）
    async def _ui_loop_fn(wire: Wire) -> None:
        wire_ui = wire.ui_side(merge=True)
        while True:
            msg = await wire_ui.receive()
            _super_wire_send(msg)

    # ④ 创建全新的、隔离的 Context（子 Agent 完全不知道主 Agent 的历史）
    subagent_context_file = await self._get_subagent_context_file()
    context = Context(file_backend=subagent_context_file)
    soul = KimiSoul(agent, context=context)

    # ⑤ 启动子 Agent 运行
    try:
        await run_soul(soul, prompt, _ui_loop_fn, asyncio.Event())
    except MaxStepsReached as e:
        return ToolError(message=f"Max steps {e.n_steps} reached...", ...)

    # ⑥ 取子 Agent 的最后一条消息作为结果
    final_response = context.history[-1].extract_text(sep="\n")

    # ⑦ 回复过短（<200字符）→ 追加 CONTINUE_PROMPT 要求补充
    n_attempts_remaining = MAX_CONTINUE_ATTEMPTS
    if len(final_response) < 200 and n_attempts_remaining > 0:
        await run_soul(soul, CONTINUE_PROMPT, _ui_loop_fn, asyncio.Event())
        final_response = context.history[-1].extract_text(sep="\n")

    return ToolOk(output=final_response)
```

### 12.6 消息穿透机制——最精妙的设计

子 Agent 运行期间产生的所有事件分两类处理：`ApprovalRequest`、`QuestionRequest` 等需要用户交互的消息直接穿透到根 Wire（不包装），UI 展示给用户等待响应；其他消息（流式文字、工具调用展示等）包装成 `SubagentEvent(task_tool_call_id=xxx, event=msg)`，UI 知道这是子 Agent 的事件，可以缩进展示或折叠。

审批要穿透的原因：因为审批需要用户实时响应，如果被包装进 `SubagentEvent` 卡在某一层，用户就无法看到也无法响应，整个流程会死锁。

```Shell
子 Agent 产生的消息
        │
        ├─ ApprovalRequest / QuestionRequest（需要用户交互）
        │       ↓
        │   直接发到根 Wire（穿透！不包装）
        │   → UI 展示给用户，等待用户响应
        │
        └─ 其他消息（流式文字、工具调用展示等）
                ↓
            包装成 SubagentEvent(task_tool_call_id=xxx, event=msg)
                ↓
            UI 知道这是子 Agent 的事件，可以缩进展示或折叠
```

### 12.7 续写兜底机制

```Python
# src/kimi_cli/tools/multiagent/task.py  29-36
CONTINUE_PROMPT = """
Your previous response was too brief. Please provide a more comprehensive summary that includes:

1. Specific technical details and implementations
2. Complete code examples if relevant
3. Detailed findings and analysis
4. All important information that should be aware of by the caller
""".strip()
```

如果子 Agent 回复不足 200 字符，自动追加这个 prompt 要求它补充。这是因为主 Agent 只能看到子 Agent 的最后一条消息，如果子 Agent 只说了"完成了"，主 Agent 什么信息都拿不到。

### 12.8 与 CreateSubagent 的配合

`Task` 只负责调用已有的子 Agent，`CreateSubagent` 负责在运行时创建新的子 Agent：

```Python
# src/kimi_cli/tools/multiagent/create.py  41-47
subagent = Agent(
    name=params.name,
    system_prompt=params.system_prompt,
    toolset=self._toolset,       # 共享主 Agent 的工具集
    runtime=self._runtime.copy_for_dynamic_subagent(),  # 共享 LaborMarket
)
self._runtime.labor_market.add_dynamic_subagent(params.name, subagent)
# 持久化到 session state，下次启动自动恢复
self._runtime.session.state.dynamic_subagents.append(...)
```

创建后立即就能被 `Task` 工具通过名字调用。

### 12.9 整体数据流总结

```Shell
主 Agent LLM
    ↓ 调用 Task(subagent_name="coder", prompt="修复第42行的bug...")
    ↓
Task.__call__
    ↓ 从 LaborMarket 查到 coder Agent
    ↓
_run_subagent
    ↓ 创建全新 Context（空白历史）
    ↓ 创建 KimiSoul
    ↓ run_soul(prompt="修复第42行的bug...")
    ↓
    子 Agent ReAct 循环（ReadFile → StrReplaceFile → Shell 验证...）
    ↓ 子 Agent 输出最终总结
    ↓
取 context.history[-1] 最后一条消息文字
    ↓ 长度 < 200？→ 追加 CONTINUE_PROMPT 再跑一轮
    ↓
return ToolOk(output="我修复了第42行，将 None 改为 []，原因是...")
    ↓
主 Agent 收到工具结果 → grow_context → 下一轮继续
```

主 Agent 整个对话历史里只有一条简短的工具结果，子 Agent 做了多少步骤、读了多少文件，主 Agent 完全不知道——这就是 Context Isolation 在数据流层面的完整体现。

---

## 十三、CreateSubagent 工具全解析：动态子 Agent 的创建与持久化

### 13.1 工具本身做什么

```Python
class CreateSubagent(CallableTool2[Params]):
    async def __call__(self, params: Params) -> ToolReturnValue:
        # 1. 重名检查
        if params.name in self._runtime.labor_market.subagents:
            return ToolError(message=f"Subagent with name '{params.name}' already exists.")

        # 2. 用主 Agent 的 toolset 创建新 Agent
        subagent = Agent(
            name=params.name,
            system_prompt=params.system_prompt,
            toolset=self._toolset,       # ← 共享主 Agent 的工具集
            runtime=self._runtime.copy_for_dynamic_subagent(),
        )

        # 3. 注册到 LaborMarket
        self._runtime.labor_market.add_dynamic_subagent(params.name, subagent)

        # 4. 持久化到 session state
        self._runtime.session.state.dynamic_subagents.append(
            DynamicSubagentSpec(name=params.name, system_prompt=params.system_prompt)
        )
        self._runtime.session.save_state()

        # 5. 返回当前所有可用子 Agent 列表
        return ToolOk(
            output="Available subagents: " + ", ".join(self._runtime.labor_market.subagents.keys()),
        )
```

### 13.2 工具本身何时被创建（实例化）

程序启动时，`load_agent()` 里执行 `toolset.load_tools(tools, tool_deps)` 这一步，对 `agent.yaml` 里每一行工具路径做 `importlib` + 反射实例化：

```Python
# src/kimi_cli/soul/agent.py  286-303
toolset = KimiToolset()
tool_deps = {
    KimiToolset: toolset,   # ← CreateSubagent 需要这个
    Runtime: runtime,       # ← CreateSubagent 需要这个
    ...
}
toolset.load_tools(tools, tool_deps)
```

`_load_tool` 内部通过检查 `__init__` 参数自动注入依赖：

```Python
# src/kimi_cli/soul/toolset.py  192-214
@staticmethod
def _load_tool(tool_path: str, dependencies: dict[type, Any]) -> ToolType | None:
    module_name, class_name = tool_path.rsplit(":", 1)
    module = importlib.import_module(module_name)
    tool_cls = getattr(module, class_name)

    args: list[Any] = []
    if "__init__" in tool_cls.__dict__:
        for param in inspect.signature(tool_cls).parameters.values():
            if param.kind == inspect.Parameter.KEYWORD_ONLY:
                break
            args.append(dependencies[param.annotation])  # 按类型自动匹配注入

    return tool_cls(*args)
```

`CreateSubagent.__init__` 的签名是 `def __init__(self, toolset: KimiToolset, runtime: Runtime)`，框架看到两个参数类型，自动从 `tool_deps` 字典里找到对应实例注入。一句话：`CreateSubagent` 实例在 `kimi` 启动、`load_agent()` 被调用时就已经创建好，和其他工具一起注册进 `KimiToolset`。

### 13.3 动态子 Agent 的特点：共享 vs 独立

关键在 `copy_for_dynamic_subagent()` 与 `copy_for_fixed_subagent()` 的差异：

```Python
# src/kimi_cli/soul/agent.py  197-212（动态子 Agent）
def copy_for_dynamic_subagent(self) -> Runtime:
    return Runtime(
        ...
        denwa_renji=DenwaRenji(),       # 独立的 D-Mail 收发器
        approval=self.approval.share(), # 共享审批状态
        labor_market=self.labor_market, # ← 共享同一个 LaborMarket！
        ...
    )

# src/kimi_cli/soul/agent.py  180-195（固定子 Agent）
def copy_for_fixed_subagent(self) -> Runtime:
    return Runtime(
        ...
        labor_market=LaborMarket(),  # ← 全新的、独立的 LaborMarket
        ...
    )
```

固定子 Agent 的 LaborMarket 完全独立，看不到其他子 Agent，工具集独立加载，每次启动自动从 YAML 加载，且 `sub.yaml` 中 `exclude_tools` 排除了 `CreateSubagent`，不能再创建下级。动态子 Agent 的 LaborMarket 共享主 Agent 的，工具集也共享主 Agent 的（包含 `CreateSubagent`，因此理论上可以继续创建子 Agent），保存在 session state 中重启后恢复。

### 13.4 持久化机制——跨会话恢复

`CreateSubagent` 执行完后把定义写入 session state，下次启动时 `load_agent()` 会把它们恢复出来：

```Python
# src/kimi_cli/soul/agent.py  321-332
# Restore dynamic subagents from persisted session state
if _restore_dynamic_subagents:
    for subagent_spec in runtime.session.state.dynamic_subagents:
        if subagent_spec.name not in runtime.labor_market.subagents:
            subagent = Agent(
                name=subagent_spec.name,
                system_prompt=subagent_spec.system_prompt,
                toolset=toolset,
                runtime=runtime.copy_for_dynamic_subagent(),
            )
            runtime.labor_market.add_dynamic_subagent(subagent_spec.name, subagent)
```

### 13.5 完整生命周期

```Shell
程序启动
  └─ load_agent(agent.yaml)
       └─ toolset.load_tools(["kimi_cli.tools.multiagent:CreateSubagent", ...])
            └─ CreateSubagent(toolset, runtime) 实例化 ← 此刻被创建
                 ├─ 注册进 KimiToolset._tool_dict["CreateSubagent"]
                 └─ session state 里有旧的动态子 Agent → 恢复到 LaborMarket

用户对话中，LLM 决定调用 CreateSubagent:
  └─ CreateSubagent.__call__(name="summarizer", system_prompt="你是一个总结专家...")
       ├─ 创建 Agent 对象（共享 toolset + runtime）
       ├─ 注册到 LaborMarket.dynamic_subagents["summarizer"]
       └─ 持久化到 session state（下次启动可恢复）

随后 LLM 调用 Task:
  └─ Task.__call__(subagent_name="summarizer", prompt="帮我总结...")
       └─ LaborMarket.subagents["summarizer"] → 找到了 → 运行
```

---

## 十四、代码搜索场景完整解析：三层工具组合

kimi-cli 的代码搜索没有"混合检索 + Rerank"，而是三层工具组合，每层覆盖不同粒度的搜索需求。

### 14.1 第一层：Glob——按文件名/路径模式搜索

定位：我知道文件叫什么名字，找到它在哪。

```Python
class Params(BaseModel):
    pattern: str  # 如 "**/*.py", "src/**/test_*.py"
    directory: str | None  # 限定搜索目录
    include_dirs: bool = True
```

执行逻辑极简，直接调用 `KaosPath.glob()`，但有两个关键安全约束：不允许以 `**` 开头（防止扫描 node_modules 等大目录），路径必须在 workspace 内，且最多返回 1000 个结果。

```Python
# src/kimi_cli/tools/file/glob.py  80-142
async def __call__(self, params: Params) -> ToolReturnValue:
    if pattern.startswith("**"):
        return ToolError("Pattern starts with '**' which is not allowed...")
    if not is_within_workspace(resolved_dir, self._work_dir, self._additional_dirs):
        return ToolError("directory is outside the workspace...")
    async for match in dir_path.glob(params.pattern):
        matches.append(match)
    if len(matches) > MAX_MATCHES:
        matches = matches[:MAX_MATCHES]
```

### 14.2 第二层：Grep——按内容正则搜索（核心）

定位：我知道代码里有什么关键词/模式，找到它在哪个文件哪一行。底层是 ripgrep，首次使用时自动下载二进制：

```Python
# src/kimi_cli/tools/file/grep_local.py  116-240
RG_VERSION = "15.0.0"
RG_BASE_URL = "http://cdn.kimi.com/binaries/kimi-cli/rg"

def _find_existing_rg(bin_name: str) -> Path | None:
    # 查找顺序：
    # 1. ~/.kimi/bin/rg         （已下载的）
    # 2. kimi_cli/deps/bin/rg   （打包内置的）
    # 3. 系统 PATH 中的 rg      （用户自己装的）
    # 4. 都没有 → 从 CDN 下载

async def _download_and_install_rg(bin_name: str) -> Path:
    target = _detect_target()  # 检测平台: x86_64-apple-darwin 等
    url = f"{RG_BASE_URL}/ripgrep-{RG_VERSION}-{target}.tar.gz"
    # 下载 → 解压 → 放到 share_dir/bin/rg → 设执行权限
```

执行时通过 `ripgrepy` 库包装 rg 命令，参数逐一映射到 rg 命令行选项，支持三种输出模式：`files_with_matches`（只返回文件路径）、`count_matches`（返回匹配数量）、`content`（默认，返回匹配行内容）。

```Python
# src/kimi_cli/tools/file/grep_local.py  248-314
rg = ripgrepy.Ripgrepy(params.pattern, params.path, rg_path=rg_path)
if params.ignore_case:    rg = rg.ignore_case()      # -i
if params.multiline:      rg = rg.multiline()         # -U
if params.before_context: rg = rg.before_context(n)  # -B n
if params.after_context:  rg = rg.after_context(n)   # -A n
if params.glob:           rg = rg.glob(pattern)       # --glob
if params.type:           rg = rg.type_(lang)         # --type py
result = rg.run(universal_newlines=False)
```

### 14.3 第三层：ReadFile——精确定位后全量阅读

定位：我已经知道要看哪个文件，读取具体内容。有四重限制（每次最多 1000 行，每行最多 2000 字符，总共最多 100KB），输出带行号方便后续 StrReplaceFile 定位：

```Python
# src/kimi_cli/tools/file/read.py  160-166
for line_num, line in zip(range(params.line_offset, ...), lines):
    lines_with_no.append(f"{line_num:6d}\t{line}")
# 输出示例：
#      1→import asyncio
#      2→from pathlib import Path
```

同时有文件类型检测，图片、视频会返回 ToolError 提示使用 ReadMediaFile，未知二进制文件提示使用 shell 命令，避免 LLM 误读乱码。

### 14.4 三层工具的协同搜索模式

LLM 在处理代码任务时实际的搜索策略（由 system.md 中的指南引导）：

```Shell
任务：找到 approval 机制相关的所有代码并理解它

Step 1: Glob 定位候选文件
  Glob(pattern="**/approval*")
  → soul/approval.py, tools/utils.py(ToolRejectedError)

Step 2: Grep 交叉验证，找调用点
  Grep(pattern="approval\.request", output_mode="files_with_matches")
  → tools/shell/__init__.py, tools/file/write.py, tools/multiagent/task.py...

Step 3: Grep 看具体调用上下文
  Grep(pattern="approval\.request", path="tools/shell/__init__.py",
       output_mode="content", -C=3)
  → 第48行：if not await self._approval.request(...)

Step 4: ReadFile 深读核心文件
  ReadFile(path="/project/src/kimi_cli/soul/approval.py")
  → 完整阅读 160 行
```

### 14.5 为什么不需要向量检索

知识问答 Agent 的搜索目标是"语义相关的文档段落"，最佳工具是向量相似度，需要处理模糊同义词（"汽车"≈"车辆"），召回单位是文档 chunk。而代码工程 Agent 的搜索目标是"包含 `class Foo` 的文件"，最佳工具是精确正则匹配，代码符号是精确的（函数名就是函数名），召回单位是文件行/函数。

ripgrep 在代码搜索场景的具体优势：基于 Rust 速度极快（比 grep 快 10-100x），自动忽略 `.gitignore` 规则；`--type py` 直接只搜 Python 文件，比 glob 更高效；支持完整正则，可以匹配 `def\s+\w+` 这类结构模式；`-C 5` 直接附带前后 5 行，减少 ReadFile 的调用次数。

向量检索解决的是"我不知道确切的词，只知道大概意思"的问题——代码里基本不存在这种场景，函数名、类名、变量名都是精确的符号。这正是第四章"差异分析"的代码层面证据：kimi-cli 定位为代码工程 Agent 而非知识问答 Agent，因此 ripgrep 的精确匹配远比向量检索有效。

---

## 十五、检索机制的面试应对：把"项目里没有"变成"我理解何时该用"

### 15.1 面试中检索机制考察的本质

面试官考察检索机制，想验证的是你是否理解：为什么需要检索（大模型 context 有限，外部知识库怎么接入）；检索的工程权衡（召回率 vs 精准率，延迟 vs 效果）；不同场景下的选型（代码 vs 文档 vs 对话）。kimi-cli 没有向量检索，不代表你不懂检索，反而可以用它来展示更深的理解。

### 15.2 角度一：解释为什么 kimi-cli 不需要向量检索（展示选型判断力）

"kimi-cli 是代码工程 Agent，面对的是结构化符号（函数名、类名、变量名），不存在同义词模糊问题。ripgrep 的精确正则匹配在这个场景下比向量检索效果更好、速度更快、无需额外基础设施。这是一个针对场景的合理取舍，不是技术缺失。"然后可以反问回去："向量检索更适合非结构化文档场景，比如用户问'怎么配置认证'，需要在数百页文档里找语义相关的段落——这时候 BM25 找不到，向量检索才有优势。kimi-cli 的场景是 grep 'class Foo'，ripgrep 足够了。" 这个回答展示了场景驱动的技术选型能力，比背书混合检索流程更有深度。

### 15.3 角度二：kimi-cli 里实际有一个"隐式 RAG"（展示理解本质）

混合检索 + Rerank 的终极目的是：把相关信息注入 Prompt，让 LLM 能回答。kimi-cli 用工具调用实现了同样的目的，只是方式不同：

```Shell
传统 RAG 流程：
  用户 Query → 向量检索 → Rerank → Top-K 段落 → 注入 Prompt → LLM 回答

kimi-cli 的 Agent RAG：
  用户 Query → LLM 自主决定用什么工具搜什么 → Grep/ReadFile → 结果进 Context → LLM 回答
```

区别在于：传统 RAG 预先定义检索策略，一次性召回；Agent RAG 动态由 LLM 决定搜什么、搜几次、搜哪里，迭代式检索。kimi-cli 实际执行的"检索-注入"过程：

```Python
# Step 1: 检索（LLM 调用工具）
Grep(pattern="class Approval", output_mode="files_with_matches")
# → soul/approval.py

# Step 2: 精排（LLM 自主判断哪个文件更相关，ReadFile 精读）
ReadFile(path="/project/src/kimi_cli/soul/approval.py")

# Step 3: 注入（工具结果进 Context，LLM 基于此回答）
# 160 行代码 → context.history → 下一轮 LLM 调用携带
```

这本质上是 Agentic RAG，比静态 RAG 更灵活——LLM 可以多轮检索，每轮根据上一轮结果调整策略。

### 15.4 角度三：如果面试官追问"你会怎么给 kimi-cli 加检索"

这才是真正考察理解深度的时候。如果要给 kimi-cli 加语义检索能力，场景应该是用户问关于代码库的高层问题，比如"这个项目的认证流程是怎么设计的"，这时候单靠 grep 找不到，需要语义理解。可以这样设计：索引阶段用 `tree-sitter` 解析代码，提取函数/类/注释，以函数粒度做 embedding，存入本地向量库（比如 qdrant 或 sqlite-vec）；召回阶段向量检索（语义）+ ripgrep（精确）双路召回，各取 Top-10，合并去重；精排阶段用轻量 Cross-Encoder 或直接让 LLM 打分（因为已经有 LLM 了），选出 Top-5；注入阶段把 Top-5 代码片段通过 `<system>` 标签注入到 context。现有架构里其实不需要新增太多代码——只需要新增一个 `SemanticSearch` 工具，LLM 自主决定何时用它，和 Grep 互补。

### 15.5 面试回答模板

```Shell
面试官问：你了解混合检索吗？

你的回答结构：

1. 先说原理（30秒）
   "混合检索是向量检索+BM25双路召回，再用 Rerank 精排，
    解决单一检索召回率或精准率不足的问题。"

2. 说场景差异（1分钟）
   "不同场景选型不同：
    - 非结构化文档（FAQ、手册）→ 必须向量检索，有同义词问题
    - 结构化代码 → ripgrep 精确匹配更有效，无需向量
    我在 kimi-cli 项目里就做了这个判断..."

3. 说 kimi-cli 的 Agentic RAG（1分钟）
   "kimi-cli 用 Agent 工具调用实现了动态 RAG：
    LLM 自主决定搜什么、多轮迭代，比静态 RAG 更灵活。
    这是另一种检索注入范式。"

4. 说如果要扩展怎么做（体现设计能力）
   "如果要加语义检索，我会这样设计...（tree-sitter+向量库+新工具）"
```

核心策略：把"项目里没有"变成"我理解什么时候该用、什么时候不该用"，这比背书流程更能体现工程判断力。

---

## 十六、Harness Agent：多 Agent 编排架构深度解析

### 16.1 什么是 Harness Agent？

"Harness agent" 是指**驾驭/编排多个子 agent 的主 agent 框架**，即：主 agent 作为"脚手架"（harness），负责调度、隔离、监控子 agent 的执行，让它们协作完成复杂任务。这在 AI agent 系统中是非常核心的多 agent 架构模式。

---

### 16.2 核心组件：`LaborMarket` — 子 Agent 注册表

`LaborMarket` 是 harness 的核心数据结构，管理两类 agent：

```Python
@dataclass(frozen=True, slots=True, kw_only=True)
class Agent:
    """The loaded agent."""
    name: str
    system_prompt: str
    toolset: Toolset
    runtime: Runtime
    """Each agent has its own runtime, which should be derived from its main agent."""

class LaborMarket:
    def __init__(self):
        self.fixed_subagents: dict[str, Agent] = {}
        self.fixed_subagent_descs: dict[str, str] = {}
        self.dynamic_subagents: dict[str, Agent] = {}

    @property
    def subagents(self) -> Mapping[str, Agent]:
        return {**self.fixed_subagents, **self.dynamic_subagents}

    def add_fixed_subagent(self, name: str, agent: Agent, description: str):
        self.fixed_subagents[name] = agent
        self.fixed_subagent_descs[name] = description

    def add_dynamic_subagent(self, name: str, agent: Agent):
        self.dynamic_subagents[name] = agent
```

两类 agent 的区别：

- **fixed subagent**：在 YAML spec 里预定义，启动时就加载好，拥有独立的 `LaborMarket`，是隔离的专用角色
- **dynamic subagent**：主 agent 在运行时用 `CreateSubagent` 工具动态创建，共享父 agent 的 `LaborMarket`，可以互相感知和调用

---

### 16.3 `Runtime` 隔离与共享的精细设计

这是项目中最值得深挖的工程决策——同样是 fork 出一份 Runtime，fixed 和 dynamic subagent 的资源共享策略截然不同：

```Python
def copy_for_fixed_subagent(self) -> Runtime:
    return Runtime(
        denwa_renji=DenwaRenji(),       # 独立消息路由
        approval=self.approval.share(), # 共享权限状态
        labor_market=LaborMarket(),     # 独立 LaborMarket（完全隔离）
        additional_dirs=self.additional_dirs,
        ...
    )

def copy_for_dynamic_subagent(self) -> Runtime:
    return Runtime(
        denwa_renji=DenwaRenji(),            # 独立消息路由
        approval=self.approval.share(),      # 共享权限状态
        labor_market=self.labor_market,      # 共享 LaborMarket（可互相调用）
        additional_dirs=self.additional_dirs,
        ...
    )
```

资源共享策略总结：

| 资源 | Fixed Subagent | Dynamic Subagent | 设计原因 |
| --- | --- | --- | --- |
| `LaborMarket` | **独立** | **共享** | dynamic agent 可调用兄弟 agent；fixed agent 是隔离的专用角色 |
| `Approval` | **共享 state** | **共享 state** | 权限策略（yolo 模式、auto-approve）统一由主 agent 控制 |
| `DenwaRenji` | **独立** | **独立** | 每个 agent 有独立消息路由，避免串线 |
| `additional_dirs` | **共享引用** | **共享引用** | `/add-dir` 命令的变更要传播到所有 agent |

---

### 16.4 Task 工具 — 触发子 Agent 执行的入口

```Python
@override
async def __call__(self, params: Params) -> ToolReturnValue:
    subagents = self._labor_market.subagents
    agent = subagents[params.subagent_name]
    result = await self._run_subagent(agent, params.prompt)
    ...

async def _run_subagent(self, agent: Agent, prompt: str) -> ToolReturnValue:
    context = Context(file_backend=subagent_context_file)  # 独立 Context！
    soul = KimiSoul(agent, context=context)
    try:
        await run_soul(soul, prompt, _ui_loop_fn, asyncio.Event())
    ...
```

每次 Task 调用都会给子 agent **创建独立的 Context（对话历史文件）**，实现**上下文隔离**——这是 harness 架构的核心价值之一，避免子任务的执行历史污染主 agent 的上下文窗口。

---

### 16.5 事件透传：SubagentEvent 的全链路可观测设计

子 agent 的 UI 事件会被包装成 `SubagentEvent` 透传给父 agent 的 Wire，实现全链路可观测：

```Python
event = SubagentEvent(
    task_tool_call_id=current_tool_call_id,
    event=msg,
)
super_wire.soul_side.send(event)
```

而 `ApprovalRequest` 等权限审批消息则**直接穿透**到根 Wire，确保权限请求不被阻塞在子 agent 层面，避免嵌套审批造成死锁。

---

### 16.6 动态 Agent 创建 + 会话持久化恢复

```Python
subagent = Agent(
    name=params.name,
    system_prompt=params.system_prompt,
    toolset=self._toolset,  # 共享父 agent 的 toolset
    runtime=self._runtime.copy_for_dynamic_subagent(),
)
self._runtime.labor_market.add_dynamic_subagent(params.name, subagent)

# 持久化动态 agent 定义
self._runtime.session.state.dynamic_subagents.append(
    DynamicSubagentSpec(name=params.name, system_prompt=params.system_prompt)
)
self._runtime.session.save_state()
```

动态创建的 agent 会持久化到 session 状态文件，**下次启动时通过 **`**_restore_dynamic_subagents**`** 自动恢复**，做到无状态重建，会话不丢失。

---

### 16.7 面试回答模板

```
面试官问：你了解 Harness Agent 架构吗？在你的项目里是怎么体现的？

你的回答结构：

1. 先定义（20秒）
   "Harness agent 是多 agent 系统中主 agent 作为编排者的架构模式，
    主 agent 负责调度、隔离、监控子 agent，让它们协作完成复杂任务。"

2. 说核心组件（1分钟）
   "在 kimi-cli 里，我们用 LaborMarket 作为 agent 注册表，
    区分 fixed（YAML 预定义）和 dynamic（运行时创建）两类子 agent。"

3. 说资源隔离的精细设计（1分钟，这是亮点）
   "每个子 agent fork 一份 Runtime，但共享策略按类型不同：
    dynamic subagent 共享父 agent 的 LaborMarket，可以互相调用；
    fixed subagent 完全隔离，适合专用角色。
    权限审批的 state 始终共享，统一由主 agent 控制安全策略。"

4. 说上下文隔离（30秒）
   "Task 工具每次给子 agent 分配独立的 Context 文件，
    避免子任务历史污染主 agent 的上下文窗口。"

5. 说可观测性与安全（30秒）
   "子 agent 的所有事件通过 SubagentEvent 包装后透传到根 Wire，
    UI 层可以全链路感知；ApprovalRequest 直接穿透到根 Wire，防止嵌套审批死锁。"

6. 说持久化（20秒）
   "动态创建的 agent 定义写入 session 状态，重启后自动恢复，无状态重建。"
```

---

### 16.8 Agent 互相调用的完整调用链

Agent 之间的互相调用靠的是 `**Task**`** 工具**，整条链路如下：

```
主 agent LLM
    → 决定调用 Task(subagent_name="code_reviewer", prompt="...")
    → Task.__call__()
        → 从 self._labor_market.subagents 里取出目标 Agent 对象
        → 创建独立 Context（新文件）
        → new KimiSoul(agent, context)
        → await run_soul(soul, prompt, ...)  ← 完整跑一遍子 agent 的 LLM 循环
        → 取 context.history[-1] 的文本作为返回值
    → 把结果作为 tool result 返回给主 agent LLM
```

---

### 16.9 为什么 Dynamic Subagent 能互相调用

因为 dynamic subagent 的 Runtime 里 `**labor_market**`** 是共享引用**：

```Python
# copy_for_dynamic_subagent
approval=self.approval.share(),
labor_market=self.labor_market,  # dynamic subagent shares LaborMarket with main agent
```

所以当 `agent_A`（dynamic）拿到的 `Task` 工具初始化时：

```Python
def __init__(self, runtime: Runtime):
    super().__init__(
        description=load_desc(
            Path(__file__).parent / "task.md",
            {
                "SUBAGENTS_MD": "\n".join(
                    f"- `{name}`: {desc}"
                    for name, desc in runtime.labor_market.fixed_subagent_descs.items()
                ),
            },
        ),
    )
    self._labor_market = runtime.labor_market
```

`self._labor_market` 就是主 agent 的那个 `LaborMarket`——里面能看到所有 dynamic subagent（包括 `agent_B`）。于是 `agent_A` 就可以 `Task(subagent_name="agent_B", ...)` 调用兄弟。

**而 fixed subagent 的 **`**labor_market=LaborMarket()**`**（空的新对象），所以它的 Task 工具看不到任何兄弟 agent，无法跨调用。**

---

### 16.10 Task 对子 Agent 输出质量的自动把控

Task 工具还内置了一个回复质量检查机制：

```Python
n_attempts_remaining = MAX_CONTINUE_ATTEMPTS
if len(final_response) < 200 and n_attempts_remaining > 0:
    await run_soul(soul, CONTINUE_PROMPT, _ui_loop_fn, asyncio.Event())
```

子 agent 回复太短（< 200字）时，会自动用 `CONTINUE_PROMPT` 追问一次，让它补充详细内容再返回给主 agent。这是 harness 对子 agent 输出质量的一种**自动把控**机制，体现了 harness 架构中 orchestrator 对 worker 输出的监管职责。

面试时可以用这个细节说明：harness 不只是"调度"，还要对子 agent 的输出做**质量 guard**，这是工程上的成熟体现。

---

### 16.11 LLM 如何"知道"有哪些 Subagent 可用

Task 工具在初始化时会把 fixed subagent 的列表注入到工具描述里：

```Python
description=load_desc(
    Path(__file__).parent / "task.md",
    {
        "SUBAGENTS_MD": "\n".join(
            f"- `{name}`: {desc}"
            for name, desc in runtime.labor_market.fixed_subagent_descs.items()
        ),
    },
)
```

`task.md` 末尾有占位符 `${SUBAGENTS_MD}`，`load_desc` 会将其替换为所有 fixed subagent 的名字和描述，最终生成类似如下内容发给 LLM：

```
**Available Subagents:**

- `code_reviewer`: Reviews code for correctness and style
- `test_writer`: Writes unit tests for given code
```

LLM 就是靠这段 tool description 知道"有哪些 subagent、各自干什么"的。

而 dynamic subagent 不在 description 里，采用的是**运行时告知**的机制——LLM 自己调用 `CreateSubagent` 创建，创建工具的返回值会把当前所有 subagent 列表一并返回：

```Python
return ToolOk(
    output="Available subagents: " + ", ".join(self._runtime.labor_market.subagents.keys()),
    message=f"Subagent '{params.name}' created successfully.",
)
```

LLM 靠 context history 里的这条 tool result 来记住 dynamic subagent 的存在。

两类 agent 的"告知"机制对比：

|  | Fixed Subagent | Dynamic Subagent |
| --- | --- | --- |
| LLM 如何知道 | **初始化时**注入 tool description | **运行时**靠 CreateSubagent 的 tool result |
| 时机 | 对话开始前就知道 | 自己创建后才知道 |
| 持久性 | 每次对话都有 | 只在当前 context 里记着（session 会持久化恢复） |

本质上：**fixed subagent 是"预装软件"，dynamic subagent 是"运行时安装的软件"**，告知 LLM 的方式自然也不同。

---

### 16.12 Agent 之间的通信模型：文本总线

Dynamic subagent 之间**不能直接通信**，只能通过主 agent（或上层 agent）中转。根本原因在于 Task 工具是同步阻塞的：

```Python
async def _run_subagent(self, agent: Agent, prompt: str) -> ToolReturnValue:
    soul = KimiSoul(agent, context=context)
    await run_soul(soul, prompt, _ui_loop_fn, asyncio.Event())  # 等待子 agent 跑完
    final_response = context.history[-1].extract_text(sep="\n")
    return ToolOk(output=final_response)  # 把最后一条消息作为字符串返回
```

`await run_soul(...)` 会一直等子 agent 跑完，然后把最后一条消息作为字符串返回。通信模型是这样的：

```
主 agent
  ├─ Task(agent_A, "做X") → 等待 → 拿到结果字符串
  └─ Task(agent_B, "基于X的结果做Y，X的结果是: {上面的字符串}") → 等待
```

agent_A 和 agent_B 之间没有直接的消息通道，只有主 agent 把 A 的输出手动拼进 B 的 prompt 里。

之前说的 dynamic subagent 共享 LaborMarket，意思是 agent_A 自己也可以用 Task 工具在执行过程中再派生 agent_B，这是**嵌套调用**，不是平行通信：

```
主 agent
  └─ Task(agent_A, ...)
       └─ agent_A 运行中...
            └─ Task(agent_B, ...)   ← A 内部再派生 B
                 └─ agent_B 跑完，结果返回给 A
            └─ A 继续运行，把 B 的结果用上
       └─ A 跑完，结果返回给主 agent
```

即便如此，**A → B 的通信方式还是一样**：A 把信息拼进 prompt 字符串发给 B，B 把结果作为字符串返回给 A。

---

### 16.13 文本总线的工程权衡

没有共享内存、没有消息队列、没有 RPC——**所有 agent 间的信息传递都是自然语言字符串，靠调用方手动拼接**。

```Python
# 主 agent 中转的典型模式
result_a = Task(subagent_name="agent_a", prompt="分析这段代码...")
result_b = Task(subagent_name="agent_b", prompt=f"根据以下分析写测试：\n{result_a}")
#                                                  ↑ 把 A 的输出粘贴进 B 的 prompt
```

这是 LLM agent 系统的普遍设计，有意为之：

|  | 说明 |
| --- | --- |
| **优点** | 简单、可调试、天然解耦，LLM 本来就以文本为接口 |
| **缺点** | 大量中间结果会撑大主 agent 的 context window |

这也是为什么项目里有**自动 compaction** 机制来兜底——当 context 超过阈值时自动压缩历史，防止 context 爆炸。

面试时可以用这个设计权衡展示对 LLM agent 系统底层模型的理解：**文本总线不是偷懒，而是与 LLM 天然接口对齐的最优选择**，代价是需要 context 管理机制配套。
