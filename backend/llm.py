"""
LangChain 对话核心模块 —— 整个项目最关键的一个文件。

这里做的事情：
    prompt 模板 ──> 大模型 ──> 输出解析
                      ↓
              由 RunnableWithMessageHistory 包装，
              每次调用时自动从 Redis 取历史、说完再写回

「大模型有记忆」和「区分不同会话」就是靠这一层实现的：
    每个会话有一个 session_id
    每个 session_id 在 Redis 里对应一个独立的 list
    调用时通过 config={"configurable": {"session_id": xxx}} 指定用哪一份历史
    所以同一个 chat_agent 实例，对不同的 session_id 就是不同的对话上下文。

写完可以单独跑这个文件自测：
    python -m backend.llm
"""

from __future__ import annotations

import asyncio
import json
from typing import AsyncIterator, Sequence

import redis
from langchain.chat_models import init_chat_model
from langchain_core.chat_history import BaseChatMessageHistory
from langchain_core.messages import (
    AIMessage,
    BaseMessage,
    HumanMessage,
    message_to_dict,
    messages_from_dict,
)
from langchain_core.output_parsers import StrOutputParser
from langchain_core.prompts import ChatPromptTemplate, MessagesPlaceholder
from langchain_core.runnables import RunnableWithMessageHistory
from langchain_core.runnables.config import RunnableConfig
from loguru import logger

from backend.config import settings

# Redis key 前缀。加前缀是为了和课程里其它 demo 的 key 隔离，
# 因为我们现在用的还是那个公用 Redis 服务器（实测里面已经有
# 课程留下的 message_store:xxx 数据）。
REDIS_KEY_PREFIX = "chat:"


# ============================================================
#  Redis 连接池
# ============================================================
# 整个进程共用一个连接池。远程 Redis 每次新建 TCP 连接都要一次往返，
# 复用连接能省下这部分开销。
_connection_pool = redis.ConnectionPool.from_url(
    settings.REDIS_URL,
    # 使用 RESP2 协议：兼容 Windows 常见的 Redis 5.x，同时 Redis 6/7/8 也完全支持。
    # 不固定时 redis-py 8 会优先发送 HELLO 3，老版本 Redis 会直接报错。
    protocol=2,
    max_connections=20,
    socket_timeout=5,          # 远程 Redis 必须设超时，否则网络抖动会把请求挂死
    socket_connect_timeout=5,
    socket_keepalive=True,
    health_check_interval=30,  # 每 30 秒探活，避免用到已被服务端断开的连接
)
_redis_client = redis.Redis(connection_pool=_connection_pool)


class RedisChatHistory(BaseChatMessageHistory):
    """
    基于 Redis 的会话记忆，接口和课程里用的 RedisChatMessageHistory 完全一致。

    ── 为什么要自己写一个，而不是直接用 langchain_community 那个？ ──
    我用同样的接口压了一下，发现官方的实现有两个实打实的开销：

    1. 它每次构造实例都会走 `get_client()`，而 `get_client()`
       内部会调一次 `_check_for_cluster()`，也就是真的发一条
       `INFO cluster` 命令去探测是不是集群模式。而远程 Redis
       一次往返大约 470ms（实测），RunnableWithMessageHistory
       每轮对话要构造它两次（进 history 一次、出 history 一次），
       等于每轮白白多花将近 1 秒。
    2. 它每次都 `redis.from_url()` 新建一个连接池，实例用完就丢，
       连接无法复用。

    另外基类的 `add_messages` 是「逐条」调用 `add_message` 的，
    一问一答要 4 次网络往返（2 次 LPUSH + 2 次 EXPIRE）。
    这里用 pipeline 合并成一次。

    自己实现之后，上面这些开销都没了，而且顺带干掉了
    langchain-community 的 DeprecationWarning（该包官方已标记 sunset）。
    """

    def __init__(self, session_id: str, ttl: int | None = None, max_messages: int | None = None):
        # 注意：官方实现里 Redis 的 key 就是 key_prefix + session_id，
        # 这里保持一致，方便用 redis-cli 直接查。
        self.key = REDIS_KEY_PREFIX + session_id
        self.ttl = ttl
        self.max_messages = max_messages

    @property
    def messages(self) -> list[BaseMessage]:
        """
        读出这个会话的全部历史。

        Redis 里存的是 list，我们写入时用的是 LPUSH（从左边塞），
        所以最新的在最左边，取出来要反转一下才是正常的时间顺序。

        注意 max_messages：Redis 里始终保留完整记录，
        这里只截断「喂给大模型」的部分，避免聊了几十轮之后
        prompt 越来越长、又慢又贵。
        """
        raw = _redis_client.lrange(self.key, 0, -1)
        items = [json.loads(m.decode("utf-8")) for m in raw[::-1]]
        messages = messages_from_dict(items)
        if self.max_messages:
            return messages[-self.max_messages :]
        return messages

    def add_message(self, message: BaseMessage) -> None:
        _redis_client.lpush(self.key, json.dumps(message_to_dict(message), ensure_ascii=False))
        if self.ttl:
            # 每次写入都刷新过期时间，也就是「滑动过期」：
            # 只要还在聊，记忆就不会过期；七天不聊才自动清掉
            _redis_client.expire(self.key, self.ttl)

    def add_messages(self, messages: Sequence[BaseMessage]) -> None:
        """
        批量写入。用 pipeline 把所有命令打包成一次网络往返。

        注意 LPUSH 是从左边插入，所以按原顺序依次 LPUSH 之后，
        列表头部是最新的消息，和单条写入的结果完全一致。
        """
        if not messages:
            return

        with _redis_client.pipeline(transaction=False) as pipe:
            for message in messages:
                pipe.lpush(self.key, json.dumps(message_to_dict(message), ensure_ascii=False))
            if self.ttl:
                pipe.expire(self.key, self.ttl)
            pipe.execute()

    def clear(self) -> None:
        """清空这个会话的记忆（删除会话时调用）"""
        _redis_client.delete(self.key)


# ============================================================
#  1) 大模型
# ============================================================
# 走阿里云百炼的 OpenAI 兼容接口，所以 model_provider 用 "openai"。
# 注意：这里**不要**设 max_tokens —— 实测给 qwen3.8-max 设 max_tokens=20 时
# 会返回空字符串，让它用默认长度生成就好。
model = init_chat_model(
    model=settings.QWEN_MODEL,
    api_key=settings.QWEN_API_KEY,
    model_provider="openai",
    base_url=settings.QWEN_BASE_URL,
    temperature=0.7,
    streaming=True,
)


# ============================================================
#  2) 提示词模板
# ============================================================
#   system   —— 设定 AI 的人设
#   history  —— 占位符，运行时被替换成这个会话的历史消息
#   human    —— 用户这次的问题
prompt_template = ChatPromptTemplate.from_messages(
    [
        ("system", settings.SYSTEM_PROMPT),
        MessagesPlaceholder(variable_name="history"),
        ("human", "{input}"),
    ]
)

# StrOutputParser 把模型返回的 AIMessage 对象转成纯字符串，
# 这样流式输出的每个 chunk 就是可以直接显示的文字，而不是消息对象。
parser = StrOutputParser()

chain = prompt_template | model | parser


# ============================================================
#  3) 会话记忆
# ============================================================
def get_session_history(session_id: str) -> BaseChatMessageHistory:
    """
    根据 session_id 取（或创建）一份独立的对话记忆。

    RunnableWithMessageHistory 会在每次对话开始和结束时调用这个函数：
        开始时 → 读历史，拼进 prompt
        结束时 → 把这一轮的新消息写回 Redis

    ttl 是过期时间，防止 Redis 里的历史无限堆积。
    传进来的 session_id 是会话表里的 uuid，Redis 里实际的 key 是 "chat:" + uuid。
    """
    return RedisChatHistory(
        session_id=session_id,
        ttl=settings.REDIS_TTL or None,
        max_messages=settings.MAX_HISTORY_MESSAGES or None,
    )


def clear_session_history(session_id: str) -> None:
    """删除某个会话的记忆（用户删掉会话时调用）"""
    try:
        get_session_history(session_id).clear()
    except Exception as exc:  # noqa: BLE001
        # 清理失败不该影响主流程（比如 Redis 暂时连不上）
        logger.warning(f"清理 Redis 会话记忆失败 session_id={session_id}: {exc}")


# ============================================================
#  4) 把记忆挂到链上
# ============================================================
chat_agent = RunnableWithMessageHistory(
    chain,
    get_session_history,
    input_messages_key="input",       # 输入字典里哪一项是用户这次的问题
    history_messages_key="history",   # 历史消息往模板里哪个占位符塞
)


# ============================================================
#  5) 对外提供的流式对话接口
# ============================================================
async def stream_chat(session_id: str, user_input: str) -> AsyncIterator[str]:
    """
    流式生成回答。每 yield 一次就是一个文字片段，直接推给前端就能做出打字机效果。

    关于异步：RunnableWithMessageHistory 的异步路径会调用
    hist.aget_messages() / hist.aadd_messages()，而 RedisChatMessageHistory
    本身是同步实现，基类用 run_in_executor 把它丢进线程池了，
    所以不会阻塞 asyncio 事件循环，我们不需要额外换异步 Redis 驱动。
    """
    config = RunnableConfig(configurable={"session_id": session_id})

    completed = False
    chunks: list[str] = []

    try:
        async for chunk in chat_agent.astream({"input": user_input}, config=config):
            # qwen3.8-max 会吐出不少空字符串 chunk（实测 33 个里有 16 个是空的），
            # 顺手过滤掉，避免往后端和前端推一堆没用的空帧
            if not chunk:
                continue
            chunks.append(chunk)
            yield chunk
        completed = True

    except asyncio.CancelledError:
        # 客户端中途断开（关页面 / 点停止）。把已经生成的部分记下来，然后原样抛出。
        logger.info(f"客户端中断了流式对话 session_id={session_id}")
        raise

    finally:
        # 正常跑完的话，RunnableWithMessageHistory 已经把这一轮写进 Redis 了。
        # 但如果中途异常/被取消，写回动作可能没执行，这段记忆就丢了。
        # 所以在没跑完的情况下兜底补写一次（函数内部做了去重，不会写重复）。
        if not completed and chunks:
            partial = "".join(chunks)
            try:
                await asyncio.shield(_ensure_persisted(session_id, user_input, partial))
            except Exception as exc:  # noqa: BLE001
                logger.warning(f"兜底写入会话记忆失败 session_id={session_id}: {exc}")


async def _ensure_persisted(session_id: str, user_input: str, reply: str) -> None:
    """
    确保「用户提问 + AI 回复」这一对消息已经存在于 Redis 记忆中。

    先看一眼历史里最后两条是不是就是这一对，是的话说明 LangChain 已经写过了，
    直接返回，避免重复写入导致上下文里出现两遍同样的话。
    """
    history = get_session_history(session_id)

    try:
        existing = await history.aget_messages()
    except Exception:  # noqa: BLE001
        existing = []

    tail = existing[-2:]
    if (
        len(tail) == 2
        and isinstance(tail[0], HumanMessage)
        and tail[0].content == user_input
        and isinstance(tail[1], AIMessage)
        and tail[1].content == reply
    ):
        return

    await history.aadd_messages(
        [HumanMessage(content=user_input), AIMessage(content=reply)]
    )


# ============================================================
#  自测：python -m backend.llm
# ============================================================
async def _self_test() -> None:
    """验证记忆生效、会话隔离、流式输出三件事"""
    logger.info("=" * 60)
    logger.info("开始自测：LangChain 记忆 + 会话隔离 + 流式输出")
    logger.info("=" * 60)

    sid_a = "selftest-aaa"
    sid_b = "selftest-bbb"
    clear_session_history(sid_a)
    clear_session_history(sid_b)

    # --- 测试 1：记忆是否生效 ---
    logger.info("[测试1] 会话 A：先自我介绍，再问「我叫什么」")
    async for c in stream_chat(sid_a, "我叫小明，请记住我的名字。只说『好的』两个字"):
        print(c, end="", flush=True)
    print()

    print("A 再问「我叫什么名字？」→ ", end="", flush=True)
    async for c in stream_chat(sid_a, "我叫什么名字？"):
        print(c, end="", flush=True)
    print()

    # --- 测试 2：会话隔离 ---
    logger.info("[测试2] 换一个全新的会话 B，问同样的问题")
    print("B 问「我叫什么名字？」→ ", end="", flush=True)
    async for c in stream_chat(sid_b, "我叫什么名字？"):
        print(c, end="", flush=True)
    print()
    print("（上面如果答不出名字，说明会话隔离成功）")

    clear_session_history(sid_a)
    clear_session_history(sid_b)
    logger.info("自测结束，已清理测试数据")


if __name__ == "__main__":
    asyncio.run(_self_test())
