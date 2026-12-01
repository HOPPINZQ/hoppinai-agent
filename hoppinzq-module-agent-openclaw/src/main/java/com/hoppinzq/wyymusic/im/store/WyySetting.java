package com.hoppinzq.wyymusic.im.store;

import com.baomidou.mybatisplus.annotation.TableId;
import com.baomidou.mybatisplus.annotation.TableName;
import lombok.Data;

import java.time.LocalDateTime;

/**
 * 网易云私信的运行时可变配置（表 wyy_setting，key/value）。
 * <p>目前存扫码登录拿到的 cookie（key = wyy.im.cookie）：yml 里的 cookie 是启动期静态值，
 * 扫码登录在运行时产生新 cookie，必须持久化才能在重启后继续生效。
 *
 * @author hoppinzq
 */
@Data
@TableName("wyy_setting")
public class WyySetting {

    @TableId
    private String skey;

    private String svalue;

    private LocalDateTime updatedAt;
}
