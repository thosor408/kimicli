# KimiCLI 源码分析（五）：JSONRPCMessage 的设计

# 深入讲解 JSONRPCMessage 的设计

`JSONRPCMessage` 是 Kimi CLI Wire 协议的**核心消息基类**，负责验证和分类所有 JSON-RPC 2.0 消息。

## 一、整体架构：分层设计

```Plain
┌──────────────────────────────────────────────┐
│ _MessageBase (基础层)                         │
│ - jsonrpc: "2.0" (协议版本常量)               │
│ - model_config: extra="ignore" (容错设计)     │
└──────────────────────┬───────────────────────┘
                       ↓
┌──────────────────────────────────────────────┐
│ JSONRPCMessage (通用验证层)                   │
│ - method: str | None = None                  │
│ - id: str | None = None                      │
│ - params/result/error: 各种可能              │
│ + 4个判断方法: is_request/response/notification/...
└──────────────────────┬───────────────────────┘
                       ↓
        ┌──────────────┼──────────────┐
        ↓              ↓              ↓
  ┌─────────────┐ ┌──────────┐ ┌──────────────┐
  │ 入站消息     │ │ 出站消息 │ │ 响应类消息   │
  │ (From C)    │ │ (To C)   │ │(Request Resp)│
  └─────────────┘ └──────────┘ └──────────────┘
```

## 二、核心类设计

### `_MessageBase` - 基础协议版本

```python
class _MessageBase(BaseModel):
    jsonrpc: Literal["2.0"] = "2.0"
    model_config = ConfigDict(extra="ignore")
```

**设计要点：**

- `Literal["2.0"]`：严格的 JSON-RPC 2.0 版本标识，只能是字符串 `"2.0"`
- `extra="ignore"`：**容错机制**，忽略未知的额外字段（向前兼容）
- 所有其他消息类都继承这个基类

**为什么需要 **`**extra="ignore"**`**？**

```Plain
客户端发来：
{
  "jsonrpc": "2.0",
  "method": "prompt",
  "id": "123",
  "params": {...},
  "x-custom-field": "foo"  ← 未来可能的新字段
}

如果没有 extra="ignore"：会报 ValidationError
有了它：自动忽略，消息仍能处理 ✅
```

### `JSONRPCMessage` - 通用验证和分类

```python
class JSONRPCMessage(_MessageBase):
    """The generic JSON-RPC message format used for validation."""

    method: str | None = None
    id: str | None = None
    params: JsonType | None = None
    result: JsonType | None = None
    error: JSONRPCErrorObject | None = None

    def method_is_inbound(self) -> bool:
        return self.method in JSONRPC_IN_METHODS

    def is_request(self) -> bool:
        return self.method is not None and self.id is not None

    def is_notification(self) -> bool:
        return self.method is not None and self.id is None

    def is_response(self) -> bool:
        return self.method is None and self.id is not None
```

**关键设计：四个字段都是可选的**

| 字段 | 用途 | 何时有值 |
| --- | --- | --- |
| `method` | RPC 方法名 | 请求/通知时 |
| `id` | 请求 ID（用于响应匹配） | 请求/响应时 |
| `params` | 方法参数 | 请求时 |
| `result` | 成功响应结果 | 成功响应时 |
| `error` | 错误对象 | 错误响应时 |

**四个判断方法的逻辑（组合矩阵）：**

```Plain
                    method  id
1. is_request()       有    有  ← 需要响应
2. is_notification()  有    无  ← 无需响应（单向）
3. is_response()      无    有  ← 这是对请求的响应
4. 其他               无    无  ← 无效
```

**实际例子：**

```json
// 1. Request（需要响应）
{
  "jsonrpc": "2.0",
  "method": "prompt",
  "id": "uuid-123",
  "params": {"user_input": "hello"}
}
→ is_request() = True ✅

// 2. Notification（无需响应）
{
  "jsonrpc": "2.0",
  "method": "event",
  "params": {...}
}
→ is_notification() = True ✅

// 3. Response（成功）
{
  "jsonrpc": "2.0",
  "id": "uuid-123",
  "result": {"status": "ok"}
}
→ is_response() = True ✅

// 4. Error Response
{
  "jsonrpc": "2.0",
  "id": "uuid-123",
  "error": {"code": -32000, "message": "..."}
}
→ is_response() = True ✅
```

## 三、具体消息类型

### 📥 入站消息（`JSONRPCInMessage`）- 从客户端来

```python
type JSONRPCInMessage = (
    JSONRPCSuccessResponse
    | JSONRPCErrorResponse
    | JSONRPCInitializeMessage
    | JSONRPCPromptMessage
    | JSONRPCSteerMessage
    | JSONRPCReplayMessage
    | JSONRPCCancelMessage
)
JSONRPC_IN_METHODS = {"initialize", "prompt", "steer", "replay", "cancel"}
```

**5种入站请求方法：**

| 方法 | 作用 | 参数 | 响应 |
| --- | --- | --- | --- |
| `initialize` | 握手初始化 | `protocol_version`, `client_info`, `external_tools` | success/error |
| `prompt` | 用户提问 | `user_input` | success/error |
| `steer` | 实时指令注入 | `user_input` | success/error |
| `replay` | 重放上一步 | 无参数 | success/error |
| `cancel` | 取消当前运行 | 无参数 | success/error |

**示例 - Initialize 消息：**

```python
class JSONRPCInitializeMessage(_MessageBase):
    class Params(BaseModel):
        protocol_version: str
        client: ClientInfo | None = None
        external_tools: list[ExternalTool] | None = None
        capabilities: ClientCapabilities | None = None

    method: Literal["initialize"] = "initialize"
    id: str
    params: Params
```

```json
// 客户端发送
{
  "jsonrpc": "2.0",
  "method": "initialize",
  "id": "init-001",
  "params": {
    "protocol_version": "1.0",
    "client": {"name": "VSCode", "version": "1.95.0"},
    "external_tools": [
      {
        "name": "RunCommand",
        "description": "Run shell command on client",
        "parameters": {}
      }
    ],
    "capabilities": {
      "supports_question": true
    }
  }
}

// 服务端响应
{
  "jsonrpc": "2.0",
  "id": "init-001",
  "result": {
    "accepted": ["RunCommand"],
    "rejected": []
  }
}
```

### 📤 出站消息（`JSONRPCOutMessage`）- 发往客户端

```python
type JSONRPCOutMessage = (
    JSONRPCSuccessResponse
    | JSONRPCErrorResponse
    | JSONRPCErrorResponseNullableID
    | JSONRPCEventMessage
    | JSONRPCRequestMessage
)
JSONRPC_OUT_METHODS = {"event", "request"}
```

**2 种出站方法：**

| 方法 | 作用 | 例子 |
| --- | --- | --- |
| `event` | 单向事件通知 | `TurnBegin`, `ToolCall`, `TextPart` 等 |
| `request` | 双向请求（需要响应） | `ApprovalRequest`, `QuestionRequest` |

**示例 - Event 消息（无需响应）：**

```python
class JSONRPCEventMessage(_MessageBase):
    method: Literal["event"] = "event"
    params: Event  # TurnBegin, StepBegin, ToolCall 等

    @field_serializer("params")
    def _serialize_params(self, params: Event) -> dict[str, JsonType]:
        return serialize_wire_message(params)

    @field_validator("params", mode="before")
    @classmethod
    def _validate_params(cls, value: Any) -> Event:
        if is_event(value):
            return value
        raise NotImplementedError("Event message deserialization is not implemented.")
```

```json
// 服务端发送 - 无 id，无需响应
{
  "jsonrpc": "2.0",
  "method": "event",
  "params": {
    "type": "TurnBegin",
    "payload": {
      "user_input": "hello"
    }
  }
}
```

**示例 - Request 消息（需要响应）：**

```python
class JSONRPCRequestMessage(_MessageBase):
    method: Literal["request"] = "request"
    id: str
    params: Request  # ApprovalRequest, ToolCallRequest, QuestionRequest

    @field_serializer("params")
    def _serialize_params(self, params: Request) -> dict[str, JsonType]:
        return serialize_wire_message(params)

    @field_validator("params", mode="before")
    @classmethod
    def _validate_params(cls, value: Any) -> Request:
        if is_request(value):
            return value
        raise NotImplementedError("Request message deserialization is not implemented.")
```

```json
// 服务端发送 - 有 id，需要客户端响应
{
  "jsonrpc": "2.0",
  "method": "request",
  "id": "req-approval-001",
  "params": {
    "type": "ApprovalRequest",
    "payload": {
      "id": "approval-uuid",
      "action": "run command",
      "description": "Run command `npm install`",
      "sender": "Shell",
      "tool_call_id": "tool-call-123"
    }
  }
}

// 客户端响应
{
  "jsonrpc": "2.0",
  "id": "req-approval-001",
  "result": {
    "type": "ApprovalResponse",
    "payload": {
      "request_id": "approval-uuid",
      "response": "approve"
    }
  }
}
```

## 四、消息处理流程（在 WireServer 中）

```python
# 1. 读取原始 JSON 文本
raw_line = await self._reader.readline()
line = raw_line.decode("utf-8", errors="replace").strip()

# 2. 解析 JSON
msg_json = json.loads(line)  # 可能抛 ValueError

# 3. 验证为通用 JSONRPCMessage（快速检查）
generic_msg = JSONRPCMessage.model_validate(msg_json)
# 在这一步，所有字段都是 None 或通用类型

# 4. 判断消息类型
if generic_msg.is_response():
    # 响应消息 → 直接进入 handle_response
    msg = JSONRPCInMessageAdapter.validate_python(msg_json)

elif not generic_msg.method_is_inbound():
    # 非法的方法 → 返回 METHOD_NOT_FOUND 错误

else:
    # 请求或通知 → 精确验证
    msg = JSONRPCInMessageAdapter.validate_python(msg_json)

# 5. 分发到对应处理函数
match msg:
    case JSONRPCInitializeMessage():
        resp = await self._handle_initialize(msg)
    case JSONRPCPromptMessage():
        resp = await self._handle_prompt(msg)
    ...
```

## 五、错误码定义

```python
class ErrorCodes:
    # JSON-RPC 2.0 标准错误码
    PARSE_ERROR = -32700       # JSON 解析错误
    INVALID_REQUEST = -32600   # 请求格式错误
    METHOD_NOT_FOUND = -32601  # 方法不存在
    INVALID_PARAMS = -32602    # 参数错误
    INTERNAL_ERROR = -32603    # 内部错误

    # Kimi 自定义错误码（-32000 到 -32099 范围）
    INVALID_STATE = -32000     # 无效的服务器状态
    LLM_NOT_SET = -32001       # LLM 未配置
    LLM_NOT_SUPPORTED = -32002 # 不支持的 LLM
    CHAT_PROVIDER_ERROR = -32003 # 聊天提供者错误
```

**为什么用负数？** JSON-RPC 2.0 规范规定 `-32768` 到 `-32000` 预留给标准和扩展错误，其他范围供应用自定义。

## 六、关键设计模式

### 两步验证法

```Plain
第一步（快速）：JSONRPCMessage
├─ 只检查基本结构：method, id, params...
├─ 速度快，容错强
└─ 用于分类消息类型

第二步（精确）：JSONRPCInMessageAdapter
├─ 根据 method 严格检查参数
├─ 例如：prompt 必须有 user_input 参数
└─ 类型精确匹配
```

### 序列化器定制

某些消息类型包含复杂的 Wire 类型（如 `Event`, `Request`），需要自定义序列化：

```python
@field_serializer("params")
def _serialize_params(self, params: Event) -> dict[str, JsonType]:
    return serialize_wire_message(params)  # 自定义序列化逻辑

@field_validator("params", mode="before")
@classmethod
def _validate_params(cls, value: Any) -> Event:
    if is_event(value):
        return value
    raise NotImplementedError(...)  # 防止无效反序列化
```

### 状态约束

```python
if self._is_streaming:
    return JSONRPCErrorResponse(
        id=msg.id,
        error=JSONRPCErrorObject(
            code=ErrorCodes.INVALID_STATE,
            message="An agent turn is already in progress",
        ),
    )
```

同一时间只能运行一个 turn，防止竞态条件。

### 优雅关闭

```python
async def _shutdown(self) -> None:
    for request in self._pending_requests.values():
        if request.resolved:
            continue
        match request:
            case ApprovalRequest():
                request.resolve("reject")     # 全部拒绝
            case ToolCallRequest():
                request.resolve(ToolError(...))  # 返回错误
            case QuestionRequest():
                request.resolve({})            # 返回空答案
```

当 Wire 断开时，所有待决请求都被拒绝/错误处理，不会有协程永远阻塞。

## 七、完整消息分类树

```Plain
JSONRPCMessage（根 - 通用验证）
├── Requests（需要响应）
│   ├── JSONRPCInitializeMessage (initialize)
│   ├── JSONRPCPromptMessage (prompt)
│   ├── JSONRPCSteerMessage (steer)
│   ├── JSONRPCReplayMessage (replay)
│   └── JSONRPCCancelMessage (cancel)
├── Notifications（无需响应）
│   └── （目前没有）
├── Responses（对 Request 的回复）
│   ├── JSONRPCSuccessResponse (result 字段)
│   └── JSONRPCErrorResponse (error 字段)
└── Outbound（服务端主动发送）
    ├── JSONRPCEventMessage (event - 单向通知)
    └── JSONRPCRequestMessage (request - 双向请求)
```

## 总结

`JSONRPCMessage` 的核心设计理念体现在以下几个方面：简洁性上，四个可选字段即可覆盖所有消息类型；容错性上，`extra="ignore"` 支持向前兼容；分层验证上，快速分类与精确检查分离；类型安全上，Pydantic 强制约束保证运行时正确性；标准遵循上，严格遵守 JSON-RPC 2.0 规范；可扩展性上，自定义错误码和序列化器预留了扩展空间。

这就是为什么 Kimi CLI 的 Wire 协议既能做到**标准 JSON-RPC 2.0 兼容**，又能**灵活支持** Soul 和客户端之间的复杂交互的根本原因。

---

# `JSONRPCMessage` 的真实用途：两步验证中的"快速分类"

## 一、关键代码流程

`JSONRPCMessage` **不是基类**，它是一个独立的工具类，专门用于**两步验证中的第一步——快速分类**。

Wire Server 的 `_read_loop()` 处理流程如下：

```python
try:
    generic_msg = JSONRPCMessage.model_validate(msg_json)
except pydantic.ValidationError as e:
    logger.error("Invalid JSON-RPC message: {error}", error=e)
    await self._send_msg(JSONRPCErrorResponseNullableID(...))
    continue

if generic_msg.is_response():
    # for responses, we skip the method check
    try:
        msg = JSONRPCInMessageAdapter.validate_python(msg_json)
```

**两步处理：**

```Plain
┌─────────────────────────────────────────────────────┐
│ 第一步：快速分类                                     │
│ generic_msg = JSONRPCMessage.model_validate(...)    │
│ 用通用类来判断：is_response() / is_request() / ...  │
└────────┬────────────────────────────────────────────┘
         │
         ├─ 如果是 response → is_response() == True
         │                    ↓
         │                第二步：精确验证
         │   msg = JSONRPCInMessageAdapter.validate_python(...)
         │
         ├─ 如果是 inbound request → method_is_inbound() == True
         │                            ↓
         │                第二步：精确验证
         │   msg = JSONRPCInMessageAdapter.validate_python(...)
         │
         └─ 如果是其他 → 返回错误
```

## 二、四个判断方法

```python
def method_is_inbound(self) -> bool:
    return self.method in JSONRPC_IN_METHODS

def is_request(self) -> bool:
    return self.method is not None and self.id is not None

def is_notification(self) -> bool:
    return self.method is not None and self.id is None

def is_response(self) -> bool:
    return self.method is None and self.id is not None
```

这些方法都是**基于基本字段的逻辑判断**，不涉及复杂验证：

| 方法 | 用途 | 判断方式 |
| --- | --- | --- |
| `is_response()` | 判断是否是响应 | `method is None and id is not None` |
| `method_is_inbound()` | 判断方法是否允许从客户端来 | `method in {"initialize", "prompt", "steer", ...}` |
| `is_request()` | 判断是否是请求（需要响应） | `method is not None and id is not None` |
| `is_notification()` | 判断是否是通知（无需响应） | `method is not None and id is None` |

## 三、为什么需要两步验证？

### 直接用 JSONRPCInMessageAdapter 的问题

客户端发来一个**坏的请求**：

```json
{
  "jsonrpc": "2.0",
  "method": "unknown_method",
  "id": "123"
}
```

`JSONRPCInMessageAdapter` 会尝试匹配所有 7 个消息类型，最后都失败，错误信息极其噪杂：

```Plain
ValidationError: None of the 7 types matched:
- JSONRPCSuccessResponse failed: method required
- JSONRPCErrorResponse failed: error required
- JSONRPCInitializeMessage failed: method must be "initialize"
- JSONRPCPromptMessage failed: method must be "prompt"
- JSONRPCReplayMessage failed: method must be "replay"
- JSONRPCSteerMessage failed: method must be "steer"
- JSONRPCCancelMessage failed: method must be "cancel"
```

### 两步法的优势

```python
# 第一步
generic_msg = JSONRPCMessage.model_validate(msg_json)  # ✓ 通过

# 第二步：立即返回清晰的错误
if not generic_msg.method_is_inbound():
    await self._send_msg(JSONRPCErrorResponse(
        id=generic_msg.id,
        error=JSONRPCErrorObject(
            code=ErrorCodes.METHOD_NOT_FOUND,
            message=f"Unexpected method received: {generic_msg.method}",
        ),
    ))
```

错误诊断清晰，用户知道发送的方法不被接受。

## 四、完整的验证流程图

```Plain
Raw JSON Line
      ↓
[1] json.loads()  ← 解析 JSON 文本
      ↓
   msg_json dict
      ↓
[2] JSONRPCMessage.model_validate()  ← 第一步：快速分类
      ↓
 generic_msg（通用对象）
      ├─ method: str | None
      ├─ id: str | None
      ├─ params/result/error: JsonType
      ↓
[3] 判断消息类型（四个判断方法）
      │
      ├─ if generic_msg.is_response() → 是响应
      │     ↓
      │  [4] JSONRPCInMessageAdapter.validate_python()  ← 第二步：精确验证
      │     ↓
      │  msg: JSONRPCSuccessResponse | JSONRPCErrorResponse
      │
      ├─ else if generic_msg.method_is_inbound() → 是入站请求
      │     ↓
      │  [4] JSONRPCInMessageAdapter.validate_python()  ← 第二步：精确验证
      │     ↓
      │  msg: JSONRPCInitializeMessage | JSONRPCPromptMessage | ...
      │
      └─ else → 错误，未知方法
            ↓
         返回 METHOD_NOT_FOUND 错误
```

## 五、实际代码对比

### 方案 A：不用 JSONRPCMessage 的快速分类（❌ 问题版）

```python
try:
    msg = JSONRPCInMessageAdapter.validate_python(msg_json)
except pydantic.ValidationError as e:
    # 可能失败的原因太多了
    # 方法不存在？参数错误？格式不对？
    # 日志很混乱
    await self._send_msg(JSONRPCErrorResponseNullableID(
        id=msg_json.get("id"),
        error=JSONRPCErrorObject(
            code=ErrorCodes.INVALID_REQUEST,
            message="Invalid request",  # 太笼统了！
        ),
    ))
```

### 方案 B：用 JSONRPCMessage 的两步法（✅ 正确版）

```python
# 第一步：快速分类
try:
    generic_msg = JSONRPCMessage.model_validate(msg_json)
except pydantic.ValidationError as e:
    # 连基本的 JSON-RPC 结构都不对
    await self._send_msg(JSONRPCErrorResponseNullableID(
        id=None,
        error=JSONRPCErrorObject(
            code=ErrorCodes.INVALID_REQUEST,
            message="Invalid JSON-RPC format",
        ),
    ))
    continue

# 快速检查方法是否允许
if not generic_msg.method_is_inbound():
    await self._send_msg(JSONRPCErrorResponse(
        id=generic_msg.id,
        error=JSONRPCErrorObject(
            code=ErrorCodes.METHOD_NOT_FOUND,
            message=f"Method '{generic_msg.method}' is not a valid inbound method",
        ),
    ))
    continue

# 第二步：精确验证
try:
    msg = JSONRPCInMessageAdapter.validate_python(msg_json)
except pydantic.ValidationError as e:
    # 如果到这里还失败，说明参数格式错了
    await self._send_msg(JSONRPCErrorResponse(
        id=generic_msg.id,
        error=JSONRPCErrorObject(
            code=ErrorCodes.INVALID_PARAMS,
            message=f"Invalid parameters for method '{generic_msg.method}'",
        ),
    ))
```

## 六、总结

`JSONRPCMessage` 不是基类，而是**快速分类工具**：

| 角色 | 作用 | 速度 | 错误类型 |
| --- | --- | --- | --- |
| `JSONRPCMessage` | 分类消息类型 | ⚡ 很快 | JSON-RPC 格式错 / 方法不允许 |
| `JSONRPCInMessageAdapter` | 精确验证消息 | 较慢 | 参数类型错 / 参数缺失 |

两步验证带来的好处：快速失败（在明确错误原因前快速排除明显问题）、精准错误码（提供准确的错误码和错误信息）、更好的性能（不需要逐一尝试所有可能的消息类型）、代码逻辑更清晰（分离了"路由"逻辑和"验证"逻辑）。

这就是为什么即使有了具体的消息类，Kimi CLI 还要保留 `JSONRPCMessage` 的原因。

---

# 深入讲解 `_handle_steer` 方法

## 一、Steer 是什么？

**Steer = 方向盘**。用户在 Agent **正在运行的过程中**，可以发送实时指令来改变 Agent 的行为方向。

```Plain
类比：
  Agent 在思考和执行任务  ↔  用户发送 Steer  ↔  Agent 改变策略
  车在行驶               ↔  转动方向盘      ↔  车改变方向
```

## 二、完整的 Steer 流程

```Plain
┌──────────────────────────────────────────────────┐
│ IDE / 客户端                                     │
│ 用户在 Agent 运行时按下 "修改方向" 按钮          │
└────────────────────┬─────────────────────────────┘
                     │ 发送 JSON-RPC 消息
                     ↓
      ┌─────────────────────────────────┐
      │ {                               │
      │   "jsonrpc": "2.0",             │
      │   "method": "steer",            │
      │   "id": "steer-001",            │
      │   "params": {                   │
      │     "user_input": "改用更快的策略"│
      │   }                             │
      │ }                               │
      └────────────────────┬────────────┘
                           ↓
      ┌──────────────────────────────────────┐
      │ WireServer._handle_steer()           │
      └────────────┬─────────────────────────┘
                   │ 验证状态
                   ├─ 是否是 KimiSoul?
                   ├─ 是否正在运行 (_is_streaming)?
                   │
                   ├─ 如果都满足:
                   │  self._soul.steer(user_input)
                   │  └─ 放入 _steer_queue
                   │
                   └─ 返回成功 / 错误响应
```

## 三、代码详解

```python
async def _handle_steer(
    self, msg: JSONRPCSteerMessage
) -> JSONRPCSuccessResponse | JSONRPCErrorResponse:
```

**函数签名：**

- 输入：`JSONRPCSteerMessage` - 包含 `method="steer"`, `id`, `params.user_input`
- 输出：成功响应或错误响应

### 状态验证

```python
if not isinstance(self._soul, KimiSoul) or not self._is_streaming:
    return JSONRPCErrorResponse(
        id=msg.id,
        error=JSONRPCErrorObject(
            code=ErrorCodes.INVALID_STATE,
            message="No agent turn is in progress",
        ),
    )
```

检查两个条件：

| 条件 | 含义 | 失败原因 |
| --- | --- | --- |
| `isinstance(self._soul, KimiSoul)` | Soul 是否是 KimiSoul 实例？ | 可能是其他 Soul 类型（测试/Mock） |
| `self._is_streaming` | Agent 是否正在运行？ | 没有 Agent 在运行，无法改变方向 |

`_is_streaming` 的定义：

```python
@property
def _is_streaming(self) -> bool:
    return self._cancel_event is not None  # Agent 运行时设置
```

- `_is_streaming=True`：说明有 Agent 在 `_agent_loop()` 中运行
- `_is_streaming=False`：没有 Agent 运行，Steer 无效，返回 `INVALID_STATE`（-32000）

### 队列操作

```python
self._soul.steer(msg.params.user_input)
```

调用 Soul 的 `steer` 方法：

```python
def steer(self, content: str | list[ContentPart]) -> None:
    """Queue a steer message for injection into the current turn."""
    self._steer_queue.put_nowait(content)
```

`put_nowait` 是非阻塞操作，把用户指令放入队列后立即返回。

### 成功响应

```python
return JSONRPCSuccessResponse(
    id=msg.id,
    result={"status": Statuses.STEERED},
)
```

告诉客户端指令已经队列化，无需等待 Agent 实际处理。

## 四、Steer 消息如何被处理？

Steer 不会立即改变 Agent 的行为，它被队列化后在步骤间隙注入。

### 在 `_agent_loop` 中检查队列

```python
while True:
    step_no += 1
    step_outcome = await self._step()

    # 每个步骤完成后检查队列
    if step_outcome is not None:
        has_steers = await self._consume_pending_steers()
        if step_outcome.stop_reason == "no_tool_calls" and has_steers:
            continue  # ← 如果有 Steer，强制再运行一步！
```

### `_consume_pending_steers()` 实现

```python
async def _consume_pending_steers(self) -> bool:
    """Drain the steer queue and inject as synthetic tool results."""
    consumed = False
    while not self._steer_queue.empty():
        content = self._steer_queue.get_nowait()
        await self._inject_steer(content)
        consumed = True
    return consumed
```

### `_inject_steer()` —— 关键：伪造成工具调用

```python
async def _inject_steer(self, content: str | list[ContentPart]) -> None:
    """Inject a single steer as a synthetic ``_steer`` tool_call + tool result pair."""
    from uuid import uuid4

    steer_id = f"steer_{uuid4().hex[:8]}"
    text = (
        content
        if isinstance(content, str)
        else Message(role="user", content=content).extract_text(" ")
    )
    await self._context.append_message(
        [
            Message(
                role="assistant",
                content=[],
                tool_calls=[ToolCall(
                    id=steer_id,
                    function=ToolCall.FunctionBody(name="_steer", arguments=None),
                )],
            ),
            Message(
                role="tool",
                content=[system(f"The user has sent a real-time instruction:\n\n{text}")],
                tool_call_id=steer_id,
            ),
        ]
    )
```

Steer 被**伪造成一对虚拟工具调用消息**插入 Context：

```Plain
用户的 Steer 指令："改用更快的策略"
        ↓ 转换成
1. Assistant Message（含 ToolCall）：
   ToolCall(name="_steer")

2. Tool Result Message：
   "The user has sent a real-time instruction: 改用更快的策略"

        ↓ 插入到 Context 历史

下次 LLM 调用时，模型看到整个历史，
包含新注入的指令，从而重新考虑并改变策略。
```

## 五、完整的时序图

```Plain
┌──────────────────┐
│ IDE 客户端        │
│ 用户操作         │
└────────┬─────────┘
         │ 发送 steer 消息（method="steer"）
         ↓
┌─────────────────────────────────────────┐
│ WireServer._handle_steer()              │
│ ├─ 检查: _is_streaming? (Agent 运行?)  │
│ │  └─ NO: 返回 INVALID_STATE 错误       │
│ ├─ 检查: isinstance(KimiSoul)?         │
│ │  └─ YES: 继续                        │
│ ├─ soul.steer(user_input)              │
│ │  └─ _steer_queue.put_nowait(content) │
│ └─ 返回 STEERED 状态                   │
└──────────┬──────────────────────────────┘
           │ 响应 {"status": "steered"}
           ↓
┌──────────────────────────────────────────┐
│ IDE 显示 "修改方向已发送"                │
└──────────────────────────────────────────┘

（同时，Agent 在后台运行）

┌──────────────────────────────────────────┐
│ Agent._agent_loop()                      │
│ 第 N 步完成后...                        │
│ has_steers = _consume_pending_steers()   │
│ ├─ 检查 _steer_queue 是否有消息          │
│ ├─ 有: _inject_steer(content)           │
│ │  └─ 合成虚拟的工具调用 + 结果          │
│ │  └─ 追加到 Context                    │
│ ├─ 返回 consumed=True                   │
│ └─ 由于有 Steers，继续第 N+1 步         │
│    LLM 看到新指令，重新策划              │
└──────────────────────────────────────────┘
```

## 六、关键设计点

### 为什么要队列化而不是直接阻塞等待？

```python
# ✅ 好设计：不阻塞
self._soul.steer(msg.params.user_input)
# → 立即返回成功，客户端继续
# → Soul 在合适的时候读取队列

# ❌ 不好的设计：阻塞等待
await self._soul.receive_steer_and_apply(msg.params.user_input)
# → 客户端要等 Agent 完成当前步骤
# → 其间的其他消息无法发送
```

### 为什么伪造成工具调用？

伪造成工具调用的好处：LLM 能看到完整的对话历史，用户指令被标记为"系统级"，不破坏现有的 Agent 循环机制。而直接改变 Agent 状态则需要特殊处理逻辑、LLM 看不到指令发送的时刻、且容易出现竞态条件。

### 为什么不立即应用？

Agent 必须在 LLM 调用之间应用 Steer，不能在 LLM 生成过程中中断。因此 `_consume_pending_steers()` 只在每步完成后调用。

## 七、实际例子

**场景：** 用户让 Agent 写代码，中途发现策略不对，发送 Steer。

时刻 1：Agent 开始分析需求，LLM："我会用 Python 写…"

时刻 2：Agent 正在执行第 2 步，用户发送 Steer "用 Rust 写吧，更快"。`_handle_steer` 将指令队列化，立即返回成功。

时刻 3：Agent 完成第 2 步。`_consume_pending_steers()` 发现队列中有消息，将用户指令注入 Context，强制继续第 3 步。

时刻 4：LLM 看到新指令，重新规划："哦，改成 Rust 啊，那么我…"，改用 Rust 实现。

## 总结

| 方面 | 说明 |
| --- | --- |
| 作用 | 在 Agent 运行时发送实时指令 |
| 前置条件 | 必须有 Agent 正在运行（`_is_streaming=True`） |
| 实现机制 | Steer 被队列化，伪造成虚拟工具调用注入 Context |
| 执行时机 | 在每个 Agent 步骤完成后检查队列 |
| 非阻塞 | 客户端立即获得响应，不需要等待 |
| LLM 可见 | LLM 通过 Context 历史看到用户指令 |

通过**伪造工具调用**的方式，实现了在不破坏现有循环逻辑的前提下，让用户能在运行时动态改变 Agent 的行为方向。

---

# `<system>` 标记与工具结果流转机制

## 一、`<system>{message}</system>` 的作用

```python
def system(message: str) -> ContentPart:
    return TextPart(text=f"<system>{message}</system>")
```

`system()` 函数用 `<system>` 标记来标识**系统级消息**，与普通文本区分。

**为什么需要这个标记？**

```Plain
# 没有标记
"ERROR: File not found"
# → LLM 可能认为这是工具的正常输出，继续调用该工具

# 有 <system> 标记
"<system>ERROR: File not found</system>"
# → LLM 清楚地知道这是系统级错误，应该改变策略
```

**实际使用场景（**`**tool_result_to_message()**`**）：**

```python
def tool_result_to_message(tool_result: ToolResult) -> Message:
    if tool_result.return_value.is_error:
        # 错误消息用 <system> 标记
        content: list[ContentPart] = [system(f"ERROR: {message}")]
    else:
        content: list[ContentPart] = []
        if tool_result.return_value.message:
            content.append(system(tool_result.return_value.message))
        if not content:
            content.append(system("Tool output is empty."))  # 空输出也标记

    return Message(
        role="tool",
        content=content,
        tool_call_id=tool_result.tool_call_id,  # ← 关键：关联到具体工具调用
    )
```

三种典型使用场景：工具出错时 `system("ERROR: Permission denied")`；工具成功但无输出时 `system("Tool output is empty.")`；Steer 注入时 `system("The user has sent a real-time instruction:\n\nchange strategy")`。

## 二、一轮 Step 之后工具结果的流转

### 完整的 Step 工作流程

```Plain
Step 开始 (async def _step())
      ↓
[1] 调用 kosong.step()
    ├─ 把 context.history 传给 LLM
    ├─ LLM 生成响应 + 工具调用
    └─ 返回 StepResult（包含 tool_calls）
      ↓
[2] 等待工具执行结果
    result = await result.tool_results()
    ├─ 工具被执行
    └─ 返回 ToolResult 列表
      ↓
[3] 工具结果转换成消息
    tool_messages = [tool_result_to_message(tr) for tr in tool_results]
    ├─ 每个 ToolResult 转成 Message(role="tool", ...)
    └─ 包含 <system> 标记的消息内容
      ↓
[4] 消息追加到 Context  ← 关键！
    await self._context.append_message(result.message)   # Assistant 消息
    await self._context.append_message(tool_messages)    # Tool 结果消息
      ↓
[5] 返回 Step 结果
    有工具调用 → return None（继续循环）
    无工具调用 → return StepOutcome（停止）
      ↓
[6] 下一次 LLM 调用
    context.history 现在包含：
    ├─ User 消息
    ├─ Assistant 消息（工具调用）
    ├─ Tool 消息（工具结果）← LLM 能看到！
    └─ ...
```

### 关键函数：`_grow_context()`

```python
async def _grow_context(self, result: StepResult, tool_results: list[ToolResult]):
    tool_messages = [tool_result_to_message(tr) for tr in tool_results]

    # 追加 Assistant 消息（包含工具调用）
    await self._context.append_message(result.message)
    if result.usage is not None:
        await self._context.update_token_count(result.usage.total)

    # 追加 Tool 消息（工具结果）← 这里是工具结果进入 Context 的入口
    await self._context.append_message(tool_messages)
```

### LLM 如何看到工具结果

```python
async def _run_step_once() -> StepResult:
    return await kosong.step(
        chat_provider,
        self._agent.system_prompt,
        self._agent.toolset,
        self._context.history,  # ← LLM 能看到整个历史！
        on_message_part=wire_send,
        on_tool_result=wire_send,
    )
```

`kosong.step()` 把完整的 `context.history`（包含所有工具结果）传给 LLM，模型因此能在下一步推理时"看到"之前所有工具的执行结果。

## 三、完整的时序图

```Plain
时刻 1: _step() 开始
    context.history = [User消息, Assistant消息(调用ReadFile), ...]

时刻 2: kosong.step() 处理
    发送 LLM 请求：history + 系统提示词
    LLM 返回：ToolCall(name="ReadFile", id="tool_123", ...)
    返回 StepResult

时刻 3: 执行工具
    ReadFile 工具运行
    返回 ToolResult(tool_call_id="tool_123", return_value=ToolOk(...))
    result = await result.tool_results()  阻塞等待

时刻 4: 工具结果转换
    tool_result_to_message(ToolResult)
    → Message(role="tool", content=[system("文件内容: ...")], tool_call_id="tool_123")

时刻 5: 追加到 Context  ← 最关键！
    await self._context.append_message(result.message)
    → context.history 现在包含 Assistant 消息 + 工具调用信息

    await self._context.append_message(tool_messages)
    → context.history 现在包含 Tool 消息 + 工具结果 ✓

时刻 6: 继续循环（有工具调用时 return None）
    再次调用 kosong.step()
    LLM 看到完整的 history：
    ├─ User:      "帮我读文件"
    ├─ Assistant: 调用 ReadFile("file.txt")
    ├─ Tool:      <system>File content: ...</system>  ← LLM 能看到！
    └─ ...
    LLM 基于文件内容生成下一步，继续执行
```

## 四、完整的流转过程图

```Plain
┌─────────────────────────────────────────┐
│ 第 1 步：LLM 生成工具调用              │
├─────────────────────────────────────────┤
│ Context:                                │
│ [User: "读文件"]                        │
│ [Assistant: ToolCall(ReadFile, ...)]    │
└────────────┬────────────────────────────┘
             │ kosong.step() 返回 StepResult
             ↓
┌─────────────────────────────────────────┐
│ 第 2 步：执行工具                       │
├─────────────────────────────────────────┤
│ ReadFile 工具运行                       │
│ 返回 ToolResult(success)                │
└────────────┬────────────────────────────┘
             │ result.tool_results()
             ↓
┌─────────────────────────────────────────┐
│ 第 3 步：转换成消息                     │
├─────────────────────────────────────────┤
│ tool_result_to_message():               │
│ → Message(                              │
│     role="tool",                        │
│     content=[system("文件内容: ...")],  │
│     tool_call_id="..."                  │
│   )                                     │
└────────────┬────────────────────────────┘
             │ append_message()
             ↓
┌─────────────────────────────────────────┐
│ 第 4 步：追加到 Context（关键！）       │
├─────────────────────────────────────────┤
│ Context.history 现在是：                │
│ [User: "读文件"]                        │
│ [Assistant: ToolCall]                   │
│ [Tool: <system>文件内容...</system>]    │
│           ↑ LLM 下次可以看到这个！      │
└────────────┬────────────────────────────┘
             │ 继续循环
             ↓
┌─────────────────────────────────────────┐
│ 第 5 步：下一次 kosong.step()           │
├─────────────────────────────────────────┤
│ LLM 调用参数：                          │
│ messages = context.history  ← 包含工具结果│
│                                         │
│ LLM 看到：                              │
│ ├─ 用户要求: "读文件"                   │
│ ├─ 我的行动: 调用 ReadFile              │
│ └─ 执行结果: "文件内容: ..."            │
│                                         │
│ LLM 基于结果生成响应                    │
└─────────────────────────────────────────┘
```

## 五、关键要点总结

| 概念 | 说明 |
| --- | --- |
| `<system>` 标记 | 标识系统级消息，帮助 LLM 区分普通文本和系统信息 |
| `tool_result_to_message()` | 把工具结果转换成 `Message`，包含 `role="tool"` |
| `_grow_context()` | 把工具结果消息**追加到 Context**，这是关键入口 |
| `context.history` | LLM 下一次调用时会读取它，包含所有工具结果 |
| `tool_call_id` | 关联消息到具体的工具调用 |
| 生命周期 | `ToolResult` → `Message` → `append_message` → `context.history` → LLM 下次调用 |

**最核心的流程：**

工具执行完毕后，结果经 `tool_result_to_message()` 转成 `Message`，再由 `_grow_context()` 追加到 `Context`；LLM 下次调用 `kosong.step()` 时读取完整的 `context.history`，从而看到工具结果，基于结果继续推理。这就是 Agent 能"记住"工具执行结果并持续思考的根本机制。

---

# `<system>` 标记是否为标准？Context 追加时机全解析

## 一、`<system>` 标记：自定义设计而非行业标准

**结论：这是 Kimi CLI / kosong 框架的自定义设计，不是 LLM 行业标准。**

行业标准（OpenAI ChatGPT API）通过 `role` 字段区分消息类型：

```python
# LLM 行业标准 - 通过 role 区分
messages = [
    {"role": "system", "content": "You are helpful assistant"},
    {"role": "user", "content": "What is 2+2?"},
    {"role": "assistant", "content": "The answer is 4"},
]
```

而 Kimi CLI 统一用 `ContentPart`，在内容中嵌入 `<system>` 标记：

```python
# Kimi CLI 的方式 - 通过标记区分
messages = [
    Message(role="user", content="help me"),
    Message(role="assistant", content=[...], tool_calls=[...]),
    Message(role="tool", content=[
        TextPart(text="<system>ERROR: File not found</system>")  # 自定义标记
    ], tool_call_id="..."),
]
```

**为什么要这样设计？** kosong 的 `Message.role` 只有 `["user", "assistant", "tool"]` 三种，没有独立的 `"system"` role。因此需要用内容中的标记来标识系统级信息。同时这样也更灵活，可以在同一条 `tool` 消息里混合系统信息和实际输出：

```python
Message(role="tool", content=[
    TextPart(text="<system>ERROR:...</system>"),  # 系统消息
    TextPart(text="File details: ..."),            # 实际输出
])
```

## 二、Context 追加的全部时机

Context 追加绝不只有 `_grow_context()` 这一处，共有 **6 个时机**：

```python
# 时机 1：用户消息追加
async def _turn(self, user_message: Message) -> TurnOutcome:
    await self._context.append_message(user_message)

# 时机 2：Steer 消息追加
async def _inject_steer(self, content: str | list[ContentPart]) -> None:
    await self._context.append_message([
        Message(role="assistant", content=[], tool_calls=[ToolCall(...)]),
        Message(role="tool", content=[system(...)], tool_call_id=steer_id),
    ])

# 时机 3：D-Mail 时间旅行（回滚后补追加）
if back_to_the_future is not None:
    await self._context.revert_to(back_to_the_future.checkpoint_id)
    await self._context.append_message(back_to_the_future.messages)

# 时机 4：追加 LLM 的 Assistant 响应（含工具调用）
async def _grow_context(self, result: StepResult, tool_results: list[ToolResult]):
    await self._context.append_message(result.message)

# 时机 5：追加工具执行结果
    tool_messages = [tool_result_to_message(tr) for tr in tool_results]
    await self._context.append_message(tool_messages)

# 时机 6：上下文压缩后追加摘要
async def compact_context(self, ...):
    await self._context.clear()
    await self._context.append_message(compaction_result.messages)
```

## 三、LLM 调用 vs Context 追加的时序

关键认识：`**kosong.step()**`** 只读取 **`**context.history**`**，不修改它**。Context 追加是在 `step()` 返回之后由 Soul 层完成的。

```Plain
步骤 1：用户提问
  user_msg = "读文件"
  await context.append_message(user_msg)       ← 追加①
  context.history = [user_msg]

步骤 2：调用 kosong.step()
  result = await kosong.step(
      chat_provider,
      system_prompt,
      toolset,
      context.history,   ← 只读快照！kosong 不修改 history
  )
  context.history 仍然是 [user_msg]            ← 还未追加

步骤 3：执行工具 + 转换结果
  tool_results = await result.tool_results()
  tool_messages = [tool_result_to_message(tr) for tr in tool_results]
  context.history 仍然是 [user_msg]            ← 工具结果还在内存中

步骤 4：追加到 Context  ← 关键！
  await context.append_message(result.message)
  → context.history 包含 Assistant 消息
  await context.append_message(tool_messages)  ← 追加②③
  → context.history 包含 Tool 消息

  context.history = [
      user_msg,
      assistant_msg (tool_call),
      tool_msg (result),   ← 现在入库了
  ]

步骤 5：下一次 kosong.step()
  result = await kosong.step(
      chat_provider,
      system_prompt,
      toolset,
      context.history,   ← 包含工具结果！LLM 能看到
  )
  LLM 看到：
    User:      "读文件"
    Assistant: ReadFile 调用
    Tool:      <system>文件内容...</system>
```

## 四、`Context.append_message()` 的实现

```python
async def append_message(self, message: Message | Sequence[Message]):
    messages = [message] if isinstance(message, Message) else message
    self._history.extend(messages)          # 内存中立即更新
    async with aiofiles.open(self._file_backend, "a", encoding="utf-8") as f:
        for message in messages:
            await f.write(message.model_dump_json(exclude_none=True) + "\n")  # 持久化
```

每次追加都同时更新内存和写入文件，保证 Context 可用于恢复或重放。

## 五、关键对比：LLM 调用 vs Context 追加

| 时刻 | 操作 | context.history 状态 | 说明 |
| --- | --- | --- | --- |
| T1 | `kosong.step(history=ctx.history)` | 只读快照 | kosong 只读，不修改 |
| T2 | 工具执行完成 | 仍无工具结果 | 结果在内存中，未入库 |
| T3 | `await context.append_message(tool_msg)` | **✓ 包含工具结果** | 写入 Context |
| T4 | `kosong.step(history=ctx.history)` | **✓ LLM 能看到** | 下次 LLM 调用能看到 |

## 六、为什么分离"LLM 调用"和"Context 追加"？

```python
# ❌ 错误设计：在 kosong.step() 内部追加
async def step(history):
    result = await generate(history)
    await context.append_message(result.message)    # 耦合！
    tool_results = await result.tool_results()
    await context.append_message(tool_results)      # 耦合！

# ✅ 正确设计：分离关注点
result = await kosong.step(history)    # kosong 只负责调用 LLM
# ... 工具执行 ...
await context.append_message(result.message)        # Soul 负责管理 Context
await context.append_message(tool_results)
```

这样分离的好处：kosong 专注 LLM 调用，Soul 专注 Context 管理；可以在追加前插入 Steer 等额外处理；工具执行失败时也不会破坏 Context。

## 七、`asyncio.shield()` 的作用

```python
# shield the context manipulation from interruption
await asyncio.shield(self._grow_context(result, results))
```

`asyncio.shield()` 防止 Context 追加过程中被用户取消操作中断：

```python
# 没有 shield 的风险
await self._grow_context(...)
# 如果此时 cancel_event 被设置，可能导致
# Context 追加一半、文件写一半，数据不一致

# 有 shield 的保证
await asyncio.shield(self._grow_context(...))
# _grow_context() 必须完全完成，才能处理取消信号
```

## 总结

| 问题 | 答案 |
| --- | --- |
| `<system>` 是行业标准吗？ | 不是。LLM 标准用 role 区分，Kimi CLI 自定义用标记 |
| Context 只在 `_grow_context()` 追加？ | 否。共有 6 个追加时机（用户消息、Steer、工具结果、D-Mail、压缩等） |
| LLM 调用时会修改 Context？ | 不会。`kosong.step()` 只读 history，追加在 step() 返回后 |
| 为什么分离调用与追加？ | 关注点分离、灵活性、容错性 |
| `asyncio.shield()` 的作用？ | 防止 Context 追加过程中被中断导致数据不一致 |

**核心认识：Context 追加是 Soul 层的职责，不是 kosong 层的！kosong 只负责调用 LLM，返回结果给 Soul，Soul 决定何时、以何种方式将结果写入 Context。**

---

# `system.md` 如何被喂给大模型？

**核心答案：**`**system.md**`** 以标准 OpenAI **`**"system"**`** 角色消息传给 LLM，而不是用 **`**<system>**`** 标签包裹。**

## 完整的调用链路

```Plain
system.md 文档
      ↓ 模板处理（展开 ${KIMI_NOW} 等变量）
Agent.system_prompt（字符串）
      ↓ 传入 kosong.step()
kosong.generate()
      ↓ 传给 ChatProvider.generate()
Kimi ChatProvider
      ↓ 转换为 OpenAI 格式
{"role": "system", "content": "..."}
      ↓ 发送给 LLM API
```

## 各步骤详解

### 第 1 步：system.md 被加载和模板化

```python
# soul/agent.py
system_prompt = _load_system_prompt(
    agent_spec.system_prompt_path,   # system.md 的路径
    agent_spec.system_prompt_args,
    runtime.builtin_args,
)
```

`system.md` 是带模板变量的文本文件，`_load_system_prompt()` 读取文件后展开 `${KIMI_NOW}` 等占位符，得到最终的系统提示字符串。

### 第 2 步：system_prompt 传入 kosong.step()

```python
# soul/kimisoul.py
return await kosong.step(
    chat_provider,
    self._agent.system_prompt,   # ← system.md 文档内容（已模板化）
    self._agent.toolset,
    self._context.history,
    ...
)
```

### 第 3 步：kosong.step() 传递给 kosong.generate()

```python
# packages/kosong/src/kosong/__init__.py
async def step(
    chat_provider: ChatProvider,
    system_prompt: str,       # ← 接收 system.md 文档内容
    toolset: Toolset,
    history: Sequence[Message],
    ...
):
    stream = await generate(
        chat_provider,
        system_prompt,         # ← 继续向下传递
        ...
    )
```

### 第 4 步：kosong.generate() 调用 ChatProvider.generate()

```python
# packages/kosong/src/kosong/_generate.py
stream = await chat_provider.generate(system_prompt, tools, history)
```

### 第 5 步：Kimi ChatProvider 转换为 OpenAI 格式

```python
# packages/kosong/src/kosong/chat_provider/kimi.py
async def generate(
    self,
    system_prompt: str,
    tools: Sequence[Tool],
    history: Sequence[Message],
) -> "KimiStreamedMessage":
    messages: list[ChatCompletionMessageParam] = []
    if system_prompt:
        messages.append({"role": "system", "content": system_prompt})  # ← 关键！
    messages.extend(_convert_message(message) for message in history)

    response = await self.client.chat.completions.create(
        model=self.model,
        messages=messages,    # ← 发送给 LLM API
        ...
    )
```

`system_prompt` 在这里被封装成标准的 `{"role": "system", ...}` 格式，**放在消息列表的最前面**，然后 history 中的对话历史跟在后面。

## 关键区别：三种"系统"概念

这是理解整个架构时最容易混淆的地方，下表做了明确区分：

| 概念 | 角色 / 结构 | 作用 |
| --- | --- | --- |
| `system.md` 文档 | OpenAI 标准 `{"role": "system", "content": "..."}` | 对 LLM 设置全局行为规则，放在 API 消息列表首位 |
| `<system>` 标签 | kosong `Message` 中 `TextPart` 的内容前缀 | Kimi CLI 内部约定，标记工具结果 / 错误等系统级文本 |
| kosong `Message.role` | `"user"` / `"assistant"` / `"tool"` | kosong 框架内部的消息分类，无 `"system"` role |

**这三个机制完全独立**：`system.md` 用的是 LLM API 标准的 system role；`<system>` 标签是 Kimi CLI 自定义的、仅在 `tool` 消息内容中使用的文本标记。

## 最终发送给 LLM API 的消息结构示例

```json
[
  {
    "role": "system",
    "content": "You are Kimi, an AI assistant...\n\nToday is 2024-01-01..."
  },
  {
    "role": "user",
    "content": "帮我读文件 foo.txt"
  },
  {
    "role": "assistant",
    "content": null,
    "tool_calls": [{"id": "tool_123", "function": {"name": "ReadFile", "arguments": "..."}}]
  },
  {
    "role": "tool",
    "tool_call_id": "tool_123",
    "content": "<system>File content: hello world</system>"
  }
]
```

可以看到：第一条是来自 `system.md` 的标准 system 消息；最后一条 tool 消息的内容里使用了 `<system>` 标签，这是 Kimi CLI 内部约定，LLM 通过阅读这段文本来理解这是系统级信息。

## 一句话总结

`system.md` 文档经模板化后，以标准 OpenAI `{"role": "system"}` 消息的形式位于 API 请求的消息列表首位传给 LLM；`<system>` 标签则是 Kimi CLI 在 `tool` 消息内容里自定义的文本标记，两者完全独立、互不干扰。

---

# 深入讲解 `_handle_replay` 方法

`_handle_replay` 的核心功能是**将之前 agent 运行过程中记录的所有 Wire 消息重新回放给客户端**，让重新连接的客户端能恢复历史状态。

## 完整代码结构

整个方法分为 5 个步骤：状态检查 → 获取 wire_file → 异步迭代回放 → 返回统计 → 清理。

## 第 1 步：状态检查

```python
async def _handle_replay(
    self, msg: JSONRPCReplayMessage
) -> JSONRPCSuccessResponse | JSONRPCErrorResponse:
    if self._is_streaming:
        return JSONRPCErrorResponse(
            id=msg.id,
            error=JSONRPCErrorObject(
                code=ErrorCodes.INVALID_STATE,
                message="An agent turn is already in progress",
            ),
        )
```

防止在 agent 正在执行时进行回放。`_is_streaming` 为真时意味着有新消息正在写入 `wire.jsonl`，此时回放会产生竞争；同时两者并发也会在客户端造成混乱。

## 第 2 步：获取 wire_file 引用

```python
wire_file = self._soul.wire_file if isinstance(self._soul, KimiSoul) else None

self._cancel_event = asyncio.Event()
events = 0
requests = 0

if wire_file is None or not wire_file.path.exists():
    return JSONRPCSuccessResponse(
        id=msg.id,
        result={"status": Statuses.FINISHED, "events": 0, "requests": 0},
    )
```

`wire_file` 来自 `self._runtime.session.wire_file`，指向 `wire.jsonl` 文件。文件格式为 JSON Lines，第一行是 metadata（协议版本），后续每行一条 `WireMessageRecord`：

```python
class WireMessageRecord(BaseModel):
    timestamp: float
    message: WireMessageEnvelope  # 包含序列化的 WireMessage
```

文件不存在或 soul 不是 `KimiSoul` 时，直接返回成功（0 条消息）。

## 第 3 步：异步迭代读取与发送

```python
async for record in wire_file.iter_records():
    # 每次迭代先检查取消信号
    if self._cancel_event.is_set():
        return JSONRPCSuccessResponse(
            id=msg.id,
            result={"status": Statuses.CANCELLED, "events": events, "requests": requests},
        )

    # 反序列化记录
    try:
        wire_msg = record.to_wire_message()
    except Exception:
        logger.exception(
            "Failed to deserialize wire record for replay: {file}",
            file=wire_file.path,
        )
        continue  # 某条记录损坏不影响其余记录

    # 按类型分发
    if is_request(wire_msg):
        await self._send_msg(JSONRPCRequestMessage(id=wire_msg.id, params=wire_msg))
        requests += 1
    elif is_event(wire_msg):
        await self._send_msg(JSONRPCEventMessage(params=wire_msg))
        events += 1
    else:
        logger.warning("Skipping non-wire message during replay: {msg}", msg=wire_msg)

    await asyncio.sleep(0)  # yield control for cancel handling
```

### Request vs Event 的区别

| 消息类型 | 例子 | 发送方式 | 是否需要客户端响应 |
| --- | --- | --- | --- |
| Request | `ToolCallRequest`, `ApprovalRequest`, `QuestionRequest` | `JSONRPCRequestMessage`（含 `id`） | 是 |
| Event | `TurnBegin`, `TextPart`, `ToolResult` 等 | `JSONRPCEventMessage`（无 `id`） | 否 |

### `asyncio.sleep(0)` 的重要性

每条消息发送后主动让出事件循环，使其他协程（如接收 cancel 请求的协程）有机会运行。若没有这一行，长回放会持续占用事件循环，导致 cancel 信号无法被及时处理。

## 第 4 步：完成返回

```python
if self._cancel_event.is_set():
    return JSONRPCSuccessResponse(
        id=msg.id,
        result={"status": Statuses.CANCELLED, "events": events, "requests": requests},
    )

return JSONRPCSuccessResponse(
    id=msg.id,
    result={"status": Statuses.FINISHED, "events": events, "requests": requests},
)
```

循环结束后再次检查取消信号（防止最后一次 sleep 前被取消），然后返回统计信息。

## 第 5 步：异常处理与清理

```python
except Exception:
    logger.exception("Replay failed:")
    return JSONRPCErrorResponse(
        id=msg.id,
        error=JSONRPCErrorObject(
            code=ErrorCodes.INTERNAL_ERROR,
            message="Replay failed",
        ),
    )
finally:
    self._cancel_event = None
```

`finally` 块确保无论正常结束还是异常，`_cancel_event` 都会被清理，不影响后续操作。

## 完整工作流程图

```Plain
客户端请求 replay
      ↓
检查 _is_streaming
      ├─ 是 → 返回 INVALID_STATE 错误
      └─ 否 ↓
创建 asyncio.Event()（cancel 信号）
初始化计数器 events=0, requests=0
      ↓
打开 wire.jsonl 文件
      ↓
逐行异步迭代
      ├─ 检查 cancel 事件 → 是 → 返回 CANCELLED
      ├─ 反序列化 record → 失败 → 跳过，继续
      ├─ is_request? → 发送 JSONRPCRequestMessage，requests++
      ├─ is_event?   → 发送 JSONRPCEventMessage，events++
      ├─ 否则        → 跳过，记日志
      └─ asyncio.sleep(0)（让出控制权）
      ↓
再次检查 cancel → 返回 CANCELLED / FINISHED
      ↓
finally: self._cancel_event = None
```

## 关键设计特点

| 特点 | 原因 |
| --- | --- |
| 分离 Request / Event | Request 需要客户端响应，Event 是单向通知，回放时都要原样发送 |
| 返回统计信息 | 让客户端了解回放的规模 |
| cancel 事件支持 | 允许用户中断冗长的回放 |
| `asyncio.sleep(0)` | 防止长回放阻塞事件循环，确保 cancel 能被及时处理 |
| 单条异常宽松处理 | 某条记录损坏不影响其他记录的回放 |
| 状态检查 | 防止与正在进行的 agent turn 并发冲突 |

## 使用场景

Replay 主要用于客户端重连后恢复历史状态，例如 Web UI 刷新、IDE 重启后重新连接到 agent 服务、用户想查看之前的完整交互过程，或调试 agent 运行行为。客户端发出 `replay` 请求后，WireServer 按序回放所有历史消息，包括工具调用、审批请求、消息片段和工具结果，让客户端界面恢复到与 agent 当前状态一致的视图。

---

# `self._cancel_event = asyncio.Event()` 的设计

## asyncio.Event 是什么？

`asyncio.Event` 是一个**异步信号对象**，只有两个核心操作：`.set()` 将信号置为"已触发"，`.is_set()` 检查是否已触发。

## 为什么每次都要新建？

### 反面教材：重用同一个 Event

```python
# ❌ 错误的做法
class WireServer:
    def __init__(self):
        self._cancel_event = asyncio.Event()  # 全局共用一个
```

会发生什么？

```
第一次 run：
    _cancel_event.set()   ← 被取消，设置为"已触发"
    ... 运行完成，但没有重置 ...
            ↓
第二次 run：
    if self._cancel_event.is_set():   ← ⚠️ 立即成立！（之前的状态还在）
        return {"status": "CANCELLED"}
    第二次 run 会立即被取消！❌
```

### 正确的做法：每次新建

```python
# ✅ 正确的做法
self._cancel_event = asyncio.Event()  # 每次都是新的、未触发的状态
```

每次 run 或 replay 开始时都新建一个干净的 Event，运行结束后设为 `None` 清理，下次再新建，状态彼此隔离。

## 两个使用场景

### 场景 1：`_handle_prompt`（agent 运行）

```python
self._cancel_event = asyncio.Event()
try:
    await run_soul(
        self._soul,
        msg.params.user_input,
        self._stream_wire_messages,
        self._cancel_event,   # ← 传给 run_soul，让它监听 cancel 信号
        self._soul.wire_file if isinstance(self._soul, KimiSoul) else None,
    )
```

`_cancel_event` 作为参数传给 `run_soul()`，由 `run_soul` 在内部定期检查。

### 场景 2：`_handle_replay`（历史回放）

```python
self._cancel_event = asyncio.Event()
...
async for record in wire_file.iter_records():
    if self._cancel_event.is_set():   # ← 自己每条检查 cancel 信号
        return JSONRPCSuccessResponse({"status": Statuses.CANCELLED, ...})
```

回放循环自己检查 `_cancel_event`，每处理一条记录后检查一次。

## 关键设计：`_is_streaming` 属性

```python
@property
def _is_streaming(self) -> bool:
    return self._cancel_event is not None
```

用 `_cancel_event` 是否为 `None` 来表达"是否有 turn 正在运行"，不需要额外的布尔标志：

| 状态 | `_cancel_event` | `_is_streaming` | 含义 |
| --- | --- | --- | --- |
| 空闲 | `None` | `False` | 没有运行中的 turn |
| 运行中 | `asyncio.Event()`（未触发） | `True` | 正在执行 |
| 取消中 | `asyncio.Event()`（已 set） | `True` | 仍在清理 |

## 与 cancel 消息的交互

```python
async def _handle_cancel(self, msg: JSONRPCCancelMessage):
    if not self._is_streaming:
        return JSONRPCErrorResponse(code=ErrorCodes.INVALID_STATE, ...)

    assert self._cancel_event is not None
    self._cancel_event.set()   # ← 设置信号，由运行中的协程负责检测并停止
    return JSONRPCSuccessResponse(id=msg.id, result={})
```

时序图：

```
客户端                          WireServer
    │                                │
    ├─ send("run", prompt)           │
    │                                ├─ _cancel_event = Event()
    │                                ├─ await run_soul(...)
    │                                │    (运行中...)
    │                                │
    ├─ send("cancel")                │
    │─────────────────────────────→  ├─ _handle_cancel()
    │                                │    _cancel_event.set()
    │                                │
    │                                ├─ run_soul 检测到 cancel，停止
    │ ←─────────────────────────────┤ 返回 {"status": "cancelled"}
    │                                ├─ _cancel_event = None
```

## 完整的状态机

```
┌──────────────┐
│     IDLE     │
│ _cancel_event│
│   = None     │
└──────┬───────┘
       │ send("run") 或 send("replay")
       ▼
┌──────────────────────┐
│      RUNNING         │
│ _cancel_event        │
│  = Event()（未触发） │
└──────┬─────────┬─────┘
       │         │
  正常完成       │ send("cancel")
       │         ▼
       │  ┌──────────────────┐
       │  │   CANCELLING     │
       │  │ _cancel_event    │
       │  │  = Event()（已set）│
       │  └────────┬─────────┘
       │           │
       └─────┬─────┘
             ▼
     ┌──────────────┐
     │   CLEANUP    │
     │ _cancel_event│
     │   = None     │
     └──────┬───────┘
            │
            ▼
     ┌──────────────┐
     │     IDLE     │
     └──────────────┘
```

## 总结

| 问题 | 答案 |
| --- | --- |
| 为什么是新建？ | 每次都需要一个干净的未触发状态；重用会导致状态污染 |
| 初始化为什么是 `None`？ | 用来表示"无运行中的 turn"，`_is_streaming` 利用这一点 |
| 为什么最后要设为 `None`？ | 清理状态，为下一次运行做准备，同时标记运行已结束 |
| 什么时候被 `set()`？ | 收到 cancel 请求或系统中断时 |
| 谁监听它？ | `run_soul()` 和 `_handle_replay()` 都会定期检查 `.is_set()` |
