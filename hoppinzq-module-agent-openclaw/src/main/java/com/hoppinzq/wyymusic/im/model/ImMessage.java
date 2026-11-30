package com.hoppinzq.wyymusic.im.model;

import lombok.AllArgsConstructor;
import lombok.Builder;
import lombok.Data;
import lombok.NoArgsConstructor;

/**
 * 一条网易云私信。
 *
 * @author hoppinzq
 */
@Data
@Builder
@NoArgsConstructor
@AllArgsConstructor
public class ImMessage {

    /** 消息 id；接口不返回时为 0 */
    private long msgId;
    /** 是否由当前登录账号发出 */
    private boolean fromSelf;
    /** 发送者用户 id */
    private long senderId;
    /** 发送者昵称 */
    private String senderName;
    /** 消息正文；非文本消息为可读的占位描述 */
    private String text;
    /** 消息时间（毫秒时间戳） */
    private long time;
    /** 消息类型（接口原始 type 字段） */
    private int type;

    /**
     * 去重键：入库的唯一键，也是「这条消息处理过没有」的查询依据。
     * <p>有消息 id 时 {@code msg:<id>}；接口不返回 id 时退回「会话 + 时间 + 正文哈希」。
     * 入库与查重必须用同一个公式，所以放在模型上、只此一处。
     *
     * @param peerUid 对方用户 id（消息属于哪个会话）
     */
    public String dedupeKey(long peerUid) {
        if (msgId > 0) {
            return "msg:" + msgId;
        }
        String body = text == null ? "" : text;
        return "peer:" + peerUid + ":" + time + ":" + Integer.toHexString(body.hashCode());
    }
}