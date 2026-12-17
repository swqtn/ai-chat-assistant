-- ============================================================
--  智能聊天应用系统 —— 数据库初始化脚本
--  适用于 MySQL 8.x
--  用法：在 Navicat / 命令行里整体执行本文件即可
--      mysql -u root -p < sql/init.sql
-- ============================================================

-- 字符集必须是 utf8mb4，否则用户发 emoji 会报错
CREATE DATABASE IF NOT EXISTS chat_boat
    DEFAULT CHARACTER SET utf8mb4
    COLLATE utf8mb4_unicode_ci;

USE chat_boat;

-- ------------------------------------------------------------
-- 用户表
-- ------------------------------------------------------------
CREATE TABLE IF NOT EXISTS users (
    id            BIGINT       NOT NULL AUTO_INCREMENT,
    username      VARCHAR(50)  NOT NULL                COMMENT '登录名，唯一',
    password_hash VARCHAR(255) NOT NULL                COMMENT 'bcrypt 哈希，绝不存明文',
    nickname      VARCHAR(50)  NOT NULL                COMMENT '昵称，注册时可选，默认与用户名相同',
    created_at    DATETIME     NOT NULL DEFAULT CURRENT_TIMESTAMP,
    PRIMARY KEY (id),
    UNIQUE KEY uk_username (username)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COMMENT='用户表';

-- ------------------------------------------------------------
-- 会话表：一个用户可以有多个会话，这是「区分不同会话」的落库依据
-- ------------------------------------------------------------
CREATE TABLE IF NOT EXISTS conversations (
    id         BIGINT       NOT NULL AUTO_INCREMENT,
    user_id    BIGINT       NOT NULL                      COMMENT '所属用户',
    title      VARCHAR(100) NOT NULL DEFAULT '新对话'      COMMENT '会话标题',
    session_id VARCHAR(64)  NOT NULL                      COMMENT 'Redis 会话记忆的 key，uuid4().hex',
    created_at DATETIME     NOT NULL DEFAULT CURRENT_TIMESTAMP,
    updated_at DATETIME     NOT NULL DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP,
    PRIMARY KEY (id),
    UNIQUE KEY uk_session_id (session_id),
    -- 会话列表按「最近活跃」排序，这个联合索引正好覆盖
    KEY idx_user_updated (user_id, updated_at),
    CONSTRAINT fk_conv_user FOREIGN KEY (user_id)
        REFERENCES users (id) ON DELETE CASCADE
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COMMENT='会话表';

-- ------------------------------------------------------------
-- 消息表：完整聊天记录落库，刷新页面靠它恢复
-- ------------------------------------------------------------
CREATE TABLE IF NOT EXISTS messages (
    id              BIGINT      NOT NULL AUTO_INCREMENT,
    conversation_id BIGINT      NOT NULL                  COMMENT '所属会话',
    role            VARCHAR(16) NOT NULL                  COMMENT 'user 或 assistant',
    content         LONGTEXT    NOT NULL                  COMMENT '消息正文',
    created_at      DATETIME    NOT NULL DEFAULT CURRENT_TIMESTAMP,
    PRIMARY KEY (id),
    -- 按会话查历史，走这个联合索引
    KEY idx_conv_id (conversation_id, id),
    CONSTRAINT fk_msg_conv FOREIGN KEY (conversation_id)
        REFERENCES conversations (id) ON DELETE CASCADE
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COMMENT='消息表';

-- ------------------------------------------------------------
-- 附件表：保存用户上传的图片/文件，发送消息时绑定到 messages.id
-- ------------------------------------------------------------
CREATE TABLE IF NOT EXISTS attachments (
    id            BIGINT       NOT NULL AUTO_INCREMENT,
    user_id       BIGINT       NOT NULL                    COMMENT '上传者',
    message_id    BIGINT       NULL                        COMMENT '绑定的消息，未发送时为空',
    original_name VARCHAR(255) NOT NULL                    COMMENT '原始文件名',
    stored_name   VARCHAR(255) NOT NULL                    COMMENT '磁盘上的随机文件名',
    mime_type     VARCHAR(100) NOT NULL,
    size          BIGINT       NOT NULL                    COMMENT '文件字节数',
    url           VARCHAR(500) NOT NULL                    COMMENT '访问地址 /uploads/...',
    created_at    DATETIME     NOT NULL DEFAULT CURRENT_TIMESTAMP,
    PRIMARY KEY (id),
    UNIQUE KEY uk_stored_name (stored_name),
    KEY idx_attachment_message (message_id),
    KEY idx_attachment_user (user_id),
    CONSTRAINT fk_attachment_user FOREIGN KEY (user_id)
        REFERENCES users (id) ON DELETE CASCADE,
    CONSTRAINT fk_attachment_message FOREIGN KEY (message_id)
        REFERENCES messages (id) ON DELETE CASCADE
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COMMENT='聊天附件表';

-- ------------------------------------------------------------
-- 自检：四张表都建出来了吗
-- ------------------------------------------------------------
SELECT TABLE_NAME AS '已创建的表', TABLE_COMMENT AS '说明'
FROM information_schema.TABLES
WHERE TABLE_SCHEMA = 'chat_boat'
ORDER BY TABLE_NAME;
