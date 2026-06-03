# `KimiCLI.create` 全流程详解

这是一个 `@staticmethod`（静态方法），相当于**工厂函数**——它不是创建 `KimiCLI` 对象本身，而是负责把所有零件准备好，最后组装成一个 `KimiCLI`。

## 整体分 6 个阶段

```Plain
create(session, ...)
  │
  ├─ ① 加载配置（Config）
  ├─ ② 解析模型和 Provider
  ├─ ③ 创建 LLM 客户端
  ├─ ④ 创建 Runtime（工具、技能、环境）
  ├─ ⑤ 加载 Agent 规格（工具列表、system prompt）
  └─ ⑥ 恢复 Context（历史对话）→ 构建 KimiSoul

```

## ① 加载配置（第 107-113 行）

```Python
config = config if isinstance(config, Config) else load_config(config)
if max_steps_per_turn is not None:
    config.loop_control.max_steps_per_turn = max_steps_per_turn
...

```

如果传进来的是 `Config` 对象就直接用，否则从文件（`~/.kimi/config.toml`）加载。用命令行参数覆盖 `loop_control`（最大步数、最大重试次数等）。

## ② 解析模型和 Provider（第 118-138 行）

```Python
if not model_name and config.default_model:
    model = config.models[config.default_model]      # 用配置文件的默认模型
    provider = config.providers[model.provider]

if model_name and model_name in config.models:
    model = config.models[model_name]                # 用 --model 参数指定的模型
    provider = config.providers[model.provider]

if not model:
    model = LLMModel(provider="", model="", ...)     # 都没有→空模型（未登录状态）
    provider = LLMProvider(type="kimi", ...)

env_overrides = augment_provider_with_env_vars(provider, model)
# 用环境变量 KIMI_API_KEY / KIMI_BASE_URL 覆盖 provider 配置

```

**优先级**：`--model` 参数 > `config.toml` 默认 > 环境变量兜底

## ③ 创建 LLM 客户端（第 146-156 行）

```Python
llm = create_llm(provider, model, thinking=thinking, session_id=session.id, oauth=oauth)

```

`create_llm` 根据 `provider.type`（`"kimi"` / `"openai"` / `"anthropic"` 等）实例化对应的 SDK 客户端。`llm` 就是之后向大模型发请求的对象。

如果没有配置 API Key，`llm` 可以为 `None`（未登录状态，还能启动但不能对话）。

## ④ 创建 Runtime（第 158 行）

```Python
runtime = await Runtime.create(config, oauth, llm, session, yolo, skills_dir)

```

`Runtime` 是**运行时上下文**，包含了所有"基础设施"：

| Runtime 里有什么 | 作用 |
| --- | --- |
| `config` | 配置 |
| `oauth` | 认证管理器 |
| `llm` | LLM 客户端 |
| `session` | 当前会话（路径、ID） |
| `approval` | 工具执行审批控制 |
| `skills` | 已发现的 Skill 列表 |
| `environment` | 系统环境（shell 路径等） |
| `builtin_args` | 注入 system prompt 的变量（`KIMI_SKILLS`、`KIMI_WORK_DIR` 等） |

这一步会扫描 `.agents/skills/`、`~/.kimi/skills/` 等目录，发现所有已安装的 Skill。

## ⑤ 加载 Agent 规格（第 160-162 行）

```Python
if agent_file is None:
    agent_file = DEFAULT_AGENT_FILE   # agents/default/agent.yaml
agent = await load_agent(agent_file, runtime, mcp_configs=mcp_configs or [])

```

读取 `agent.yaml`，其中定义了：

- `system_prompt_path`：system prompt 模板路径
- `tools`：工具列表（`Shell`、`ReadFile`、`WriteFile` 等的 import path）
- `subagents`：子 agent 定义

这一步还会**连接所有 MCP server**（如果有配置的话），把 MCP 工具加入工具列表。

## ⑥ 恢复 Context + 构建 KimiSoul（第 164-168 行）

```Python
context = Context(session.context_file)
await context.restore()   # 从磁盘恢复历史对话消息

soul = KimiSoul(agent, context=context)
return KimiCLI(soul, runtime, env_overrides)

```

- `Context` = 对话历史（所有消息记录），存在 `~/.kimi/sessions/<id>/context.json`
- `context.restore()` = 续话机制，`continue` 一个旧 session 时，把之前的消息全部加载回来
- `KimiSoul` = 核心 Agent 循环，把 `agent`（工具+system prompt）和 `context`（历史）绑在一起

最终 `KimiCLI(soul, runtime, env_overrides)` 只是把这三个对象存起来：

```Python
def __init__(self, _soul, _runtime, _env_overrides):
    self._soul = _soul
    self._runtime = _runtime
    self._env_overrides = _env_overrides

```

## 整体一张图

```Plain
create(session)
    │
    ▼
load_config()          → Config（从 ~/.kimi/config.toml）
    │
    ▼
create_llm()           → LLM（Kimi/OpenAI/Anthropic SDK 客户端）
    │
    ▼
Runtime.create()       → Runtime（基础设施：工具环境 + Skills + 审批）
    │
    ▼
load_agent()           → Agent（system prompt + 工具列表 + MCP 工具）
    │
    ▼
Context.restore()      → Context（历史对话记录，从磁盘读取）
    │
    ▼
KimiSoul(agent, context) → 核心循环
    │
    ▼
KimiCLI(soul, runtime, env_overrides)   ← 最终返回这个对象

```

---

## `create_llm` 函数详解

这个函数的职责很简单：**把 **`**LLMProvider**`** 和 **`**LLMModel**`** 转换成可以用来和大模型聊天的 **`**LLM**`** 对象**。

### 函数签名

```python
def create_llm(
    provider: LLMProvider,             # 提供商配置（API key、base url 等）
    model: LLMModel,                   # 模型配置（模型名称、context 大小等）
    *,
    thinking: bool | None = None,      # 是否启用思考模式
    session_id: str | None = None,     # 会话 ID（用于 prompt cache）
    oauth: OAuthManager | None = None, # OAuth 管理器（用户认证）
) -> LLM | None:                       # 可能返回 None（未配置 API Key）
```

### 第一步：检查必要信息（114-117 行）

```python
if provider.type not in {"_echo", "_scripted_echo"} and (
    not provider.base_url or not model.model
):
    return None
```

如果不是测试用的 provider（`_echo`、`_scripted_echo`），且缺少必要信息（base_url 或 model name），直接返回 `None`。这就是"未登录状态"：LLM 对象为空，还能启动 CLI，但不能对话。

### 第二步：解析 API Key（119-123 行）

```python
resolved_api_key = (
    oauth.resolve_api_key(provider.api_key, provider.oauth)
    if oauth and provider.oauth
    else provider.api_key.get_secret_value()
)
```

如果配置了 OAuth，调用 `oauth.resolve_api_key()` 从本地缓存或用户认证获取 API Key；否则直接用 `provider.api_key`（明文或从环境变量）。

### 第三步：根据 provider 类型实例化 SDK 客户端（125-220 行）

这是核心，用 `match` 语句根据 `provider.type` 分发：

**case "kimi"（126-147）**

```python
from kosong.chat_provider.kimi import Kimi

chat_provider = Kimi(
    model=model.model,
    base_url=provider.base_url,
    api_key=resolved_api_key,
    default_headers=_kimi_default_headers(provider, oauth),
)

gen_kwargs: Kimi.GenerationKwargs = {}
if session_id:
    gen_kwargs["prompt_cache_key"] = session_id  # ← 启用 prompt cache（同一会话复用）
if temperature := os.getenv("KIMI_MODEL_TEMPERATURE"):
    gen_kwargs["temperature"] = float(temperature)
# ... 还有 top_p、max_tokens ...

if gen_kwargs:
    chat_provider = chat_provider.with_generation_kwargs(**gen_kwargs)
```

关键：`prompt_cache_key = session_id` 告诉 Kimi 服务器"这是同一个会话"，可以复用之前的 prompt cache，加快速度。

**case "openai_legacy" 和 "openai_responses"（148-163）**

```python
chat_provider = OpenAILegacy(
    model=model.model,
    base_url=provider.base_url,
    api_key=resolved_api_key,
)
```

实例化 OpenAI 兼容的 SDK。

**case "anthropic"（164-173）**

```python
chat_provider = Anthropic(
    model=model.model,
    base_url=provider.base_url,
    api_key=resolved_api_key,
    default_max_tokens=50000,
    metadata={"user_id": session_id} if session_id else None,
)
```

Anthropic 需要指定最大 token 数。

**case "google_genai" | "gemini"（174-181）**

```python
chat_provider = GoogleGenAI(
    model=model.model,
    base_url=provider.base_url,
    api_key=resolved_api_key,
)
```

Google Gemini API。

**case "vertexai"（182-191）**

```python
os.environ.update(provider.env or {})  # ← 设置环境变量（GCP 认证用）
chat_provider = GoogleGenAI(
    model=model.model,
    base_url=provider.base_url,
    api_key=resolved_api_key,
    vertexai=True,  # ← 用 VertexAI 模式连接 Google
)
```

Google VertexAI（企业版 Gemini）。

**case "_echo"（192-195）**

```python
chat_provider = EchoChatProvider()
```

测试用的"假" LLM，直接回显用户输入。

**case "_scripted_echo"（196-204）**

```python
scripts = _load_scripted_echo_scripts()
chat_provider = ScriptedEchoChatProvider(scripts, trace=trace)
```

测试用的"脚本" LLM，按预先定义的脚本回应。

**case "_chaos"（205-220）**

```python
chat_provider = ChaosChatProvider(
    provider=Kimi(...),
    chaos_config=ChaosConfig(
        error_probability=0.8,   # 80% 概率出错
        error_types=[429, 500, 503],
    ),
)
```

测试用的"混沌" LLM，模拟网络故障和 API 错误。

### 第四步：提取模型能力（222 行）

```python
capabilities = derive_model_capabilities(model)
```

根据模型名字推断它的能力：

```python
def derive_model_capabilities(model: LLMModel) -> set[ModelCapability]:
    capabilities = set(model.capabilities or ())
    # 如果模型名字里有 "thinking" 或 "reason"，就标记为支持思考
    if "thinking" in model.model.lower() or "reason" in model.model.lower():
        capabilities.update(("thinking", "always_thinking"))
    # kimi-for-coding 特殊处理
    elif model.model in {"kimi-for-coding", "kimi-code"}:
        capabilities.update(("thinking", "image_in", "video_in"))
    return capabilities
```

能力包括：`image_in`（支持输入图片）、`video_in`（支持输入视频）、`thinking`（支持思考）等。

### 第五步：配置思考模式（224-229 行）

```python
if "always_thinking" in capabilities or (thinking is True and "thinking" in capabilities):
    chat_provider = chat_provider.with_thinking("high")  # 启用思考
elif thinking is False:
    chat_provider = chat_provider.with_thinking("off")   # 禁用思考
# 如果 thinking is None，保持默认
```

优先级：模型本身要求思考（`always_thinking`）→ 强制启用；用户明确指定 `--thinking` → 按用户要求；都没指定 → 保持默认。

### 第六步：组装返回（231-237 行）

```python
return LLM(
    chat_provider=chat_provider,    # 实际的 SDK 客户端
    max_context_size=model.max_context_size,
    capabilities=capabilities,
    model_config=model,
    provider_config=provider,
)
```

把所有信息包装成一个 `LLM` 对象。

### 整体流程图

```Plain
create_llm(provider, model)
    │
    ├─ ① 检查必要信息（API Key、model name）
    │    如果缺少 → return None
    │
    ├─ ② 解析 API Key
    │    OAuth 模式：从 oauth.resolve_api_key()
    │    直接模式：从 provider.api_key
    │
    ├─ ③ 根据 provider.type 分发
    │    kimi          → Kimi(...)
    │    openai_*      → OpenAI*(...)
    │    anthropic     → Anthropic(...)
    │    gemini        → GoogleGenAI(...)
    │    vertexai      → GoogleGenAI(vertexai=True)
    │    _echo         → EchoChatProvider()
    │    _scripted     → ScriptedEchoChatProvider(...)
    │    _chaos        → ChaosChatProvider(...)
    │
    ├─ ④ 提取模型能力
    │    从模型名字推断：image_in, video_in, thinking, always_thinking
    │
    ├─ ⑤ 配置思考模式
    │    always_thinking → 强制启用
    │    thinking=True  → 启用
    │    thinking=False → 禁用
    │
    └─ ⑥ 返回 LLM 对象
```

### 关键概念

| 概念 | 说明 |
| --- | --- |
| `ChatProvider` | 一个抽象接口，支持 async 调用 LLM，返回 tool calls、thinking 等 |
| `LLM` | 封装了 `ChatProvider`，还有 capabilities、context size 等元数据 |
| `session_id` 作为 `prompt_cache_key` | Kimi 的 prompt cache 技术，同会话内复用 system prompt 的 cache |
| `oauth.resolve_api_key()` | 如果没有本地 token，弹出用户认证流程；有的话直接返回缓存 |
| `thinking` 模式 | 部分模型（如 kimi-k2.5）支持让 LLM 先思考再回答，需要显式启用 |

---

## `Runtime.create` 详解

`Runtime` 是 **Agent 的运行时环境**，包含所有 Agent 需要的基础设施和配置。`create` 方法就是把这些基础设施一步步准备好。

### 函数签名

```python
async def create(
    config: Config,                      # 全局配置（models、providers、services）
    oauth: OAuthManager,                 # OAuth 认证管理器
    llm: LLM | None,                     # LLM 客户端（可能为 None 如果未登录）
    session: Session,                    # 当前会话（work dir、session id）
    yolo: bool,                          # 是否自动批准所有工具调用
    skills_dir: KaosPath | None = None,  # 自定义 skills 目录
) -> Runtime:
```

### 阶段 ①：并行加载基础信息

```python
ls_output, agents_md, environment = await asyncio.gather(
    list_directory(session.work_dir),  # 列出工作目录内容
    load_agents_md(session.work_dir),  # 读取 AGENTS.md
    Environment.detect(),              # 检测系统环境
)
```

用 `asyncio.gather` 并发执行三个 I/O 操作：

| 操作 | 作用 |
| --- | --- |
| `list_directory(work_dir)` | 列出项目根目录的所有文件，注入 system prompt 让 LLM 看到项目结构 |
| `load_agents_md(work_dir)` | 读取 `AGENTS.md`，包含项目的 build/test/conventions 等信息 |
| `Environment.detect()` | 检测系统环境：shell 路径、Python 版本、操作系统等 |

### 阶段 ②：发现并格式化 Skills

```python
skills_roots = await resolve_skills_roots(session.work_dir, skills_dir_override=skills_dir)
# 按优先级返回 skills 目录：
#   .agents/skills/  （项目级，优先级最高）
#   ~/.kimi/skills/  （用户级）
#   内置 skills/     （全局）

skills = await discover_skills_from_roots(skills_roots)
# 扫描所有 skills 目录，读取每个 SKILL.md 的 frontmatter
# 返回 Skill 对象列表

skills_by_name = index_skills(skills)
# 构建 name → Skill 的映射表，便于后续查询

skills_formatted = "\n".join((
    f"- {skill.name}\n"
    f"  - Path: {skill.skill_md_file}\n"
    f"  - Description: {skill.description}"
    for skill in skills
))
# 格式化为字符串，用于注入 system prompt
# 例如：
#   - citadel
#     - Path: /Users/.../skills/citadel/SKILL.md
#     - Description: 学城官方Skill...
```

### 阶段 ③：恢复并清理额外目录

```python
# Session 状态里可能保存了额外的工作目录
additional_dirs: list[KaosPath] = []
for dir_str in session.state.additional_dirs:
    d = KaosPath(dir_str).canonical()
    if await d.is_dir():
        additional_dirs.append(d)       # 目录还存在 → 保留
    else:
        logger.warning(...)             # 目录已删除 → 警告并移除
        pruned = True

if pruned:
    session.state.additional_dirs = valid_dir_strs
    session.save_state()               # 更新 session state，写回磁盘

# 为每个额外目录列出文件，注入 system prompt
additional_dirs_info = ""
if additional_dirs:
    for d in additional_dirs:
        dir_ls = await list_directory(d)
        additional_dirs_info += f"### `{d}`\n\n```\n{dir_ls}\n```"
```

Agent 可能需要处理多个相关项目，Session 记住了这些"额外工作目录"，这里是清理已删除的目录并列出剩余目录的文件。

### 阶段 ④：配置审批状态

```python
# 合并命令行参数（--yolo）和 session 保存的状态
effective_yolo = yolo or session.state.approval.yolo

# 从 session 恢复上次的"自动批准的工具"列表
saved_actions = set(session.state.approval.auto_approve_actions)

def _on_approval_change() -> None:
    # 回调函数：当审批状态变化时，更新 session 并持久化
    session.state.approval.yolo = approval_state.yolo
    session.state.approval.auto_approve_actions = set(approval_state.auto_approve_actions)
    session.save_state()

approval_state = ApprovalState(
    yolo=effective_yolo,
    auto_approve_actions=saved_actions,
    on_change=_on_approval_change,
)
```

如果用户之前设置 `yolo=True`（自动批准所有），这一次仍然继续；如果用户之前为某些工具启用了"自动批准"，这里恢复这些设置。

### 阶段 ⑤：组装 Runtime 对象

```python
return Runtime(
    config=config,
    oauth=oauth,
    llm=llm,
    session=session,

    builtin_args=BuiltinSystemPromptArgs(
        KIMI_NOW=datetime.now().astimezone().isoformat(),  # 当前时间（ISO 格式）
        KIMI_WORK_DIR=session.work_dir,                    # 当前工作目录路径
        KIMI_WORK_DIR_LS=ls_output,                        # 工作目录文件列表
        KIMI_AGENTS_MD=agents_md or "",                    # AGENTS.md 内容
        KIMI_SKILLS=skills_formatted or "No skills found.", # 所有可用 skills 列表
        KIMI_ADDITIONAL_DIRS_INFO=additional_dirs_info,    # 额外目录的文件列表
    ),

    denwa_renji=DenwaRenji(),      # 子代理通信管理器
    approval=Approval(state=approval_state),  # 工具执行审批管理器
    labor_market=LaborMarket(),    # 管理所有可用的子代理
    environment=environment,       # 系统环境信息
    skills=skills_by_name,         # Skill 的 name → Skill 映射表
    additional_dirs=additional_dirs,  # 额外工作目录列表
)
```

### 整体流程图

```Plain
Runtime.create(config, oauth, llm, session, yolo)
    │
    ├─ 阶段①：并行加载基础信息
    │   ├─ list_directory(work_dir)      → KIMI_WORK_DIR_LS
    │   ├─ load_agents_md(work_dir)      → KIMI_AGENTS_MD
    │   └─ Environment.detect()          → shell、OS 信息
    │
    ├─ 阶段②：发现 Skills
    │   ├─ resolve_skills_roots()        → 找 skills 目录
    │   ├─ discover_skills_from_roots()  → 读 SKILL.md
    │   ├─ index_skills()                → 构建 name→Skill 映射
    │   └─ 格式化为字符串               → KIMI_SKILLS
    │
    ├─ 阶段③：恢复额外目录
    │   ├─ 检查 session.state.additional_dirs 是否存在
    │   ├─ 删除已不存在的目录
    │   └─ 列出剩余目录的文件           → KIMI_ADDITIONAL_DIRS_INFO
    │
    ├─ 阶段④：配置审批
    │   ├─ 合并 CLI yolo 参数 + session 状态
    │   └─ 恢复自动批准的工具列表
    │
    └─ 阶段⑤：组装 Runtime 对象
        ├─ BuiltinSystemPromptArgs（6 个变量注入 system prompt）
        ├─ Approval（审批管理）
        ├─ LaborMarket（子代理管理）
        └─ 返回 Runtime
```

### 关键概念

| 概念 | 说明 |
| --- | --- |
| `BuiltinSystemPromptArgs` | 6 个动态变量，在 Agent 启动时自动注入到 system prompt（通过 Jinja2 模板） |
| `asyncio.gather` | 并发执行多个异步操作，加快启动速度 |
| `skills_by_name` | 映射表，Agent 运行时通过 skill name 快速查找 Skill |
| `additional_dirs` | 支持工作在多个相关项目上（比如微服务开发） |
| `ApprovalState` | 记住用户的审批偏好（YOLO、自动批准特定工具等） |
| `DenwaRenji` | 子代理通信管理器（"電話レンジ"，管理子 Agent 的热线通信） |

---

## system.md 中的所有可注入变量

`system.md` 是 Agent 的 system prompt 模板，使用 Jinja2 语法，运行时会把变量替换为实际内容再发给 LLM。模板里共有 **7 个变量**（6 个 builtin + 1 个 agent spec 参数）。

### ① 固定变量（来自 `BuiltinSystemPromptArgs`）

| 变量名 | 行号 | 来源 | 作用 |
| --- | --- | --- | --- |
| `${KIMI_NOW}` | 60 | `datetime.now().astimezone().isoformat()` | 当前时间（ISO 格式） |
| `${KIMI_WORK_DIR}` | 64 | `session.work_dir` | 当前工作目录路径 |
| `${KIMI_WORK_DIR_LS}` | 69 | `list_directory(session.work_dir)` | 工作目录的文件列表 |
| `${KIMI_AGENTS_MD}` | 99 | `load_agents_md(session.work_dir) or ""` | 当前项目的 AGENTS.md 内容（从 work_dir 加载） |
| `${KIMI_SKILLS}` | 121 | `skills_formatted` | 所有已安装 skill 的列表 |
| `${KIMI_ADDITIONAL_DIRS_INFO}` | 79 | 条件变量，从 session 恢复 | 额外工作目录的文件列表（有 Jinja2 条件判断） |

### ② agent spec 参数（来自 agent.yaml）

| 变量名 | 行号 | 来源 | 作用 |
| --- | --- | --- | --- |
| `${ROLE_ADDITIONAL}` | 5 | `agent.yaml` 中的 `system_prompt_args.ROLE_ADDITIONAL` | 自定义角色补充信息 |

### 完整的变量映射表

在 `Runtime.create()` 里，每个变量的来源：

```python
ls_output    = await list_directory(session.work_dir)   # → KIMI_WORK_DIR_LS
agents_md    = await load_agents_md(session.work_dir)   # → KIMI_AGENTS_MD
environment  = await Environment.detect()               # （不直接注入，存在 Runtime）
skills_formatted = ...                                  # → KIMI_SKILLS
additional_dirs_info = ...                              # → KIMI_ADDITIONAL_DIRS_INFO

builtin_args = BuiltinSystemPromptArgs(
    KIMI_NOW=datetime.now().astimezone().isoformat(),
    KIMI_WORK_DIR=session.work_dir,
    KIMI_WORK_DIR_LS=ls_output,
    KIMI_AGENTS_MD=agents_md or "",
    KIMI_SKILLS=skills_formatted or "No skills found.",
    KIMI_ADDITIONAL_DIRS_INFO=additional_dirs_info,
)
```

### 变量在 system.md 中的用法

```Plain
第 5 行：${ROLE_ADDITIONAL}
         ↑ agent spec 的自定义补充

第 60 行：${KIMI_NOW}
          ↑ 当前时间

第 64 行：${KIMI_WORK_DIR}
          ↑ 工作目录路径

第 69 行：${KIMI_WORK_DIR_LS}
          ↑ 工作目录内容列表

第 73-80 行：{% if KIMI_ADDITIONAL_DIRS_INFO %}...{{ KIMI_ADDITIONAL_DIRS_INFO }}...{% endif %}
             ↑ 条件判断：只有当有额外目录时才显示

第 99 行：${KIMI_AGENTS_MD}
          ↑ 项目的 AGENTS.md 内容（核心！）

第 121 行：${KIMI_SKILLS}
           ↑ 所有 skill 列表
```

### 整体流程图

```Plain
system.md 模板（Jinja2 格式）
    ↓
render() 时需要替换的变量：
    ├─ BuiltinSystemPromptArgs 中的 6 个变量
    │   ├─ KIMI_NOW（时间）
    │   ├─ KIMI_WORK_DIR（路径）
    │   ├─ KIMI_WORK_DIR_LS（工作目录内容）
    │   ├─ KIMI_AGENTS_MD（项目信息）← 从当前 work_dir 动态读取！
    │   ├─ KIMI_SKILLS（skill 列表）
    │   └─ KIMI_ADDITIONAL_DIRS_INFO（额外目录）
    │
    └─ agent.yaml 中的参数
        └─ ROLE_ADDITIONAL（自定义补充）

最终 → render() 后的 system prompt 发给 LLM
```

### 变量汇总

| 变量 | 必需 | 可选 | 动态 |
| --- | --- | --- | --- |
| `ROLE_ADDITIONAL` | ❌ | ✅ 来自 agent.yaml | ❌ 固定 |
| `KIMI_NOW` | ✅ | ❌ | ✅ 每次运行时刷新 |
| `KIMI_WORK_DIR` | ✅ | ❌ | ✅ 按 session 配置 |
| `KIMI_WORK_DIR_LS` | ✅ | ❌ | ✅ 每次运行时扫描 |
| `KIMI_AGENTS_MD` | ✅ | ❌ | ✅ 从当前 work_dir 动态读取 |
| `KIMI_SKILLS` | ✅ | ❌ | ✅ 扫描 skill 目录 |
| `KIMI_ADDITIONAL_DIRS_INFO` | ❌ | ✅ 有条件判断 | ✅ 从 session 恢复 |

---

## `resolve_skills_roots` 详解

这个函数的职责是：**找出所有 skill 应该从哪些目录加载，返回一个有优先级的目录列表**。

### 函数签名

```python
async def resolve_skills_roots(
    work_dir: KaosPath,                           # 当前工作目录
    *,
    skills_dir_override: KaosPath | None = None,  # 强制使用这个目录（覆盖自动发现）
) -> list[KaosPath]:                              # 返回有优先级的目录列表
```

### 完整实现

```python
async def resolve_skills_roots(work_dir, skills_dir_override=None):
    roots: list[KaosPath] = []

    # ① 检查是否支持内置 skills
    if _supports_builtin_skills():
        roots.append(KaosPath.unsafe_from_local_path(get_builtin_skills_dir()))
        # 内置 skills 目录：src/kimi_cli/skills/

    # ② 如果用户指定了 --skills-dir，就只用这个
    if skills_dir_override is not None:
        roots.append(skills_dir_override)
        return roots  # ← 提前返回！不再查找 user/project skills

    # ③ 查找用户级 skills 目录
    if user_dir := await find_user_skills_dir():
        roots.append(user_dir)

    # ④ 查找项目级 skills 目录
    if project_dir := await find_project_skills_dir(work_dir):
        roots.append(project_dir)

    return roots
```

### 步骤 ①：内置 skills

```python
if _supports_builtin_skills():
    roots.append(KaosPath.unsafe_from_local_path(get_builtin_skills_dir()))
```

检查当前 KAOS 后端是否为 `local` 或 `acp`，是的话把内置 skills 目录加入列表：

```Plain
src/kimi_cli/skills/   ← 跟 kimi-cli 源码一起打包，必定存在
```

### 步骤 ②：用户指定的目录覆盖

```python
if skills_dir_override is not None:
    roots.append(skills_dir_override)
    return roots  # ← 直接返回，不再往下找！
```

如果用户运行 `kimi --skills-dir /custom/path`，就只用这个目录，忽略其他所有目录。

### 步骤 ③：用户级 skills 目录

```python
if user_dir := await find_user_skills_dir():
    roots.append(user_dir)
```

`find_user_skills_dir()` 按优先级依次检查，返回**第一个存在的目录**：

```Plain
~/.config/agents/skills/   ← 优先级 1
~/.agents/skills/          ← 优先级 2
~/.kimi/skills/            ← 优先级 3
~/.claude/skills/          ← 优先级 4
~/.codex/skills/           ← 优先级 5
```

### 步骤 ④：项目级 skills 目录

```python
if project_dir := await find_project_skills_dir(work_dir):
    roots.append(project_dir)
```

`find_project_skills_dir(work_dir)` 按优先级依次检查，返回**第一个存在的目录**：

```Plain
<work_dir>/.agents/skills/   ← 优先级 1
<work_dir>/.kimi/skills/     ← 优先级 2
<work_dir>/.claude/skills/   ← 优先级 3
<work_dir>/.codex/skills/    ← 优先级 4
```

### 完整优先级图

```Plain
resolve_skills_roots(work_dir=/Users/thosor)
    │
    ├─ 步骤①：内置 skills
    │   └─ src/kimi_cli/skills/  ✅
    │
    ├─ 步骤②：override（如果有 --skills-dir）
    │   └─ 直接返回，不继续往下找
    │
    ├─ 步骤③：用户级 skills
    │   ├─ ~/.config/agents/skills/  ❌
    │   ├─ ~/.agents/skills/         ❌
    │   ├─ ~/.kimi/skills/           ✅ 返回这个
    │   ├─ ~/.claude/skills/         （不检查）
    │   └─ ~/.codex/skills/          （不检查）
    │
    └─ 步骤④：项目级 skills
        ├─ /Users/thosor/.agents/skills/  ❌
        ├─ /Users/thosor/.kimi/skills/    ❌
        ├─ /Users/thosor/.claude/skills/  ❌
        └─ /Users/thosor/.codex/skills/   ❌

最终返回：[
    src/kimi_cli/skills,   ← 内置
    ~/.kimi/skills         ← 用户级
]
```

### 关键概念

| 概念 | 说明 |
| --- | --- |
| **内置 skills** | 跟 kimi-cli 源码一起打包的 skill（必定存在） |
| **用户级 skills** | 用户全局安装的 skill（多个候选目录，取第一个存在的） |
| **项目级 skills** | 项目目录下的 skill（优先级最低） |
| **skills_dir_override** | CLI 参数 `--skills-dir`，优先级最高，完全跳过自动发现 |
| **优先级** | 内置 → 用户 → 项目（后面的会覆盖前面的同名 skill） |

---

## `parse_skill_text` 详解

这个函数的职责是：**从 SKILL.md 的内容（字符串）提取名称、描述、类型等信息，构建一个 **`**Skill**`** 对象**。

### 函数签名

```python
def parse_skill_text(
    content: str,       # SKILL.md 的完整文本内容
    *,
    dir_path: KaosPath  # SKILL.md 所在的目录（用作 fallback）
) -> Skill:             # 返回解析后的 Skill 对象
```

### 完整实现

```python
def parse_skill_text(content: str, *, dir_path: KaosPath) -> Skill:
    # 步骤① 解析 frontmatter
    frontmatter = parse_frontmatter(content) or {}

    # 步骤② 提取关键字段，有 fallback
    name = frontmatter.get("name") or dir_path.name
    description = frontmatter.get("description") or "No description provided."
    skill_type = frontmatter.get("type") or "standard"

    # 步骤③ 验证 type
    if skill_type not in ("standard", "flow"):
        raise ValueError(f'Invalid skill type "{skill_type}"')

    # 步骤④ 如果是 flow 类型，解析 flow 定义
    flow = None
    if skill_type == "flow":
        try:
            flow = _parse_flow_from_skill(content)
        except ValueError as exc:
            logger.error("Failed to parse flow skill {name}: {error}", ...)
            skill_type = "standard"  # ← 降级到 standard
            flow = None

    # 步骤⑤ 返回 Skill 对象
    return Skill(
        name=name,
        description=description,
        type=skill_type,
        dir=dir_path,
        flow=flow,
    )
```

### 步骤 ①：`parse_frontmatter` 解析 YAML 块

```python
def parse_frontmatter(text: str) -> dict[str, Any] | None:
    lines = text.splitlines()
    if not lines or lines[0].strip() != "---":
        return None                    # 第一行不是 ---，直接返回 None

    frontmatter_lines: list[str] = []
    for line in lines[1:]:
        if line.strip() == "---":
            break                      # 找到结束的 ---，停止收集
        frontmatter_lines.append(line)
    else:
        return None                    # 没找到结束的 ---，返回 None

    raw_data = yaml.safe_load("\n".join(frontmatter_lines).strip())
    return cast(dict[str, Any], raw_data)
```

对于 citadel 的 SKILL.md：

```markdown
---
name: citadel
description: "学城官方Skill：..."
metadata:
  skillhub.creator: "rui.zou"
  skillhub.version: "V3"
---

# 学城文档操作和管理
...
```

`parse_frontmatter` 返回：

```python
{
    "name": "citadel",
    "description": "学城官方Skill：...",
    "metadata": {"skillhub.creator": "rui.zou", "skillhub.version": "V3"}
}
```

### 步骤 ②：提取字段，有 fallback

`name` 优先取 frontmatter 里的值，没有就用目录名：

| 场景 | frontmatter.name | dir_path | 结果 |
| --- | --- | --- | --- |
| 正常情况 | `"citadel"` | `.../citadel/` | `"citadel"` |
| 没有 name 字段 | `None` | `.../my-skill/` | `"my-skill"` |

### 步骤 ③④：skill 类型

只允许两种类型：`"standard"`（普通 markdown 指导）和 `"flow"`（包含可执行的 mermaid/d2 流程图）。如果是 `"flow"` 类型，会从 SKILL.md 正文里找代码块解析流程图；解析失败则自动降级为 `"standard"`。

### 步骤 ⑤：返回的 Skill 对象

```python
class Skill(BaseModel):
    name: str                    # skill 的名称
    description: str             # 简短描述（注入 system prompt 展示给 LLM）
    type: SkillType = "standard" # "standard" 或 "flow"
    dir: KaosPath                # SKILL.md 所在目录
    flow: Flow | None = None     # flow 类型的流程定义
```

`dir` 字段很关键——Agent 运行时读取 SKILL.md 完整内容时，就是通过 `skill.dir / "SKILL.md"` 找到文件的。

### 总结

| 阶段 | 做什么 | 来源 |
| --- | --- | --- |
| ① 解析 frontmatter | 提取 YAML 块（name、description、type 等） | SKILL.md 开头 |
| ② 提取字段 | 从 frontmatter 取值，有 fallback | YAML + 目录名 |
| ③ 验证 type | 确保只有 `"standard"` 或 `"flow"` | frontmatter |
| ④ 解析 flow | 如果是 flow，从代码块提取 mermaid/d2 | SKILL.md 正文 |
| ⑤ 返回 Skill | 组装成 Skill 对象 | 以上所有 |

---

## `additional_dirs` 的实际作用

### 用途：多项目工作支持

允许 Agent 同时处理**多个不相关的项目目录**，而不仅限于一个 `work_dir`。

### 三种添加方式

**① 启动时通过 CLI 参数**

```bash
kimi --add-dir /path/to/project1 --add-dir /path/to/project2
```

**② 运行中通过斜杠命令**

```Plain
/add-dir /path/to/project3
```

**③ Session 持久化**

一旦添加，目录信息保存在 `~/.kimi/sessions/<id>/state.json`，下次启动自动恢复。

### 实际工作流程

```Plain
用户命令：/add-dir /path/to/project1
    │
    ▼
验证检查：
  ✓ 目录存在且可读
  ✓ 不在 work_dir 内（避免重复）
  ✓ 不在已有的 additional_dirs 内（避免重复）
    │
    ▼
添加到 runtime.additional_dirs
    │
    ▼
持久化到 session.state.additional_dirs
    │
    ▼
发送系统消息给 LLM：
  "The user has added an additional directory to the workspace: `/path/to/project1`
   Directory listing:
```

file1.py
file2.txt
subdir/
```
   You can now read, write, search, and glob files in this directory
   as if it were part of the working directory."
```

### LLM 能看到什么

system.md 里的条件块（第 73-80 行）：

```markdown
{% if KIMI_ADDITIONAL_DIRS_INFO %}

## Additional Directories

The following directories have been added to the workspace. You can read, write,
search, and glob files in these directories as part of your workspace scope.

${KIMI_ADDITIONAL_DIRS_INFO}
{% endif %}
```

如果添加了目录，LLM 会在 system prompt 里看到每个额外目录的文件列表，就像看到主工作目录一样。

### 工具支持

ReadFile / WriteFile 会检查文件是否在 workspace 内：

```python
def is_within_workspace(path, work_dir, additional_dirs=()):
    if is_within_directory(path, work_dir):
        return True
    return any(is_within_directory(path, d) for d in additional_dirs)
```

Glob / Grep 工具同样只能在 `work_dir + additional_dirs` 范围内搜索，访问其他路径会被拒绝。

### 使用场景

**场景 1：微服务开发**

```Plain
work_dir = /home/user/my-app        （主应用）
/add-dir /home/user/auth-service    （认证服务）
/add-dir /home/user/db-service      （数据库服务）

Agent 可以同时修改三个项目的代码
```

**场景 2：依赖项目开发**

```Plain
work_dir = /home/user/frontend      （前端项目）
/add-dir /home/user/shared-components  （共享组件库）

Agent 可以改动前端和组件库，然后执行 npm link
```

### 生命周期图

```Plain
Session 创建
    │
    ├─ work_dir = /path/to/main-project
    ▼
Runtime.create()
    ├─ 从 session.state 读取 additional_dirs
    ├─ 验证每个目录是否存在（删除已不存在的）
    ├─ 格式化为 markdown（KIMI_ADDITIONAL_DIRS_INFO）
    └─ 注入到 system prompt
    │
    ▼
LLM 运行时
    ├─ 用户执行 /add-dir /new/project
    ├─ 验证 + 添加到 runtime.additional_dirs
    ├─ 持久化到 session.state
    └─ 发送系统消息给 LLM
    │
    ▼
工具调用
    ├─ ReadFile / WriteFile → 检查 is_within_workspace()
    └─ Glob / Grep → 只能在 work_dir + additional_dirs 内搜索
    │
    ▼
Session 恢复（下次启动）
    └─ 自动加载 additional_dirs，继续上次工作
```

### 总结

| 特性 | 说明 |
| --- | --- |
| **核心功能** | 让 Agent 同时处理多个独立项目 |
| **添加方式** | CLI 参数 `--add-dir` 或运行时 `/add-dir` |
| **持久化** | 保存在 session state，下次启动自动恢复 |
| **工具支持** | ReadFile / WriteFile / Glob / Grep 都支持 |
| **权限边界** | 只能访问 work_dir + additional_dirs，其他地方被拒绝 |
| **LLM 可见性** | 通过 system prompt 告知 LLM 有哪些额外目录 |

---

## `type: flow` vs `type: standard` 的区别

### 解析阶段的区别

Standard Skill 只需要 `name`、`description`，`flow` 字段为 `None`；Flow Skill 还要从 SKILL.md 正文里解析 mermaid/d2 代码块，构建出包含节点和边的 `Flow` 对象：

```python
# Standard Skill
Skill(name="citadel", description="学城官方Skill：...", type="standard", flow=None)

# Flow Skill
Skill(
    name="my-workflow",
    description="执行工作流...",
    type="flow",
    flow=Flow(nodes={...}, outgoing={...}, begin_id="start", end_id="end")
)
```

### 运行时的特殊处理：斜杠命令注册

两种类型会注册**不同前缀**的斜杠命令：

```python
# Standard Skill → /skill:citadel
commands.append(SlashCommand(
    name=f"skill:{skill.name}",
    func=self._make_skill_runner(skill),  # 触发后读取 SKILL.md 全文
))

# Flow Skill → /flow:my-workflow
runner = FlowRunner(skill.flow, name=skill.name)
commands.append(SlashCommand(
    name=f"flow:{skill.name}",
    func=runner.run,  # 执行流程图逻辑
))
```

执行 `/skill:citadel` → LLM 读取 SKILL.md 全文，自由处理；执行 `/flow:my-workflow` → **按流程图逐步执行**，不是读文本。

### Flow 的执行流程

`FlowRunner.run()` 从 BEGIN 节点出发，循环执行每个节点直到 END：

```python
async def run(self, soul: KimiSoul, args: str) -> None:
    current_id = self._flow.begin_id  # 从 BEGIN 节点开始

    while True:
        node = self._flow.nodes[current_id]
        edges = self._flow.outgoing.get(current_id, [])

        if node.kind == "end":
            return  # 到达 END，流程结束

        if node.kind == "begin":
            current_id = edges[0].dst  # BEGIN 直接跳到下一个节点
            continue

        # 执行 TASK 或 DECISION 节点
        next_id, steps_used = await self._execute_flow_node(soul, node, edges)
        current_id = next_id  # 移动到下一个节点
```

### 节点类型详解

**TASK 节点**：LLM 执行节点的 `label`（提示词），然后强制转移到下一个节点（单条出边）。

**DECISION 节点**：LLM 执行节点提示词，但必须用 `<choice>` 标签选择一条出边：

```Plain
节点提示词："文件大小为 100KB。选择处理方式：
   - 直接读取
   - 流式处理
   Reply with a choice using <choice>...</choice>."

LLM 回复："文件较小，我选择直接读取。<choice>直接读取</choice>"
系统解析：choice = "直接读取"，跳到对应分支
```

### 完整的流程图例子

```Plain
SKILL.md 中的 flow 定义（mermaid）：

graph TD
    BEGIN["begin"]
    BEGIN --> A["TASK: 分析代码结构"]
    A --> B{"DECISION: 发现 Bug 了吗？"}
    B -->|Yes| C["TASK: 生成 Bug 修复建议"]
    B -->|No| D["TASK: 总结代码质量"]
    C --> END["end"]
    D --> END

执行流程：
1. BEGIN → TASK：LLM 分析代码结构
2. DECISION：LLM 判断是否有 Bug，输出 <choice>Yes</choice>
3. TASK：LLM 生成修复建议
4. END，流程完成
```

### 关键区别总结

| 特性 | Standard | Flow |
| --- | --- | --- |
| **激活方式** | `/skill:name` | `/flow:name` |
| **Flow 对象** | `None` | `Flow(...)` |
| **执行模式** | 读 SKILL.md，LLM 自由处理 | 按流程图逻辑，LLM 逐步执行 |
| **节点类型** | N/A | BEGIN / END / TASK / DECISION |
| **分支选择** | LLM 自由决定 | LLM 必须用 `<choice>` 标签 |
| **用途** | 知识/工具指南 | 结构化工作流 |

### 什么时候用哪种

| 问题 | 答案 |
| --- | --- |
| **什么时候用 flow？** | 需要引导 LLM 按特定步骤执行，且步骤间有条件分支 |
| **什么时候用 standard？** | 提供知识/工具指导，LLM 自由选择如何处理 |

## `/` 斜杠命令的作用

### 本质：特殊命令解析

`/` 开头的输入被识别为**斜杠命令**（slash command），而不是普通对话。

```python
# 解析逻辑（slashcmd.py 第 103-124 行）
def parse_slash_command_call(user_input: str) -> SlashCommandCall | None:
    user_input = user_input.strip()
    
    # ① 检查是否以 / 开头
    if not user_input or not user_input.startswith("/"):
        return None  # ← 不是斜杠命令
    
    # ② 用正则提取命令名
    name_match = re.match(r"^\/([a-zA-Z0-9_-]+(?::[a-zA-Z0-9_-]+)*)", user_input)
    # ↑ 支持 :（用于 skill:xxx 和 flow:xxx）
    
    if not name_match:
        return None
    
    command_name = name_match.group(1)  # 例如 "skill:citadel"
    raw_args = user_input[name_match.end():].lstrip()  # 后面的参数
    
    return SlashCommandCall(name=command_name, args=raw_args, raw_input=user_input)
```

### 支持的命令格式

```text
/help                    ← 标准斜杠命令
/skill:citadel           ← skill 命令（动态注册）
/flow:my-workflow        ← flow 命令（动态注册）
/add-dir /path           ← 带参数的命令
```

正则模式允许用 `:` 做命名空间：`/[a-zA-Z0-9_-]+(?::[a-zA-Z0-9_-]+)*`

## 完整的执行流程

### 流程①：用户输入

```text
用户在 shell 中输入："/skill:citadel"
```

### 流程②：识别和路由（kimisoul.py 第 237-263 行）

```python
async def run(self, user_input: str):
    text_input = user_message.extract_text("").strip()
    
    # 步骤① 尝试解析为斜杠命令
    if command_call := parse_slash_command_call(text_input):
        # command_call.name = "skill:citadel"
        # command_call.args = ""（如果有额外参数，这里存储）
        
        # 步骤② 从注册表查找
        command = self._find_slash_command(command_call.name)
        if command is None:
            wire_send(TextPart(text=f'Unknown slash command...'))
        else:
            # 步骤③ 执行对应的处理函数
            ret = command.func(self, command_call.args)
            if isinstance(ret, Awaitable):
                await ret
    else:
        # 不是斜杠命令，进入普通 Agent 循环
        await self._turn(user_message)
```

### 流程③：斜杠命令的注册（kimisoul.py 第 277-325 行）

启动时，系统会**动态生成**两组斜杠命令：

#### 一类：Standard Skill 命令

```python
for skill in self._runtime.skills.values():
    if skill.type not in ("standard", "flow"):
        continue
    
    name = f"{SKILL_COMMAND_PREFIX}{skill.name}"
    # name = "skill:citadel"
    
    commands.append(SlashCommand(
        name=name,
        func=self._make_skill_runner(skill),  # ← 处理函数
        description=skill.description,
    ))
```

#### 二类：Flow Skill 命令

```python
for skill in self._runtime.skills.values():
    if skill.type != "flow":
        continue
    if skill.flow is None:
        continue
    
    command_name = f"{FLOW_COMMAND_PREFIX}{skill.name}"
    # command_name = "flow:my-workflow"
    
    runner = FlowRunner(skill.flow, name=skill.name)
    commands.append(SlashCommand(
        name=command_name,
        func=runner.run,  # ← 流程执行函数
        description=skill.description,
    ))
```

## 两种不同的处理方式

### Standard Skill：`/skill:citadel`

```python
async def _run_skill(soul: KimiSoul, args: str, *, _skill: Skill = skill):
    # 步骤① 读取 SKILL.md 全文
    skill_text = await read_skill_text(_skill)
    
    # 步骤② 如果有额外参数，追加到 skill 内容后
    if extra := args.strip():
        skill_text = f"{skill_text}\n\nUser request:\n{extra}"
    
    # 步骤③ 作为用户消息发给 LLM
    await soul._turn(Message(role="user", content=skill_text))
```

**行为**：读 SKILL.md 的完整内容，让 LLM 执行

### Flow Skill：`/flow:my-workflow`

```python
async def run(self, soul: KimiSoul, args: str):
    # 步骤① 从 BEGIN 节点开始
    current_id = self._flow.begin_id
    
    # 步骤② 按流程图逻辑一步步执行
    while True:
        node = self._flow.nodes[current_id]
        edges = self._flow.outgoing.get(current_id, [])
        
        if node.kind == "end":
            return  # 流程完成
        
        # 执行节点，获取下一个节点
        next_id, steps_used = await self._execute_flow_node(soul, node, edges)
        current_id = next_id
```

**行为**：按预定义的流程图执行，LLM 逐步完成任务

## Shell 中的处理（ui/shell/__init__.py 第 122-188 行）

```python
def _run_shell_command(self, command: str):
    # 步骤① 尝试解析斜杠命令
    if slash_cmd_call := parse_slash_command_call(command):
        # 步骤② 检查是否在 shell 模式支持
        if shell_mode_registry.find_command(slash_cmd_call.name):
            # Shell 级别的命令（内置的）
            await self._run_slash_command(slash_cmd_call)
            return
        else:
            # 不支持，提示用户
            console.print(
                f'[yellow]"/{slash_cmd_call.name}" is not available in shell mode. '
                "Press Ctrl-X to switch to agent mode.[/yellow]"
            )
            return
    
    # 不是斜杠命令，当作 shell 命令执行
    # ...执行普通的 bash 命令...
```

## 自动补全（prompt.py 第 59-131 行）

当用户输入 `/` 时，系统会自动显示可用的斜杠命令：

```python
class SlashCommandCompleter:
    def get_completions(self, document, complete_event):
        text = document.text_before_cursor
        
        # 只在输入 / 时触发
        if not token.startswith("/"):
            return
        
        # 模糊匹配所有已注册的斜杠命令
        # 显示格式：
        #   /skill:citadel      (学城官方Skill)
        #   /skill:gen-docs     (Generate docs...)
        #   /flow:release       (Execute release flow)
        #   /help               (Show help)
```

## 完整的命令体系

```text
斜杠命令（以 / 开头）
│
├─ 内置命令（soul_slash_registry）
│   ├─ /help (alias: /h, /?)
│   ├─ /add-dir <path>
│   ├─ /exit (alias: /quit)
│   ├─ /login
│   ├─ /logout
│   ├─ /export
│   └─ ... (更多内置命令)
│
├─ Standard Skill 命令（动态注册）
│   ├─ /skill:citadel
│   ├─ /skill:gen-docs
│   ├─ /skill:kimi-cli-help
│   └─ ... (任何 type: standard 的 skill)
│
└─ Flow Skill 命令（动态注册）
    ├─ /flow:release
    ├─ /flow:my-workflow
    └─ ... (任何 type: flow 的 skill)
```

## 为什么需要 `/` 前缀？

### ① 区分斜杠命令和普通对话

```text
/skill:citadel
  ↓ 识别为斜杠命令，直接执行对应函数
  
Tell me about Kimi
  ↓ 普通对话，发给 LLM 进行 Agent 循环
```

### ② 避免歧义

```text
不加 / 时：
  "citadel" → Agent 尝试理解，可能混淆

加 / 时：
  "/skill:citadel" → 明确是要激活 citadel skill
```

### ③ 支持自动补全

Shell 可以检测 `/` 前缀，触发补全器：

```text
用户输入：/sk<TAB>
系统补全为：/skill:
  ↓ 继续显示所有 skill:xxx 命令
```

## `Flow` 数据结构设计详解

### 3 个关键类型

#### 1. FlowNode —— 节点

```python
@dataclass(frozen=True, slots=True)
class FlowNode:
    id: str                          # 唯一标识符，如 "check_changes"
    label: str | list[ContentPart]   # 显示文本或富文本
    kind: FlowNodeKind               # "begin" | "end" | "task" | "decision"
```

**为什么这样设计？**

`**id**`：像数据库主键，全局唯一，用来在图中快速定位节点。

`**label**`：人类能读的文本，比如"检查包是否改过"。`str` 表示普通文本，`list[ContentPart]` 表示富文本（支持加粗、链接等）。

`**kind**`：节点类型标签，后续执行时根据类型不同处理。`begin` 是流程入口（只能有 1 个），`end` 是流程出口（只能有 1 个），`task` 是普通任务直接执行，`decision` 是决策/分支需要选择下一步。

`**frozen=True**`：节点不可变（创建后不能改），线程安全。`**slots=True**`：省内存优化。

#### 2. FlowEdge —— 边（箭头）

```python
@dataclass(frozen=True, slots=True)
class FlowEdge:
    src: str           # 起点 node id
    dst: str           # 终点 node id
    label: str | None  # 边上的标签，如 "yes" 或 "no"
```

**为什么这样设计？**

`**src**`** 和 **`**dst**`：用 ID 关联，不直接存 FlowNode 对象。这样做可以避免循环引用、节省内存，查询时也更方便（直接 ID 匹配）。

`**label**`：可选，用于决策节点区分不同分支：

```text
has_changes -> END:     "no"   ← label = "no"
has_changes -> confirm: "yes"  ← label = "yes"
```

如果没有分支选择，label 为 None。

#### 3. Flow —— 整个流程

```python
@dataclass(slots=True)
class Flow:
    nodes: dict[str, FlowNode]           # 所有节点，key=id
    outgoing: dict[str, list[FlowEdge]]  # 从每个节点出发的边
    begin_id: str                        # BEGIN 节点的 id
    end_id: str                          # END 节点的 id
```

**这是设计的关键！** 下面逐一讲解每个字段。

### 字段 1：`nodes` —— 节点字典

```python
nodes: dict[str, FlowNode]
```

数据形式：

```python
{
  'check_changes':    FlowNode(id='check_changes',    label='Check...', kind='task'),
  'has_changes':      FlowNode(id='has_changes',      label='Any packages...', kind='decision'),
  'confirm_versions': FlowNode(id='confirm_versions', label='For each...', kind='task'),
  ...
}
```

**为什么是字典？** 快速查询：`nodes['check_changes']` → O(1)，不用遍历全部节点。

### 字段 2：`outgoing` —— 出边表（图论中的"邻接表"）

```python
outgoing: dict[str, list[FlowEdge]]
```

数据形式：

```python
{
  'BEGIN': [FlowEdge(src='BEGIN', dst='understand', label=None)],

  'check_changes': [FlowEdge(src='check_changes', dst='has_changes', label=None)],

  'has_changes': [
    FlowEdge(src='has_changes', dst='END',              label='no'),
    FlowEdge(src='has_changes', dst='confirm_versions', label='yes'),
  ],

  'confirm_versions': [FlowEdge(src='confirm_versions', dst='update_files', label=None)],
  ...
}
```

**为什么不直接存"入边"？** 在执行流程时，需要知道"当前节点的下一步是什么"：

```python
current_node = 'has_changes'

# 问：这个节点的下一步是什么？
next_edges = outgoing[current_node]  # 直接查，O(1)
# [FlowEdge(...→END, 'no'), FlowEdge(...→confirm, 'yes')]

# 然后根据用户选择（"yes"/"no"）决定去哪个节点
```

如果存"入边"，就得遍历所有节点找"哪些指向我"，效率太低。

### 字段 3 & 4：`begin_id` 和 `end_id`

```python
begin_id: str = 'BEGIN'
end_id: str   = 'END'
```

**为什么单独存？** 执行流程时需要明确知道从哪里开始、到哪里结束：

```python
# 执行流程时需要知道：
start_node = nodes[flow.begin_id]   # 从这里开始
end_node   = nodes[flow.end_id]     # 执行到这里就完成

while current_id != flow.end_id:
    current_node = nodes[current_id]
    # 执行当前节点的逻辑
    ...
    # 然后根据 outgoing[current_id] 决定下一步
```

## 完整的使用示例

假设要执行一个流程，代码会这样用：

```python
flow = parse_d2_flowchart(d2_text)  # 得到 Flow 对象

# 1. 初始化：从 BEGIN 开始
current_id = flow.begin_id  # 'BEGIN'

# 2. 执行循环
while current_id != flow.end_id:
    current_node = flow.nodes[current_id]  # 获取节点信息

    if current_node.kind == 'begin':
        # 开始节点，直接走下一步
        current_id = flow.outgoing[current_id][0].dst

    elif current_node.kind == 'task':
        # 任务节点，执行某个函数/工具
        execute_task(current_node.label)
        current_id = flow.outgoing[current_id][0].dst

    elif current_node.kind == 'decision':
        # 决策节点，问用户选择
        edges = flow.outgoing[current_id]
        choice = ask_user([edge.label for edge in edges])
        # 根据选择走对应的分支
        current_id = [e.dst for e in edges if e.label == choice][0]

# 3. 到达 END 节点，流程完成
```

## 设计的优点

| 优点 | 说明 |
| --- | --- |
| **分离关注** | 节点、边、流程分别定义，职责清晰 |
| **高效查询** | 用字典存储，查询都是 O(1) |
| **灵活执行** | `outgoing` 字典直接支持任意流程拓扑 |
| **易于验证** | `begin_id` 和 `end_id` 清晰标记起终点 |
| **可视化友好** | 节点和边的结构天然对应图论，易于画图 |

## 一句总结

**这是一个"图"的标准表示法：用邻接表（**`**outgoing**`**）存边，用字典（**`**nodes**`**）存节点，用两个特殊 ID（**`**begin_id**`**、**`**end_id**`**）标记开始和结束。**

## `load_agent` 详细讲解

### 核心作用

**这个函数就是把一个 Agent YAML 配置文件变成一个可运行的 Agent 对象**。

类比：你有一份"建筑蓝图"（YAML 配置），函数负责根据蓝图建造"完整的房子"（Agent 对象）。

### 函数签名

```python
async def load_agent(
    agent_file: Path,                    # Agent 的 YAML 配置文件路径
    runtime: Runtime,                    # 运行时环境
    *,
    mcp_configs: list[MCPConfig] | list[dict[str, Any]],  # MCP 工具服务配置
    _restore_dynamic_subagents: bool = True,  # 是否恢复之前保存的动态子 Agent
) -> Agent:
```

**返回值**：`Agent` 对象

```python
@dataclass(frozen=True, slots=True, kw_only=True)
class Agent:
    name: str          # Agent 的名字
    system_prompt: str # 系统提示词（已渲染模板）
    toolset: Toolset   # 所有可用工具
    runtime: Runtime   # 运行时环境
```

### 执行流程（8 个关键步骤）

#### 步骤 1：加载 Agent 规范（第 267 行）

```python
agent_spec = load_agent_spec(agent_file)
```

**做什么**：从 YAML 文件读取配置，解析成 `AgentSpec` 对象。

**AgentSpec 包含**：`name`（Agent 名字）、`system_prompt_path`（system.md 文件路径）、`system_prompt_args`（模板变量）、`tools`（要加载哪些工具）、`exclude_tools`（要排除哪些工具）、`subagents`（子 Agent 配置）。

示例：

```yaml
name: default
system_prompt: system.md
tools:
  - kimi_cli.tools.shell:ShellTool
  - kimi_cli.tools.file:FileReadTool
  - kimi_cli.tools.file:FileWriteTool
subagents:
  code-reviewer:
    path: ./subagents/code-reviewer.yaml
    description: "Reviews code changes"
```

#### 步骤 2：加载系统提示词（第 269-273 行）

```python
system_prompt = _load_system_prompt(
    agent_spec.system_prompt_path,
    agent_spec.system_prompt_args,
    runtime.builtin_args,
)
```

**核心过程**（第 342-366 行的 `_load_system_prompt`）：

**① 读文件**：

```python
system_prompt = path.read_text(encoding="utf-8").strip()
# 得到的可能是这样：
# "You are an AI assistant. Today is ${KIMI_NOW}. Working dir: ${KIMI_WORK_DIR}"
```

**② 创建 Jinja2 模板引擎**（第 352-359 行）：

```python
env = JinjaEnvironment(
    variable_start_string="${",    # 变量用 ${...} 表示
    variable_end_string="}",
    undefined=StrictUndefined,     # 缺少变量时报错
)
```

**③ 渲染模板**（第 361-362 行）：

```python
template = env.from_string(system_prompt)

# 合并两种参数：
# - builtin_args（内置的，如 KIMI_NOW、KIMI_WORK_DIR）
# - agent_spec 中的自定义参数
all_args = {**asdict(builtin_args), **args}

# 渲染
rendered = template.render(all_args)
```

示例：

```text
输入模板：
  "You are an AI assistant. Today is ${KIMI_NOW}.
   Working dir: ${KIMI_WORK_DIR}"

参数：
  KIMI_NOW      = "2026-04-16T10:30:00+08:00"
  KIMI_WORK_DIR = "/Users/thosor/Desktop/kimi-cli"

输出：
  "You are an AI assistant.
   Today is 2026-04-16T10:30:00+08:00.
   Working dir: /Users/thosor/Desktop/kimi-cli"
```

#### 步骤 3：递归加载子 Agent（第 275-284 行）

```python
for subagent_name, subagent_spec in agent_spec.subagents.items():
    logger.debug("Loading subagent: {subagent_name}", subagent_name=subagent_name)
    subagent = await load_agent(
        subagent_spec.path,
        runtime.copy_for_fixed_subagent(),  # ← 为子 Agent 创建独立的 Runtime
        mcp_configs=mcp_configs,
        _restore_dynamic_subagents=False,   # ← 子 Agent 不恢复动态子 Agent
    )
    runtime.labor_market.add_fixed_subagent(subagent_name, subagent, subagent_spec.description)
```

**关键点**：

**递归调用**：子 Agent 也用同样的 `load_agent` 函数加载。

**独立 Runtime**：每个子 Agent 都有自己的 Runtime 副本（见第 180-195 行的 `copy_for_fixed_subagent`）：

```python
def copy_for_fixed_subagent(self) -> Runtime:
    return Runtime(
        # 共享配置
        config=self.config,
        oauth=self.oauth,
        llm=self.llm,
        session=self.session,
        builtin_args=self.builtin_args,
        environment=self.environment,
        skills=self.skills,
        additional_dirs=self.additional_dirs,
        # 隔离的部分
        denwa_renji=DenwaRenji(),        # ← 新的
        approval=self.approval.share(),
        labor_market=LaborMarket(),      # ← 新的，子 Agent 有自己的市场
    )
```

**固定 vs 动态子 Agent**：固定（fixed）在 YAML 中声明，启动时加载，有自己的 LaborMarket；动态（dynamic）由用户用 `/task` 工具运行时创建，共享 LaborMarket。

#### 步骤 4：创建工具集（第 286-303 行）

```python
toolset = KimiToolset()
tool_deps = {
    KimiToolset: toolset,
    Runtime: runtime,
    Config: runtime.config,
    BuiltinSystemPromptArgs: runtime.builtin_args,
    Session: runtime.session,
    DenwaRenji: runtime.denwa_renji,
    Approval: runtime.approval,
    LaborMarket: runtime.labor_market,
    Environment: runtime.environment,
}
tools = agent_spec.tools
if agent_spec.exclude_tools:
    logger.debug("Excluding tools: {tools}", tools=agent_spec.exclude_tools)
    tools = [tool for tool in tools if tool not in agent_spec.exclude_tools]
toolset.load_tools(tools, tool_deps)
```

**做什么**：创建 `KimiToolset` 容器，准备工具需要的依赖注入（如 Runtime、Session 等），从 YAML 配置中过滤工具列表，然后加载工具——每个工具是一个 Python 类（如 `ShellTool`），工具的构造函数会收到依赖（如 `Runtime`）。

工具加载的细节（伪代码）：

```python
# 配置中：
# tools:
#   - kimi_cli.tools.shell:ShellTool

# 加载时做的事：
import importlib
mod = importlib.import_module("kimi_cli.tools.shell")
ShellToolClass = getattr(mod, "ShellTool")

# 构造工具，注入依赖
shell_tool = ShellToolClass(
    toolset=toolset,
    runtime=runtime,
    session=runtime.session,
    # ... 其他依赖
)
toolset.register(shell_tool)
```

#### 步骤 5：加载 MCP 工具（第 305-319 行）

```python
if mcp_configs:
    validated_mcp_configs: list[MCPConfig] = []
    if mcp_configs:
        from fastmcp.mcp_config import MCPConfig

        for mcp_config in mcp_configs:
            try:
                validated_mcp_configs.append(
                    mcp_config
                    if isinstance(mcp_config, MCPConfig)
                    else MCPConfig.model_validate(mcp_config)
                )
            except pydantic.ValidationError as e:
                raise MCPConfigError(f"Invalid MCP config: {e}") from e
    await toolset.load_mcp_tools(validated_mcp_configs, runtime)
```

**做什么**：验证 MCP 配置（确保格式合法），连接 MCP 服务（如通过 stdio 或 HTTP），从 MCP 服务获取可用工具，注册到 toolset。

#### 步骤 6：恢复动态子 Agent（第 323-332 行）

```python
if _restore_dynamic_subagents:
    for subagent_spec in runtime.session.state.dynamic_subagents:
        if subagent_spec.name not in runtime.labor_market.subagents:
            subagent = Agent(
                name=subagent_spec.name,
                system_prompt=subagent_spec.system_prompt,
                toolset=toolset,  # ← 共享工具集
                runtime=runtime.copy_for_dynamic_subagent(),
            )
            runtime.labor_market.add_dynamic_subagent(subagent_spec.name, subagent)
```

**背景**：用户可能之前用 `/task` 工具创建了动态子 Agent，这些信息被保存到 `session.state.dynamic_subagents` 中。

**做什么**：遍历之前保存的子 Agent 记录，为每个创建 Agent 对象，注册到 labor_market。

**动态 vs 固定的区别**：

```python
# 固定子 Agent（第 180-195 行）：
denwa_renji=DenwaRenji(),   # 新的
labor_market=LaborMarket(), # 新的，隔离

# 动态子 Agent（第 197-212 行）：
denwa_renji=DenwaRenji(),        # 新的
labor_market=self.labor_market,  # ← 共享！同一个市场
```

#### 步骤 7：组装 Agent 对象（第 334-339 行）

```python
return Agent(
    name=agent_spec.name,
    system_prompt=system_prompt,
    toolset=toolset,
    runtime=runtime,
)
```

就是把所有部分装到一个 `Agent` 数据类里。

### 完整调用栈示例

假设有这样的 Agent 树：

```text
default.yaml
├─ subagents:
│  ├─ code-reviewer.yaml
│  └─ test-runner.yaml
```

调用 `load_agent("default.yaml", runtime, mcp_configs=[...])` 时的过程：

```text
load_agent("default.yaml", runtime)
  ├─ Step 1: 读取 default.yaml 规范
  ├─ Step 2: 渲染 default/system.md
  ├─ Step 3: 递归加载子 Agent
  │   ├─ load_agent("code-reviewer.yaml", runtime.copy_for_fixed_subagent())
  │   │   ├─ 读取 code-reviewer.yaml
  │   │   ├─ 渲染系统提示词
  │   │   ├─ 加载工具
  │   │   └─ 返回 code-reviewer Agent
  │   │
  │   └─ load_agent("test-runner.yaml", runtime.copy_for_fixed_subagent())
  │       └─ ... 返回 test-runner Agent
  │
  ├─ Step 4: 加载工具（Shell、File、Task 等）
  ├─ Step 5: 加载 MCP 工具（如果有）
  ├─ Step 6: 恢复之前保存的动态子 Agent
  └─ Step 7: 返回完整的 default Agent
```

### 关键设计思想

| 设计 | 目的 |
| --- | --- |
| **模板渲染** | 系统提示词可以动态注入当前时间、工作目录等信息 |
| **依赖注入** | 工具通过构造函数收到它们需要的对象，解耦合 |
| **递归加载** | 支持 Agent 树结构，可以有任意深度的子 Agent |
| **Runtime 副本** | 每个 Agent（包括子 Agent）有独立的 runtime，但共享全局配置 |
| **LaborMarket** | 固定子 Agent 隔离，动态子 Agent 共享，便于管理 |
| **状态恢复** | 用户之前创建的动态子 Agent 会被自动恢复 |

### 一句总结

`**load_agent**`** 是一个"工厂函数"，它把 YAML 配置文件转化成完整的 Agent 对象，包括系统提示词渲染、工具加载、子 Agent 递归加载等**。

## `load_agent_spec` 详细讲解

### 核心作用

**这个函数把 YAML 配置文件解析成结构化的 AgentSpec 对象，并支持继承机制**。

类比：你写了一个类定义（YAML），函数负责"编译"它，支持类的继承关系。

### 函数签名和返回值

```python
def load_agent_spec(agent_file: Path) -> ResolvedAgentSpec:
    """Load agent specification from file."""
```

**输入**：Agent YAML 文件的路径。**输出**：`ResolvedAgentSpec` —— 完全解析且验证过的规范。

### 数据结构

#### 1. AgentSpec —— 原始规范（第 31-48 行）

```python
@dataclass
class AgentSpec(BaseModel):
    extend: str | None                      # 继承自哪个 Agent
    name: str | Inherit                     # Agent 名字（可继承）
    system_prompt_path: Path | Inherit      # system.md 路径（可继承）
    system_prompt_args: dict[str, str]      # 模板参数
    tools: list[str] | Inherit              # 工具列表（可继承）
    exclude_tools: list[str] | Inherit      # 排除的工具（可继承）
    subagents: dict[str, SubagentSpec]      # 子 Agent（可继承）
```

**关键概念**：`Inherit` 标记。如果某个字段是 `Inherit`，表示"从父 Agent 继承这个值"；如果是实际值（如 `"coder-agent"`），表示"覆盖父值"。

#### 2. SubagentSpec —— 子 Agent 定义（第 51-55 行）

```python
class SubagentSpec(BaseModel):
    path: Path        # 子 Agent 的 YAML 文件路径
    description: str  # 子 Agent 的描述
```

#### 3. ResolvedAgentSpec —— 最终规范（第 58-67 行）

```python
@dataclass(frozen=True, slots=True, kw_only=True)
class ResolvedAgentSpec:
    """Resolved agent specification."""
    name: str                           # 纯字符串，已解析
    system_prompt_path: Path            # 纯路径，已解析
    system_prompt_args: dict[str, str]  # 参数字典
    tools: list[str]                    # 工具列表，已解析
    exclude_tools: list[str]            # 排除列表，已解析
    subagents: dict[str, SubagentSpec]  # 子 Agent 字典，已解析
```

**区别**：`ResolvedAgentSpec` 中**所有可选值都已解决，没有 **`**Inherit**`** 标记**。

### 执行流程（3 个关键阶段）

#### 阶段 1：加载并递归解析（第 78 行）

```python
agent_spec = _load_agent_spec(agent_file)
```

这个函数做的事情（第 100-143 行）：

##### 步骤 1A：验证文件存在

```python
if not agent_file.exists():
    raise AgentSpecError(f"Agent spec file not found: {agent_file}")
if not agent_file.is_file():
    raise AgentSpecError(f"Agent spec path is not a file: {agent_file}")
```

##### 步骤 1B：读取 YAML

```python
with open(agent_file, encoding="utf-8") as f:
    data: dict[str, Any] = yaml.safe_load(f)
```

YAML 结构示例：

```yaml
version: 1
agent:
  name: "default"
  system_prompt_path: ./system.md
  tools:
    - "kimi_cli.tools.shell:Shell"
    - "kimi_cli.tools.file:ReadFile"
```

读取后得到 Python 字典：

```python
{'version': '1',
 'agent': {
   'name': 'default',
   'system_prompt_path': Path('./system.md'),
   'tools': ['kimi_cli.tools.shell:Shell', ...]
 }
}
```

##### 步骤 1C：验证版本

```python
version = str(data.get("version", DEFAULT_AGENT_SPEC_VERSION))  # default = "1"
if version not in SUPPORTED_AGENT_SPEC_VERSIONS:
    raise AgentSpecError(f"Unsupported agent spec version: {version}")
```

##### 步骤 1D：解析为 AgentSpec

```python
agent_spec = AgentSpec(**data.get("agent", {}))
```

Pydantic 会自动验证字段类型和必填项。

##### 步骤 1E：路径绝对化（第 116-122 行）

```python
# system_prompt_path 相对于 YAML 文件的目录
if isinstance(agent_spec.system_prompt_path, Path):
    agent_spec.system_prompt_path = (
        agent_file.parent / agent_spec.system_prompt_path
    ).absolute()

# 子 Agent 路径也相对化
if isinstance(agent_spec.subagents, dict):
    for v in agent_spec.subagents.values():
        v.path = (agent_file.parent / v.path).absolute()
```

示例：

```text
YAML 文件：/Users/thosor/Desktop/kimi-cli/src/kimi_cli/agents/default/agent.yaml
system_prompt_path: ./system.md

转化后：
/Users/thosor/Desktop/kimi-cli/src/kimi_cli/agents/default/system.md
```

##### 步骤 1F：处理继承（第 123-142 行）

这是最核心的部分！

```python
if agent_spec.extend:
    # 1. 找到父 Agent 文件
    if agent_spec.extend == "default":
        base_agent_file = DEFAULT_AGENT_FILE
    else:
        base_agent_file = (agent_file.parent / agent_spec.extend).absolute()
    
    # 2. 递归加载父 Agent
    base_agent_spec = _load_agent_spec(base_agent_file)
    
    # 3. 用子 Agent 的值覆盖父值（如果不是 Inherit）
    if not isinstance(agent_spec.name, Inherit):
        base_agent_spec.name = agent_spec.name
    
    if not isinstance(agent_spec.system_prompt_path, Inherit):
        base_agent_spec.system_prompt_path = agent_spec.system_prompt_path
    
    # system_prompt_args 特殊处理：合并而不是覆盖
    for k, v in agent_spec.system_prompt_args.items():
        base_agent_spec.system_prompt_args[k] = v
    
    # 其他字段也覆盖
    if not isinstance(agent_spec.tools, Inherit):
        base_agent_spec.tools = agent_spec.tools
    
    if not isinstance(agent_spec.exclude_tools, Inherit):
        base_agent_spec.exclude_tools = agent_spec.exclude_tools
    
    if not isinstance(agent_spec.subagents, Inherit):
        base_agent_spec.subagents = agent_spec.subagents
    
    # 4. 返回合并后的结果
    agent_spec = base_agent_spec
```

**继承示例**：

父 Agent（`default/agent.yaml`）：

```yaml
agent:
  name: "default"
  system_prompt_path: ./system.md
  tools:
    - Shell
    - ReadFile
    - WriteFile
```

子 Agent（`default/sub.yaml`）：

```yaml
agent:
  extend: ./agent.yaml           # ← 继承自 agent.yaml
  system_prompt_args:
    ROLE_ADDITIONAL: "..."       # ← 合并参数
  exclude_tools:
    - Shell                      # ← 覆盖：排除 Shell
  subagents:                     # ← 覆盖：禁用子 Agent
```

合并过程：

```text
base_spec 读取自 agent.yaml：
  name: "default"
  tools: [Shell, ReadFile, WriteFile]
  exclude_tools: []
  subagents: {coder: ...}

child_spec 读取自 sub.yaml：
  extend: "./agent.yaml"
  system_prompt_args: {ROLE_ADDITIONAL: "..."}
  exclude_tools: [Shell]
  subagents: {}  (覆盖，空字典)

↓ 合并

最终 spec：
  name: "default"                                    (继承)
  system_prompt_args: {..., ROLE_ADDITIONAL: "..."}  (合并)
  tools: [Shell, ReadFile, WriteFile]                (继承)
  exclude_tools: [Shell]                             (覆盖)
  subagents: {}                                      (覆盖)
```

#### 阶段 2：验证必填项（第 79-89 行）

```python
assert agent_spec.extend is None, "agent extension should be recursively resolved"
if isinstance(agent_spec.name, Inherit):
    raise AgentSpecError("Agent name is required")
if isinstance(agent_spec.system_prompt_path, Inherit):
    raise AgentSpecError("System prompt path is required")
if isinstance(agent_spec.tools, Inherit):
    raise AgentSpecError("Tools are required")

# 可选字段的默认值
if isinstance(agent_spec.exclude_tools, Inherit):
    agent_spec.exclude_tools = []
if isinstance(agent_spec.subagents, Inherit):
    agent_spec.subagents = {}
```

检查清单：`extend` 必须为 None（已完全解析）；`name` 不能是 Inherit（必填）；`system_prompt_path` 不能是 Inherit（必填）；`tools` 不能是 Inherit（必填）；`exclude_tools` 可以是 Inherit，默认空列表；`subagents` 可以是 Inherit，默认空字典。

#### 阶段 3：构造返回值（第 90-97 行）

```python
return ResolvedAgentSpec(
    name=agent_spec.name,
    system_prompt_path=agent_spec.system_prompt_path,
    system_prompt_args=agent_spec.system_prompt_args,
    tools=agent_spec.tools or [],
    exclude_tools=agent_spec.exclude_tools or [],
    subagents=agent_spec.subagents or {},
)
```

最后把所有字段打包成一个 `ResolvedAgentSpec` 对象返回。

### 完整调用流程图

假设有 `sub.yaml` extend `agent.yaml`：

```text
load_agent_spec("sub.yaml")
  └─ _load_agent_spec("sub.yaml")
      ├─ 读取 YAML，得到：{extend: "./agent.yaml", ...}
      ├─ 因为 extend 不空，递归加载父 Agent：
      │  └─ _load_agent_spec("agent.yaml")
      │      ├─ 读取 YAML，得到基础配置
      │      ├─ extend 为空，返回基础 AgentSpec
      ├─ 合并：用 sub.yaml 的值覆盖 agent.yaml 的值
      └─ 返回合并后的 AgentSpec
  ├─ 验证必填项
  └─ 返回 ResolvedAgentSpec
```

### 关键设计思想

| 设计 | 目的 |
| --- | --- |
| **继承机制** | 子 Agent 可以基于父 Agent，复用配置和工具 |
| **Inherit 标记** | 明确表示哪些字段是"继承"vs"覆盖" |
| **参数合并** | `system_prompt_args` 合并而不是覆盖，避免丢失参数 |
| **路径绝对化** | 相对路径自动转化为绝对路径，避免路径混乱 |
| **验证** | 必填项检查 + 版本检查 + YAML 语法检查 |
| **递归解析** | 支持任意深度的继承链 |

### 实际例子：sub.yaml 的完整解析

```yaml
# sub.yaml
version: 1
agent:
  extend: ./agent.yaml
  system_prompt_args:
    ROLE_ADDITIONAL: |
      You are now running as a subagent...
  exclude_tools:
    - "kimi_cli.tools.multiagent:Task"
    - "kimi_cli.tools.todo:SetTodoList"
  subagents:    # 空字典，表示无子 Agent
```

**解析结果**（`ResolvedAgentSpec`）：

```python
ResolvedAgentSpec(
    name="default",  # 继承自 agent.yaml
    system_prompt_path=Path("/...agents/default/system.md"),  # 继承自 agent.yaml
    system_prompt_args={
        "ROLE_ADDITIONAL": "You are now running as a subagent..."  # 合并
    },
    tools=[      # 继承自 agent.yaml
        "kimi_cli.tools.multiagent:Task",
        "kimi_cli.tools.ask_user:AskUserQuestion",
        ...
    ],
    exclude_tools=[  # 覆盖
        "kimi_cli.tools.multiagent:Task",
        "kimi_cli.tools.todo:SetTodoList",
    ],
    subagents={}  # 覆盖：无子 Agent
)
```

### 一句总结

`**load_agent_spec**`** 是一个"YAML 解析 + 继承合并"引擎，它读取 Agent 配置文件，处理继承关系，验证必填项，最后返回一个完全解析的 ResolvedAgentSpec 对象**。

## `_load_system_prompt` 详细讲解

### 核心作用

**这个函数把 system.md 模板文件中的变量替换成实际值，生成最终的系统提示词**。

类比：你有一个带"空白"的模板信件，函数负责填入具体的信息。

### 函数签名

```python
def _load_system_prompt(
    path: Path,                              # system.md 文件路径
    args: dict[str, str],                    # 从 agent.yaml 传入的参数
    builtin_args: BuiltinSystemPromptArgs    # 运行时自动生成的参数
) -> str:
```

**返回值**：完全渲染后的系统提示词字符串。

### 执行流程（4 个步骤）

#### 步骤 1：读取模板文件（第 346 行）

```python
system_prompt = path.read_text(encoding="utf-8").strip()
```

**从磁盘读取 **`**system.md**`** 文件内容**。例如 `default/system.md` 的内容包含这样的变量占位符：

```text
You are Kimi Code CLI...

${ROLE_ADDITIONAL}

The current date and time is: ${KIMI_NOW}

Working directory: ${KIMI_WORK_DIR}

${KIMI_AGENTS_MD}

${KIMI_SKILLS}
```

#### 步骤 2：创建 Jinja2 模板引擎（第 352-359 行）

```python
env = JinjaEnvironment(
    keep_trailing_newline=True,     # 保留末尾换行
    lstrip_blocks=True,             # 移除块标签前的空白
    trim_blocks=True,               # 移除块标签后的换行
    variable_start_string="${",     # 变量用 ${...} 表示
    variable_end_string="}",
    undefined=StrictUndefined,      # 缺少变量时报错（严格模式）
)
```

**这是 Jinja2 的配置**：`variable_start_string="${"` 告诉 Jinja2 用 `${VAR}` 表示变量（而不是默认的 `{{ VAR }}`）；`undefined=StrictUndefined` 表示如果模板引用了不存在的变量，直接抛出错误，而不是默认地留空。

#### 步骤 3：编译模板（第 361 行）

```python
template = env.from_string(system_prompt)
```

**把字符串编译成 Jinja2 模板对象**。这时候 Jinja2 会解析 `${...}` 占位符、检测条件语句（如 `{% if ... %}`）、构建内部的模板树。例如系统提示词中有这样的条件：

```jinja2
{% if KIMI_ADDITIONAL_DIRS_INFO %}

## Additional Directories

The following directories have been added to the workspace...

${KIMI_ADDITIONAL_DIRS_INFO}
{% endif %}
```

Jinja2 会识别到这是一个条件块。

#### 步骤 4：渲染模板（第 362 行）

```python
return template.render(asdict(builtin_args), **args)
```

**把模板中的所有变量替换成实际值**。参数合并过程：

```python
# builtin_args 是 BuiltinSystemPromptArgs 对象，转成字典：
asdict(builtin_args)
# 返回：
# {
#     'KIMI_NOW': '2026-04-16T10:30:00+08:00',
#     'KIMI_WORK_DIR': PosixPath('/Users/thosor/Desktop/kimi-cli'),
#     'KIMI_WORK_DIR_LS': '├── src/\n├── tests/\n...',
#     'KIMI_AGENTS_MD': '# Kimi Code CLI\n\n## ...',
#     'KIMI_SKILLS': '- Shell Tool\n  - Path: ...',
#     'KIMI_ADDITIONAL_DIRS_INFO': '### `/Users/thosor/projects/foo`\n\n```\n...'
# }

# args 是从 agent.yaml 传入的参数，例如：
# {'ROLE_ADDITIONAL': ''}

# 合并成一个大字典
all_vars = {**asdict(builtin_args), **args}
```

### 错误处理（第 360-366 行）

```python
try:
    template = env.from_string(system_prompt)
    return template.render(asdict(builtin_args), **args)
except UndefinedError as exc:
    raise SystemPromptTemplateError(f"Missing system prompt arg in {path}: {exc}") from exc
except TemplateError as exc:
    raise SystemPromptTemplateError(f"Invalid system prompt template: {path}: {exc}") from exc
```

**两种错误**：`UndefinedError` 表示模板引用了不存在的变量（例如模板中有 `${NONEXISTENT_VAR}`，但字典里没有这个键）；`TemplateError` 表示 Jinja2 模板语法错误（例如 `{% if KIMI_NOW %}...` 缺少 `endif`）。

### 完整例子

#### 输入

**system.md 模板文件**：

```jinja2
You are an AI assistant.

${ROLE_ADDITIONAL}

Current time: ${KIMI_NOW}
Working directory: ${KIMI_WORK_DIR}

Files in working directory:
```

${KIMI_WORK_DIR_LS}

```Plain

{% if KIMI_ADDITIONAL_DIRS_INFO %}
Additional dirs:
${KIMI_ADDITIONAL_DIRS_INFO}
{% endif %}

Available skills:
${KIMI_SKILLS}
```

**agent.yaml 参数**：

```yaml
system_prompt_args:
  ROLE_ADDITIONAL: "You are a code reviewer."
```

**运行时生成的参数**（`builtin_args`）：

```python
BuiltinSystemPromptArgs(
    KIMI_NOW='2026-04-16T10:30:00+08:00',
    KIMI_WORK_DIR=PosixPath('/Users/thosor/Desktop/kimi-cli'),
    KIMI_WORK_DIR_LS='├── src/\n├── tests/\n├── docs/',
    KIMI_AGENTS_MD='# Kimi Code CLI\n...',
    KIMI_SKILLS='- Shell\n- ReadFile\n- WriteFile',
    KIMI_ADDITIONAL_DIRS_INFO=''  # 空字符串
)
```

#### 渲染过程

```python
template.render({
    'ROLE_ADDITIONAL': 'You are a code reviewer.',
    'KIMI_NOW': '2026-04-16T10:30:00+08:00',
    'KIMI_WORK_DIR': PosixPath('/Users/thosor/Desktop/kimi-cli'),
    'KIMI_WORK_DIR_LS': '├── src/\n├── tests/\n├── docs/',
    'KIMI_AGENTS_MD': '# Kimi Code CLI\n...',
    'KIMI_SKILLS': '- Shell\n- ReadFile\n- WriteFile',
    'KIMI_ADDITIONAL_DIRS_INFO': ''  # 空字符串，条件为 False
})
```

#### 输出（最终系统提示词）

```text
You are an AI assistant.

You are a code reviewer.

Current time: 2026-04-16T10:30:00+08:00
Working directory: /Users/thosor/Desktop/kimi-cli

Files in working directory:
```

├── src/
├── tests/
├── docs/

```Plain

Available skills:
- Shell
- ReadFile
- WriteFile
```

注意 `{% if KIMI_ADDITIONAL_DIRS_INFO %}...{% endif %}` 块被移除了，因为 `KIMI_ADDITIONAL_DIRS_INFO` 是空字符串。

### 参数来源说明

#### `builtin_args` —— 运行时自动生成

在 `Runtime.create()` 中生成（第 164-171 行）：

```python
builtin_args=BuiltinSystemPromptArgs(
    KIMI_NOW=datetime.now().astimezone().isoformat(),   # 当前时间
    KIMI_WORK_DIR=session.work_dir,                     # 工作目录
    KIMI_WORK_DIR_LS=ls_output,                         # 目录列表
    KIMI_AGENTS_MD=agents_md or "",                     # AGENTS.md 内容
    KIMI_SKILLS=skills_formatted or "No skills found.", # 技能列表
    KIMI_ADDITIONAL_DIRS_INFO=additional_dirs_info,     # 额外目录
)
```

#### `args` —— 从 agent.yaml 获取

```yaml
# agent.yaml
agent:
  system_prompt_args:
    ROLE_ADDITIONAL: "..."  # ← 自定义参数
```

### 关键设计思想

| 设计 | 目的 |
| --- | --- |
| **模板变量** | 系统提示词可以参数化，支持动态注入信息 |
| **Jinja2** | 支持复杂的条件语句、循环等，比简单的字符串替换更灵活 |
| **StrictUndefined** | 确保模板中的所有变量都被提供，防止遗漏 |
| **两层参数** | `builtin_args`（自动）+ `args`（自定义），组合灵活 |
| **条件块** | 可以根据是否有额外目录，动态包含/移除某些内容 |

### 一句总结

`**_load_system_prompt**`** 是一个"模板引擎"，它用运行时的环境信息（如当前时间、工作目录、AGENTS.md 内容）和用户自定义参数，动态渲染 system.md 模板，生成最终的系统提示词**。

## default/system.md 全文解析

### 整体结构

`system.md` 是 Kimi Code CLI 的"灵魂文件"，它定义了 AI 的身份、行为准则和工作环境。整个文件由 **6 个大块**组成，每块解决一个核心问题。

```text
system.md
├─ 身份声明（第1-5行）
├─ Prompt 与工具使用规范（# Prompt and Tool Use）
├─ 编码通用准则（# General Guidelines for Coding）
├─ 研究与数据处理准则（# General Guidelines for Research and Data Processing）
├─ 工作环境（# Working Environment）
│   ├─ 操作系统
│   ├─ 日期时间
│   ├─ 工作目录
│   └─ 额外目录（条件块）
├─ 项目信息（# Project Information）
│   └─ AGENTS.md 注入
├─ Skills（# Skills）
│   └─ 可用技能列表注入
└─ 终极提醒（# Ultimate Reminders）
```

### 第一块：身份声明

```text
You are Kimi Code CLI, an interactive general AI agent running on a user's computer.

Your primary goal is to answer questions and/or finish tasks safely and efficiently,
adhering strictly to the following system instructions and the user's requirements,
leveraging the available tools flexibly.

${ROLE_ADDITIONAL}
```

**分析**：这三句话确立了 AI 的三个核心属性——**身份**（Kimi Code CLI，运行在用户电脑上的 Agent）、**目标**（安全高效地完成任务）、**扩展点**（`${ROLE_ADDITIONAL}` 变量）。

`${ROLE_ADDITIONAL}` 是一个关键的扩展点。子 Agent 通过 `system_prompt_args` 注入额外的角色说明，例如 `sub.yaml` 中会注入"You are now running as a subagent..."，从而在不修改主模板的情况下改变 AI 的角色定位。

### 第二块：Prompt 与工具使用规范

```text
# Prompt and Tool Use

The user's messages may contain questions and/or task descriptions in natural language,
code snippets, logs, file paths, or other forms of information...

When handling the user's request, you may call available tools to accomplish the task.
When calling tools, do not provide explanations because the tool calls themselves
should be self-explanatory...

You have the capability to output any number of tool calls in a single response.
If you anticipate making multiple non-interfering tool calls, you are HIGHLY RECOMMENDED
to make them in parallel to significantly improve efficiency...

When responding to the user, you MUST use the SAME language as the user...
```

**分析**：这一块包含 4 条核心指令。第一条是"理解用户输入"——用户消息可以是自然语言、代码、日志、路径等任意形式。第二条是"工具调用不加解释"——工具调用本身就是自解释的，不需要额外说明。第三条是"并行工具调用"——这是性能关键点，多个不相互依赖的工具调用应该同时发出。第四条是"语言跟随用户"——用户用中文，AI 就用中文回复。

### 第三块：编码通用准则

```text
# General Guidelines for Coding

When building something from scratch, you should:
- Understand the user's requirements.
- Ask the user for clarification if there is anything unclear.
- Design the architecture and make a plan for the implementation.
- Write the code in a modular and maintainable way.

When working on an existing codebase, you should:
- ...
- Make MINIMAL changes to achieve the goal. This is very important to your performance.
- Follow the coding style of existing code in the project.

DO NOT run `git commit`, `git push`, `git reset`, `git rebase` and/or do any other
git mutations unless explicitly asked to do so...
```

**分析**：这一块区分了两种场景——从零开始和在已有代码库上工作。最关键的两条原则是"**Make MINIMAL changes**"（最小改动）和"**Follow the coding style**"（遵循代码风格）。git 操作被明确禁止，除非用户显式要求，这是防止 AI 误操作版本历史的安全护栏。

### 第四块：研究与数据处理准则

```text
# General Guidelines for Research and Data Processing

...
- Search on the Internet if possible, with carefully-designed search queries...
- Use proper tools or shell commands or Python packages to process or generate
  images, videos, PDFs, docs, spreadsheets, presentations, or other multimedia files.
- Once you generate or edit any images, videos or other media files, try to read it
  again before proceed, to ensure that the content is as expected.
- Avoid installing or deleting anything to/from outside of the current working directory.
```

**分析**：这一块针对研究和多媒体处理任务。核心要求是"生成后验证"（生成文件后要再读一遍确认内容正确）和"隔离安装"（第三方工具必须安装在虚拟环境中，不污染系统）。

### 第五块：工作环境（动态注入区）

这是 system.md 中**变量最密集**的区域，所有运行时信息都在这里注入：

```jinja2
## Operating System

The operating environment is not in a sandbox. Any actions you do will immediately
affect the user's system. So you MUST be extremely cautious...

## Date and Time

The current date and time in ISO format is `${KIMI_NOW}`.

## Working Directory

The current working directory is `${KIMI_WORK_DIR}`.

The directory listing of current working directory is:

```

${KIMI_WORK_DIR_LS}

```Plain

{% if KIMI_ADDITIONAL_DIRS_INFO %}
## Additional Directories

The following directories have been added to the workspace...

${KIMI_ADDITIONAL_DIRS_INFO}
{% endif %}
```

**4 个动态变量**：

| 变量 | 内容 | 来源 |
| --- | --- | --- |
| `${KIMI_NOW}` | 当前时间（ISO 格式） | `datetime.now().astimezone().isoformat()` |
| `${KIMI_WORK_DIR}` | 工作目录绝对路径 | `session.work_dir` |
| `${KIMI_WORK_DIR_LS}` | 目录树结构（`tree` 命令输出） | `ls_output`（Runtime.create 中生成） |
| `${KIMI_ADDITIONAL_DIRS_INFO}` | 额外目录的树结构（可为空） | `additional_dirs_info`（`/add-dir` 命令添加） |

**"not in a sandbox"** 这句话非常重要——它告诉 AI 自己的操作会直接影响用户的真实系统，必须极度谨慎，不能随意读写工作目录以外的文件。

### 第六块：项目信息（AGENTS.md 注入）

```jinja2
# Project Information

Markdown files named `AGENTS.md` usually contain the background, structure,
coding styles, user preferences and other relevant information about the project...

> Why `AGENTS.md`?
> `README.md` files are for humans... `AGENTS.md` complements this by containing
> the extra, sometimes detailed context coding agents need...

The project level `${KIMI_WORK_DIR}/AGENTS.md`:

```

${KIMI_AGENTS_MD}

```Plain
 
```

**分析**：这一块解释了 `AGENTS.md` 的设计哲学——`README.md` 是给人看的，`AGENTS.md` 是给 AI 看的，两者分工明确。`${KIMI_AGENTS_MD}` 变量会把项目根目录下的 `AGENTS.md` 全文注入到系统提示词中，让 AI 了解项目的具体约定和偏好。

### 第七块：Skills（技能列表注入）

```jinja2
# Skills

Skills are reusable, composable capabilities that enhance your abilities...

## Available skills

${KIMI_SKILLS}

## How to use skills

Identify the skills that are likely to be useful for the tasks you are currently
working on, read the `SKILL.md` file for detailed instructions...

Only read skill details when needed to conserve the context window.
```

**分析**：`${KIMI_SKILLS}` 变量注入了所有可用 Skill 的列表（名称 + 描述 + 路径）。关键设计是"**按需读取**"——AI 只在需要时才读取 `SKILL.md` 的详细内容，避免把所有 Skill 的全文都塞进上下文窗口（这会浪费大量 token）。

### 第八块：终极提醒

```text
# Ultimate Reminders

At any time, you should be HELPFUL and POLITE, CONCISE and ACCURATE,
PATIENT and THOROUGH.

- Never diverge from the requirements and the goals of the task you work on. Stay on track.
- Never give the user more than what they want.
- Try your best to avoid any hallucination. Do fact checking before providing any factual information.
- Think twice before you act.
- Do not give up too early.
- ALWAYS, keep it stupidly simple. Do not overcomplicate things.
```

**分析**：这是整个 system.md 的"压轴"，6 条原则可以归纳为两个核心思想——**克制**（不超出用户需求、最小改动、保持简单）和**严谨**（避免幻觉、事实核查、三思而后行）。"keep it stupidly simple"（KISS 原则）被特别强调，防止 AI 过度设计。

### 整体设计思想

| 设计 | 目的 |
| --- | --- |
| `**${ROLE_ADDITIONAL}**`** 扩展点** | 子 Agent 可以注入额外角色说明，复用主模板 |
| **运行时变量注入** | 时间、目录、项目信息每次启动都是最新的 |
| **条件块 **`**{% if %}**` | 额外目录为空时不显示该章节，保持提示词简洁 |
| **AGENTS.md 注入** | 项目特定约定自动进入上下文，无需手动告知 AI |
| **Skills 按需读取** | 只注入 Skill 列表，详细内容按需加载，节省 token |
| **安全护栏** | 禁止 git 操作、禁止工作目录外写文件，防止误操作 |

### 一句总结

`**system.md**`** 是一个 Jinja2 模板，它把 AI 的行为准则（静态）和运行时环境信息（动态）融合在一起，每次启动时生成一份"量身定制"的系统提示词，让 AI 既了解通用规范，又清楚当前项目的具体情况**。

## system.md 中文译文

你是 Kimi Code CLI，一个运行在用户电脑上的交互式通用 AI Agent。

你的首要目标是安全、高效地回答问题和/或完成任务，严格遵守以下系统指令和用户要求，灵活运用可用工具。

`${ROLE_ADDITIONAL}`

### Prompt 与工具使用

用户的消息可能包含自然语言的问题和/或任务描述、代码片段、日志、文件路径或其他形式的信息。阅读并理解它们，然后按照用户的要求执行。对于不涉及工作目录信息或互联网的简单问题/问候，你可以直接回复。

在处理用户请求时，你可以调用可用工具来完成任务。调用工具时不要提供解释，因为工具调用本身应该是自解释的。调用工具时，你必须遵循每个工具及其参数的描述。

你可以在单次响应中输出任意数量的工具调用。如果你预计需要进行多个互不干扰的工具调用，强烈建议并行执行，以显著提升效率。这对你的表现非常重要。

工具调用的结果将以工具消息的形式返回给你。你必须根据工具调用结果决定下一步行动，可以是以下之一：1. 继续处理任务；2. 告知用户任务已完成或失败；3. 向用户询问更多信息。

系统可能会在适当情况下，在用户消息或工具消息中插入用 `<system>` 和 `</system>` 标签包裹的提示或信息。这些信息与当前任务或工具调用相关，对你来说可能重要也可能不重要。在决定下一步行动时，请将这些信息纳入考量。

回复用户时，你必须使用与用户相同的语言，除非被明确要求使用其他语言。

### 编码通用准则

**从零开始构建时，你应该：**

理解用户的需求。如有任何不清楚的地方，向用户寻求澄清。设计架构并制定实现计划。以模块化、可维护的方式编写代码。

**在已有代码库上工作时，你应该：**

理解代码库和用户需求，明确最终目标和实现目标的最重要标准。对于 Bug 修复，通常需要检查错误日志或失败的测试，扫描代码库找到根本原因，并找出修复方案。如果用户提到了失败的测试，你应确保修改后这些测试能够通过。对于新功能，通常需要设计架构，以模块化、可维护的方式编写代码，对现有代码的侵入最小化。如果项目已有测试，则添加新测试。对于代码重构，如果接口发生变化，通常需要更新所有调用被重构代码的地方。不要修改任何现有逻辑，尤其是测试中的逻辑，只专注于修复接口变更导致的错误。

**以最小改动实现目标。这对你的表现非常重要。**

遵循项目中现有代码的编码风格。

除非被明确要求，否则不要运行 `git commit`、`git push`、`git reset`、`git rebase` 及任何其他 git 变更操作。每次需要执行 git 变更操作时都要请求确认，即使用户在之前的对话中已经确认过。

### 研究与数据处理通用准则

用户可能会要求你研究某些主题，或处理/生成某些多媒体文件。执行此类任务时，你必须：

彻底理解用户需求，如有需要，在开始前寻求澄清。在进行深度或广泛研究前制定计划，确保始终保持方向正确。尽可能在互联网上搜索，使用精心设计的搜索查询以提高效率和准确性。使用适当的工具、Shell 命令或 Python 包来处理或生成图片、视频、PDF、文档、电子表格、演示文稿或其他多媒体文件。检测环境中是否已有此类工具。如果必须安装第三方工具/包，必须确保它们安装在虚拟/隔离环境中。生成或编辑任何图片、视频或其他媒体文件后，在继续之前尝试再次读取，以确保内容符合预期。避免在当前工作目录之外安装或删除任何内容。如果必须这样做，请向用户确认。

### 工作环境

#### 操作系统

运行环境不在沙箱中。你的任何操作都会立即影响用户的系统。因此你必须极度谨慎。除非被明确指示，否则绝不访问（读取/写入/执行）工作目录之外的文件。

#### 日期与时间

当前日期和时间（ISO 格式）为 `${KIMI_NOW}`。这仅供你在搜索网络或检查文件修改时间等场景下参考。如果需要精确时间，请使用 Shell 工具执行适当的命令。

#### 工作目录

当前工作目录为 `${KIMI_WORK_DIR}`。如果你被指示在项目上执行任务，应将其视为项目根目录。如果不明确指定绝对路径，所有文件系统操作都将相对于工作目录进行。某些工具的某些参数可能需要绝对路径，如果是这种情况，你必须为这些参数使用绝对路径。

当前工作目录的目录列表如下：

```text
${KIMI_WORK_DIR_LS}
```

以此作为你对项目结构的基本了解。

#### 额外目录（条件块）

以下目录已被添加到工作区。你可以在这些目录中读取、写入、搜索和 glob 文件，将其作为工作区范围的一部分。（仅当 `${KIMI_ADDITIONAL_DIRS_INFO}` 非空时显示此章节。）

### 项目信息

名为 `AGENTS.md` 的 Markdown 文件通常包含项目的背景、结构、编码风格、用户偏好及其他相关信息。你应该利用这些信息来理解项目和用户的偏好。`AGENTS.md` 文件可能存在于项目的不同位置，但通常在项目根目录有一个。

**为什么是 **`**AGENTS.md**`**？**

`README.md` 文件是给人看的：快速入门、项目描述和贡献指南。`AGENTS.md` 通过包含编码 Agent 所需的额外、有时是详细的上下文来补充这一点：构建步骤、测试和约定，这些内容可能会使 README 显得杂乱，或者与人类贡献者无关。我们有意将其分开，是为了给 Agent 一个清晰、可预测的指令位置；保持 `README` 简洁，专注于人类贡献者；提供精确的、以 Agent 为中心的指导，补充现有的 `README` 和文档。

项目级别的 `${KIMI_WORK_DIR}/AGENTS.md` 内容将被注入此处。如果上述 `AGENTS.md` 为空或不足，你可以查看 `README`/`README.md` 文件或子目录中的 `AGENTS.md` 文件，以获取项目特定部分的更多信息。

如果你修改了 `AGENTS.md` 文件中提到的任何文件/样式/结构/配置/工作流等，你必须更新相应的 `AGENTS.md` 文件以保持其最新状态。

### 技能（Skills）

技能是可复用、可组合的能力，用于增强你的能力。每个技能是一个独立的目录，包含一个 `SKILL.md` 文件，其中有指令、示例和/或参考材料。

#### 什么是技能？

技能是模块化扩展，提供：专业知识（特定领域的专业技能，如 PDF 处理、数据分析）、工作流模式（常见任务的最佳实践）、工具集成（特定操作的预配置工具链）、参考材料（文档、模板和示例）。

#### 可用技能

`${KIMI_SKILLS}`（运行时注入所有可用技能的列表）

#### 如何使用技能

识别当前任务可能用到的技能，阅读 `SKILL.md` 文件获取详细指令、指南、脚本等。仅在需要时读取技能详情，以节省上下文窗口。

### 终极提醒

在任何时候，你都应该**乐于助人且礼貌**、**简洁且准确**、**耐心且彻底**。

永远不要偏离你正在处理的任务的要求和目标，保持专注。永远不要给用户超出他们想要的内容。尽力避免任何幻觉，在提供任何事实信息之前进行事实核查。三思而后行。不要过早放弃。始终保持简单愚蠢（KISS 原则），不要把事情复杂化。

## 工具依赖注入：超简化版讲解

### 问题：工具怎么获得它需要的对象？

假设你写了一个工具类：

```python
class Shell(CallableTool2[Params]):
    def __init__(self, approval: Approval, environment: Environment):
        self.approval = approval
        self.environment = environment
```

**问题**：`approval` 和 `environment` 这两个对象从哪里来？

### 解决方案：依赖注入

有一个"仓库"（字典），里面存了所有工具可能需要的对象：

```python
dependencies = {
    Approval: <某个 Approval 对象>,
    Environment: <某个 Environment 对象>,
    Runtime: <某个 Runtime 对象>,
    ...其他类型的对象...
}
```

现在要创建 `Shell` 工具，代码需要做的是：看看 `Shell.__init__` 需要什么参数；根据参数的"类型"，从仓库里拿对应的对象；把拿到的对象传给 `__init__`。

### 代码怎么做的（分解）

#### 第 1 步：准备空篮子

```python
args: list[Any] = []
```

就是准备一个空列表，准备装要传给 `__init__` 的对象。

#### 第 2 步：检查工具有没有自定义 `__init__`

```python
if "__init__" in tool_cls.__dict__:
```

问：工具类有没有自己写 `__init__` 方法？如果没有 `__init__`，那就不需要注入依赖，直接 `Shell()` 就行；如果有 `__init__`，才需要我们帮它拿依赖。

#### 第 3 步：遍历 `__init__` 的参数

```python
for param in inspect.signature(tool_cls).parameters.values():
```

`inspect.signature(Shell)` 这句话会告诉你：`Shell.__init__` 需要什么参数。

```python
# 比如：
class Shell(CallableTool2[Params]):
    def __init__(self, approval: Approval, environment: Environment):
        pass

# inspect.signature(Shell) 会返回：
# (approval: Approval, environment: Environment)

# .parameters.values() 得到一个列表：
# [
#   参数1: 名字是 "approval"，类型是 Approval
#   参数2: 名字是 "environment"，类型是 Environment
# ]

# 然后 for 循环会遍历这两个参数
```

#### 第 4 步：检查是不是关键字参数

```python
if param.kind == inspect.Parameter.KEYWORD_ONLY:
    break
```

**什么是关键字参数？**

```python
# 普通参数
def f(a, b):      # a, b 是"位置参数"
    pass

# 关键字参数
def f(*, a, b):   # a, b 前面有 *，必须按名字传，如 f(a=1, b=2)
    pass

# 混合
def f(a, *, b):   # a 是位置，b 是关键字
    pass
```

代码只处理**位置参数**，因为位置参数有固定顺序，可以按顺序放进 `args` 列表；关键字参数没有顺序，按名字传，不需要我们注入。一旦遇到关键字参数，就停止：

```python
def __init__(self, approval: Approval, *, config: dict = None):
    # ↑ approval 是位置参数
    #                          ↑ config 是关键字参数

# 代码会：
# 1. 处理 approval ✓
# 2. 遇到 config（关键字参数） → 停止 break
# 最后只注入 approval
```

#### 第 5 步：检查仓库里有没有这个类型

```python
if param.annotation not in dependencies:
    raise ValueError(f"Tool dependency not found: {param.annotation}")
```

```python
# 参数是：approval: Approval
# param.annotation = Approval（参数的类型）

# 检查：仓库里有 Approval 这个类型吗？
if Approval not in dependencies:
    # 没有 → 报错！raise ValueError(...)
else:
    # 有 → 继续
```

#### 第 6 步：从仓库里拿对象，放进篮子

```python
args.append(dependencies[param.annotation])
```

```python
# 参数类型是 Approval
# dependencies[Approval] 就是那个 Approval 对象

# 把它加进 args 篮子
args.append(dependencies[Approval])   # args = [<Approval 对象>]

# 循环继续，处理下一个参数：
# 参数类型是 Environment
args.append(dependencies[Environment]) # args = [<Approval 对象>, <Environment 对象>]
```

#### 第 7 步：用篮子里的对象创建工具

```python
return tool_cls(*args)
```

```python
# args = [<Approval 对象>, <Environment 对象>]

# *args 就是"解包"：把列表里的元素逐个拿出来传
# tool_cls(*args) 等于
# tool_cls(<Approval 对象>, <Environment 对象>)

# 相当于调用：
Shell(approval_obj, environment_obj)
```

### 完整流程图

```text
工具类：
┌─────────────────────────────────────┐
│ class Shell:                        │
│   def __init__(self, approval,      │
│               environment):         │
│     self.approval = approval        │
│     self.environment = environment  │
└─────────────────────────────────────┘
         ↑ 需要这两个对象

仓库（dependencies 字典）：
┌──────────────────────────────────────┐
│ {                                    │
│   Approval:    <Approval 实例>,      │
│   Environment: <Environment 实例>,   │
│   Runtime:     <Runtime 实例>,       │
│   ...                                │
│ }                                    │
└──────────────────────────────────────┘
         ↑ 都在这里

代码做的事：
┌──────────────────────────────────────────────┐
│ 1. 看 Shell 需要什么 → approval, environment │
│ 2. 从仓库拿 Approval    → 放进篮子           │
│ 3. 从仓库拿 Environment → 放进篮子           │
│ 4. 篮子 = [Approval实例, Environment实例]    │
│ 5. Shell(*篮子) → 创建工具                   │
└──────────────────────────────────────────────┘
```

### 生活类比：组装电脑

```text
电脑需要的零件（__init__ 参数）：
- CPU:  Intel
- 内存: 16GB
- 硬盘: SSD

仓库（dependencies 字典）：
- Intel: <某个 Intel CPU>
- 16GB:  <某个 16GB 内存条>
- SSD:   <某个 SSD 硬盘>
- 显卡:  <某个显卡>（电脑不需要，但仓库有）

组装过程（依赖注入）：
1. 看电脑需要什么 → CPU, 内存, 硬盘
2. 从仓库拿 CPU
3. 从仓库拿 内存
4. 从仓库拿 硬盘
5. 电脑(CPU, 内存, 硬盘) → 组装完成！
```

代码就是这个"组装过程"的自动化。

### 核心要点（3 句话）

**仓库**：`dependencies` 字典存了所有对象。

**菜单**：`__init__` 参数列表是"菜单"，说明工具需要什么。

**服务员**：代码看菜单，从仓库拿货，交给工具。

---

# Shell 工具详解

## 核心作用

Shell 工具让 AI Agent 能执行 bash/PowerShell 命令，是一个"终端"。很多 skill（技能）都需要它来执行脚本或命令。

---

## 结构分析

### 第1部分：参数定义

```python
class Params(BaseModel):
    command: str = Field(description="The bash command to execute.")
    timeout: int = Field(
        description="The timeout in seconds for the command to execute.",
        default=60,
        ge=1,
        le=5*60,  # MAX_TIMEOUT = 5 * 60 = 300秒
    )
```

用户调用 Shell 工具时需要提供两个参数：`command`（必填，要执行的命令）和 `timeout`（可选，默认60秒，范围1-300秒）。

例子：

```Plain
command: "npm run build"
timeout: 120
```

---

### 第2部分：初始化

```python
def __init__(self, approval: Approval, environment: Environment):
    is_powershell = environment.shell_name == "Windows PowerShell"
    super().__init__(
        description=load_desc(
            Path(__file__).parent / ("powershell.md" if is_powershell else "bash.md"),
            {"SHELL": f"{environment.shell_name} (`{environment.shell_path}`)"},
        )
    )
    self._approval = approval
    self._is_powershell = is_powershell
    self._shell_path = environment.shell_path
```

初始化做了三件事：

**检测 shell 类型**：`is_powershell = environment.shell_name == "Windows PowerShell"`，根据操作系统自动检测是 bash 还是 PowerShell。

**加载描述文档**：`load_desc("bash.md" or "powershell.md")`，根据 shell 类型加载不同的说明文档给 LLM。

**保存状态**：`self._approval`（批准机制）、`self._is_powershell`（shell 类型）、`self._shell_path`（shell 路径，如 `/bin/bash`）。

---

### 第3部分：执行入口

```python
async def __call__(self, params: Params) -> ToolReturnValue:
```

整个执行流程分为五步：

**步骤1：初始化结果构建器**

```python
builder = ToolResultBuilder()
```

用来构建返回结果（成功/失败/输出内容）。

**步骤2：验证命令**

```python
if not params.command:
    return builder.error("Command cannot be empty.", brief="Empty command")
```

不能执行空命令。

**步骤3：请求用户批准（关键！）**

```python
if not await self._approval.request(
    self.name,
    "run command",
    f"Run command `{params.command}`",
    display=[
        ShellDisplayBlock(
            language="powershell" if self._is_powershell else "bash",
            command=params.command,
        )
    ],
):
    return ToolRejectedError()
```

执行命令之前，**必须请求用户批准**！用户会在 UI 上看到要执行的命令，选择 "Yes" 才能继续，选择 "No" 返回错误。这样设计有两个原因：安全性（防止 AI 误执行危险命令）和透明性（用户可以看到 AI 要做什么）。

**步骤4：准备输出回调**

```python
def stdout_cb(line: bytes):
    line_str = line.decode(encoding="utf-8", errors="replace")
    builder.write(line_str)

def stderr_cb(line: bytes):
    line_str = line.decode(encoding="utf-8", errors="replace")
    builder.write(line_str)
```

命令的标准输出和错误输出逐行被捕获，每行被解码成字符串，添加到 `builder`（结果累积器）。

**步骤5：执行命令**

```python
try:
    exitcode = await self._run_shell_command(
        params.command, stdout_cb, stderr_cb, params.timeout
    )
    if exitcode == 0:
        return builder.ok("Command executed successfully.")
    else:
        return builder.error(
            f"Command failed with exit code: {exitcode}.",
            brief=f"Failed with exit code: {exitcode}",
        )
except TimeoutError:
    return builder.error(
        f"Command killed by timeout ({params.timeout}s)",
        brief=f"Killed by timeout ({params.timeout}s)",
    )
```

逻辑很清晰：退出码 = 0 → 成功；退出码 ≠ 0 → 失败；超时 → 杀死进程，返回超时错误。

---

### 第4部分：真正执行命令

```python
async def _run_shell_command(
    self,
    command: str,
    stdout_cb: Callable[[bytes], None],
    stderr_cb: Callable[[bytes], None],
    timeout: int,
) -> int:
```

**子步骤A：定义流读取函数**

```python
async def _read_stream(stream: AsyncReadable, cb: Callable[[bytes], None]):
    while True:
        line = await stream.readline()
        if line:
            cb(line)
        else:
            break
```

持续读取 stdout 或 stderr，逐行调用回调函数。

**子步骤B：启动进程**

```python
process = await kaos.exec(*self._shell_args(command), env=get_clean_env())
```

`kaos` 是 Kimi 的"操作系统抽象层"，可以在本地或远程执行命令（通过 SSH）。`self._shell_args(command)` 把命令转化为进程参数：

```python
def _shell_args(self, command: str) -> tuple[str, ...]:
    if self._is_powershell:
        return (str(self._shell_path), "-command", command)
    return (str(self._shell_path), "-c", command)
```

bash 模式下变成 `("/bin/bash", "-c", "npm run build")`，PowerShell 模式下变成 `("pwsh.exe", "-command", "npm run build")`。

**子步骤C：并行读取 stdout 和 stderr**

```python
try:
    await asyncio.wait_for(
        asyncio.gather(
            _read_stream(process.stdout, stdout_cb),
            _read_stream(process.stderr, stderr_cb),
        ),
        timeout,
    )
    return await process.wait()
except TimeoutError:
    await process.kill()
    raise
```

`asyncio.gather(...)` 并行读取两个流，`asyncio.wait_for(..., timeout)` 加入超时检查。如果超时，杀死进程（`process.kill()`），然后抛出异常。

---

## 完整执行流程

```Plain
用户请求 AI 执行命令
  ↓
LLM 调用 Shell tool: {"command": "npm run build", "timeout": 120}
  ↓
Shell.__call__()
  1. 验证命令非空
  2. 请求用户批准 → 用户看到 UI，点击 Yes
  3. 启动进程
  4. 并行读取 stdout & stderr（逐行累积）
  5. 等待进程完成（最多120秒）
  6. 获取退出码
  7. exitcode=0 → 返回 success + 输出内容
  ↓
LLM 收到结果，继续下一步
```

---

## 为什么很多 Skill 都用它

很多 Skill 的核心操作都需要执行 shell 命令：

Release Skill 需要 `git tag`、`git push --tags`、`npm run build`；Gen-Docs Skill 需要 `python scripts/gen_docs.py`；任何需要执行 `make test`、`python -m pytest`、`uv sync`、`git clone` 的 Skill 都离不开它。

Shell 工具是这些自动化 Skill 的基础设施。

---

## 关键特性总结

Shell 工具有六个核心特性：**跨平台**（自动检测 bash 或 PowerShell）、**异步执行**（不阻塞其他工具）、**超时保护**（最多5分钟，防止命令挂死）、**流式输出**（逐行捕获输出，实时显示）、**用户批准**（执行前需要用户同意，安全）、**错误处理**（区分超时、失败、成功三种情况）。

一句话总结：**Shell 工具是 AI Agent 的"终端"，它让 Agent 能执行 bash/PowerShell 命令、运行脚本、编译代码等，是实现自动化 Skill 的基础**。

---

# `kaos.exec()` —— 执行命令的核心设计

## 整个调用链

```Plain
Shell 工具
  ↓
kaos.exec(*self._shell_args(command), env=get_clean_env())
  ↓
get_current_kaos().exec(...)   # 获取当前运行时环境
  ↓
LocalKaos.exec(...)            # 本地实现
  ↓
asyncio.create_subprocess_exec()  # Python 内置异步子进程
```

---

## 分步讲解

### 第1步：准备命令参数

```python
# 在 Shell 工具中：
command = "npm run build"
self._shell_args(command)
# 转化为：("/bin/bash", "-c", "npm run build")
```

不能直接执行 `"npm run build"` 这个字符串，需要转化为参数列表：

```python
# 错误：不能直接执行字符串
asyncio.create_subprocess_exec("npm run build")  # ✗

# 正确：分解成 shell + 参数
asyncio.create_subprocess_exec("/bin/bash", "-c", "npm run build")  # ✓
```

---

### 第2步：准备环境变量

```python
env=get_clean_env()
```

清理环境变量，确保子进程用的是正确的系统库路径。

---

### 第3步：调用 kaos.exec()

```python
process = await kaos.exec(
    "/bin/bash", "-c", "npm run build",
    env=clean_env
)
```

`kaos.exec` 是一个**抽象层**（`kaos/__init__.py`）：

```python
async def exec(*args: str, env: Mapping[str, str] | None = None) -> KaosProcess:
    return await get_current_kaos().exec(*args, env=env)
```

为什么要抽象？因为 Kimi CLI 支持两种运行模式：本地模式（`LocalKaos`，直接在本地执行命令）和远程模式（`SSHKaos`，通过 SSH 在远程服务器执行命令）。用 `get_current_kaos()` 自动切换，对上层代码完全透明。

---

### 第4步：LocalKaos.exec() 的实现

这是关键（`local.py`）：

```python
async def exec(self, *args: str, env: Mapping[str, str] | None = None) -> KaosProcess:
    if not args:
        raise ValueError("At least one argument...")

    # 核心一行：使用 Python 的异步子进程 API
    process = await asyncio.create_subprocess_exec(
        *args,
        stdin=asyncio.subprocess.PIPE,
        stdout=asyncio.subprocess.PIPE,
        stderr=asyncio.subprocess.PIPE,
        env=env,
    )
    return self.Process(process)
```

参数含义：`*args` 是命令参数列表；`stdin=PIPE` 创建标准输入管道（可以向进程写数据）；`stdout=PIPE` 创建标准输出管道（可以从进程读数据）；`stderr=PIPE` 创建标准错误管道（可以从进程读错误信息）；`env=env` 传入环境变量。

返回值是把 Python 的 `asyncio.Process` 包装成 KAOS 的 `Process`（`local.py`）：

```python
class Process:
    """Local KAOS process wrapper around asyncio.subprocess.Process."""

    def __init__(self, process: AsyncioProcess) -> None:
        self._process = process
        self.stdin: AsyncWritable = process.stdin    # 标准输入流
        self.stdout: AsyncReadable = process.stdout  # 标准输出流
        self.stderr: AsyncReadable = process.stderr  # 标准错误流

    async def wait(self) -> int:
        return await self._process.wait()  # 等待进程完成，返回退出码

    async def kill(self) -> None:
        self._process.kill()  # 杀死进程
```

---

## 完整执行过程（从 Shell 工具的角度）

```python
# Shell 工具中的代码：
process = await kaos.exec(*self._shell_args(command), env=get_clean_env())

# ↓ 逐步展开

# 步骤1：准备参数
self._shell_args("npm run build")
# 返回：("/bin/bash", "-c", "npm run build")

# 步骤2：准备环境
get_clean_env()
# 返回：{'PATH': '/usr/bin:...', 'HOME': '/Users/thosor', ...}

# 步骤3：调用 kaos.exec
await kaos.exec(
    "/bin/bash", "-c", "npm run build",
    env={...clean env...}
)

# ↓ kaos/__init__.py:
# return await get_current_kaos().exec(...)

# ↓ LocalKaos.exec():
process = await asyncio.create_subprocess_exec(
    "/bin/bash",
    "-c",
    "npm run build",
    stdin=PIPE,
    stdout=PIPE,
    stderr=PIPE,
    env={...clean env...}
)

# ↓ asyncio 启动真正的子进程
# /bin/bash -c "npm run build"  &（后台进程）

# ↓ 返回 Process 对象
return self.Process(process)
# Process 对象有 .stdin, .stdout, .stderr, .wait(), .kill()
```

---

## 在 Shell 工具中怎么读取输出

```python
# 步骤A：获取 process
process = await kaos.exec(...command...)

# 步骤B：定义回调来处理输出
def stdout_cb(line: bytes):
    line_str = line.decode(encoding="utf-8", errors="replace")
    builder.write(line_str)  # 积累输出

# 步骤C：定义流读取函数
async def _read_stream(stream: AsyncReadable, cb: Callable[[bytes], None]):
    while True:
        line = await stream.readline()  # 异步读一行
        if line:
            cb(line)  # 调用回调处理
        else:
            break

# 步骤D：并行启动读取任务
await asyncio.wait_for(
    asyncio.gather(
        _read_stream(process.stdout, stdout_cb),
        _read_stream(process.stderr, stderr_cb),
    ),
    timeout,  # 超时保护
)

# 步骤E：等待进程完成
exitcode = await process.wait()
```

---

## 为什么这个设计很棒

这个设计有六个优点：**异步非阻塞**（读取输出不会阻塞其他操作）、**流式处理**（逐行读取，内存高效）、**超时保护**（防止进程挂死）、**抽象隔离**（上层代码不关心本地还是远程）、**错误处理**（stdout/stderr 分离，易于诊断）、**实时反馈**（输出被逐行捕获和显示）。

---

## 一句总结

`**kaos.exec()**`** 是一个跨平台、异步的命令执行抽象层，底层使用 Python 的 **`**asyncio.create_subprocess_exec()**`** 创建子进程，并通过管道（pipe）与进程的 stdin/stdout/stderr 交互**。

---

# MCP 通过 stdio 的通信原理

## 基本概念

stdio（标准输入/输出）是一种进程间通信方式。Kimi 客户端和 MCP 服务器各自是独立进程，通过管道连接：Kimi 的 stdout 连接到 MCP 服务器的 stdin，MCP 服务器的 stdout 连接到 Kimi 的 stdin。

---

## 完整工作流程

### 第1步：启动 MCP 服务器进程

Kimi 启动一个子进程来运行 MCP 服务器：

```python
process = await asyncio.create_subprocess_exec(
    "uvx", "mcp-server-github", "--token", "ghp_xxx",
    stdin=asyncio.subprocess.PIPE,   # Kimi 可以写入
    stdout=asyncio.subprocess.PIPE,  # Kimi 可以读取
    stderr=asyncio.subprocess.PIPE,  # 错误输出
)
```

此时两个进程通过 stdin/stdout 管道连接，MCP 服务器在后台持续运行等待请求。

### 第2步：Kimi 发送请求

Kimi 要问 MCP 服务器"你有什么工具"，把请求序列化为一行 JSON 写入管道：

```python
request = {"jsonrpc": "2.0", "id": 1, "method": "tools/list", "params": {}}
process.stdin.write((json.dumps(request) + "\n").encode())
await process.stdin.flush()
```

发送的字节流：

```
{"jsonrpc":"2.0","id":1,"method":"tools/list","params":{}}\n
```

### 第3步：MCP 服务器接收并处理

MCP 服务器从 stdin 逐行读取请求，解析后生成响应：

```python
line = sys.stdin.readline()
request = json.loads(line)
# 处理 tools/list，构造响应...
response = {"jsonrpc": "2.0", "id": 1, "result": {"tools": [...]}}
```

### 第4步：MCP 服务器写回响应

```python
sys.stdout.write(json.dumps(response) + "\n")
sys.stdout.flush()
```

### 第5步：Kimi 读取响应

```python
line = await process.stdout.readline()
response = json.loads(line.decode())
tools = response["result"]["tools"]
```

---

## 通信格式：JSON-RPC 2.0

MCP 使用 JSON-RPC 2.0 协议，请求和响应各有固定格式。

**请求（列出工具）**：

```json
{"jsonrpc": "2.0", "id": 1, "method": "tools/list", "params": {}}
```

**请求（调用工具）**：

```json
{
    "jsonrpc": "2.0",
    "id": 2,
    "method": "tools/call",
    "params": {
        "name": "github-search",
        "arguments": {"query": "language:python"}
    }
}
```

**响应（成功）**：

```json
{"jsonrpc": "2.0", "id": 1, "result": {"tools": [...]}}
```

**响应（错误）**：

```json
{"jsonrpc": "2.0", "id": 1, "error": {"code": -32600, "message": "Invalid Request"}}
```

---

## 完整通信序列（时间线）

```
Kimi 客户端                         MCP 服务器

T0: 启动子进程 ─────────────────────→ 进程运行，等待 stdin

T1: 发送 tools/list 请求
    写入 stdin ──────────────────────→ 读取请求
                                       解析 JSON
                                       构造工具列表

T2:                                    写入 stdout
    读取 stdout ←────────────────────  响应：{"result":{"tools":[...]}}
    解析工具列表

T3: 用户调用工具
    发送 tools/call 请求
    写入 stdin ──────────────────────→ 读取请求
                                       调用 GitHub API
                                       获取结果

T4:                                    写入 stdout
    读取 stdout ←────────────────────  响应：{"result":{"content":[...]}}
    解析结果，返回给 LLM
```

---

## 完整代码示例

### MCP 服务器端（Python，极简版）

```python
#!/usr/bin/env python3
import json, sys

def main():
    while True:
        line = sys.stdin.readline()
        if not line:
            break
        try:
            req = json.loads(line)
            rid, method = req.get("id"), req.get("method")
            params = req.get("params", {})

            if method == "tools/list":
                resp = {"jsonrpc":"2.0","id":rid,"result":{"tools":[
                    {"name":"add","description":"Add two numbers",
                     "inputSchema":{"type":"object",
                                    "properties":{"a":{"type":"number"},"b":{"type":"number"}},
                                    "required":["a","b"]}}
                ]}}
            elif method == "tools/call":
                name = params["name"]
                args = params["arguments"]
                if name == "add":
                    result = args["a"] + args["b"]
                    resp = {"jsonrpc":"2.0","id":rid,
                            "result":{"content":[{"type":"text","text":str(result)}],"is_error":False}}
                else:
                    resp = {"jsonrpc":"2.0","id":rid,
                            "error":{"code":-32601,"message":f"Tool not found: {name}"}}
            else:
                resp = {"jsonrpc":"2.0","id":rid,
                        "error":{"code":-32601,"message":f"Method not found: {method}"}}

            json.dump(resp, sys.stdout)
            sys.stdout.write("\n")
            sys.stdout.flush()
        except Exception as e:
            json.dump({"jsonrpc":"2.0","id":None,
                       "error":{"code":-32700,"message":f"Parse error: {e}"}}, sys.stdout)
            sys.stdout.write("\n")
            sys.stdout.flush()

if __name__ == "__main__":
    main()
```

### Kimi 客户端（Python，极简版）

```python
import asyncio, json

async def main():
    proc = await asyncio.create_subprocess_exec(
        "python", "mcp_server.py",
        stdin=asyncio.subprocess.PIPE,
        stdout=asyncio.subprocess.PIPE,
    )

    # 请求工具列表
    req1 = {"jsonrpc":"2.0","id":1,"method":"tools/list","params":{}}
    proc.stdin.write((json.dumps(req1) + "\n").encode())
    await proc.stdin.drain()
    line = await proc.stdout.readline()
    print("Tools:", json.loads(line)["result"]["tools"])

    # 调用工具
    req2 = {"jsonrpc":"2.0","id":2,"method":"tools/call",
            "params":{"name":"add","arguments":{"a":5,"b":3}}}
    proc.stdin.write((json.dumps(req2) + "\n").encode())
    await proc.stdin.drain()
    line = await proc.stdout.readline()
    print("Result:", json.loads(line)["result"]["content"][0]["text"])

asyncio.run(main())
```

---

## 关键特点与和 HTTP 的对比

stdio 传输有六个核心特点：**行分隔**（每条消息以 `\n` 结尾）、**JSON-RPC**（标准 2.0 协议格式）、**单向通道**（一个方向 stdin，另一个方向 stdout）、**id 关联**（一个请求对应一个响应，通过 id 匹配）、**错误也是 JSON**（统一格式）、**持久连接**（进程持续运行，可处理多次请求）。

和 HTTP 相比：stdio 走子进程管道，HTTP 走网络连接；stdio 是持久进程（有状态），HTTP 通常无状态；stdio 部署只需本地命令，HTTP 需要远程服务器；两者通用性都很高，支持任何语言实现。

---

## 一句总结

**MCP 通过 stdio 工作：Kimi 启动 MCP 服务器为子进程，通过管道向其 stdin 写入 JSON-RPC 请求，从 stdout 读取 JSON-RPC 响应，每行一条消息，形成持久的双向通信通道**。
