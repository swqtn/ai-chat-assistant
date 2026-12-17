"""
FastAPI 应用入口。

启动方式（在 chat-boat 目录下）：
    python -m uvicorn backend.main:app --reload --port 8000

启动后：
    聊天界面    http://127.0.0.1:8000
    接口文档    http://127.0.0.1:8000/docs
"""

from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from loguru import logger
from sqlalchemy import text

from backend.config import BASE_DIR, settings
from backend.database import engine
from backend.routers import auth, chat, uploads
from backend.routers.uploads import UPLOAD_DIR

FRONTEND_DIR = BASE_DIR / "frontend"


@asynccontextmanager
async def lifespan(app: FastAPI):
    """
    应用启动 / 关闭时执行的钩子。

    启动时先探一下数据库通不通，把问题在启动阶段就暴露出来，
    总比用户点了登录才报错要好。
    """
    try:
        with engine.connect() as conn:
            conn.execute(text("SELECT 1"))
        logger.info("✅ MySQL 连接正常")
    except Exception as exc:  # noqa: BLE001
        logger.error("❌ 连不上 MySQL，请检查：")
        logger.error("   1. MySQL 服务启动了吗？  net start mysql")
        logger.error("   2. 数据库建了吗？        mysql -u root -p < sql/init.sql")
        logger.error("   3. .env 里的 DATABASE_URL 密码对吗？")
        logger.error(f"   原始错误：{exc}")

    logger.info(f"✅ 大模型：{settings.QWEN_MODEL}")
    logger.info(f"✅ 会话记忆 Redis：{settings.REDIS_URL}")
    logger.info(f"🌐 打开浏览器访问 http://{settings.HOST}:{settings.PORT}")
    yield


app = FastAPI(
    title="智能聊天应用系统",
    description="基于 LangChain + FastAPI 的智能聊天系统，支持多会话记忆、流式输出、修改密码与文件/图片上传",
    version="1.2.0",
    lifespan=lifespan,
)

# CORS。
# 正常情况下前端由本服务托管，属于同源请求，用不到 CORS。
# 这里留着是为了方便你单独用 VSCode Live Server 之类的方式调试前端。
# 注意不要写 allow_origins=["*"] 又开 allow_credentials=True，
# 浏览器会直接拒绝这种组合。
app.add_middleware(
    CORSMiddleware,
    allow_origins=[
        "http://127.0.0.1:8000",
        "http://localhost:8000",
        "http://127.0.0.1:5500",
        "http://localhost:5500",
    ],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# 注册路由
app.include_router(auth.router)
app.include_router(chat.router)
app.include_router(uploads.router)


# ---------- 静态文件（前端） ----------
# 把 css / js 目录挂载出去，index.html 里就能用 /css/xxx.css、/js/xxx.js 引用
app.mount("/css", StaticFiles(directory=FRONTEND_DIR / "css"), name="css")
app.mount("/js", StaticFiles(directory=FRONTEND_DIR / "js"), name="js")
# 上传的图片/文件通过随机文件名访问（/uploads/<uuid>.<ext>）
app.mount("/uploads", StaticFiles(directory=UPLOAD_DIR), name="uploads")


@app.get("/", include_in_schema=False)
def index() -> FileResponse:
    """访问根路径直接返回聊天界面"""
    return FileResponse(FRONTEND_DIR / "index.html")


@app.get("/health", tags=["系统"], summary="健康检查")
def health() -> dict:
    """用来快速确认服务和数据库是否正常"""
    db_ok = True
    try:
        with engine.connect() as conn:
            conn.execute(text("SELECT 1"))
    except Exception:  # noqa: BLE001
        db_ok = False
    return {"status": "ok", "database": "up" if db_ok else "down"}


if __name__ == "__main__":
    # 也支持直接 python -m backend.main 启动
    import uvicorn

    uvicorn.run("backend.main:app", host=settings.HOST, port=settings.PORT, reload=True)
