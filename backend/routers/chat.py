"""
会话与对话路由：会话的增删改查 + SSE 流式对话。

这里有两个容易出错、值得说清楚的点：

1. 【越权校验】所有针对某个会话的操作，都必须确认这个会话属于当前登录用户。
   统一用 get_owned_conversation 依赖处理，并且返回 404 而不是 403
   —— 403 等于告诉别人「这个会话存在，只是你没权限」，会泄露信息。

2. 【SSE 生成器里的数据库操作】流式响应是一个异步生成器，里面直接调同步的
   SQLAlchemy 会阻塞事件循环，必须用 run_in_threadpool 丢线程池。
   而且生成器里不能复用请求作用域的 session（请求可能已经结束了），
   所以每个写库操作都自己开一个短会话。
"""

import asyncio
import json
import uuid
from datetime import datetime
from typing import AsyncIterator

from fastapi import APIRouter, Depends, HTTPException, status
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import StreamingResponse
from loguru import logger
from sqlalchemy import func, select
from sqlalchemy.orm import Session, selectinload

from backend.database import SessionLocal, get_db
from backend.llm import clear_session_history, stream_chat
from backend.models import Attachment, Conversation, Message, User
from backend.routers.uploads import UPLOAD_DIR
from backend.schemas import (
    ChatReq,
    ConversationCreateReq,
    ConversationListItem,
    ConversationOut,
    ConversationRenameReq,
    MessageOut,
)
from backend.security import get_current_user

router = APIRouter(prefix="/api", tags=["会话与对话"])

# 用户第一次发消息时，拿消息开头这么多字当会话标题
TITLE_MAX_LEN = 20

# SSE 响应头。X-Accel-Buffering 是防止中间层（Nginx 等）缓冲导致无法逐字显示
SSE_HEADERS = {
    "Cache-Control": "no-cache",
    "Connection": "keep-alive",
    "X-Accel-Buffering": "no",
}


# ============================================================
#  工具函数
# ============================================================
def sse(payload: dict) -> str:
    """
    把字典打包成一条 SSE 消息。

    ensure_ascii=False 很关键：否则中文会被转义成 \\u4f60\\u597d 这种形式，
    虽然前端也能解析，但调试时完全没法看。
    """
    return f"data: {json.dumps(payload, ensure_ascii=False)}\n\n"


def get_owned_conversation(
    conv_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> Conversation:
    """
    FastAPI 依赖：取会话，并确认它属于当前用户。

    不是自己的会话一律按「不存在」处理，返回 404。
    """
    conv = db.scalar(
        select(Conversation).where(
            Conversation.id == conv_id,
            Conversation.user_id == current_user.id,
        )
    )
    if conv is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="会话不存在")
    return conv


def _friendly_error(exc: Exception) -> str:
    """把底层异常翻译成用户看得懂的提示"""
    text = str(exc)
    lowered = text.lower()

    if (
        "insufficient balance" in lowered
        or "insufficient_balance" in lowered
        or "balance" in lowered
        or "402" in text
    ):
        return "大模型账号余额不足，请到当前模型服务商控制台充值后重试"
    if (
        "insufficient_quota" in lowered
        or "free quota exhausted" in lowered
        or "quota" in lowered
    ):
        return "大模型账号额度已用尽，请检查当前模型服务商控制台的余额或免费额度"
    if "429" in text or "rate limit" in lowered or "exceeded" in lowered:
        return "大模型接口触发限流（429），请等几秒再发一次"
    if "401" in text or "invalid_api_key" in lowered or "authentication" in lowered:
        return "大模型 API Key 无效，请检查 .env 里的 QWEN_API_KEY"
    if "403" in text or "permission" in lowered:
        return "大模型接口拒绝访问（403），请检查账号权限或模型是否可用"
    if "timeout" in lowered or "timed out" in lowered:
        return "大模型响应超时，请重试"
    if "connection" in lowered:
        return "连不上大模型服务，请检查网络"

    logger.error(f"调用大模型失败: {type(exc).__name__}: {exc}")
    return "服务出了点问题，请稍后重试"


# --- 下面这些函数会在流式生成器里被 run_in_threadpool 调用 ---
# 它们各自开一个短会话，不共用请求作用域的 session，避免跨线程使用同一个 Session。


def _save_message(
    conversation_id: int,
    role: str,
    content: str,
    attachment_ids: list[int] | None = None,
) -> int:
    """写入一条消息，返回它的 id；如果带了附件 id，就顺带绑定到这条消息"""
    with SessionLocal() as db:
        msg = Message(conversation_id=conversation_id, role=role, content=content)
        db.add(msg)
        if attachment_ids:
            attachments = db.scalars(
                select(Attachment).where(
                    Attachment.id.in_(attachment_ids),
                    Attachment.message_id.is_(None),
                )
            ).all()
            for attachment in attachments:
                attachment.message = msg
        db.commit()
        db.refresh(msg)
        return msg.id


def _touch_and_maybe_title(conversation_id: int, user_message: str) -> str | None:
    """
    更新会话的活跃时间；如果会话还是默认标题，就用第一条用户消息的前 20 字当标题。

    返回新的标题（没改标题就返回 None），前端据此实时刷新侧边栏。
    """
    with SessionLocal() as db:
        conv = db.get(Conversation, conversation_id)
        if conv is None:
            return None

        conv.updated_at = datetime.now()

        new_title = None
        if conv.title == "新对话":
            title = user_message.strip().replace("\n", " ")[:TITLE_MAX_LEN]
            if title:
                conv.title = title
                new_title = title

        db.commit()
        return new_title


# ============================================================
#  会话管理
# ============================================================
@router.get("/conversations", response_model=list[ConversationListItem], summary="会话列表")
def list_conversations(
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> list[ConversationListItem]:
    """
    当前用户的所有会话，按最近活跃排序。

    顺便带出每个会话的最后一条消息，用于列表里的预览文字。
    """
    conversations = db.scalars(
        select(Conversation)
        .where(Conversation.user_id == current_user.id)
        .order_by(Conversation.updated_at.desc())
    ).all()

    if not conversations:
        return []

    # 一次查出所有会话的最后一条消息，避免在循环里逐个查库（N+1 问题）
    conv_ids = [c.id for c in conversations]
    last_msg_id_subq = (
        select(func.max(Message.id))
        .where(Message.conversation_id.in_(conv_ids))
        .group_by(Message.conversation_id)
        .scalar_subquery()
    )
    last_messages = db.scalars(select(Message).where(Message.id.in_(last_msg_id_subq))).all()
    last_map = {m.conversation_id: m.content for m in last_messages}

    result = []
    for conv in conversations:
        item = ConversationListItem.model_validate(conv)
        preview = last_map.get(conv.id)
        if preview:
            # 列表里只显示一小段，太长会撑破布局
            item.last_message = preview.replace("\n", " ")[:30]
        result.append(item)
    return result


@router.post(
    "/conversations",
    response_model=ConversationOut,
    status_code=status.HTTP_201_CREATED,
    summary="新建会话",
)
def create_conversation(
    payload: ConversationCreateReq,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> Conversation:
    """
    新建一个会话。

    session_id 用 uuid4 生成：它是 Redis 里那份对话记忆的唯一标识，
    和 MySQL 里的会话 id 一一对应。用 uuid 而不是「chat:{会话id}」，
    是为了避免「先插入拿到自增 id、再回头更新 session_id」这种绕圈子的做法。
    """
    conv = Conversation(
        user_id=current_user.id,
        title=(payload.title or "").strip() or "新对话",
        session_id=uuid.uuid4().hex,
    )
    db.add(conv)
    db.commit()
    db.refresh(conv)
    return conv


@router.patch("/conversations/{conv_id}", response_model=ConversationOut, summary="重命名会话")
def rename_conversation(
    payload: ConversationRenameReq,
    conv: Conversation = Depends(get_owned_conversation),
    db: Session = Depends(get_db),
) -> Conversation:
    """修改会话标题"""
    conv.title = payload.title
    db.commit()
    db.refresh(conv)
    return conv


@router.delete("/conversations/{conv_id}", summary="删除会话")
def delete_conversation(
    conv: Conversation = Depends(get_owned_conversation),
    db: Session = Depends(get_db),
) -> dict:
    """
    删除会话。

    要做两件事：
      1. 删 MySQL 记录（messages 表有外键级联，消息会自动一起删）
      2. 删 Redis 里对应的对话记忆，否则会留下永远没人用的垃圾 key
    """
    session_id = conv.session_id
    # 先记下这条会话对应的上传文件，删库后一起清理磁盘文件
    stored_names = db.scalars(
        select(Attachment.stored_name)
        .join(Message, Attachment.message_id == Message.id)
        .where(Message.conversation_id == conv.id)
    ).all()

    db.delete(conv)
    db.commit()

    # Redis 清理失败不影响删除结果，所以放在 commit 之后
    clear_session_history(session_id)
    for stored_name in stored_names:
        (UPLOAD_DIR / stored_name).unlink(missing_ok=True)

    return {"ok": True}


@router.get(
    "/conversations/{conv_id}/messages",
    response_model=list[MessageOut],
    summary="会话的历史消息",
)
def list_messages(
    conv: Conversation = Depends(get_owned_conversation),
    db: Session = Depends(get_db),
) -> list[Message]:
    """打开某个会话时，用它把聊天记录恢复到界面上"""
    return list(
        db.scalars(
            select(Message)
            .options(selectinload(Message.attachments))
            .where(Message.conversation_id == conv.id)
            .order_by(Message.id.asc())
        ).all()
    )


# ============================================================
#  对话（SSE 流式）
# ============================================================
@router.post("/chat/stream", summary="发送消息（SSE 流式返回）")
async def chat_stream(
    payload: ChatReq,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> StreamingResponse:
    """
    发一条消息给大模型，用 SSE 把回复一个字一个字推回来。

    返回的事件类型：
        start  流开始
        token  一段文字
        title  会话标题被自动更新了
        done   正常结束
        error  出错了
        最后还会发一条 [DONE] 作为结束标记
    """
    # 先把需要的数据取出来存成普通变量。
    # 因为下面返回的是流式响应，等生成器开始跑的时候，
    # 请求作用域的数据库 session 可能已经被 FastAPI 关掉了。
    conv_id = payload.conversation_id
    conv = db.scalar(
        select(Conversation).where(
            Conversation.id == conv_id,
            Conversation.user_id == current_user.id,
        )
    )
    if conv is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="会话不存在")

    session_id = conv.session_id
    user_message = payload.message

    # 附件必须在发送前属于当前用户且“还没被任何消息使用”，防止拿别人的 id 或重复绑定。
    attachment_ids = list(dict.fromkeys(payload.attachments))
    attachment_names: list[str] = []
    if attachment_ids:
        attachments = db.scalars(
            select(Attachment).where(
                Attachment.id.in_(attachment_ids),
                Attachment.user_id == current_user.id,
                Attachment.message_id.is_(None),
            )
        ).all()
        by_id = {a.id: a.original_name for a in attachments}
        if len(by_id) != len(attachment_ids):
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="附件不存在、已被使用或不属于当前用户",
            )
        attachment_names = [by_id[i] for i in attachment_ids]

    # 让大模型知道这一轮带了哪些附件；目前把文件名作为文字上下文提供。
    llm_input = user_message
    if attachment_names:
        llm_input += "\n\n[用户上传的附件：" + "、".join(attachment_names) + "]"

    async def event_generator() -> AsyncIterator[str]:
        # 1) 用户消息先落库，保证即使模型挂了，聊天记录里也有这条
        try:
            await run_in_threadpool(
                _save_message, conv_id, "user", user_message, attachment_ids
            )
        except Exception as exc:  # noqa: BLE001
            logger.exception("保存用户消息失败")
            yield sse({"type": "error", "message": "保存消息失败，请重试"})
            return

        yield sse({"type": "start", "conversation_id": conv_id})

        # 2) 流式调用大模型
        reply_parts: list[str] = []
        try:
            async for chunk in stream_chat(session_id, llm_input):
                reply_parts.append(chunk)
                yield sse({"type": "token", "content": chunk})
        except asyncio.CancelledError:
            # 客户端主动断开，不该当成错误
            logger.info(f"客户端断开 SSE 连接 conversation_id={conv_id}")
            raise
        except Exception as exc:  # noqa: BLE001
            yield sse({"type": "error", "message": _friendly_error(exc)})
            return

        reply = "".join(reply_parts)
        if not reply:
            yield sse({"type": "error", "message": "大模型没有返回内容，请重试"})
            return

        # 3) AI 回复落库 + 更新会话活跃时间（可能顺带自动改标题）
        try:
            message_id = await run_in_threadpool(_save_message, conv_id, "assistant", reply)
            new_title = await run_in_threadpool(_touch_and_maybe_title, conv_id, user_message)
        except Exception as exc:  # noqa: BLE001
            logger.exception("保存 AI 回复失败")
            yield sse({"type": "error", "message": "回复已生成但保存失败"})
            return

        if new_title:
            yield sse({"type": "title", "title": new_title})

        yield sse({"type": "done", "message_id": message_id})
        yield "data: [DONE]\n\n"

    return StreamingResponse(event_generator(), media_type="text/event-stream", headers=SSE_HEADERS)
