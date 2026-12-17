"""
一键建库建表脚本。

作用等同于手动执行 sql/init.sql，但不用打开 Navicat。
它会读取 .env 里的 DATABASE_URL，自动建好数据库和四张表。

用法（在 chat-boat 目录下）：
    python init_db.py

前提：MySQL 服务已经启动（net start mysql）。
"""

import sys

from sqlalchemy import create_engine, text
from sqlalchemy.engine import URL, make_url

from backend.config import settings
from backend.database import Base

# 这行看着「没用」，但绝对不能删：
# 必须先导入 models，Base.metadata 里才会登记上四张表，
# 否则 create_all 会认为「没有任何表要建」，一声不响地什么都不做。
from backend import models  # noqa: F401


def main() -> int:
    url = make_url(settings.DATABASE_URL)
    db_name = url.database
    if not db_name:
        print("❌ .env 里的 DATABASE_URL 没有指定库名，形如 .../chat_boat?charset=utf8mb4")
        return 1

    # 建库这一步要连到 MySQL 服务器本身，而不是连到某个库，因为库现在还不存在。
    # 注意：这里不能用 url.set(database=None) —— 实测它在这个版本里是空操作
    # （SQLAlchemy 把 None 当成「这个参数没传」），库名并不会被去掉。
    # 所以用 URL.create() 显式重建一个不带 database 的连接串。
    server_url = URL.create(
        drivername=url.drivername,
        username=url.username,
        password=url.password,
        host=url.host,
        port=url.port,
        query=url.query,
    )

    print(f"→ 连接 MySQL: {server_url.render_as_string(hide_password=True)}")
    try:
        server_engine = create_engine(server_url)
        with server_engine.begin() as conn:
            conn.execute(
                text(
                    f"CREATE DATABASE IF NOT EXISTS `{db_name}` "
                    "DEFAULT CHARACTER SET utf8mb4 COLLATE utf8mb4_unicode_ci"
                )
            )
        print(f"✅ 数据库 `{db_name}` 已就绪（不存在则新建）")
    except Exception as exc:  # noqa: BLE001
        print(f"❌ 连接 MySQL 失败：{exc}")
        print("   请检查：")
        print("   1. MySQL 服务启动了吗？  net start mysql")
        print("   2. .env 里 DATABASE_URL 的用户名和密码对吗？")
        return 1

    # 建表
    try:
        Base.metadata.create_all(create_engine(settings.DATABASE_URL))
        print("✅ 数据表已就绪：users / conversations / messages / attachments")
    except Exception as exc:  # noqa: BLE001
        print(f"❌ 建表失败：{exc}")
        return 1

    # 列出实际的表，让结果看得见
    with create_engine(settings.DATABASE_URL).connect() as conn:
        rows = conn.execute(text("SHOW TABLES")).fetchall()
    print("→ 当前库里的表：" + ", ".join(r[0] for r in rows))

    print("\n🎉 初始化完成，可以启动服务了：")
    print("   python -m uvicorn backend.main:app --reload --port 8000")
    return 0


if __name__ == "__main__":
    sys.exit(main())
