package com.hoppinzq.wyymusic.im.store;

import com.baomidou.mybatisplus.core.conditions.query.LambdaQueryWrapper;
import lombok.extern.slf4j.Slf4j;
import org.springframework.stereotype.Service;

import java.time.LocalDateTime;
import java.util.LinkedHashMap;
import java.util.Map;
import java.util.Set;

/**
 * wyy_setting 的读写（cookie 等运行时可变配置）。
 * <p>查询失败按「无值」返回：cookie 缺失只是功能不可用（日志已有提示），不该让启动失败。
 *
 * @author hoppinzq
 */
@Slf4j
@Service
public class WyySettingStore {

    /** 扫码登录得到的 cookie 的存储键（与 yml 配置项同名，便于对账） */
    public static final String KEY_COOKIE = "wyy.im.cookie";

    private final WyySettingMapper mapper;

    public WyySettingStore(WyySettingMapper mapper) {
        this.mapper = mapper;
    }

    /** 读一个配置值；不存在或查询失败返回 null */
    public String get(String key) {
        try {
            WyySetting row = mapper.selectOne(new LambdaQueryWrapper<WyySetting>()
                    .eq(WyySetting::getSkey, key));
            return row == null ? null : row.getSvalue();
        } catch (Exception e) {
            log.warn("[wyy-im] 读取配置失败 key={}: {}", key, e.getMessage());
            return null;
        }
    }

    /** 写/更新一个配置值（upsert）；失败只记日志——cookie 没存上意味着重启后要重新扫码 */
    public void put(String key, String value) {
        try {
            WyySetting row = mapper.selectOne(new LambdaQueryWrapper<WyySetting>()
                    .eq(WyySetting::getSkey, key));
            if (row == null) {
                row = new WyySetting();
                row.setSkey(key);
                row.setSvalue(value);
                row.setUpdatedAt(LocalDateTime.now());
                mapper.insert(row);
            } else {
                row.setSvalue(value);
                row.setUpdatedAt(LocalDateTime.now());
                mapper.updateById(row);
            }
        } catch (Exception e) {
            log.error("[wyy-im] 保存配置失败（重启后需要重新扫码）key={}", key, e);
        }
    }
}
