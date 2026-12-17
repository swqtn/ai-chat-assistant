"""文件 / 图片上传路由。

上传成功后先在 attachments 表里保留一条「未绑定消息」的记录，
发送聊天消息时再把附件 id 一起提交，由 chat 路由绑定到用户消息上。
"""

import mimetypes
import uuid
from pathlib import Path

from fastapi import APIRouter, Depends, File, HTTPException, UploadFile, status
from sqlalchemy.orm import Session

from backend.config import BASE_DIR
from backend.database import get_db
from backend.models import Attachment, User
from backend.schemas import AttachmentOut
from backend.security import get_current_user

router = APIRouter(prefix="/api/uploads", tags=["附件"])

UPLOAD_DIR = BASE_DIR / "uploads"
UPLOAD_DIR.mkdir(parents=True, exist_ok=True)

MAX_UPLOAD_BYTES = 10 * 1024 * 1024  # 单个文件 10MB
CHUNK_SIZE = 1024 * 1024

ALLOWED_EXTENSIONS = {
    # 图片
    ".jpg", ".jpeg", ".png", ".gif", ".webp",
    # 常见文档
    ".pdf", ".txt", ".md", ".csv", ".json",
    ".doc", ".docx", ".xls", ".xlsx", ".ppt", ".pptx",
    ".zip",
}


@router.post(
    "",
    response_model=AttachmentOut,
    summary="上传图片或文件（返回附件 id 和访问地址）",
    status_code=status.HTTP_201_CREATED,
)
async def upload_file(
    file: UploadFile = File(...),
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> Attachment:
    raw_name = file.filename or ""
    safe_name = Path(raw_name).name.strip()
    if not safe_name:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="文件名不能为空")

    ext = Path(safe_name).suffix.lower()
    if ext not in ALLOWED_EXTENSIONS:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="不支持的文件类型，仅支持图片、PDF、Office 文档、txt/csv/json/zip",
        )

    if len(safe_name) > 255:
        safe_name = safe_name[:240] + ext
    stored_name = f"{uuid.uuid4().hex}{ext}"
    target = UPLOAD_DIR / stored_name
    size = 0
    try:
        with target.open("wb") as out:
            while True:
                chunk = await file.read(CHUNK_SIZE)
                if not chunk:
                    break
                size += len(chunk)
                if size > MAX_UPLOAD_BYTES:
                    raise HTTPException(
                        status_code=status.HTTP_413_REQUEST_ENTITY_TOO_LARGE,
                        detail="单个文件不能超过 10MB",
                    )
                out.write(chunk)
    except HTTPException:
        target.unlink(missing_ok=True)
        raise
    except Exception as exc:  # noqa: BLE001
        target.unlink(missing_ok=True)
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="文件保存失败，请稍后重试",
        ) from exc
    finally:
        await file.close()

    if size == 0:
        target.unlink(missing_ok=True)
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="不能上传空文件")

    mime_type = mimetypes.guess_type(safe_name)[0] or "application/octet-stream"
    attachment = Attachment(
        user_id=current_user.id,
        original_name=safe_name,
        stored_name=stored_name,
        mime_type=mime_type,
        size=size,
        url=f"/uploads/{stored_name}",
    )
    db.add(attachment)
    db.commit()
    db.refresh(attachment)
    return attachment
