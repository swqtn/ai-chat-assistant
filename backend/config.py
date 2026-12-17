"""
配置管理模块。

所有可变配置都放在项目根目录的 .env 里，代码里不写死任何密钥。
.env.example 是模板，复制一份改名成 .env 即可使用。
"""

from functools import lru_cache
from pathlib import Path

from pydantic_settings import BaseSettings, SettingsConfigDict

# 项目根目录（也就是 chat-boat/ 这一层）
BASE_DIR = Path(__file__).resolve().parent.parent


class Settings(BaseSettings):
    """
    读取 .env 得到全部配置。

    字段名和 .env 里的 key 一一对应，大小写不敏感。
    想加新配置：这里加一个字段，.env.example 里加一行说明即可。
    """

    model_config = SettingsConfigDict(
        # 用绝对路径，这样不管从哪个目录启动 uvicorn 都能找到 .env
        env_file=BASE_DIR / ".env",
        env_file_encoding="utf-8",
        case_sensitive=False,
        extra="ignore",  # .env 里多出来的键直接忽略，不报错
    )

    # ---------- 数据库 ----------
    # 形如 mysql+pymysql://root:密码@127.0.0.1:3306/chat_boat?charset=utf8mb4
    DATABASE_URL: str

    # ---------- Redis（存 LangChain 会话记忆） ----------
    REDIS_URL: str = "redis://127.0.0.1:6379"
    REDIS_TTL: int = 604800  # 秒，默认 7 天；0 表示永不过期
    # 每次最多把最近多少条消息喂给大模型（Redis 里仍然保留完整记录）。
    # 不限制的话，聊到几十轮之后 prompt 会越来越长，又慢又贵。
    # 40 条 = 20 轮问答。设成 0 表示不限制。
    MAX_HISTORY_MESSAGES: int = 40

    # ---------- 大模型（DeepSeek / 其他 OpenAI 兼容接口） ----------
    # 变量名 QWEN_* 是历史命名，保留是为了兼容已有 .env
    QWEN_API_KEY: str
    QWEN_BASE_URL: str = "https://api.deepseek.com/v1"
    QWEN_MODEL: str = "deepseek-chat"
    SYSTEM_PROMPT: str = "你是一个友好、耐心、思路清晰的 AI 助手。"

    # ---------- JWT ----------
    JWT_SECRET: str
    JWT_ALGORITHM: str = "HS256"
    JWT_EXPIRE_MINUTES: int = 10080  # 7 天

    # ---------- 服务 ----------
    HOST: str = "127.0.0.1"
    PORT: int = 8000


@lru_cache
def get_settings() -> Settings:
    """
    带缓存的配置读取。

    lru_cache 保证整个进程只解析一次 .env，
    所以到处 import settings 也不会有性能问题。
    """
    return Settings()


# 全局单例，其它模块直接 from backend.config import settings 就能用
settings = get_settings()
