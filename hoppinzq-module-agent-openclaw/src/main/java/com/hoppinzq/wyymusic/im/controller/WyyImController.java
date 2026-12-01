package com.hoppinzq.wyymusic.im.controller;

import com.fasterxml.jackson.databind.JsonNode;
import com.fasterxml.jackson.databind.node.ObjectNode;
import com.hoppinzq.wyymusic.im.WyyImProperties;
import com.hoppinzq.wyymusic.im.model.ImConversation;
import com.hoppinzq.wyymusic.im.model.ImMessage;
import com.hoppinzq.wyymusic.im.model.ImRunResult;
import com.hoppinzq.wyymusic.im.service.WyyBotDetector;
import com.hoppinzq.wyymusic.im.service.WyyImClient;
import com.hoppinzq.wyymusic.im.service.WyyImService;
import com.hoppinzq.wyymusic.im.store.WyyImMessage;
import com.hoppinzq.wyymusic.im.store.WyyImMessageStore;
import com.hoppinzq.wyymusic.im.store.WyySettingStore;
import com.hoppinzq.wyymusic.service.WyyService;
import org.springframework.web.bind.annotation.CrossOrigin;
import org.springframework.web.bind.annotation.GetMapping;
import org.springframework.web.bind.annotation.PostMapping;
import org.springframework.web.bind.annotation.RequestBody;
import org.springframework.web.bind.annotation.RequestMapping;
import org.springframework.web.bind.annotation.RequestParam;
import org.springframework.web.bind.annotation.RestController;

import java.time.Instant;
import java.time.LocalDateTime;
import java.time.ZoneId;
import java.util.ArrayList;
import java.util.LinkedHashMap;
import java.util.List;
import java.util.Map;

/**
 * 网易云私信机器人调试接口。
 * <p>
 * 注意：/run 会真实发送私信，未开启 dryRun 时请谨慎调用。
 *
 * @author hoppinzq
 */
@RestController
@RequestMapping("/wyy/im")
@CrossOrigin(origins = "*")
public class WyyImController {

    private final WyyImService wyyImService;
    private final WyyImProperties properties;
    private final WyyImMessageStore messageStore;
    private final WyyService wyyService;
    private final WyyImClient wyyImClient;
    private final WyySettingStore settingStore;

    public WyyImController(WyyImService wyyImService, WyyImProperties properties,
                           WyyImMessageStore messageStore, WyyService wyyService,
                           WyyImClient wyyImClient, WyySettingStore settingStore) {
        this.wyyImService = wyyImService;
        this.properties = properties;
        this.messageStore = messageStore;
        this.wyyService = wyyService;
        this.wyyImClient = wyyImClient;
        this.settingStore = settingStore;
    }

    /**
     * 扫码登录第一步：生成登录二维码。
     *
     * @return key（轮询 check 用）与 qrimg（base64 dataURL，前端直接 &lt;img&gt; 展示）
     */
    @GetMapping("/login/qr")
    public Map<String, Object> loginQr() {
        com.fasterxml.jackson.databind.node.ObjectNode keyRoot = wyyService.loginQrKey();
        String key = firstText(keyRoot, "data", "unikey");
        com.fasterxml.jackson.databind.node.ObjectNode qrRoot = wyyService.loginQrCreate(key, true);
        String qrimg = firstText(qrRoot, "data", "qrimg");
        Map<String, Object> result = new LinkedHashMap<>();
        result.put("key", key);
        result.put("qrimg", qrimg);
        return result;
    }

    /**
     * 扫码登录第二步：轮询扫码状态。
     * <p>code 语义（NeteaseCloudMusicApi）：800 二维码过期，801 等待扫码，802 已扫码待确认，
     * 803 授权成功（响应携带 cookie）。803 时自动应用 cookie：更新 WyyService（立即生效）、
     * 重置 WyyImClient 的账号缓存、写回 properties 并持久化到 wyy_setting（重启后仍有效）。
     */
    @GetMapping("/login/check")
    public Map<String, Object> loginCheck(@RequestParam("key") String key) {
        com.fasterxml.jackson.databind.node.ObjectNode root = wyyService.loginQrCheck(key);
        int code = root.path("code").asInt(root.path("data").path("code").asInt(0));
        String message = root.path("message").asText(root.path("data").path("message").asText(""));
        Map<String, Object> result = new LinkedHashMap<>();
        result.put("code", code);
        result.put("message", message);
        if (code == 803) {
            String cookie = root.path("cookie").asText(root.path("data").path("cookie").asText(""));
            if (cookie.isBlank()) {
                result.put("applied", false);
                result.put("message", message + "（响应中未携带 cookie，请检查 API 服务版本）");
                return result;
            }
            applyCookie(cookie);
            result.put("applied", true);
        }
        return result;
    }

    /**
     * 应用扫码得到的 cookie：803 回传的 Set-Cookie 原文<b>原样</b>保存与传递——
     * API 服务以 {@code ?cookie=} 查询参数解析它（见 AuthenticationInterceptor），清洗反而破坏。
     */
    private void applyCookie(String cookie) {
        if (cookie == null || cookie.isBlank()) {
            throw new IllegalStateException("cookie 为空，请检查 API 服务返回");
        }
        wyyService.setCookie(cookie);
        wyyImClient.resetLogin();
        properties.setCookie(cookie);
        settingStore.put(WyySettingStore.KEY_COOKIE, cookie);
    }

    /** 从响应节点取字段：先看 data 包装层，再兜底顶层（NeteaseCloudMusicApi 新旧版本结构不同） */
    private static String firstText(com.fasterxml.jackson.databind.node.ObjectNode root, String container, String field) {
        com.fasterxml.jackson.databind.JsonNode viaData = root.path(container).path(field);
        if (!viaData.isMissingNode() && !viaData.asText().isBlank()) {
            return viaData.asText();
        }
        return root.path(field).asText(null);
    }

    /**
     * 当前登录的网易云账号信息（昵称、头像、uid），供控制台展示。
     * <p>未登录 / cookie 失效 / 接口不可达时 loggedIn=false。
     */
    @GetMapping("/account")
    public Map<String, Object> account() {
        Map<String, String> info = wyyImClient.accountInfo();
        Map<String, Object> result = new LinkedHashMap<>();
        result.put("loggedIn", info != null);
        if (info != null) {
            result.putAll(info);
        }
        return result;
    }

    /**
     * 查看与某个用户的私信留档（数据库里的 wyy_im_message：收到的私信、发出的回复/歌曲及处理状态），
     * 按消息时间倒序。只读，不请求网易云接口。
     */
    @GetMapping("/messages")
    public List<WyyImMessage> messages(@RequestParam("uid") long uid,
                                       @RequestParam(value = "limit", defaultValue = "50") int limit) {
        return messageStore.listByPeer(uid, limit);
    }

    /**
     * 立即执行一轮：拉取会话 -> AI -> 回复（与定时任务逻辑一致）。
     */
    @PostMapping("/run")
    public ImRunResult run() {
        return wyyImService.runOnce();
    }

    /**
     * 查看会话列表（不发送消息）。
     */
    @GetMapping("/conversations")
    public List<ImConversation> conversations() {
        return wyyImService.listConversations();
    }

    /**
     * 查看与某个用户的聊天记录（不发送消息）。
     */
    @GetMapping("/history")
    public List<ImMessage> history(@RequestParam("uid") long uid) {
        return wyyImService.history(uid);
    }

    /**
     * 查看机器人配置与登录状态。
     */
    @GetMapping("/status")
    public Map<String, Object> status() {
        Map<String, Object> status = new LinkedHashMap<>();
        status.put("enabled", properties.isEnabled());
        status.put("agentAutoReply", properties.isAgentAutoReply());
        status.put("dryRun", properties.isDryRun());
        status.put("sendSong", properties.isSendSong());
        status.put("cookieConfigured", properties.getCookie() != null && !properties.getCookie().isBlank());
        status.put("baseUrl", properties.getBaseUrl());
        status.put("pollIntervalMs", properties.getPollIntervalMs());
        status.put("selfUid", wyyImService.selfUid());
        return status;
    }

    // ==================== 实时私信（含机器人标注）与发送 ====================

    /**
     * 与某个用户的实时私信对话（直接从网易云拉取），逐条做机器人判定：
     * <ul>
     *   <li>会话级（peerBot）：对方 uid 在黑名单 / 昵称命中关键词；</li>
     *   <li>消息级（bot/botReason）：正文命中推广特征词（加微信、返利、外部链接…）。</li>
     * </ul>
     * 判定是启发式的，供人工复核；自动回复的筛选规则与此一致（同一判定器）。
     */
    @GetMapping("/chat")
    public Map<String, Object> chat(@RequestParam("uid") long uid,
                                    @RequestParam(value = "limit", defaultValue = "30") int limit) {
        long selfUid = wyyImClient.resolveSelfUid();
        Map<String, Object> result = new LinkedHashMap<>();
        if (selfUid <= 0) {
            result.put("loggedIn", false);
            return result;
        }
        result.put("loggedIn", true);

        // 会话级判定：从会话列表找昵称做关键词判定；不在列表里的（如系统账号直接发消息）按 uid 黑名单兜底
        ImConversation conversation = null;
        for (ImConversation c : wyyImClient.listConversations(selfUid)) {
            if (c.getUserId() == uid) {
                conversation = c;
                break;
            }
        }
        boolean peerBot = properties.getBotUserIds() != null && properties.getBotUserIds().contains(uid);
        if (!peerBot && conversation != null) {
            peerBot = WyyBotDetector.isBot(conversation, properties);
        }
        result.put("peerBot", peerBot);
        result.put("peerNickname", conversation == null ? String.valueOf(uid) : conversation.getNickname());

        int size = Math.max(1, Math.min(limit, 100));
        List<ImMessage> history = wyyImClient.history(selfUid, uid);
        int from = Math.max(0, history.size() - size);
        List<Map<String, Object>> messages = new ArrayList<>();
        for (int i = from; i < history.size(); i++) {
            ImMessage msg = history.get(i);
            Map<String, Object> item = new LinkedHashMap<>();
            item.put("fromSelf", msg.isFromSelf());
            item.put("text", msg.getText());
            item.put("time", msg.getTime() > 0
                    ? LocalDateTime.ofInstant(Instant.ofEpochMilli(msg.getTime()), ZoneId.systemDefault()).toString()
                    : null);
            String reason = WyyBotDetector.spamReason(msg.getText());
            item.put("bot", reason != null);
            item.put("botReason", reason);
            messages.add(item);
        }
        result.put("messages", messages);
        return result;
    }

    /**
     * 向指定用户发送一条文本私信（真实发送；网关层会自动留档到 wyy_im_message）。
     */
    @PostMapping("/send")
    public Map<String, Object> send(@RequestBody Map<String, Object> body) {
        long uid = body.get("uid") instanceof Number n ? n.longValue() : 0L;
        String msg = body.get("msg") == null ? "" : body.get("msg").toString().trim();
        Map<String, Object> result = new LinkedHashMap<>();
        if (uid <= 0 || msg.isEmpty()) {
            result.put("success", false);
            result.put("message", "uid 与 msg 必填");
            return result;
        }
        boolean ok = wyyImClient.sendText(uid, msg);
        result.put("success", ok);
        result.put("message", ok ? "已发送给 uid=" + uid + "：" + msg
                : "发送失败（Cookie 失效或网易云接口不可用）");
        return result;
    }

    // ==================== 粉丝 / 歌单 ====================

    /**
     * 用户的粉丝列表（uid 缺省 = 当前登录账号），逐个标注会话级机器人判定。
     */
    @GetMapping("/followeds")
    public List<Map<String, Object>> followeds(@RequestParam(value = "uid", required = false) Long uid,
                                               @RequestParam(value = "limit", defaultValue = "50") int limit) {
        long selfUid = wyyImClient.resolveSelfUid();
        long target = uid != null && uid > 0 ? uid : selfUid;
        ObjectNode root = wyyService.getUserFolloweds(String.valueOf(target),
                Math.max(1, Math.min(limit, 100)), 0);
        List<Map<String, Object>> out = new ArrayList<>();
        for (JsonNode node : root.path("followeds")) {
            Map<String, Object> item = new LinkedHashMap<>();
            long userId = node.path("userId").asLong();
            String nickname = node.path("nickname").asText("");
            item.put("uid", userId);
            item.put("nickname", nickname);
            item.put("avatarUrl", textOrNull(node, "avatarUrl"));
            item.put("bot", WyyBotDetector.isBot(
                    ImConversation.builder().userId(userId).nickname(nickname).build(), properties));
            out.add(item);
        }
        return out;
    }

    /**
     * 用户创建/收藏的歌单（uid 缺省 = 当前登录账号）。
     */
    @GetMapping("/playlists")
    public List<Map<String, Object>> playlists(@RequestParam(value = "uid", required = false) Long uid,
                                               @RequestParam(value = "limit", defaultValue = "30") int limit) {
        long selfUid = wyyImClient.resolveSelfUid();
        long target = uid != null && uid > 0 ? uid : selfUid;
        ObjectNode root = wyyService.getUserPlaylist(String.valueOf(target),
                Math.max(1, Math.min(limit, 100)), 0);
        List<Map<String, Object>> out = new ArrayList<>();
        for (JsonNode node : root.path("playlist")) {
            Map<String, Object> item = new LinkedHashMap<>();
            item.put("id", node.path("id").asLong());
            item.put("name", node.path("name").asText(""));
            item.put("trackCount", node.path("trackCount").asInt());
            item.put("playCount", node.path("playCount").asLong());
            item.put("coverImgUrl", textOrNull(node, "coverImgUrl"));
            out.add(item);
        }
        return out;
    }

    private static String textOrNull(JsonNode node, String field) {
        JsonNode value = node.path(field);
        return value.isMissingNode() || value.isNull() ? null : value.asText();
    }
}