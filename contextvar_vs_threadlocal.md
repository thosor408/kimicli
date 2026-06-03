# ContextVar vs ThreadLocal 深度对比

## 一、核心概念对比

### Java ThreadLocal
```java
// Java 代码
public class ThreadLocalExample {
    // 定义线程局部变量
    private static ThreadLocal<Wire> currentWire = new ThreadLocal<>();

    public void runSoul() {
        Wire wire = new Wire();

        // 设置值 (对当前线程可见)
        currentWire.set(wire);

        try {
            // 线程内任意位置都能获取
            processRequest();
        } finally {
            // 清理,防止内存泄漏
            currentWire.remove();
        }
    }

    public void processRequest() {
        // 获取当前线程的值
        Wire wire = currentWire.get();
        wire.send("Hello");
    }
}
```

### Python ContextVar
```python
# Python 代码
from contextvars import ContextVar

# 定义上下文变量
_current_wire: ContextVar[Wire | None] = ContextVar("current_wire", default=None)

async def run_soul():
    wire = Wire()

    # 设置值 (对当前协程可见)
    token = _current_wire.set(wire)

    try:
        # 协程内任意位置都能获取
        await process_request()
    finally:
        # 恢复原值
        _current_wire.reset(token)

async def process_request():
    # 获取当前协程的值
    wire = _current_wire.get()
    wire.send("Hello")
```

---

## 二、相似之处

### 1. 隔离性

**Java ThreadLocal:**
```java
// 线程1
Thread thread1 = new Thread(() -> {
    currentWire.set(new Wire("Wire-1"));
    System.out.println(currentWire.get());  // Wire-1
});

// 线程2
Thread thread2 = new Thread(() -> {
    currentWire.set(new Wire("Wire-2"));
    System.out.println(currentWire.get());  // Wire-2
});

// 两个线程互不干扰!
```

**Python ContextVar:**
```python
# 协程1
async def task1():
    _current_wire.set(Wire("Wire-1"))
    print(_current_wire.get())  # Wire-1

# 协程2
async def task2():
    _current_wire.set(Wire("Wire-2"))
    print(_current_wire.get())  # Wire-2

# 两个协程互不干扰!
await asyncio.gather(task1(), task2())
```

### 2. 隐式传递

**Java ThreadLocal:**
```java
public void run() {
    currentWire.set(wire);

    // 调用链不需要传递 wire 参数
    methodA();  // 内部能获取 wire
}

private void methodA() {
    methodB();  // 继续传递
}

private void methodB() {
    Wire wire = currentWire.get();  // 自动获取!
}
```

**Python ContextVar:**
```python
async def run():
    _current_wire.set(wire)

    # 调用链不需要传递 wire 参数
    await method_a()  # 内部能获取 wire

async def method_a():
    await method_b()  # 继续传递

async def method_b():
    wire = _current_wire.get()  # 自动获取!
```

### 3. 典型应用场景

| 场景 | Java ThreadLocal | Python ContextVar |
|------|------------------|-------------------|
| **Web 请求上下文** | 存储 HttpServletRequest | 存储 Request 对象 |
| **数据库连接** | 存储 Connection (事务隔离) | 存储 DB Session |
| **用户身份** | 存储 SecurityContext | 存储 User 对象 |
| **日志上下文** | MDC (Mapped Diagnostic Context) | 日志追踪 ID |
| **分布式追踪** | TraceId/SpanId | OpenTelemetry Context |

---

## 三、关键区别

### 1. 线程 vs 协程

**Java ThreadLocal:**
- 绑定到**操作系统线程**
- 线程切换由操作系统调度
- 重量级资源

**Python ContextVar:**
- 绑定到**异步任务 (协程)**
- 协程切换由事件循环调度
- 轻量级资源

### 2. 继承机制

**Java ThreadLocal:**
```java
// 默认不继承
ThreadLocal<String> value = new ThreadLocal<>();
value.set("parent");

new Thread(() -> {
    System.out.println(value.get());  // null (子线程看不到!)
}).start();

// 需要使用 InheritableThreadLocal
InheritableThreadLocal<String> inheritable = new InheritableThreadLocal<>();
inheritable.set("parent");

new Thread(() -> {
    System.out.println(inheritable.get());  // "parent" (继承了!)
}).start();
```

**Python ContextVar:**
```python
# 默认自动继承
_value = ContextVar("value")
_value.set("parent")

async def child_task():
    print(_value.get())  # "parent" (自动继承!)

asyncio.create_task(child_task())  # 创建子任务时继承上下文
```

### 3. 清理机制

**Java ThreadLocal:**
```java
try {
    threadLocal.set(value);
    doWork();
} finally {
    // ⚠️ 必须手动清理,否则可能内存泄漏!
    threadLocal.remove();
}
```

**Python ContextVar:**
```python
token = context_var.set(value)
try:
    await do_work()
finally:
    # 使用 token 恢复,更安全
    context_var.reset(token)
```

### 4. 性能特性

**Java ThreadLocal:**
- 每个线程有独立的 ThreadLocalMap
- 查找性能: O(1) (哈希表)
- 内存开销: 随线程数增长

**Python ContextVar:**
- 每个 Context 有独立的映射
- 查找性能: O(1) (优化过的映射)
- 内存开销: 随协程数增长 (但协程更轻量)

---

## 四、实际应用对比

### Java Spring Web 应用

```java
// Spring Security 使用 ThreadLocal 存储用户信息
public class SecurityContextHolder {
    private static final ThreadLocal<SecurityContext> contextHolder =
        new ThreadLocal<>();

    public static SecurityContext getContext() {
        return contextHolder.get();
    }

    public static void setContext(SecurityContext context) {
        contextHolder.set(context);
    }
}

// Controller 中使用
@GetMapping("/profile")
public Profile getProfile() {
    // 自动获取当前请求的用户
    SecurityContext context = SecurityContextHolder.getContext();
    User user = context.getAuthentication().getPrincipal();
    return profileService.load(user.getId());
}
```

### Python FastAPI 应用

```python
# 使用 ContextVar 存储请求上下文
from contextvars import ContextVar
from fastapi import FastAPI, Request

_current_request: ContextVar[Request | None] = ContextVar("request", default=None)

app = FastAPI()

@app.middleware("http")
async def add_request_context(request: Request, call_next):
    # 注入请求到上下文
    token = _current_request.set(request)
    try:
        response = await call_next(request)
        return response
    finally:
        _current_request.reset(token)

# 在任意位置获取当前请求
def get_current_request() -> Request:
    return _current_request.get()

@app.get("/profile")
async def get_profile():
    # 自动获取当前请求
    request = get_current_request()
    user_id = request.headers.get("X-User-ID")
    return await profile_service.load(user_id)
```

---

## 五、kimi-cli 中的应用对比

### 如果用 Java ThreadLocal 实现 kimi-cli

```java
public class WireContext {
    private static final ThreadLocal<Wire> currentWire = new ThreadLocal<>();

    public static void runSoul(Soul soul, String input) {
        Wire wire = new Wire();
        currentWire.set(wire);

        try {
            // 启动 UI 线程
            Thread uiThread = new Thread(() -> runUI(wire));
            uiThread.start();

            // 在当前线程运行 Soul
            soul.run(input);

            uiThread.join();
        } finally {
            currentWire.remove();
        }
    }

    public static void wireSend(WireMessage msg) {
        Wire wire = currentWire.get();
        if (wire == null) {
            throw new IllegalStateException("Wire not set");
        }
        wire.getSoulSide().send(msg);
    }
}
```

### 实际 Python ContextVar 实现 (更优雅)

```python
_current_wire = ContextVar("current_wire", default=None)

async def run_soul(soul, input):
    wire = Wire()
    token = _current_wire.set(wire)

    try:
        # 并发启动多个协程 (更轻量!)
        ui_task = asyncio.create_task(run_ui(wire))
        soul_task = asyncio.create_task(soul.run(input))

        await asyncio.gather(ui_task, soul_task)
    finally:
        _current_wire.reset(token)

def wire_send(msg):
    wire = _current_wire.get()
    if wire is None:
        raise RuntimeError("Wire not set")
    wire.soul_side.send(msg)
```

---

## 六、常见陷阱对比

### Java ThreadLocal 陷阱

**1. 线程池导致的问题:**
```java
ExecutorService executor = Executors.newFixedThreadPool(10);

executor.submit(() -> {
    threadLocal.set("value");
    doWork();
    // ⚠️ 忘记 remove(),线程回到池中时值还在!
});

executor.submit(() -> {
    // ⚠️ 可能获取到上一个任务的值!
    String value = threadLocal.get();
});
```

**解决方案:**
```java
executor.submit(() -> {
    try {
        threadLocal.set("value");
        doWork();
    } finally {
        threadLocal.remove();  // 必须清理!
    }
});
```

### Python ContextVar 陷阱

**1. run_in_executor 导致的问题:**
```python
_value = ContextVar("value")
_value.set("async-value")

# 在线程池中运行同步代码
loop = asyncio.get_event_loop()
result = await loop.run_in_executor(None, sync_function)

def sync_function():
    # ⚠️ 可能获取不到值! (跨线程了)
    value = _value.get()
```

**解决方案:**
```python
# 显式传递上下文
ctx = contextvars.copy_context()
result = await loop.run_in_executor(None, ctx.run, sync_function)
```

---

## 七、进阶特性对比

### Java ThreadLocal 的扩展

**InheritableThreadLocal (子线程继承):**
```java
InheritableThreadLocal<String> itl = new InheritableThreadLocal<>();
itl.set("parent-value");

new Thread(() -> {
    System.out.println(itl.get());  // "parent-value"
}).start();
```

**TransmittableThreadLocal (阿里开源):**
```java
// 解决线程池场景的值传递问题
TransmittableThreadLocal<String> ttl = new TransmittableThreadLocal<>();
ttl.set("value");

executor.submit(TtlRunnable.get(() -> {
    System.out.println(ttl.get());  // 能正确获取!
}));
```

### Python ContextVar 的扩展

**手动控制上下文:**
```python
# 复制当前上下文
ctx = contextvars.copy_context()

# 在特定上下文中运行
ctx.run(some_function, arg1, arg2)

# 创建新的空上下文
new_ctx = contextvars.Context()
new_ctx.run(isolated_function)
```

---

## 八、总结表格

| 特性 | Java ThreadLocal | Python ContextVar |
|------|------------------|-------------------|
| **绑定单位** | 操作系统线程 | 异步任务/协程 |
| **资源开销** | 重 (线程栈 ~MB) | 轻 (协程 ~KB) |
| **并发数量** | 受限 (线程数有限) | 高 (可轻松上万协程) |
| **继承方式** | 需 InheritableThreadLocal | 默认自动继承 |
| **清理方式** | `remove()` | `reset(token)` |
| **线程池问题** | 常见 (需特别注意) | 较少 (协程生命周期短) |
| **典型场景** | Spring Web、JDBC 连接 | FastAPI、异步框架 |
| **API 设计** | `set()` / `get()` / `remove()` | `set()` / `get()` / `reset()` |

---

## 九、类比理解

**ThreadLocal:**
- 就像每个**员工 (线程)** 有自己的**工位抽屉**
- 抽屉里放的东西只有自己能看到
- 但是工位数量有限 (线程池大小)

**ContextVar:**
- 就像每个**任务 (协程)** 有自己的**虚拟背包**
- 背包里的东西只有这个任务能看到
- 可以有成千上万个背包 (协程很轻量)

---

## 十、实践建议

### Java 项目中使用 ThreadLocal

✅ **适合:**
- Spring Web 应用 (Servlet 线程模型)
- JDBC 事务管理
- 日志 MDC (Logback/Log4j)

❌ **不适合:**
- 高并发场景 (线程数受限)
- 异步编程 (CompletableFuture 等)
- 响应式编程 (WebFlux)

### Python 项目中使用 ContextVar

✅ **适合:**
- FastAPI / Starlette 应用
- aiohttp 服务器
- 异步 Agent 框架 (如 kimi-cli)

❌ **不适合:**
- 纯同步代码 (用全局变量或参数传递)
- 多进程场景 (进程间不共享)

---

## 十一、未来趋势

**Java:**
- Project Loom 引入虚拟线程 (Virtual Threads)
- 虚拟线程也支持 ThreadLocal
- 类似于 Python 协程的轻量级

**Python:**
- ContextVar 已经是成熟特性 (Python 3.7+)
- 异步编程成为主流
- 更多库开始使用 ContextVar

---

## 核心要点

你的直觉完全正确! **ContextVar 就是异步版的 ThreadLocal**:

1. **相同的核心理念**: 提供隔离的、隐式传递的上下文存储
2. **不同的适用场景**: ThreadLocal 适合多线程,ContextVar 适合多协程
3. **类似的 API 设计**: set/get 模式
4. **相似的应用场景**: Web 框架、数据库连接、用户身份

在 kimi-cli 中,`ContextVar` 完美解决了 Wire 的隐式传递问题,就像 Spring 中用 ThreadLocal 传递 SecurityContext 一样优雅!

