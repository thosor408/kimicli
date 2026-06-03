# Web 身份认证四种方式详解：Session ID / API Key / JWT / OAuth2

# Web 身份认证四种方式详解

身份认证（Authentication）是 Web 系统的核心安全机制，用于确认「你是谁」。目前主流的认证方式有四种：Session ID、API Key、JWT Token 和 OAuth2，它们分别适用于不同的场景和架构。

---

## 一、Session ID（会话 ID）

### 原理

Session ID 是传统 Web 应用最经典的认证方式。用户登录成功后，服务端在内存或数据库中创建一条 Session 记录，并将对应的 Session ID 通过 Cookie 下发给浏览器。此后每次请求，浏览器自动携带该 Cookie，服务端通过查找 Session 存储来验证身份。

### 流程

1. 用户提交用户名 + 密码
2. 服务端验证通过，生成 Session ID，存入服务端 Session 存储（内存/Redis/数据库）
3. 服务端将 Session ID 写入 Set-Cookie 响应头
4. 浏览器后续请求自动携带 Cookie（含 Session ID）
5. 服务端根据 Session ID 查找对应用户信息，完成认证

### 特点

- **有状态**：服务端需要维护 Session 存储，每次请求都要查库
- **天然支持注销**：直接删除服务端 Session 即可让 Token 立即失效
- **水平扩展困难**：多台服务器需要共享 Session 存储（如 Redis），否则会出现「登录了 A 机器，请求打到 B 机器就失效」的问题
- **CSRF 风险**：Cookie 会被浏览器自动携带，需要额外防范跨站请求伪造

### 适用场景

传统服务端渲染的 Web 应用（如早期的 Java MVC、PHP 网站），用户量不大、服务器数量有限的场景。

---

## 二、API Key（接口密钥）

### 原理

API Key 是一串由服务端颁发的静态密钥字符串，调用方在每次请求时将其附在请求头（如 `Authorization: ApiKey xxx`）或 URL 参数中。服务端收到请求后，查找该 Key 对应的账号并验证权限。

### 流程

1. 开发者在平台申请 API Key，平台生成并存储该 Key 与账号的映射关系
2. 调用方在请求头或参数中携带 API Key
3. 服务端查找 Key 对应的账号，验证是否有效及是否有权限
4. 验证通过则处理请求

### 特点

- **简单直接**：实现成本极低，适合机器对机器（M2M）调用
- **长期有效**：通常不会自动过期，泄露风险较高，需要妥善保管
- **无用户上下文**：代表的是「应用/账号」而非「某个具体用户」
- **粒度粗**：通常只能做到账号级别的权限控制，细粒度权限需要额外设计
- **易于撤销**：直接在平台删除或禁用该 Key 即可

### 适用场景

开放平台、第三方 API 集成、服务间调用（如调用 OpenAI API、地图 API、短信服务等）。

---

## 三、JWT Token（JSON Web Token）

### 原理

JWT 是一种自包含的 Token 格式，由三部分组成：Header（头部）、Payload（载荷）、Signature（签名），用 `.` 连接，Base64 编码后形如 `xxxxx.yyyyy.zzzzz`。

- **Header**：声明 Token 类型和签名算法（如 HS256、RS256）
- **Payload**：存放用户信息（userId、角色、过期时间等），明文可读
- **Signature**：用密钥对 Header + Payload 做签名，防止篡改

服务端验证时只需用密钥验签，无需查库，是典型的**无状态**认证。

### 流程

1. 用户登录，服务端验证通过后生成 JWT，签名后返回给客户端
2. 客户端将 JWT 存储在 localStorage 或内存中
3. 后续请求在 `Authorization: Bearer <token>` 头中携带 JWT
4. 服务端用密钥验证签名，解析 Payload 获取用户信息，无需查库

### 特点

- **无状态**：服务端不存储任何 Session，天然支持水平扩展和微服务架构
- **自包含**：用户信息直接编码在 Token 中，减少数据库查询
- **注销困难**：Token 在过期前始终有效，无法主动让单个 Token 失效（需要黑名单机制）
- **Payload 可见**：Base64 只是编码不是加密，敏感信息不应放入 Payload
- **过期机制**：通过 `exp` 字段控制有效期，通常配合 Refresh Token 使用

### 适用场景

现代 REST API、微服务架构、前后端分离应用、移动端 App。

---

## 四、OAuth2（开放授权协议）

### 原理

OAuth2 不是一种认证协议，而是一种**授权框架**，解决的是「如何让第三方应用在不获取用户密码的情况下，代表用户访问资源」的问题。它引入了四个角色：资源所有者（用户）、客户端（第三方应用）、授权服务器、资源服务器。

最常见的是**授权码模式（Authorization Code Flow）**。

### 流程（授权码模式）

1. 用户点击「使用 XX 账号登录」，客户端将用户重定向到授权服务器
2. 用户在授权服务器登录并同意授权
3. 授权服务器将用户重定向回客户端，附带一次性授权码（code）
4. 客户端用 code + client_secret 向授权服务器换取 Access Token（和可选的 Refresh Token）
5. 客户端用 Access Token 访问资源服务器上的用户数据

### 四种授权模式

- **授权码模式**：最安全，适合有后端的 Web 应用（如「用微信登录」）
- **PKCE 模式**：授权码模式的增强版，适合无后端的 SPA 和移动 App
- **客户端凭证模式**：无用户参与，适合服务间调用（类似 API Key）
- **设备码模式**：适合无浏览器的设备（如智能电视、CLI 工具）

### 特点

- **不传递密码**：用户密码只在授权服务器验证，第三方应用永远拿不到
- **细粒度授权**：通过 scope 控制第三方应用能访问哪些资源
- **Token 有时效**：Access Token 短期有效，Refresh Token 可换新 Token
- **实现复杂**：涉及多方交互，实现和调试成本较高

### 适用场景

第三方登录（「用 Google/微信/美团账号登录」）、开放平台授权（允许第三方应用读取用户数据）、SSO 单点登录体系。

---

## 五、四种方式横向对比

| 维度 | Session ID | API Key | JWT Token | OAuth2 |
| --- | --- | --- | --- | --- |
| 状态性 | 有状态 | 有状态 | 无状态 | 无状态 |
| 主要使用者 | 浏览器用户 | 开发者/机器 | 前后端分离/移动端 | 第三方应用 |
| 服务端存储 | 需要 | 需要 | 不需要 | 需要（授权码/Token） |
| 主动注销 | 容易 | 容易 | 困难 | 可撤销 |
| 水平扩展 | 需共享存储 | 容易 | 容易 | 容易 |
| 安全风险 | CSRF | Key 泄露 | Token 泄露/Payload 可见 | 授权码劫持 |
| 实现复杂度 | 低 | 极低 | 中 | 高 |
| 典型场景 | 传统 Web | 开放 API | REST/微服务 | 第三方登录/SSO |

---

## 六、如何选择

做传统服务端渲染网站，用户通过浏览器访问，选 **Session ID**。做开放平台或内部服务调用，调用方是程序而非用户，选 **API Key**。做前后端分离、移动 App 或微服务架构，选 **JWT Token**。需要接入第三方登录，或让第三方应用代表用户访问数据，选 **OAuth2**。

实际项目中，这四种方式往往组合使用。例如：OAuth2 授权完成后颁发 JWT 作为 Access Token，内部微服务间用 API Key 互相调用，Web 管理后台用 Session ID 维护登录状态。

---

## 七、WebSocket——从 HTTP 升级而来的全双工通信

### HTTP 的局限性

HTTP 是一种「请求-响应」模型：客户端发请求，服务端返回响应，然后连接就结束了。这意味着服务端永远无法主动向客户端推送消息。如果你想实现聊天室、实时股票行情、在线协作编辑等功能，用 HTTP 只能靠客户端不停地轮询（每隔几秒问一次「有新消息吗？」），既浪费带宽，延迟也高。

### WebSocket 是什么

WebSocket 是一种在单个 TCP 连接上进行**全双工通信**的协议。「全双工」意味着客户端和服务端可以同时互相发消息，就像打电话一样，而不是像 HTTP 那样你说完我再说。连接建立后会一直保持，直到任意一方主动关闭。

### 握手：从 HTTP 升级到 WebSocket

WebSocket 和 HTTP 共用 80（ws://）和 443（wss://）端口，连接的建立借助了 HTTP 的「协议升级」机制。整个握手过程如下：

1. 浏览器发起一个普通的 HTTP GET 请求，但在请求头里带上两个关键字段：`Upgrade: websocket` 和 `Connection: Upgrade`，告诉服务器「我想升级协议」
2. 服务器如果支持 WebSocket，返回 HTTP 101 状态码（Switching Protocols），表示「同意升级」
3. 握手完成，底层 TCP 连接从此不再走 HTTP 协议，而是走 WebSocket 帧格式，双方可以随时互发消息

握手请求示例：

```http
GET /chat HTTP/1.1
Host: example.com
Upgrade: websocket
Connection: Upgrade
Sec-WebSocket-Key: dGhlIHNhbXBsZSBub25jZQ==
Sec-WebSocket-Version: 13
```

服务器响应示例：

```http
HTTP/1.1 101 Switching Protocols
Upgrade: websocket
Connection: Upgrade
Sec-WebSocket-Accept: s3pPLMBiTxaQ9kYGzzhZRbK+xOo=
```

### WebSocket 与 HTTP 的核心区别

| 维度 | HTTP | WebSocket |
| --- | --- | --- |
| 通信模式 | 请求-响应（半双工） | 全双工，双向实时 |
| 连接生命周期 | 每次请求后断开 | 建立后持续保持 |
| 服务端推送 | 不支持（需轮询） | 原生支持 |
| 协议头开销 | 每次请求都带完整 Header | 握手后帧头极小（2~10 字节） |
| 使用端口 | 80 / 443 | 80（ws://）/ 443（wss://） |

### 浏览器中使用 WebSocket

浏览器原生支持 WebSocket API，使用非常简单：

```javascript
// 建立连接
const ws = new WebSocket('wss://example.com/chat');

// 连接成功
ws.onopen = () => {
  ws.send('Hello Server!');
};

// 收到消息
ws.onmessage = (event) => {
  console.log('收到消息：', event.data);
};

// 连接关闭
ws.onclose = () => {
  console.log('连接已关闭');
};

// 主动关闭
ws.close();
```

### 适用场景

- **即时通讯**：聊天室、客服系统，消息需要毫秒级推送
- **实时数据展示**：股票行情、体育比分、监控大屏，数据频繁变化
- **在线协作**：多人同时编辑文档（如腾讯文档、Figma），需要实时同步操作
- **网页游戏**：多人实时对战，需要低延迟双向通信
- **AI 流式输出**：大模型逐字输出回复（如 ChatGPT 的打字机效果），服务端持续推送 token

### 注意事项

- **心跳机制**：长连接可能因网络中断而静默断开，需要定期发送 ping/pong 帧检测连接存活
- **断线重连**：客户端需要实现自动重连逻辑，避免连接断开后功能失效
- **服务端资源**：每个 WebSocket 连接都会占用服务端的文件描述符和内存，高并发场景需要评估服务端承载能力
- **安全**：生产环境应使用 wss://（WebSocket over TLS），防止中间人攻击；同时需要在握手阶段验证身份（如在 URL 参数或握手请求头中携带 Token）
