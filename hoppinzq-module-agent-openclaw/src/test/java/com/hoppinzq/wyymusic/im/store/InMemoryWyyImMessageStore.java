package com.hoppinzq.wyymusic.im.store;

import com.hoppinzq.wyymusic.im.model.ImMessage;

import java.time.Instant;
import java.time.LocalDateTime;
import java.util.ArrayList;
import java.util.Collections;
import java.util.Comparator;
import java.util.List;

/**
 * {@link WyyImMessageStore} 的内存实现（测试替身）：语义与 PostgreSQL 实现保持一致——
 * 按 msg_key 幂等、状态可改查、查询失败按「已处理」。
 *
 * @author hoppinzq
 */
public class InMemoryWyyImMessageStore implements WyyImMessageStore {

    public final List<WyyImMessage> rows = Collections.synchronizedList(new ArrayList<>());

    /** 置 true：模拟数据库不可用（查询与写入都抛异常） */
    public volatile boolean down;

    private long seq = 1000;

    private WyyImMessage find(String msgKey) {
        synchronized (rows) {
            for (WyyImMessage row : rows) {
                if (row.getMsgKey().equals(msgKey)) {
                    return row;
                }
            }
            return null;
        }
    }

    private WyyImMessage row(String msgKey, String direction, long peerUid, String status, boolean dryRun) {
        WyyImMessage row = new WyyImMessage();
        row.setId(++seq);
        row.setMsgKey(msgKey);
        row.setDirection(direction);
        row.setPeerUid(peerUid);
        row.setStatus(status);
        row.setDryRun(dryRun);
        row.setCreatedAt(LocalDateTime.now());
        return row;
    }

    @Override
    public void saveIncoming(long peerUid, List<ImMessage> messages) {
        if (down) {
            throw new IllegalStateException("database down");
        }
        for (ImMessage message : messages) {
            if (message.isFromSelf()) {
                continue; // 只存「对方发来的」，与 PostgreSQL 实现一致
            }
            String key = message.dedupeKey(peerUid);
            if (find(key) != null) {
                continue;
            }
            WyyImMessage row = row(key, DIRECTION_IN, peerUid, STATUS_PENDING, false);
            row.setPeerNickname(message.getSenderName());
            row.setMsgId(message.getMsgId() > 0 ? message.getMsgId() : null);
            row.setContent(message.getText());
            if (message.getTime() > 0) {
                row.setMsgTime(LocalDateTime.ofInstant(Instant.ofEpochMilli(message.getTime()),
                        java.time.ZoneId.systemDefault()));
            }
            rows.add(row);
        }
    }

    @Override
    public void saveOutgoing(String direction, long peerUid, String content, Long songId, String songName,
                             boolean dryRun, String sessionId) {
        if (down) {
            throw new IllegalStateException("database down");
        }
        WyyImMessage row = row("out:" + direction + ":" + peerUid + ":" + seq, direction, peerUid,
                dryRun ? STATUS_DRY_RUN : STATUS_SENT, dryRun);
        row.setContent(content);
        row.setSongId(songId);
        row.setSongName(songName);
        row.setMsgTime(LocalDateTime.now());
        row.setSessionId(sessionId);
        rows.add(row);
    }

    @Override
    public boolean isHandled(String msgKey) {
        if (down) {
            throw new IllegalStateException("database down");
        }
        WyyImMessage row = find(msgKey);
        return row != null && !STATUS_PENDING.equals(row.getStatus());
    }

    @Override
    public void markHandled(long peerUid, String msgKey, String status) {
        if (down) {
            throw new IllegalStateException("database down");
        }
        WyyImMessage row = find(msgKey);
        if (row == null) {
            row = row(msgKey, DIRECTION_IN, peerUid, status, false);
            rows.add(row);
            return;
        }
        row.setStatus(status);
    }

    @Override
    public List<WyyImMessage> listByPeer(long peerUid, int limit) {
        List<WyyImMessage> result = new ArrayList<>();
        synchronized (rows) {
            for (WyyImMessage row : rows) {
                if (row.getPeerUid() == peerUid) {
                    result.add(row);
                }
            }
        }
        result.sort(Comparator.comparing(WyyImMessage::getId).reversed());
        return result.size() > limit ? new ArrayList<>(result.subList(0, limit)) : result;
    }

    public List<WyyImMessage> byDirection(String direction) {
        List<WyyImMessage> result = new ArrayList<>();
        synchronized (rows) {
            for (WyyImMessage row : rows) {
                if (direction.equals(row.getDirection())) {
                    result.add(row);
                }
            }
        }
        return result;
    }
}
