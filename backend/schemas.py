"""
Pydantic 模型：定义前后端之间的数据结构。

分成两类：
  - xxxReq  前端发给后端的数据（会被校验）
  - xxxOut  后端返回给前端的数据（决定 JSON 长什么样）

好处：接口契约写在一处，FastAPI 会自动生成 Swagger 文档（/docs）。
"""

from datetime import datetime

from pydantic import BaseModel, ConfigDict, Field, field_validator

# bcrypt 只处理密码的前 72 个字节，超长部分会被丢弃
MAX_PASSWORD_BYTES = 72


# ============================================================
#  认证相关
# ============================================================
class UserRegisterReq(BaseModel):
    """注册请求"""

    username: str = Field(
        min_length=3,
        max_length=50,
        description="登录名，3~50 位，支持中英文、数字、下划线",
    )
    password: str = Field(min_length=6, max_length=72, description="密码，6 位以上")
    nickname: str | None = Field(default=None, max_length=50, description="昵称，不填就用用户名")

    @field_validator("username")
    @classmethod
    def username_no_blank(cls, v: str) -> str:
        v = v.strip()
        if not v:
            raise ValueError("用户名不能为空")
        if len(v) < 3:
            raise ValueError("用户名至少 3 位")
        if any(c.isspace() for c in v):
            raise ValueError("用户名不能包含空格")
        return v

    @field_validator("password")
    @classmethod
    def password_within_bcrypt_limit(cls, v: str) -> str:
        # 注意是「字节」不是「字符」：一个中文占 3 字节
        if len(v.encode("utf-8")) > MAX_PASSWORD_BYTES:
            raise ValueError(f"密码过长（bcrypt 上限 {MAX_PASSWORD_BYTES} 字节，中文约 24 个字）")
        return v


class UserLoginReq(BaseModel):
    """登录请求"""

    username: str
    password: str


class ChangePasswordReq(BaseModel):
    """修改密码请求"""

    old_password: str = Field(min_length=1, max_length=72, description="当前密码")
    new_password: str = Field(min_length=6, max_length=72, description="新密码，至少 6 位")

    @field_validator("new_password")
    @classmethod
    def new_password_within_bcrypt_limit(cls, v: str) -> str:
        if len(v.encode("utf-8")) > MAX_PASSWORD_BYTES:
            raise ValueError(f"密码过长（bcrypt 上限 {MAX_PASSWORD_BYTES} 字节，中文约 24 个字）")
        return v


class UserOut(BaseModel):
    """用户信息（返回给前端，绝不含密码字段）"""

    model_config = ConfigDict(from_attributes=True)

    id: int
    username: str
    nickname: str
    created_at: datetime


class TokenOut(BaseModel):
    """登录成功的响应"""

    access_token: str
    token_type: str = "bearer"
    user: UserOut


# ============================================================
#  会话相关
# ============================================================
class ConversationCreateReq(BaseModel):
    """新建会话"""

    title: str | None = Field(default=None, max_length=100, description="不填默认为「新对话」")


class ConversationRenameReq(BaseModel):
    """重命名会话"""

    title: str = Field(min_length=1, max_length=100)

    @field_validator("title")
    @classmethod
    def title_not_blank(cls, v: str) -> str:
        v = v.strip()
        if not v:
            raise ValueError("标题不能为空")
        return v


class ConversationOut(BaseModel):
    """会话基本信息"""

    model_config = ConfigDict(from_attributes=True)

    id: int
    title: str
    session_id: str
    created_at: datetime
    updated_at: datetime


class ConversationListItem(ConversationOut):
    """会话列表项，比 ConversationOut 多一个「最后一条消息」用于列表预览"""

    last_message: str | None = None


class AttachmentOut(BaseModel):
    """上传后的附件信息"""

    model_config = ConfigDict(from_attributes=True)

    id: int
    original_name: str
    mime_type: str
    size: int
    url: str


class MessageOut(BaseModel):
    """单条消息"""

    model_config = ConfigDict(from_attributes=True)

    id: int
    role: str
    content: str
    created_at: datetime
    attachments: list[AttachmentOut] = Field(default_factory=list)


# ============================================================
#  对话相关
# ============================================================
class ChatReq(BaseModel):
    """发送消息"""

    conversation_id: int
    message: str = Field(min_length=1, max_length=4000, description="用户输入的内容")
    attachments: list[int] = Field(
        default_factory=list,
        max_length=3,
        description="先通过 /api/uploads 上传得到的附件 id，最多 3 个",
    )

    @field_validator("message")
    @classmethod
    def message_not_blank(cls, v: str) -> str:
        v = v.strip()
        if not v:
            raise ValueError("消息不能为空")
        return v
