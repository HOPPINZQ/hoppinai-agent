package com.hoppinzq.wyymusic.im.store;

import com.baomidou.mybatisplus.core.conditions.query.LambdaQueryWrapper;
import com.hoppinzq.wyymusic.im.model.ImMessage;
import lombok.extern.slf4j.Slf4j;
import org.springframework.dao.DuplicateKeyException;
import org.springframework.stereotype.Service;

import java.time.Instant;
import java.time.LocalDateTime;
import java.time.ZoneId;
import java.util.HashSet;
import java.util.LinkedHashMap;
import java.util.List;
import java.util.Map;
import java.util.Set;

/**
 * {@link WyyImMessageStore} 的 PostgreSQL 实现（MyBatis-Plus）。
 *
 * @author hoppinzq
 */
@Slf4j
@Service
public class DbWyyImMessageStore implements WyyImMessageStore {

    private final WyyImMessageMapper mapper;

    public DbWyyImMessageStore(WyyImMessageMapper mapper) {
        this.mapper = mapper;
    }

    @Override
    public void saveIncoming(long peerUid, List<ImMessage> messages) {
        if (messages == null || messages.isEmpty()) {
            return;
        }
        // 只存「对方发来的」：history 拉回的全量里混着自己发出的消息，那些不属于收件留档
        Map<String, ImMessage> unseen = new LinkedHashMap<>();
        for (ImMessage message : messages) {
            if (message != null && !message.isFromSelf()) {
                unseen.putIfAbsent(message.dedupeKey(peerUid), message);
            }
        }
        if (unseen.isEmpty()) {
            return;
        }
        // 一次查清哪些已经入库（msg_key 有唯一索引），只补缺的——每次轮询都会重复拉到最近 N 条历史
        Set<String> existing = new HashSet<>();
        List<WyyImMessage> found = mapper.selectList(new LambdaQueryWrapper<WyyImMessage>()
                .select(WyyImMessage::getMsgKey)
                .in(WyyImMessage::getMsgKey, unseen.keySet()));
        for (WyyImMessage row : found) {
            existing.add(row.getMsgKey());
        }

        LocalDateTime now = LocalDateTime.now();
        for (Map.Entry<String, ImMessage> entry : unseen.entrySet()) {
            if (existing.contains(entry.getKey())) {
                continue;
            }
            ImMessage message = entry.getValue();
            WyyImMessage row = new WyyImMessage();
            row.setMsgKey(entry.getKey());
            row.setDirection(DIRECTION_IN);
            row.setPeerUid(peerUid);
            row.setPeerNickname(blankToNull(message.getSenderName()));
            row.setMsgId(message.getMsgId() > 0 ? message.getMsgId() : null);
            row.setContent(message.getText());
            row.setMsgTime(message.getTime() > 0 ? toLocalDateTime(message.getTime()) : null);
            row.setStatus(STATUS_PENDING);
            row.setDryRun(false);
            row.setCreatedAt(now);
            mapper.insert(row);
        }
    }

    @Override
    public void saveOutgoing(String direction, long peerUid, String content, Long songId, String songName,
                             boolean dryRun, String sessionId) {
        LocalDateTime now = LocalDateTime.now();
        WyyImMessage row = new WyyImMessage();
        row.setMsgKey("out:" + direction + ":" + peerUid + ":" + System.nanoTime());
        row.setDirection(direction);
        row.setPeerUid(peerUid);
        row.setContent(content);
        row.setSongId(songId);
        row.setSongName(blankToNull(songName));
        row.setMsgTime(now);
        row.setStatus(dryRun ? STATUS_DRY_RUN : STATUS_SENT);
        row.setDryRun(dryRun);
        row.setSessionId(sessionId);
        row.setCreatedAt(now);
        mapper.insert(row);
    }

    @Override
    public boolean isHandled(String msgKey) {
        try {
            WyyImMessage row = mapper.selectOne(new LambdaQueryWrapper<WyyImMessage>()
                    .select(WyyImMessage::getStatus)
                    .eq(WyyImMessage::getMsgKey, msgKey));
            return row != null && !STATUS_PENDING.equals(row.getStatus());
        } catch (Exception e) {
            log.error("[wyy-im] 查询私信处理状态失败，按「已处理」处理以免重复回复: key={}", msgKey, e);
            return true;
        }
    }

    @Override
    public void markHandled(long peerUid, String msgKey, String status) {
        WyyImMessage patch = new WyyImMessage();
        patch.setStatus(status);
        int updated = mapper.update(patch, new LambdaQueryWrapper<WyyImMessage>()
                .eq(WyyImMessage::getMsgKey, msgKey));
        if (updated > 0) {
            return;
        }
        // 这条消息还没有对应行（例如当初入库失败）：补一条最小记录，保证「已处理」有处可查
        WyyImMessage row = new WyyImMessage();
        row.setMsgKey(msgKey);
        row.setDirection(DIRECTION_IN);
        row.setPeerUid(peerUid);
        row.setStatus(status);
        row.setDryRun(false);
        row.setCreatedAt(LocalDateTime.now());
        try {
            mapper.insert(row);
        } catch (DuplicateKeyException e) {
            // 并发下别的线程已经补上了，忽略
        }
    }

    @Override
    public List<WyyImMessage> listByPeer(long peerUid, int limit) {
        return mapper.selectList(new LambdaQueryWrapper<WyyImMessage>()
                .eq(WyyImMessage::getPeerUid, peerUid)
                .orderByDesc(WyyImMessage::getMsgTime, WyyImMessage::getId)
                .last("LIMIT " + Math.max(1, Math.min(limit, 500))));
    }

    private static LocalDateTime toLocalDateTime(long epochMillis) {
        return LocalDateTime.ofInstant(Instant.ofEpochMilli(epochMillis), ZoneId.systemDefault());
    }

    private static String blankToNull(String text) {
        return text == null || text.isBlank() ? null : text;
    }
}
