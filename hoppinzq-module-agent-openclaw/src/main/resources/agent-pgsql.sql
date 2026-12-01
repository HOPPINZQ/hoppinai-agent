-- =====================================================================================
-- hoppinzq-module-agent-openclaw 的 PostgreSQL 表结构
-- 可重复执行：全部 IF NOT EXISTS，不会改动已存在的表。
--
--   chat_session / chat_message : 对话会话与消息（列名沿用原 MySQL 版，实体按 驼峰<->下划线 映射）
--   wyy_im_message              : 网易云私信留档（收到的私信 + 发出的回复/歌曲，同时承载去重状态）
--
-- 与原 MySQL 版的差异：
--   * 自增主键           : AUTO_INCREMENT -> bigserial
--   * updated_at 自动更新: PG 没有 ON UPDATE CURRENT_TIMESTAMP，改由 ChatSessionService 显式赋值
--   * token              : int -> bigint（实体字段是 Long）
-- =====================================================================================

CREATE TABLE IF NOT EXISTS chat_session (
    session_id  varchar(100) PRIMARY KEY,
    user_id     bigint       NOT NULL DEFAULT 1,
    title       varchar(255) DEFAULT '新会话',
    created_at  timestamp    DEFAULT CURRENT_TIMESTAMP,
    updated_at  timestamp    DEFAULT CURRENT_TIMESTAMP
);

COMMENT ON TABLE chat_session IS '对话会话';

CREATE TABLE IF NOT EXISTS chat_message (
    id            bigserial    PRIMARY KEY,
    user_id       bigint       NOT NULL DEFAULT 1,
    session_id    varchar(100) NOT NULL,
    role          varchar(50)  NOT NULL,
    token         bigint,
    content       text,
    message_order int          NOT NULL DEFAULT 1,
    created_at    timestamp    DEFAULT CURRENT_TIMESTAMP
);

COMMENT ON TABLE chat_message IS '对话消息（assistant 内容里的 <!--TOOL:{...}--> 是工具调用标记）';
COMMENT ON COLUMN chat_message.role IS 'user / assistant / tool';
COMMENT ON COLUMN chat_message.token IS '本次对话 token 消耗（输入+输出）';
COMMENT ON COLUMN chat_message.content IS '消息正文；assistant 消息用 <!--TOOL:json--> 内联工具调用记录';

CREATE INDEX IF NOT EXISTS idx_chat_message_session ON chat_message (session_id);
CREATE INDEX IF NOT EXISTS idx_chat_message_session_order ON chat_message (session_id, message_order);

CREATE TABLE IF NOT EXISTS wyy_im_message (
    id            bigserial     PRIMARY KEY,
    msg_key       varchar(160)  NOT NULL,
    direction     varchar(16)   NOT NULL,
    peer_uid      bigint        NOT NULL,
    peer_nickname varchar(128),
    msg_id        bigint,
    content       text,
    song_id       bigint,
    song_name     varchar(255),
    msg_time      timestamp,
    status        varchar(16)   NOT NULL DEFAULT 'pending',
    dry_run       boolean       NOT NULL DEFAULT false,
    session_id    varchar(100),
    created_at    timestamp     DEFAULT CURRENT_TIMESTAMP,
    CONSTRAINT uk_wyy_im_message_key UNIQUE (msg_key)
);

COMMENT ON TABLE wyy_im_message IS '网易云私信留档：收到的私信 + 发出的回复/歌曲';
COMMENT ON COLUMN wyy_im_message.msg_key IS '去重键：msg:<消息id>；接口不返回 id 时为 peer:<uid>:<时间>:<正文哈希>';
COMMENT ON COLUMN wyy_im_message.direction IS 'in=收到的私信  out_text=发出的文本  out_song=发出的歌曲';
COMMENT ON COLUMN wyy_im_message.status IS '仅 in 有效：pending=待处理  replied=已回复  skipped=已跳过  expired=超时未回';
COMMENT ON COLUMN wyy_im_message.dry_run IS '是否演练模式（只记录、未真正发送）';
COMMENT ON COLUMN wyy_im_message.session_id IS 'out 有效：产生这条回复的 agent 会话 id';

CREATE INDEX IF NOT EXISTS idx_wyy_im_message_peer ON wyy_im_message (peer_uid, msg_time);

-- 运行时可变配置（扫码登录拿到的 cookie 等）：yml 是启动期静态值，扫码在运行时产生新值，
-- 必须落库才能在重启后继续生效
CREATE TABLE IF NOT EXISTS wyy_setting (
    skey       varchar(100) PRIMARY KEY,
    svalue     text,
    updated_at timestamp DEFAULT CURRENT_TIMESTAMP
);

COMMENT ON TABLE wyy_setting IS '网易云私信运行时配置（扫码登录的 cookie 等）';
