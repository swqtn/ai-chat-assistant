"""
安全模块：密码哈希 + JWT 签发校验 + 取当前用户的依赖。

设计说明（答辩可能被问）：
  1. 密码哈希直接用 bcrypt，**不用 passlib**。
     passlib 1.7.4 会去读 bcrypt.__about__.__version__，
     而 bcrypt >= 4.1 已经删掉了这个属性，一调用就抛
     AttributeError: module 'bcrypt' has no attribute '__about__'。
     绕开 passlib 直接调 bcrypt，完全没有这个问题。
  2. JWT 用 PyJWT（import jwt），比 python-jose 更轻、维护更活跃。
"""

from datetime import datetime, timedelta, timezone

import bcrypt
import jwt
from fastapi import Depends, HTTPException, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy.orm import Session

from backend.config import settings
from backend.database import get_db
from backend.models import User

MAX_PASSWORD_BYTES = 72


# ============================================================
#  密码哈希
# ============================================================
def hash_password(password: str) -> str:
    """
    把明文密码变成 bcrypt 哈希字符串（形如 $2b$12$...）。

    每次调用都会随机生成 salt，所以同一个密码两次哈希的结果不一样，
    这是正常的，也是安全的。
    """
    raw = password.encode("utf-8")
    if len(raw) > MAX_PASSWORD_BYTES:
        # 这里再兜一层，防止绕过 Pydantic 直接调用本函数
        raise ValueError(f"密码超过 {MAX_PASSWORD_BYTES} 字节，bcrypt 无法处理")
    return bcrypt.hashpw(raw, bcrypt.gensalt()).decode("utf-8")


def verify_password(password: str, password_hash: str) -> bool:
    """校验明文密码和数据库里的哈希是否匹配"""
    try:
        return bcrypt.checkpw(password.encode("utf-8"), password_hash.encode("utf-8"))
    except (ValueError, TypeError):
        # 哈希串格式不对等情况，一律当校验失败处理，不要抛出去
        return False


# ============================================================
#  JWT
# ============================================================
def create_access_token(user: User) -> str:
    """
    给用户签发一个 JWT。

    payload 里放：
      sub       用户 id（JWT 规范里主体标识固定叫 sub，且必须是字符串）
      username  用户名（方便调试时肉眼能看出来是谁）
      exp       过期时间，PyJWT 在解码时会自动校验
    """
    expire = datetime.now(timezone.utc) + timedelta(minutes=settings.JWT_EXPIRE_MINUTES)
    payload = {
        "sub": str(user.id),
        "username": user.username,
        "exp": expire,
        "iat": datetime.now(timezone.utc),
    }
    return jwt.encode(payload, settings.JWT_SECRET, algorithm=settings.JWT_ALGORITHM)


def decode_access_token(token: str) -> dict:
    """
    解码并校验 JWT。

    校验失败（过期、签名不对、被篡改）统一抛 401。
    """
    try:
        return jwt.decode(token, settings.JWT_SECRET, algorithms=[settings.JWT_ALGORITHM])
    except jwt.ExpiredSignatureError:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="登录已过期，请重新登录",
            headers={"WWW-Authenticate": "Bearer"},
        )
    except jwt.InvalidTokenError:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="无效的登录凭证，请重新登录",
            headers={"WWW-Authenticate": "Bearer"},
        )


# ============================================================
#  FastAPI 依赖
# ============================================================
# auto_error=False：没带 token 时不要直接抛默认的 403，
# 而是交给我们自己返回带中文提示的 401
bearer_scheme = HTTPBearer(auto_error=False)


def get_current_user(
    credentials: HTTPAuthorizationCredentials | None = Depends(bearer_scheme),
    db: Session = Depends(get_db),
) -> User:
    """
    从请求头 Authorization: Bearer <token> 里解析出当前登录用户。

    用法：
        @router.get("/xxx")
        def handler(current_user: User = Depends(get_current_user)):
            ...

    任何需要登录的接口，加上这个依赖就自动受保护了。
    """
    unauthorized = HTTPException(
        status_code=status.HTTP_401_UNAUTHORIZED,
        detail="请先登录",
        headers={"WWW-Authenticate": "Bearer"},
    )

    if credentials is None or not credentials.credentials:
        raise unauthorized

    payload = decode_access_token(credentials.credentials)

    user_id = payload.get("sub")
    if user_id is None:
        raise unauthorized

    try:
        user = db.get(User, int(user_id))
    except (TypeError, ValueError):
        raise unauthorized
    if user is None:
        # token 签名有效，但用户已经被删了
        raise unauthorized

    return user
