"""
数据库连接模块。

职责：
  1. 创建 SQLAlchemy 引擎（连接池）
  2. 提供 SessionLocal 会话工厂
  3. 定义所有 ORM 模型的基类 Base
  4. 提供 FastAPI 依赖 get_db()，给每个请求发一个数据库会话
"""

from sqlalchemy import create_engine
from sqlalchemy.orm import DeclarativeBase, sessionmaker

from backend.config import settings

# 创建引擎。
# 用的是同步驱动 PyMySQL，FastAPI 会把同步的路由函数自动丢到线程池执行，
# 所以不会阻塞事件循环。
engine = create_engine(
    settings.DATABASE_URL,
    echo=False,          # 想看 SQL 日志就改成 True，调试时很有用
    pool_pre_ping=True,  # 每次取连接前先 ping 一下，避免 MySQL 8 小时空闲断连
    pool_recycle=3600,   # 连接超过 1 小时就回收重建
    pool_size=10,        # 连接池常驻连接数
    max_overflow=20,     # 高峰期允许临时超出的连接数
)


# 会话工厂。expire_on_commit=False 让 commit 之后对象属性仍然可读，
# 否则返回响应时会触发额外的查询甚至报错。
SessionLocal = sessionmaker(
    bind=engine,
    autocommit=False,
    autoflush=False,
    expire_on_commit=False,
)


class Base(DeclarativeBase):
    """所有 ORM 模型的基类，见 models.py。"""


def get_db():
    """
    FastAPI 依赖：给每个请求发一个数据库会话，请求结束自动关闭。

    用法：
        @router.get("/xxx")
        def handler(db: Session = Depends(get_db)):
            ...
    """
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()
