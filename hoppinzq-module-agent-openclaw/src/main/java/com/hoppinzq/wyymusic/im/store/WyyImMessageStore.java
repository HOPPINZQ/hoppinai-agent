package com.hoppinzq.wyymusic.im.store;

import com.hoppinzq.wyymusic.im.model.ImMessage;

import java.util.List;

/**
 * 网易云私信留档的读写口。
 *
 * <p>抽成接口是为了可替换、可测试：生产用 PostgreSQL 实现（{@link DbWyyImMessageStore}），
 * 单元测试用内存实现——私信逻辑的测试不应该依赖一个数据库。
 *
 * @author hoppinzq
 */
public interface WyyImMessageStore {

    String DIRECTION_IN = "in";
    String DIRECTION_OUT_TEXT = "out_text";
    String DIRECTION_OUT_SONG = "out_song";

    String STATUS_PENDING = "pending";
    String STATUS_REPLIED = "replied";
    String STATUS_SKIPPED = "skipped";
    String STATUS_EXPIRED = "expired";
    String STATUS_SENT = "sent";
    String STATUS_DRY_RUN = "dry_run";

    /**
     * 收到的私信入库（按 msg_key 幂等：同一条消息重复拉取不会重复入库，也不会改动已有状态）。
     * <p>history 拉回的全量里混着自己发出的消息——那些不属于收件留档，实现应跳过
     * （{@code fromSelf=true} 的不入库；自己发出的留档由发送路径负责）。
     */
    void saveIncoming(long peerUid, List<ImMessage> messages);

    /** 发出的回复入库 */
    void saveOutgoing(String direction, long peerUid, String content, Long songId, String songName,
                      boolean dryRun, String sessionId);

    /**
     * 这条收到的私信是否已经处理过（已回复 / 已跳过 / 已过期）。
     * <p>查询失败时返回 true——宁可这一轮漏回，也不能因为查不到状态而重复打扰对方。
     */
    boolean isHandled(String msgKey);

    /** 标记一条收到的私信的处理状态；它若还没有对应行（入库曾失败）则补一条 */
    void markHandled(long peerUid, String msgKey, String status);

    /** 某个会话最近的留档，按消息时间倒序 */
    List<WyyImMessage> listByPeer(long peerUid, int limit);
}
