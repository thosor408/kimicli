# await 的本质: 不是"等待",而是"让出控制权"

## 对比表格

| 代码 | 同步版本 | 异步版本 |
|------|---------|---------|
| **执行** | `result = sync_func()` | `result = await async_func()` |
| **当前任务** | 阻塞在这里 | 让出控制权 |
| **其他任务** | 无法运行 | 可以运行 |
| **事件循环** | 不存在 | 继续调度 |

## 关键区别

### 同步代码 (阻塞)

```python
def sync_create_session(work_dir):
    time.sleep(1)  # ⚠️ 整个程序停在这里!
    return session

# 调用
session = sync_create_session(work_dir)  # 阻塞 1 秒
logger.info("Done")
```

**问题**: `time.sleep(1)` 期间,整个 Python 解释器什么都不能做!

### 异步代码 (非阻塞)

```python
async def async_create_session(work_dir):
    await asyncio.sleep(1)  # ✅ 让出控制权
    return session

# 调用
session = await async_create_session(work_dir)  # 不阻塞!
logger.info("Done")
```

**好处**: `await asyncio.sleep(1)` 期间,事件循环可以:
- 处理其他协程
- 响应用户输入
- 处理网络请求
- 执行其他并发任务

## 实际场景

### 场景1: 单个调用 (看起来像同步)

```python
async def _run(session_id):
    # 看起来是顺序执行
    session = await Session.create(work_dir)      # 步骤1
    instance = await KimiCLI.create(session)      # 步骤2
    succeeded = await instance.run_shell(prompt)  # 步骤3
    return session, succeeded
```

**确实是顺序!** 但如果 `Session.create()` 内部有 I/O 操作,
`await` 会让出控制权,不会阻塞整个程序。

### 场景2: 并发调用 (真正的异步优势)

```python
async def create_multiple_sessions():
    # 同时创建3个 session (并发!)
    sessions = await asyncio.gather(
        Session.create(work_dir1),  # 同时开始
        Session.create(work_dir2),  # 同时开始
        Session.create(work_dir3),  # 同时开始
    )
    # 总耗时 ≈ max(t1, t2, t3)
```

如果 `Session.create()` 是同步的,这就做不到!

## 核心原则

1. **单个 await 确实是顺序执行**
   - 当前协程会等待 `await` 完成
   - 但不会阻塞事件循环

2. **异步的优势在于可组合性**
   - 可以用 `asyncio.gather()` 并发
   - 可以用 `asyncio.create_task()` 后台运行
   - 可以让事件循环调度其他任务

3. **架构一致性很重要**
   - 整个系统都用异步,避免混用
   - 即使某个函数"看起来"不需要异步
   - 但为了与其他异步代码配合,必须保持一致

## 记忆口诀

```
单个 await 看似同步,
本质是让出控制权。
虽然当前任务等待,
事件循环不阻塞。

多个 await 可并发,
gather/task 显威力。
整体架构需一致,
异步设计更灵活!
```

## 类比理解

### 同步 = 银行柜台

- 你在窗口办业务 (阻塞)
- 柜员只能服务你 (无法服务其他人)
- 后面的人只能干等 (浪费时间)

### 异步 = 银行叫号系统

- 你拿号后可以坐下 (让出窗口)
- 柜员可以叫下一号 (服务其他人)
- 轮到你时再回窗口 (await 完成)

### 单个 await = 你一个人去银行

- 没有其他人,叫号系统看起来多余
- 但系统设计如此,必须遵守流程
- 而且以后可能同时来多人 (可扩展)

## 总结

**你的困惑很正常!** 因为单个 `await` 确实看起来像同步。

**关键点**:
- 异步不是为了"让单个调用变快"
- 而是为了"让整个系统不阻塞"
- 即使现在只有一个调用,架构设计要支持未来的并发场景

