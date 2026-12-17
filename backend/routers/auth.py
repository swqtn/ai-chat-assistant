"""
认证路由：注册 / 登录 / 获取当前用户。

统一前缀 /api/auth，在 main.py 里注册。
"""

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from backend.database import get_db
from backend.models import User
from backend.schemas import (
    ChangePasswordReq,
    TokenOut,
    UserLoginReq,
    UserOut,
    UserRegisterReq,
)
from backend.security import create_access_token, get_current_user, hash_password, verify_password

router = APIRouter(prefix="/api/auth", tags=["认证"])


@router.post("/register", response_model=UserOut, status_code=status.HTTP_201_CREATED, summary="注册")
def register(payload: UserRegisterReq, db: Session = Depends(get_db)) -> User:
    """
    注册新用户。

    - 用户名查重，重复返回 409
    - 密码用 bcrypt 哈希后入库，数据库里看不到明文
    """
    exists = db.scalar(select(User).where(User.username == payload.username))
    if exists:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="该用户名已被注册，换一个试试",
        )

    user = User(
        username=payload.username,
        password_hash=hash_password(payload.password),
        nickname=(payload.nickname or "").strip() or payload.username,
    )
    db.add(user)
    db.commit()
    db.refresh(user)
    return user


@router.post("/login", response_model=TokenOut, summary="登录")
def login(payload: UserLoginReq, db: Session = Depends(get_db)) -> TokenOut:
    """
    登录，成功后返回 JWT。

    前端拿到 access_token 后，存到 localStorage，
    之后每个请求都带 Authorization: Bearer <token>。
    """
    user = db.scalar(select(User).where(User.username == payload.username.strip()))

    # 注意：用户名不存在和密码错误返回同一个提示，
    # 避免别人靠错误信息猜出哪些用户名已注册。
    if user is None or not verify_password(payload.password, user.password_hash):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="用户名或密码错误",
        )

    return TokenOut(access_token=create_access_token(user), user=UserOut.model_validate(user))


@router.get("/me", response_model=UserOut, summary="获取当前登录用户")
def me(current_user: User = Depends(get_current_user)) -> User:
    """
    前端启动时调用，用来判断本地存的 token 还有没有效。
    返回 401 就说明要重新登录。
    """
    return current_user


@router.post("/change-password", summary="修改当前用户密码")
def change_password(
    payload: ChangePasswordReq,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> dict:
    """
    校验当前密码后更新为新密码。

    修改成功后前端会要求重新登录；这里同时拒绝与旧密码相同的输入，
    避免用户误操作。
    """
    if not verify_password(payload.old_password, current_user.password_hash):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="当前密码不正确",
        )
    if payload.old_password == payload.new_password:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="新密码不能与当前密码相同",
        )

    current_user.password_hash = hash_password(payload.new_password)
    db.add(current_user)
    db.commit()
    return {"ok": True, "message": "密码修改成功，请重新登录"}
