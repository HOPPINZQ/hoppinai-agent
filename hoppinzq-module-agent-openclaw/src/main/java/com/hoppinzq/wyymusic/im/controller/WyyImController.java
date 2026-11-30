package com.hoppinzq.wyymusic.im.controller;

import com.hoppinzq.wyymusic.im.WyyImProperties;
import com.hoppinzq.wyymusic.im.model.ImConversation;
import com.hoppinzq.wyymusic.im.model.ImMessage;
import com.hoppinzq.wyymusic.im.model.ImRunResult;
import com.hoppinzq.wyymusic.im.service.WyyImService;
import com.hoppinzq.wyymusic.im.store.WyyImMessage;
import com.hoppinzq.wyymusic.im.store.WyyImMessageStore;
import org.springframework.web.bind.annotation.CrossOrigin;
import org.springframework.web.bind.annotation.GetMapping;
import org.springframework.web.bind.annotation.PostMapping;
import org.springframework.web.bind.annotation.RequestMapping;
import org.springframework.web.bind.annotation.RequestParam;
import org.springframework.web.bind.annotation.RestController;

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

    public WyyImController(WyyImService wyyImService, WyyImProperties properties,
                           WyyImMessageStore messageStore) {
        this.wyyImService = wyyImService;
        this.properties = properties;
        this.messageStore = messageStore;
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
}