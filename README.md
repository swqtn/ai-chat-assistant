# 智能聊天助手（ai-chat-assistant）

基于 **FastAPI + LangChain + Redis + MySQL** 的多会话智能聊天系统。用户可以注册登录，创建多个互相独立的会话，与大模型流式对话——**每个会话都有自己独立的记忆**，刷新页面聊天记录还在，换个账号互相看不到对方的会话。

## 项目截图

### 登录页

![登录页](docs/screenshots/login.png)

### 多会话聊天与图片/文件上传

![聊天与附件](docs/screenshots/chat-attachments.png)

### 修改密码

![修改密码](docs/screenshots/change-password.png)

---

## 一、功能清单

| 功能 | 说明 |
|---|---|
| 用户注册 / 登录 | 密码 bcrypt 哈希存储，JWT 无状态鉴权，token 有效期 7 天 |
| **修改密码** | 校验当前密码后设置新密码，修改成功要求重新登录 |
| 多会话管理 | 新建、重命名、删除会话；列表按最近活跃排序并显示最后一条消息预览 |
| **文件 / 图片上传** | 聊天中可上传图片、PDF、Office 文档、txt/csv/json/zip，单个最大 10MB，每条消息最多 3 个；历史消息可查看/下载 |
| 智能对话 | 接入 DeepSeek（OpenAI 兼容接口），支持多轮上下文；附件文件名会作为本轮文字上下文提供给模型；可通过 `.env` 切换通义千问等兼容服务 |
| **会话记忆** | 每个会话在 Redis 里有一份独立的对话历史，互不干扰 |
| **流式输出** | SSE 逐字返回 + 前端打字机效果，首字延迟约 2~3 秒 |
| 历史持久化 | 消息落 MySQL，刷新浏览器后完整恢复 |
| 自动标题 | 首次发言后，用用户的第一句话自动生成会话标题 |
| 响应式界面 | 手机端侧边栏收起为抽屉 |

## 二、技术栈

| 层次 | 选型 |
|---|---|
| 后端框架 | FastAPI 0.143 + Uvicorn 0.54 |
| 大模型编排 | LangChain 1.4（`RunnableWithMessageHistory`） |
| 大模型 | DeepSeek `deepseek-chat`（OpenAI 兼容接口；变量名 `QWEN_*` 为历史命名，可切换通义千问等） |
| 会话记忆 | Redis 8.1（自实现 `BaseChatMessageHistory`） |
| 业务数据 | MySQL 8.4 + SQLAlchemy 2.1 + PyMySQL |
| 认证 | PyJWT + bcrypt |
| 前端 | 原生 HTML / CSS / JavaScript，**零框架、零 CDN** |
| 流式传输 | Server-Sent Events（`fetch` + `ReadableStream`） |

---

## 三、快速开始

### 环境要求

- Python 3.10+（本项目在 3.12 上开发）
- MySQL 8.x
- Redis（本地或远程都行）

### 第 1 步：装依赖

```bash
cd chat-boat
pip install -r requirements.txt
```

### 第 2 步：配置

```bash
cp .env.example .env
```

然后编辑 `.env`，**至少修改数据库、Redis 和大模型 API Key**（默认接口已配置为 DeepSeek）：

```ini
# 你的 MySQL 密码
DATABASE_URL=mysql+pymysql://root:你的密码@127.0.0.1:3306/chat_boat?charset=utf8mb4

# 你的 Redis 地址
REDIS_URL=redis://127.0.0.1:6379

# 你的 DeepSeek API Key（https://platform.deepseek.com/ 获取）
QWEN_API_KEY=sk-你的Key
# 默认接入 DeepSeek；变量名 QWEN_* 为历史命名
QWEN_BASE_URL=https://api.deepseek.com/v1
QWEN_MODEL=deepseek-chat
```

### 第 3 步：启动 MySQL 并建表

```bash
net start mysql          # 或者用管理员身份运行 MySQL 的 startup.bat
python init_db.py        # 自动建库 + 建四张表
```

> 也可以直接在 Navicat 或命令行执行 [sql/init.sql](sql/init.sql)，效果完全一样。

### 第 4 步：启动服务

```bash
python -m uvicorn backend.main:app --reload --port 8000
```

浏览器打开 **http://127.0.0.1:8000** 就能用了。接口文档在 http://127.0.0.1:8000/docs 。

> **Windows 上如果控制台中文变乱码**：在前面加 `set PYTHONUTF8=1 &&`（CMD）或 `PYTHONUTF8=1`（Git Bash）。这只是控制台显示问题，不影响功能。

---

## 四、项目结构

```
chat-boat/
├── backend/
│   ├── main.py              FastAPI 入口：CORS、路由注册、静态文件挂载、启动自检
│   ├── config.py            pydantic-settings 读 .env，全局 settings 单例
│   ├── database.py          SQLAlchemy engine / SessionLocal / Base / get_db
│   ├── models.py            ORM 模型：User / Conversation / Message / Attachment
│   ├── schemas.py           Pydantic 请求响应模型（含参数校验）
│   ├── security.py          bcrypt 密码哈希 + JWT 签发校验 + 登录依赖
│   ├── llm.py               ★ LangChain 核心：模型 / 提示词 / Redis 记忆 / 流式
│   └── routers/
│       ├── auth.py          注册 / 登录 / 当前用户 / 修改密码
│       ├── chat.py          会话 CRUD / 消息历史 / SSE 流式对话 / 附件绑定
│       └── uploads.py       图片与文件上传
├── frontend/
│   ├── index.html           单页 SPA：登录页 + 注册页 + 聊天视图 + 修改密码弹窗
│   ├── css/base.css         CSS 变量、reset、通用组件
│   ├── css/chat.css         布局、气泡、打字机动画、响应式、附件样式
│   └── js/
│       ├── api.js           fetch 封装、token 存取、统一错误处理
│       ├── auth.js          登录页 / 注册页的切换与表单提交
│       ├── account.js       修改密码弹窗
│       ├── chat.js          会话列表、消息渲染、SSE 解析、打字机、附件上传
│       └── app.js           入口：启动时校验 token、视图切换
├── uploads/                 上传的图片/文件（运行时生成，已忽略 git）
├── sql/init.sql             建库建表 SQL（可脱离 Python 直接执行）
├── init_db.py               一键建库建表脚本
├── requirements.txt         依赖清单
├── .env.example             配置模板（不含真实密钥，可提交）
└── .env                     真实配置（含密钥，已被 .gitignore 忽略）
```

---

## 五、数据库设计

库名 `chat_boat`，字符集 `utf8mb4` / `utf8mb4_unicode_ci`（必须，否则 emoji 存不进去）。

```
users ──1:N──> conversations ──1:N──> messages ──1:N──> attachments
```

| 表 | 作用 | 关键字段 |
|---|---|---|
| `users` | 账号 | `username`（唯一）、`password_hash`（bcrypt） |
| `conversations` | 会话 | `session_id`（uuid，对应 Redis key）、`updated_at` |
| `messages` | 聊天记录 | `conversation_id`、`role`、`content` |
| `attachments` | 上传的图片/文件 | `user_id`、`message_id`、`original_name`、`stored_name`、`url` |

外键均为 `ON DELETE CASCADE`：删用户会连带删掉他的所有会话、消息和附件；删会话会连带删掉它的所有消息和附件，删除会话时磁盘上的上传文件也会同步清理。

两个索引：

- `idx_user_updated(user_id, updated_at)` —— 会话列表按「最近活跃」排序时走这个索引
- `idx_conv_id(conversation_id, id)` —— 按会话查历史消息时走这个索引

**`session_id` 为什么用 uuid 而不是会话自增 id？**

因为如果 Redis 的 key 直接用 `chat:{conversation_id}`，就必须先 INSERT 拿到自增 id、再 UPDATE 回填，凭空多一次写库和一次循环依赖。改成建会话时一次性生成 `uuid4().hex`，MySQL 和 Redis 天然一一对应，且全局唯一。

---

## 六、接口文档

统一前缀 `/api`。**除注册登录外全部需要 JWT**，请求头带 `Authorization: Bearer <token>`。

### 认证

| 方法 | 路径 | 请求体 | 响应 |
|---|---|---|---|
| POST | `/api/auth/register` | `{username, password, nickname?}` | `{id, username, nickname, created_at}` |
| POST | `/api/auth/login` | `{username, password}` | `{access_token, token_type, user}` |
| GET | `/api/auth/me` | — | `{id, username, nickname, created_at}` |
| POST | `/api/auth/change-password` | `{old_password, new_password}` | `{ok: true, message}` |

### 附件

| 方法 | 路径 | 请求体 | 响应 |
|---|---|---|---|
| POST | `/api/uploads` | `multipart/form-data`，字段名 `file` | `{id, original_name, mime_type, size, url}` |

上传成功后把返回的 `id` 放进聊天请求的 `attachments` 数组即可。

### 会话

| 方法 | 路径 | 请求体 | 响应 |
|---|---|---|---|
| GET | `/api/conversations` | — | `[{id, title, session_id, created_at, updated_at, last_message}]` |
| POST | `/api/conversations` | `{title?}` | `{id, title, session_id, created_at, updated_at}` |
| PATCH | `/api/conversations/{id}` | `{title}` | `{id, title}` |
| DELETE | `/api/conversations/{id}` | — | `{ok: true}` |
| GET | `/api/conversations/{id}/messages` | — | `[{id, role, content, created_at, attachments: [{id, original_name, mime_type, size, url}]}]` |

### 对话

| 方法 | 路径 | 请求体 | 响应 |
|---|---|---|---|
| POST | `/api/chat/stream` | `{conversation_id, message, attachments?: [id, ...]}` | `text/event-stream` |

SSE 事件格式（每条 `data:` 后跟一个空行）：

```
data: {"type":"start",  "conversation_id": 12}
data: {"type":"token",  "content": "你"}
data: {"type":"token",  "content": "好"}
data: {"type":"title",  "title": "关于 Python 的讨论"}
data: {"type":"done",   "message_id": 88}
data: [DONE]
```

`type` 字段让前端能区分「正文 token」和「控制事件」，比裸文本流更好扩展。出错时推 `{"type":"error","message":"..."}`，前端直接显示成红色气泡。

### 错误码约定

| 状态码 | 含义 |
|---|---|
| 401 | 未登录 / token 失效 —— 前端会自动登出并跳回登录页 |
| 404 | 会话不存在，**或属于别的用户**（刻意不返回 403，避免泄露会话是否存在） |
| 409 | 注册时用户名已被占用 |
| 429 | 大模型账号触发限流 |
| 500 | 服务端异常 |

---

## 七、核心实现原理（答辩重点）

### 1. 大模型是怎么「记住」对话的？

靠 **`RunnableWithMessageHistory`** 这层包装。整个链是这样的：

```
用户输入
   ↓
ChatPromptTemplate          system 人设 + history 占位符 + 本轮提问
   ↓
deepseek-chat
   ↓
StrOutputParser             把 AIMessage 转成纯字符串，方便流式
   ↓
RunnableWithMessageHistory  进：自动从 Redis 读历史塞进 history 占位符
                            出：自动把这一轮问答写回 Redis
```

关键在于 `MessagesPlaceholder(variable_name="history")` —— 它是个占位符，运行时才被替换成这个会话的历史消息。所以每次提问，模型看到的 prompt 里都带着之前聊过的内容。

### 2. 为什么能区分不同会话？

**所有会话共用同一个 `chat_agent` 实例**，身份完全由调用时传入的 config 决定：

```python
config = RunnableConfig(configurable={"session_id": session_id})
async for chunk in chat_agent.astream({"input": user_input}, config=config):
    yield chunk
```

`session_id` 不同，Redis 里的 key 就不同（`chat:{session_id}`），各自是一个独立的 list。这就是「一个链实例、N 份互不可见的记忆」的实现方式——不需要为每个会话创建对象，也不需要在服务端维护会话状态表。

### 3. 流式输出（SSE）怎么做的？

后端返回 `StreamingResponse`，`media_type="text/event-stream"`，并带上 `X-Accel-Buffering: no` 防止中间层缓冲。

**前端为什么不用 `EventSource`？** 因为它有两个硬伤：① **无法设置自定义请求头**，带不了 `Authorization: Bearer`；② 只支持 GET，没法 POST 消息体。所以改用 `fetch` + `ReadableStream` 手动解析 SSE。

手动解析时必须用**缓冲区拼接**，因为一条 SSE 消息可能被 TCP 切成两半：

```js
let buffer = "";
while (true) {
  const { done, value } = await reader.read();
  if (done) break;
  buffer += decoder.decode(value, { stream: true });
  const blocks = buffer.split("\n\n");
  buffer = blocks.pop();          // ★ 最后一段可能不完整，留到下一轮
  for (const block of blocks) { /* 解析这一条 */ }
}
```

**打字机平滑**：大模型的输出通常是按「一小段」返回的，短回答（比如「好的」）会整段一次性到齐。所以前端加了一个缓冲队列，由定时器按积压量自适应地匀速吐出——积压多就多吐点（长回答不被拖慢），积压少就逐字吐（短回答也有打字机感）。

### 4. MySQL 和 Redis 各存什么？（双写策略）

| 存储 | 内容 | 用途 |
|---|---|---|
| MySQL `messages` | 完整聊天记录 | 刷新页面后恢复历史、会话列表预览 |
| Redis `chat:{sid}` | 发给大模型的上下文 | 让模型「记住」这个会话 |

一次对话的完整流程：

```
用户发消息
  ├─ 1. INSERT messages(role='user')                    → MySQL
  ├─ 2. astream 消费 token，边推 SSE 边累积             → 前端
  └─ 3. 流结束
        ├─ INSERT messages(role='assistant', 完整回复)   → MySQL
        ├─ UPDATE conversations.updated_at = NOW()       → 列表排序
        └─ 写回 Redis（RunnableWithMessageHistory 自动完成）
```

**为什么还要在 `finally` 里兜底写一次 Redis？** 因为 `RunnableWithMessageHistory` 只在正常走完时才把这一轮写回历史。SSE 场景下客户端可能中途断开（关页面、点停止 → `asyncio.CancelledError`），写回动作不一定执行，这段记忆就丢了。所以在没跑完的情况下补写一次，函数里做了去重判断（先看历史最后两条是不是就是这一对），不会重复写入。

**Redis 记忆的三个自我保护**：

- **key 前缀** `chat:` —— 和课程 demo 的数据隔离
- **TTL 7 天（滑动过期）** —— 每次写入刷新过期时间，只要还在聊就不过期，七天不聊自动清掉，防止 Redis 无限膨胀
- **`MAX_HISTORY_MESSAGES=40`** —— Redis 里保留完整记录，但只把最近 40 条（20 轮）喂给大模型，否则聊到几十轮后 prompt 越来越长、又慢又贵

### 5. 登录页和注册页是两个独立的页面

打开网站看到的**就是登录页**，页面底部有一行「还没有账号？**立即注册**」，点了会切到注册页；注册页底部对称地放着「已经有账号了？**返回登录**」。

这两个页面在 DOM 里是平级的两个 `<section>`，共用同一套卡片样式，靠 `.view--active` 类控制显示哪一个（页面切换的过渡是卡片左右滑入，方向相反，看起来像翻页）。**表单、错误提示框都是各自独立的**——在注册页出错不会串到登录页去。

两个细节值得说一下：

**① 浏览器前进/后退键能用。** 切页时会同步改地址栏（`#login` / `#register`），并监听 `hashchange`，所以后退键能退回上一页，直接访问 `/#register` 也能一步进到注册页。在聊天界面里会忽略这个事件，免得按一下后退就被弹回登录页。

**② 滑入动画必须手动重播。** `.auth-card` 一直待在 DOM 里，只是被父级的 `visibility: hidden` 藏着，所以切页时 CSS 动画不会自己重跑一遍——卡片会「嗖」地直接出现。必须手动重置一次：

```js
const card = target.querySelector('.auth-card');
card.style.animation = 'none';
void card.offsetWidth;    // 强制回流，让浏览器「忘掉」上一次的动画状态
card.style.animation = ''; // 恢复成 CSS 里定义的动画，于是重新播放
```

---

## 八、答辩可能被问到的问题

**Q：为什么用 JWT 不用 Session？**
JWT 是无状态的，服务端不用存会话表，天然适合前后端分离和水平扩展。代价是无法主动失效单个 token——本项目用 7 天有效期 + 前端失效自动登出的方式折中。

**Q：密码怎么存的？**
bcrypt 哈希，绝不存明文。这里**刻意不用 `passlib`**：`passlib 1.7.4` 会去读 `bcrypt.__about__.__version__`，而 `bcrypt >= 4.1` 已经删掉了这个属性，会直接抛 `AttributeError`（网上大量教程踩这个坑）。绕过 passlib 直接调 bcrypt 就没这个问题。同时在参数校验层限制密码不超过 72 字节——bcrypt 只处理前 72 字节，超长密码会被静默截断。

**Q：`RedisChatMessageHistory` 不是现成的吗，为什么要自己写一个？**
因为实测官方的实现有两个实打实的开销：① 它每次构造实例都会走 `get_client()`，而 `get_client()` 内部会发一条 `INFO cluster` 命令去探测是不是集群模式——远程 Redis 一次往返约 470ms，而每轮对话要构造它两次，等于每轮白白多花近 1 秒；② 它每次都新建一个连接池，用完就丢，连接无法复用。另外基类的 `add_messages` 是逐条写入的，一问一答要 4 次网络往返。自己实现之后这些开销都没了（连接池 + pipeline 合并成一次往返），还顺带干掉了 `langchain-community` 的 sunset 警告。

**Q：`langchain-community` 被标记 sunset 了怎么办？**
本项目已经不依赖它了（见上一条）。`RunnableWithMessageHistory` 在 LangChain 1.x 里也有 `LangChainDeprecationWarning`，官方建议的未来方向是 LangGraph 的内置持久化。但它功能完全正常，且是这个项目里「记忆 + 多会话隔离」最直观的实现方式，所以保留并在此注明。

**Q：同步的 SQLAlchemy 会不会阻塞异步事件循环？**
普通路由用 `def` 定义，FastAPI 会自动丢进线程池执行，不阻塞。但 SSE 是异步生成器，里面的 DB 写入**必须**用 `run_in_threadpool` 包一层，否则会卡住整个事件循环。这一点在 [backend/routers/chat.py](backend/routers/chat.py) 里已经处理。

**Q：前端为什么不用 Vue / React？**
单页应用的状态很少（一个会话列表 + 当前消息列表），原生 JS 完全够用，而且不引入构建步骤——打开浏览器就能跑，答辩演示时少一个出问题的环节。所有样式手写，也意味着每一行都能解释清楚。

---

## 九、踩坑记录

这些都是开发过程中实际踩到并已解决的，供参考：

| # | 坑 | 解决 |
|---|---|---|
| 1 | **不要随意给模型设很小的 `max_tokens`** | 部分模型在输出上限过小时会返回**空字符串**，用户会看到「AI 一个字都不回」。项目没有设置 `max_tokens`，让模型使用默认长度更稳妥 |
| 2 | 模型 API 会触发限流 | 429 限流、401 鉴权失败、403 无权限、额度不足等错误都在 [chat.py](backend/routers/chat.py) 里转成友好中文提示推给前端 |
| 3 | `url.set(database=None)` 是空操作 | 建库脚本要连「不带库名」的 MySQL，但 SQLAlchemy 把 `None` 当成「参数没传」，库名不会被去掉。改用 `URL.create()` 显式重建连接串 |
| 4 | SSE 被中间层缓冲 | 必须加 `X-Accel-Buffering: no`，否则打字机效果变成「等半天然后整段刷出」 |
| 5 | SSE 事件跨 TCP 包断裂 | 前端必须用 buffer 拼接再按 `\n\n` 切，见上文 |
| 6 | 中文被转义成 `\uXXXX` | `json.dumps(..., ensure_ascii=False)` |
| 7 | CORS 不能乱配 | `allow_origins=["*"]` 配 `allow_credentials=True` 会被浏览器直接拒绝，必须写明确的来源 |
| 8 | 客户端中断导致记忆丢失 | `finally` 里兜底写回 Redis + 去重判断 |
| 9 | MySQL 8 认证插件 | 驱动串要 `mysql+pymysql://`，且必须装 `cryptography` 才能走 `caching_sha2_password` |
| 10 | uvicorn 版本太旧 | 原环境是 0.13.4（2021 年），`--reload` 依赖已废弃的 `watchgod`。升到 0.54 |
| 11 | 越权访问他人会话 | 统一用 `get_owned_conversation()` 依赖校验 `user_id`，返回 404 而不是 403 |
| 12 | FastAPI 0.143 的 `include_router` 不再拍平路由 | `app.routes` 里看不到 `/api/*`（被包成了 `_IncludedRouter` 懒加载代理），但运行时完全正常。别被这一点误导去「修」一个不存在的 bug |

---

## 十、常见问题排查

**启动就报 `Can't connect to MySQL server`**
MySQL 没启动。`net start mysql`，或者用管理员身份跑 MySQL 的 `startup.bat`。

**报 `Unknown database 'chat_boat'`**
还没建库。跑一遍 `python init_db.py`。

**报 `Access denied for user 'root'`**
`.env` 里的 `DATABASE_URL` 密码不对，改成你本机 MySQL 的真实密码。

**登录后发消息，气泡一直转圈然后报错**
多半是大模型侧的问题。看后端控制台的日志：API Key 失效（401）、余额不足或限流（429）都会在这里打印出原始错误。

**Redis 连不上**
`REDIS_URL` 写的不对，或者远程 Redis 挂了。远程 Redis 是共享的，可能被别人清库或下线——**答辩前建议换成本地 Redis 或 Docker**：`docker run -d -p 6379:6379 redis:7-alpine`，然后 `.env` 改成 `redis://127.0.0.1:6379`，改完重启服务即可。

**回答不是逐字出现的**
① 确认没有开代理、没有经过 Nginx；② 浏览器 F12 → Network，看 `/api/chat/stream` 这个请求的 `Content-Type` 是不是 `text/event-stream`、`Transfer-Encoding` 是不是 `chunked`。如果是就说明后端流式正常，问题在前端渲染。

**想换个模型**
默认配置是 DeepSeek：`QWEN_BASE_URL=https://api.deepseek.com/v1`、`QWEN_MODEL=deepseek-chat`。如果切换通义千问，把 `QWEN_BASE_URL` 改为 `https://dashscope.aliyuncs.com/compatible-mode/v1`、`QWEN_MODEL` 改为 `qwen-plus` 等对应模型，同时更换 API Key；改完重启服务。

---

## 十一、验证清单

本项目已按下列顺序完整验证通过（也可以直接照着演示）：

| # | 验证项 | 结果 |
|---|---|---|
| 1 | 建库建表 | ✅ `users` / `conversations` / `messages` / `attachments` 四张表 |
| 2 | **登录页 ↔ 注册页切换**（含地址栏前进后退、直接访问 `/#register`） | ✅ 22 项断言全过 |
| 3 | 注册 + 自动登录 | ✅ |
| 4 | **会话记忆**：会话 A 说「我叫小明」→ 再问「我叫什么」 | ✅ 答出「小明」 |
| 5 | **会话隔离**：新建会话 B 问同样的问题 | ✅ 答「未知」，没串 |
| 6 | **真实流式**：`Transfer-Encoding: chunked`，各事件分批到达 | ✅ start 0.01s → token 3.07s → done 3.26s |
| 7 | 持久化：重新拉取消息历史 | ✅ 历史完整 |
| 8 | **用户隔离**：用户 2 读用户 1 的会话 | ✅ `404 会话不存在` |
| 9 | **删除级联**：删会话后查 MySQL 和 Redis | ✅ 消息表清空、Redis key 删除 |
| 10 | 异常路径：无 token / 伪造 token / 重复删除 | ✅ 401 / 401 / 404，中文提示正确 |
| 11 | 修改密码 | ✅ 校验旧密码、拒绝相同新密码、成功后旧密码失效、新密码可登录 |
| 12 | 文件/图片上传 | ✅ 图片与 txt 上传、类型/空文件/大小校验、聊天绑定、历史恢复、越权附件拒绝、删除会话清理磁盘文件 |

---

## 十二、许可

毕业设计项目，可自由参考使用。
