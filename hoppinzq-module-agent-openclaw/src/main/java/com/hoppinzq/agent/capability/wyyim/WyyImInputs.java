package com.hoppinzq.agent.capability.wyyim;

import com.fasterxml.jackson.annotation.JsonIgnoreProperties;
import lombok.Data;

/**
 * 网易云私信工具的入参。
 *
 * <p>{@code @JsonIgnoreProperties(ignoreUnknown = true)}：模型多传一个字段时不至于反序列化失败
 * （内核的 OBJECT_MAPPER 是默认配置，遇到未知字段会直接抛异常，工具调用就废了）。
 *
 * @author hoppinzq
 */
public final class WyyImInputs {

    private WyyImInputs() {
    }

    /** wyy_im_conversations */
    @Data
    @JsonIgnoreProperties(ignoreUnknown = true)
    public static class Conversations {
        /** 最多返回多少个会话 */
        private Integer limit;
    }

    /** wyy_im_history */
    @Data
    @JsonIgnoreProperties(ignoreUnknown = true)
    public static class History {
        /** 对方用户 id */
        private Long uid;
        /** 最多返回多少条消息 */
        private Integer limit;
    }

    /** wyy_search_song */
    @Data
    @JsonIgnoreProperties(ignoreUnknown = true)
    public static class SearchSong {
        /** 搜索关键词 */
        private String keywords;
        /** 返回数量 */
        private Integer limit;
    }

    /** wyy_send_text */
    @Data
    @JsonIgnoreProperties(ignoreUnknown = true)
    public static class SendText {
        /** 对方用户 id */
        private Long uid;
        /** 私信内容 */
        private String msg;
    }

    /** wyy_send_song */
    @Data
    @JsonIgnoreProperties(ignoreUnknown = true)
    public static class SendSong {
        /** 对方用户 id */
        private Long uid;
        /** 歌曲 id（与 keywords 二选一） */
        private Long songId;
        /** 搜歌关键词（songId 为空时使用） */
        private String keywords;
        /** 随歌曲发送的一句话 */
        private String msg;
    }

    /** wyy_im_skip */
    @Data
    @JsonIgnoreProperties(ignoreUnknown = true)
    public static class Skip {
        /** 对方用户 id */
        private Long uid;
        /** 跳过原因（仅用于日志） */
        private String reason;
    }
}
