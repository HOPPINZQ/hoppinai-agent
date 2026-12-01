package com.hoppinzq.wyymusic.im.service;

import com.hoppinzq.wyymusic.im.WyyImProperties;
import com.hoppinzq.wyymusic.im.model.ImConversation;

import java.util.LinkedHashSet;
import java.util.List;
import java.util.Locale;
import java.util.Set;

/**
 * 网易云私信机器人辨别。
 *
 * <p>两层判定（历史上这份逻辑在 WyyImService 与 WyyImCapability 里各有一份，此处收拢为唯一定义）：
 * <ul>
 *   <li><b>会话级</b> {@link #isBot(ImConversation, WyyImProperties)}：uid 黑名单（如网易云小秘书 9003）、
 *       昵称命中关键词（机器人/客服/官方…）——决定自动回复是否跳过该会话；</li>
 *   <li><b>消息级</b> {@link #spamReason(String)}：正文命中推广特征词（加微信、返利、外部链接…）——
 *       单条消息即使来自正常昵称也可能是机器人营销，控制台逐条标注。</li>
 * </ul>
 * 判定是启发式的：宁可标注错误让人复核，也不把营销号放进回复白名单。
 *
 * @author hoppinzq
 */
public final class WyyBotDetector {

    /** 推广/营销特征词（小写匹配；命中即标注疑似机器人） */
    private static final List<String> SPAM_KEYWORDS = List.of(
            "加微信", "加微信好友", "加v", "+v", "vx:", "vx号", "weixin", "微信公众号",
            "红包", "返利", "刷单", "兼职", "代充", "卖号", "收号", "推广", "接单",
            "博彩", "下注", "http://", "https://", "www.", ".com/", ".cn/", ".top/", ".xyz/",
            "诚邀", "调研", "问卷", "邀请您", "邀请你", "抽奖活动", "系统通知", "官方通知");

    private WyyBotDetector() {
    }

    /** 会话级判定：uid 黑名单或昵称命中关键词 */
    public static boolean isBot(ImConversation conversation, WyyImProperties properties) {
        List<Long> botIds = properties.getBotUserIds();
        if (botIds != null && botIds.contains(conversation.getUserId())) {
            return true;
        }
        String nickname = conversation.getNickname();
        List<String> keywords = properties.getBotNicknameKeywords();
        if (nickname == null || keywords == null) {
            return false;
        }
        String lower = nickname.toLowerCase(Locale.ROOT);
        for (String keyword : keywords) {
            if (keyword != null && !keyword.isBlank() && lower.contains(keyword.toLowerCase(Locale.ROOT))) {
                return true;
            }
        }
        return false;
    }

    /**
     * 消息级判定：正文命中推广特征词。
     *
     * @return null = 未命中；非 null = 命中的特征词集合（格式化为标注文案）
     */
    public static String spamReason(String text) {
        if (text == null || text.isBlank()) {
            return null;
        }
        String lower = text.toLowerCase(Locale.ROOT);
        Set<String> hits = new LinkedHashSet<>();
        for (String keyword : SPAM_KEYWORDS) {
            if (lower.contains(keyword.toLowerCase(Locale.ROOT))) {
                hits.add(keyword);
                if (hits.size() >= 3) {
                    break; // 标注最多列 3 个命中词，够说明问题
                }
            }
        }
        return hits.isEmpty() ? null : "命中营销特征词: " + String.join("、", hits);
    }
}
