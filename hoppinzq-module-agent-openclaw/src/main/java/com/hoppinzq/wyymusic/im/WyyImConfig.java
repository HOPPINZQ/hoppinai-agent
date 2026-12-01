package com.hoppinzq.wyymusic.im;

import com.hoppinzq.wyymusic.im.store.WyySettingStore;
import com.hoppinzq.wyymusic.service.WyyService;
import org.springframework.context.annotation.Bean;
import org.springframework.context.annotation.Configuration;

import java.time.Duration;

/**
 * 私信机器人相关 Bean。
 *
 * <p>cookie 的来源优先级：yml 显式配置 &gt; wyy_setting 表（页面扫码登录持久化的值）。
 * 启动时把最终生效的 cookie 回填进 {@link WyyImProperties}——/wyy/im/status 的
 * cookieConfigured 展示与扫码登录的「换号检测」都以它为准。
 *
 * @author hoppinzq
 */
@Configuration
public class WyyImConfig {

    /**
     * 网易云 API 客户端。cookie 与 baseUrl 全部来自配置，方便本地/线上切换。
     */
    @Bean
    public WyyService wyyMusicApiService(WyyImProperties properties, WyySettingStore settingStore) {
        // yml 未配置 cookie 时，用上次扫码登录持久化的值（重启后不用重新扫码）。
        // 兜底清洗：历史版本存过未清洗的 Set-Cookie 原文
        if (isBlank(properties.getCookie())) {
            String persisted = settingStore.get(WyySettingStore.KEY_COOKIE);
            if (persisted != null && !persisted.isBlank()) {
                properties.setCookie(WyySettingStore.cleanCookie(persisted));
            }
        }
        Duration timeout = Duration.ofSeconds(Math.max(5, properties.getRequestTimeoutSeconds()));
        return new WyyService(properties.getCookie(), properties.getBaseUrl(), timeout);
    }

    private static boolean isBlank(String text) {
        return text == null || text.isBlank();
    }
}
