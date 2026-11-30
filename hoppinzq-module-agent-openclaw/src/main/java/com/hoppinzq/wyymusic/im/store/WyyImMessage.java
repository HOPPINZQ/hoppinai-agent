package com.hoppinzq.wyymusic.im.store;

import com.baomidou.mybatisplus.annotation.IdType;
import com.baomidou.mybatisplus.annotation.TableId;
import com.baomidou.mybatisplus.annotation.TableName;
import lombok.Data;

import java.time.LocalDateTime;

/**
 * 网易云私信留档：收到的私信 + 发出的回复/歌曲（表 wyy_im_message）。
 *
 * <p>一行两类含义，由 {@link #direction} 区分：
 * <ul>
 *   <li>{@code in} —— 收到的一条私信。{@link #status} 记录它的处理状态，同时也是去重依据：
 *       待处理的消息不会被重复回复，已回复/已跳过/已过期的不再处理。</li>
 *   <li>{@code out_text} / {@code out_song} —— 以登录账号发出的一条文本 / 一首歌曲。
 *       {@link #dryRun}=true 表示演练模式下只记录、未真正发送。</li>
 * </ul>
 *
 * @author hoppinzq
 */
@Data
@TableName("wyy_im_message")
public class WyyImMessage {

    @TableId(type = IdType.AUTO)
    private Long id;

    /** 去重键：msg:&lt;消息id&gt;；接口不返回 id 时为 peer:&lt;uid&gt;:&lt;时间&gt;:&lt;正文哈希&gt;（唯一索引） */
    private String msgKey;

    /** in / out_text / out_song */
    private String direction;

    /** 对方用户 id */
    private Long peerUid;

    /** 对方昵称 */
    private String peerNickname;

    /** 网易云消息 id（收到的私信才有） */
    private Long msgId;

    /** in：私信正文；out_text：发出的文本；out_song：随歌曲发送的一句话 */
    private String content;

    /** out_song：歌曲 id */
    private Long songId;

    /** out_song：歌曲名 */
    private String songName;

    /** 消息时间（in：对方发送时间；out：发送时间） */
    private LocalDateTime msgTime;

    /** in：pending / replied / skipped / expired；out：sent / dry_run */
    private String status;

    /** 是否演练模式（只记录、未真正发送） */
    private Boolean dryRun;

    /** out：产生这条回复的 agent 会话 id */
    private String sessionId;

    private LocalDateTime createdAt;
}
