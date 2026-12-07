#!/usr/bin/env python3
"""把一章（课文片、绘本片的一集、纪录片或短视频）导出为带 .srt 字幕文件的 MP4 视频，供视频网站使用。

    uv run --with playwright --with numpy export.py ch12 --url http://localhost:8765/<book>/ --out OUT
    ... --fps 30 --height 1080 --link https://example.org/<book>/ch12/   # 课文片：片尾卡上的地址
    ... --lufs -14（声音响度；默认 -16，off：按混音原样）--to scene1（在这个 beat 后停下）

引擎把每一帧都画成 beat 时间的纯函数，所以帧是靠 seek 渲染的，不是录屏：视频精确，每次运行都一样。声音按页面播放的
方式混合：每个 beat 的 clip 从它的 `pre` 开始，纪录片（绘本片或纪录片）里还有 sfx() 音效（在场景结束时截断，因为换场
会让它们停止；铺底 { loop: true } 会反复铺到它的 `to` 或 beat 结束）以及 BGM 音轨，带交叉淡化、ducking 和
MUSIC_OFF。问题型 beat（小测与练习）会略过，然后视频结束在一张说明它们在互动课文里的卡片上（--link 加上它的地址；
这样的课文页面不播 music()，视频里也不播）；有互动时刻的纪录片（CHAPTER.film，例如读者开枪）会保留它们，每个都把
自己的画面保持 `hold` 秒（默认 1.5；场景的呼吸与眨眼继续，铺底继续播，音乐升到 70 %，与页面等待时一样），然后下一个
beat 像读者已经操作过一样继续。第四个槽位里 `video: false` 的 beat 会略过，`video: S` 的会在它时钟的 S 秒处结束，
声音和字幕也截在那里，不等待：只在页面上才成立的游戏（听音寻物停点、findWords）不会进视频。带 --link 且没有略过
问题型 beat 时（绘本片或纪录片，它们本来结束在自己的最后一场），会加一张 4 s 的卡片，只有标题和链接：纪录片不要加
--link。

响度：混音整平到 --lufs 整体响度（默认 -16，视频网站和手机不用怎么调高就能播；YouTube 会把更响的调到 -14），真峰值
低于 -1.5 dBTP，用一个增益和限制器，与 level.py 整平 clip 一样；运行会打印整平前后的响度以及最终 MP4 的响度。
--lufs off 保持页面播放的混音（绘本片大约 -19），只有会削波时才整体调低。

声音来自引擎自己的列表（sfx()、music()、MUSIC_OFF 与 MUSIC_UP_IN_PRE 作为 window 属性）。页面如果声明了自己的
SFX、引擎那种 BGM（列表；像 const BGM = .4 这样的数字是增益，不会藏起任何东西）、sfx()、music() 或 MUSIC_OFF
（旧书的声音播放器），就会把它们从引擎的列表里藏起来：运行会点名每个这样的全局变量，并说明那部分声音不在视频里。
奇数尺寸（竖屏 --height 720 宽是 405）会裁成偶数，H.264 需要。视频写到 OUT/chNN.tmp.mp4，完成后改名，所以失败的
运行不会动已有的 OUT/chNN.mp4。字幕输出为 OUT/chNN.srt，随视频一起上传；--captions 还会把它们烧进画面，与页面开着
字幕画的一样（它自己的字体、框和位置，外语行的字幕也一样），不用 ffmpeg 的字幕滤镜，因为很多 ffmpeg 构建没有
（Homebrew 的 ffmpeg 9 既没有 subtitles 也没有 drawtext）。--stems 还会写出 OUT/chNN.voice.wav、.effects.wav 与
.music.wav，每个都按页面播放、混音整平之前的电平：用来把铺底或音效对着人声测量。页面要而服务器缺的文件（一套布景、
一个纸偶、一张没拷进 site/ 的图片）会在画任何一帧之前停下运行，点名 beat 与 URL，与 check.py 一样。需要 ffmpeg；
先把站点用 HTTP 提供出来（端口或书路径不对时，运行会以一句普通消息停下）。页面加载、脚本或截图超过 --timeout 秒
（默认 120；忙的机器画得慢）会停下运行，消息里点名当时正在做的那一遍、beat 和帧，退出码 1。

竖屏片子（短视频）导出时会带上它的来源与 AI 插画标签（页面的 ?tags query），因为视频离开了给它们署名的页面；
--no-tags 会去掉。横版章节只有带 --query tags 时才显示它们。

速度：帧由 --jobs 个浏览器同时截（默认：CPU 线程数的一半，最多 8），帧 f 由浏览器 f % jobs 截，再按顺序写入。
浏览器会申请 GPU（没有 GPU 时 Chromium 回退到软件渲染），视频交给这台机器上第一个能用的硬件 H.264 编码器
（NVENC、Quick Sync、AMF、VideoToolbox），否则用 libx264；运行会打印用的是哪个。--mib 25 做出网站用的视频，
Cloudflare Pages 只托管到 25 MiB：用 libx264，比特率刚好把片长放进这个大小（实际会低 10-25 %），在给定大小下比
硬件编码器好看，而且单独跑时大约每秒 100 个竖屏帧，比浏览器画得快。视频超过 25 MiB 时运行会说明，--mib 留的比特率
太低、画面不够锐利时也会说明。
"""
import argparse, asyncio, functools, json, os, shutil, subprocess, sys, tempfile, unicodedata, wave
import numpy as np
from pathlib import Path
from playwright.async_api import async_playwright, TimeoutError as PlaywrightTimeout
from browsers import IMAGES_READY, answers, exe, missing
import level as lv

END_SECONDS = 4
PEAK = -1.5   # true-peak ceiling of a levelled mix, dBTP
BED_OVERLAP = .5   # as the engine's: a looping bed's next lay starts this long before the last one ends
FLAT = '#frame { border-radius: 0 !important; box-shadow: none !important; }'   # square corners in the video

END_CARD = """([link, asks]) => {
  const d = document.createElement('div');
  d.id = 'exportEnd';
  d.style.cssText = 'position:absolute;left:0;top:0;width:'+SW+'px;height:'+SH+'px;display:flex;flex-direction:column;' +
    'align-items:center;justify-content:center;gap:26px;background:var(--board,#1d2b27);color:var(--chalk,#ece8dc);' +
    'font-family:inherit;text-align:center;z-index:50';
  const kicker = translate('chapterNumber', { n: CHAPTER.label ?? CHAPTER.number });   // Arabic letters join: not spaced out
  d.innerHTML = `<div style="font-size:30px;opacity:.65;letter-spacing:${typeof isRTL === 'function' && isRTL(kicker) ? 0 : '.08em'};text-transform:uppercase">${kicker}</div>
    <div style="font-size:64px;font-weight:600;max-width:${SW - 300}px">${CHAPTER.title}</div>
    ${asks ? `<div style="font-size:34px;opacity:.85;margin-top:30px">${translate('checksInLesson')}</div>` : ''}
    ${link ? `<div style="font-size:30px;opacity:.65">${link}</div>` : ''}`;
  document.getElementById('frame').append(d);
}"""


RATE = 44100


def rtl_letter(c):
    return c.isalpha() and unicodedata.bidirectional(c) in ('R', 'AL')


def rtl_marked(text, rtl_film=False):
    """An .srt line whose first letter is Arabic or Hebrew, begun with a right-to-left mark (U+200F): many players lay
    out a subtitle left to right, and a line that starts or ends with a number, a Latin name or a stop then reads out
    of order. In a right-to-left film (rtl_film: most of its lines are) a line that a Latin word opens is marked too
    when its Arabic words are at least as many as its Latin ones, as the engine's isRTL decides: 'Newton قال ذلك' is
    an Arabic line, 'The word is كتاب.' is not. A line that already begins with a direction mark (U+200F or U+200E)
    and other lines are left as they are."""
    def mark(line):
        first = next((c for c in line if c.isalpha()), '')
        if not first or line[:1] in ('\u200f', '\u200e'):
            return line
        words = [w for w in line.split() if any(c.isalpha() for c in w)]
        rtl = sum(any(map(rtl_letter, w)) for w in words)
        return '\u200f' + line if rtl_letter(first) or rtl_film and rtl and 2 * rtl >= len(words) else line
    return '\n'.join(mark(line) for line in text.split('\n'))

# H.264 encoders, first that works wins; a listed hardware encoder can still fail (no such GPU), so each is tried
ENCODERS = [('h264_nvenc', ['-preset', 'p5', '-rc', 'vbr', '-cq', '20', '-b:v', '0']),
            ('h264_qsv', ['-global_quality', '20']),
            ('h264_amf', ['-rc', 'cqp', '-qp_i', '20', '-qp_p', '20']),
            ('h264_videotoolbox', ['-q:v', '65']),
            ('libx264', ['-crf', '20', '-preset', 'medium'])]


def encoder():
    for name, opts in ENCODERS:
        if subprocess.run(['ffmpeg', '-v', 'error', '-f', 'lavfi', '-i', 'color=s=256x256:d=0.1', '-pix_fmt', 'yuv420p',
                           '-c:v', name] + opts + ['-f', 'null', '-'], capture_output=True).returncode == 0:
            return name, opts
    sys.exit('ffmpeg 没有可用的 H.264 编码器')


@functools.lru_cache(maxsize=None)
def decode(src):
    """Any audio file or URL as float32 stereo samples at RATE."""
    r = subprocess.run(['ffmpeg', '-v', 'error', '-i', src, '-f', 'f32le', '-ac', '2', '-ar', str(RATE), '-'], capture_output=True)
    if r.returncode:   # a beat not voiced yet, or a moved effect: say which file
        sys.exit(f'{src}：ffmpeg 读不出它（{r.stderr.decode(errors="replace").strip().splitlines()[-1] if r.stderr.strip() else "无输出"}）')
    raw = r.stdout
    return np.frombuffer(raw, np.float32).reshape(-1, 2)


def put(track, at, clip, gain=1.0, stop=None):
    """Add clip into track from `at` seconds, cut at `stop` seconds."""
    i = round(at * RATE); j = min(len(track), i + len(clip), round(stop * RATE) if stop is not None else len(track))
    if j > i: track[i:j] += clip[:j - i] * gain


def srt_time(t):
    ms = round(t * 1000)
    return f'{ms // 3600000:02d}:{ms // 60000 % 60:02d}:{ms // 1000 % 60:02d},{ms % 1000:03d}'


SFX_JS = "SND.sfx.map(e => ({...e, src: new URL(`audio/sfx/${e.name}.mp3`, location.href).href}))"

# A page's own sound globals (an older book's player, or a const the engine cannot see): each hides its sound from the
# engine's lists, which are what the video mixes. Indirect eval reads a page's const/let as the page's code does.
CLASH_JS = """(() => {
  const own = n => { try { return (0, eval)(n); } catch { return undefined; } }, out = [];
  for (const [n, v] of [['SFX', SND.sfx], ['SFX_BED', SND.bed], ['BGM', SND.bgm]])
    if (typeof own(n) === typeof v && own(n) !== v) out.push(`${n} (the page's own, not the engine's sfx()/music() list)`);
  for (const [n, k] of [['sfx', 'SND.sfx'], ['music', 'SND.bgm']])
    if (typeof own(n) === 'function' && !String(own(n)).includes(k)) out.push(`${n}() (the page's own, replacing the engine's)`);
  for (const n of ['MUSIC_OFF', 'MUSIC_UP_IN_PRE', 'MUSIC_UP', 'MUSIC_LEVELS'])
    if (own(n) !== undefined && own(n) !== window[n]) out.push(`${n} (a const or let: the engine reads window.${n})`);
  return out;
})()"""


QUERY = ''   # extra page query (--query), e.g. 'tags&'
STEP = '正在打开章节'   # what the run is doing, named when a step times out


async def open_beat(pg, base, i):
    await pg.goto(f'{base}?{QUERY}beat={i}&t=0')
    await pg.add_style_tag(content=FLAT)
    await pg.evaluate(IMAGES_READY)   # a scene's set or puppets decoded before its first frame is shot
    await pg.wait_for_timeout(300)


async def main(a):
    global QUERY, STEP
    out = Path(a.out); out.mkdir(parents=True, exist_ok=True)
    a.url = a.url.rstrip('/') + '/'
    base = f'{a.url}{a.chapter}/index.html'
    answers(base)   # a wrong port or book path stops here with a plain message, not a page error
    async with async_playwright() as p:
        kw = exe(); kw['args'] = kw.get('args', []) + ['--enable-gpu']   # headless Chromium draws in software unless asked
        b = await p.chromium.launch(**kw)
        # The stage is 1600 x 900, or 900 x 1600 for a book with <html data-stage="portrait">.
        probe = await b.new_page(); probe.set_default_timeout(a.timeout * 1000)
        await probe.goto(base + f'?{QUERY}beat=0&t=0')
        sw, sh = await probe.evaluate('[SW, SH]')
        await probe.close()
        if sh > sw and not a.no_tags and 'tags' not in QUERY.split('&'):
            QUERY = 'tags&' + QUERY; print('竖屏片子：显示来源与 AI 标签（--no-tags 可去掉）')
        scale = (a.height or 1080 * sh / min(sw, sh)) / sh
        # The page fits the stage plus its control strip at scale 1, rendered at the requested height.
        pg = await b.new_page(viewport={'width': sw + 40, 'height': sh + 100}, device_scale_factor=scale)
        pg.set_default_timeout(a.timeout * 1000)
        errs = []
        pg.on('pageerror', lambda e: errs.append(str(e)))
        missing(pg, errs.append)   # a picture the server lacks would leave a hole in the video: named, and the run stops
        await pg.goto(base + f'?{QUERY}beat=0&t=0'); await pg.wait_for_timeout(500)
        if errs:
            sys.exit('加载时：\n  ' + '\n  '.join(dict.fromkeys(errs)) + ('\n  缺文件会在视频里留下空洞：请把它拷进 site/ 或修正路径'
                     if any(e.startswith('missing file') for e in errs) else ''))
        if clash := await pg.evaluate(CLASH_JS):
            print('注意：页面声明了自己的声音全局变量，引擎不会播放它们，视频也会略过：\n  '
                  + '\n  '.join(clash) + '\n  请把那部分声音移到引擎的 sfx() 与 music()，或设置 window.MUSIC_OFF', flush=True)
        info = await pg.evaluate("""({lang: CHAPTER.language || 'en', film: !!CHAPTER.film,
          beats: BEATS.map(b => ({id: b.id, ask: !!b.ask, pre: b.pre || 0, hold: b.hold ?? null, video: b.video ?? null,
            find: !!b.ask && /findWords/.test(String(b.ask))})),
          bgm: SND.bgm.map(m => ({src: m.a.src, beats: m.beats, gain: m.gain, fade: m.fade ?? .8})),
          upInPre: window.MUSIC_UP_IN_PRE || false, levels: window.MUSIC_LEVELS || {}})""")
        # a film's question beats (CHAPTER.film: the reader acts, e.g. fires) stay in the video: their picture holds `hold` s
        # (BEATS[i].hold, 1.5 by default) where the page waits for the reader, then the next beat plays as if they had acted
        beats = [(i, x['id']) for i, x in enumerate(info['beats']) if (not x['ask'] or info['film']) and x['video'] is not False]
        # `video` in a beat's fourth slot: false leaves it out of the video; a number (seconds on its clock) ends it
        # there, its sound and captions cut, with no wait (a point-and-read game that only works on the page)
        if a.to:   # a first part of the film: every beat up to this one, so the music stands where the film has it
            ids = [x['id'] for x in info['beats']]
            if a.to not in ids: sys.exit(f'--to {a.to}：没有这个 beat；beat 有 {", ".join(ids)}')
            beats = [(i, bid) for i, bid in beats if i <= ids.index(a.to)]
            print(f'到 {a.to} 为止：{len(beats)} 个 beat')
        last = beats[-1][0] if beats else -1
        skipped = [x['id'] for i, x in enumerate(info['beats']) if x['video'] is False and i <= last]
        if skipped: print(f'已从视频中略过（video: false）：{", ".join(skipped)}')
        for i, bid in beats:   # a game the video cannot play, left in: it holds its picture as if a reader had tapped
            if info['beats'][i]['find'] and info['beats'][i]['video'] is None:
                print(f'注意：{bid} 是听音寻物停点（findWords），第四个槽位没有 `video`：视频会保持它的等待画面，然后继续播；'
                      '请给它 video: false，或用 video: S 保留它的引入句', flush=True)
        info['sfx'] = []
        asks = not info['film'] and any(x['ask'] for x in info['beats'])   # a lesson's questions, left out: the end card says where they are
        if asks and info['bgm']:   # the engine plays no music in a lesson with questions, so neither does the video
            print('有问题的课文：它的 music() 不播放（与页面上一样）'); info['bgm'] = []
        box = await pg.locator('#stage').bounding_box()
        clip = {k: box[k] for k in ('x', 'y', 'width', 'height')}
        audio_dir = Path(tempfile.mkdtemp(prefix='export-'))
        video, part = out / f'{a.chapter}.mp4', out / f'{a.chapter}.tmp.mp4'   # renamed to video when the encoder is done
        # Pass 1: the sound track and the captions, beat by beat at the beat's length on screen.
        end_s = END_SECONDS if asks or a.link else 0   # a picture book ends on its own last scene
        lengths, starts, counts, music_off, music_up, cues, offset, waits, silent = [], [], [], [], [], [], 0.0, {}, set()
        for i, bid in beats:
            STEP = f'第 1 遍（声音），beat {bid}'
            await open_beat(pg, base, i)
            if errs:   # pass 1 opens every beat, so a missing file stops the run before any frame is drawn
                sys.exit(f'beat {bid}：' + '\n  '.join(dict.fromkeys(errs)) + '\n  视频那里会显示一个空洞：请把文件拷进 site/ '
                         '或修正它的路径（check.py 会列出这一章所有缺失的文件）')
            # the cues as the page shows them, a long sentence in short pieces (ENGINE.captionCues, engine-v2.14)
            end, T, C = await pg.evaluate('[P.end, TIMINGS[BEATS[P.i].id], typeof ENGINE === "undefined" ? null : ENGINE.captionCues?.(BEATS[P.i].id)]')
            if C is None:
                if bid == beats[0][1]: print('注意：页面的引擎没有 captionCues（早于 engine-v2.14）：'
                                                  '.srt 会把每句保持完整；要切成短句请同步引擎（engine.py）', flush=True)
                C = T['cues']
            if T.get('silent'): silent.add(bid)   # { dur } in the beat's fourth slot: no clip, its sound is silence
            cut = info['beats'][i]['video']
            if isinstance(cut, (int, float)) and not isinstance(cut, bool): end = min(end, cut)
            elif info['beats'][i]['ask']:   # from P.end the page waits
                waits[bid], hold = end, info['beats'][i]['hold']
                end += 1.5 if hold is None else hold
            # a scene lists its sfx() when its beat is built, so they are collected beat by beat
            for e in await pg.evaluate(SFX_JS):
                if e not in info['sfx']:
                    info['sfx'].append(e)
            pre = info['beats'][i]['pre']
            # frames counted on the running clock, so rounding never drifts the picture away from the sound
            count = round((offset + end) * a.fps) - round(offset * a.fps)
            lengths.append(end); starts.append(offset); counts.append(count)
            music_off.append(await pg.evaluate('([id, n, fps]) => Array.from({length: n}, (_, f) => !!window.MUSIC_OFF?.[id]?.(f / fps))',
                                               [bid, count, a.fps]))
            music_up.append(await pg.evaluate('([id, n, fps]) => Array.from({length: n}, (_, f) => !!window.MUSIC_UP?.[id]?.(f / fps))',
                                              [bid, count, a.fps]))
            for k, c in enumerate(C):   # [t, text, end?]: the page shows it at pre + t
                stop = c[2] if len(c) > 2 and c[2] is not None else C[k + 1][0] if k + 1 < len(C) else T['dur']
                if pre + c[0] < end: cues.append((offset + pre + c[0], offset + pre + min(stop, end - pre), c[1]))
            offset += end
        total = offset + end_s
        # three stems (voice, effects, music), summed into the mix; --stems writes each at the level the page plays it
        voice, effects, score = (np.zeros((round(total * RATE) + 1, 2), np.float32) for _ in range(3))
        for k, (i, bid) in enumerate(beats):
            o, pre = starts[k], info['beats'][i]['pre']
            if bid not in silent: put(voice, o + pre, decode(f'{a.url}{a.chapter}/audio/{info["lang"]}/{bid}.mp3'), 1, o + lengths[k])
            for e in info['sfx']:   # effects sit at half volume under the voices; a new scene stops them
                if e['beat'] != bid: continue
                fx = decode(e['src'])
                if e.get('loop'):   # a bed: laid again every (its length - BED_OVERLAP) s to `to`, else the beat's end and its hold
                    stop = lengths[k] if e.get('to') is None else min(lengths[k], e['to'])
                    step, at = max(.5, len(fx) / RATE - BED_OVERLAP), e['at']
                    while 0 <= at < stop:
                        put(effects, o + at, fx, .5 * e['vol'], o + stop); at += step
                elif 0 <= e['at'] < waits.get(bid, lengths[k]):   # a one-shot due past the beat's own end never plays
                    put(effects, o + e['at'], fx, .5 * e['vol'], o + lengths[k])
        # music: the engine's music player (soundTick), frame by frame: crossfades of the track's `fade` (0.8 s by default), ducked to 30 % in a
        # scene with voices; with MUSIC_UP_IN_PRE (true, or a list of beat ids) the music comes up to 70 % while a beat's
        # picture runs before its narration, in the moments MUSIC_UP marks, and in a film while the page waits for the
        # reader (the hold); MUSIC_LEVELS { under, open } gives those two levels in dB
        fps, n = a.fps, sum(len(m) for m in music_off)
        frames_id = [bid for k, (_, bid) in enumerate(beats) for _ in music_off[k]]
        frames_t = [f / fps for m in music_off for f in range(len(m))]
        frames_off = [x for m in music_off for x in m]
        frames_up = [x for m in music_up for x in m]
        lv_ = info['levels'] or {}
        under = 10 ** (lv_['under'] / 20) if lv_.get('under') is not None else .3
        open_ = 10 ** (lv_['open'] / 20) if lv_.get('open') is not None else .7
        beat_len = {bid: lengths[k] for k, (_, bid) in enumerate(beats)}
        beat_pre = {x['id']: x['pre'] for x in info['beats']}
        for m in info['bgm']:
            song, v, duck, pos = decode(m['src']), 0.0, .3, 0.0   # the engine starts at 30 % whatever the levels
            gain = np.zeros(n); at = np.zeros(n, int)
            for f in range(n):
                bid, t = frames_id[f], frames_t[f]
                current = bid in m['beats'] and not frames_off[f]
                v = max(0.0, min(1.0, v + (1 if current else -1) / fps / m['fade'])) if m['fade'] > 0 else float(current)   # 0: a cut
                up = info['upInPre']
                want = open_ if (up and (up is True or bid in up) and t < beat_pre[bid]) or t >= waits.get(bid, 1e9) or frames_up[f] else under
                duck += max(-1 / fps, min(1 / fps, want - duck))
                if current: pos = sum(beat_len.get(b, 0) for b in m['beats'][:m['beats'].index(bid)]) + t
                else: pos += 1 / fps
                # the song's sample for the frame's first track sample: while the song runs on with the film, the
                # frames' pieces of it then join sample to sample, at any --fps
                gain[f], at[f] = v * m['gain'] * duck, (round((pos - f / fps) * RATE) + round(f * RATE / fps)) % len(song)
            for f in np.nonzero(gain)[0]:
                # frame f covers track samples [round(f*RATE/fps), round((f+1)*RATE/fps)): at 24, 48 or 120 fps a frame is
                # not a whole number of samples, and a piece of round(RATE/fps) left a 1-sample gap or overlap (a click)
                i0, i1 = round(f * RATE / fps), round((f + 1) * RATE / fps)
                put(score, i0 / RATE, np.take(song, np.arange(at[f], at[f] + i1 - i0), axis=0, mode='wrap'), gain[f])
        track = voice + effects + score
        if a.stems:   # each stem as the page plays it, before the mix is levelled: measure a bed against the voice
            for name, x in (('voice', voice), ('effects', effects), ('music', score)):
                with wave.open(str(out / f'{a.chapter}.{name}.wav'), 'wb') as w:
                    w.setnchannels(2); w.setsampwidth(2); w.setframerate(RATE)
                    w.writeframes((np.clip(x, -1, 1) * 32767).astype('<i2').tobytes())
            print(f'分轨：{", ".join(f"{a.chapter}.{n}.wav" for n in ("voice", "effects", "music"))} 已写入 {out}，'
                  '按页面的电平（混音之后才整平；要比较就乘上它的增益再与 MP4 对照）', flush=True)
        peak = float(np.abs(track).max())
        if peak > 1: track *= .98 / peak   # a mix that would clip, turned down as a whole
        wav = mix = audio_dir / 'mix.wav'
        with wave.open(str(mix), 'wb') as w:
            w.setnchannels(2); w.setsampwidth(2); w.setframerate(RATE)
            w.writeframes((np.clip(track, -1, 1) * 32767).astype('<i2').tobytes())
        i0, tp0 = lv.measure(mix)[:2] if a.lufs is not None else (None, None)
        if i0 is not None and not np.isfinite(i0):   # nothing voiced yet: no loudness to level to
            print('混音是静音的（没有 clip、音效或音乐在响）：不整平', flush=True); a.lufs = None
        if a.lufs is not None:   # levelled as level.py levels a clip: a gain, a limiter, measured and redone
            wav = audio_dir / 'track.wav'
            def render(g, lim):
                subprocess.run(['ffmpeg', '-v', 'error', '-y', '-i', str(mix), '-af', lv.limiter(g, lim), '-c:a', 'pcm_s16le', str(wav)], check=True)
                return lv.measure(wav)[:2]
            i1, tp1, g, lim = lv.level_to(render, a.lufs, PEAK, a.lufs - i0)
            print(f'响度：页面混音是 {i0:.1f} LUFS、{tp0:.1f} dBTP；已整平到 {i1:.1f} LUFS、{tp1:.1f} dBTP'
                  f'（{g:+.1f} dB，限制器在 {lim:.1f} dBFS；--lufs {a.lufs:g}）'
                  + ('' if abs(a.lufs - i1) <= .5 else f'：WARNING 距目标 {a.lufs - i1:+.1f} LU，被限制器压住了'), flush=True)
        # Pass 2: frames, shot by --jobs browsers at once and piped in order into the encoder with the audio track.
        if a.mib:   # 5 % kept back for the container; the audio is 160k
            kbps = int(a.mib * 2 ** 23 * .95 / total / 1000) - 160
            if kbps < 1000:
                print(f'注意：{a.mib:g} MiB 分摊到 {total / 60:.1f} min，画面只有 {kbps} kb/s，繁忙的 1080p 帧会糊'
                      '（1.5 分钟的短视频大约有 2000）', flush=True)
            codec, opts = 'libx264', ['-b:v', f'{max(kbps, 100)}k', '-maxrate', f'{2 * max(kbps, 100)}k',
                                      '-bufsize', f'{2 * max(kbps, 100)}k', '-preset', 'medium']
        else:
            codec, opts = encoder()
        print(f'编码器 {codec}，{a.jobs} 个浏览器', flush=True)
        enc = subprocess.Popen(['ffmpeg', '-v', 'error', '-y', '-f', 'image2pipe', '-framerate', str(a.fps), '-c:v', 'mjpeg',
                                '-i', '-', '-i', str(wav),
                                # H.264 wants even sizes; the JPEG frames are full range, and a full-range MP4 plays too
                                # bright in some browsers: convert to limited range BT.709 and tag it so
                                '-vf', 'scale=trunc(iw/2)*2:trunc(ih/2)*2:in_range=pc:in_color_matrix=bt601'
                                ':out_range=tv:out_color_matrix=bt709,format=yuv420p',
                                '-c:v', codec, '-pix_fmt', 'yuv420p', '-color_range', 'tv', '-colorspace', 'bt709',
                                '-color_primaries', 'bt709', '-color_trc', 'bt709',   # hardware encoders drop these, so also:
                                '-bsf:v', 'h264_metadata=colour_primaries=1:transfer_characteristics=1:matrix_coefficients=1'
                                ':video_full_range_flag=0'] + opts +
                               ['-c:a', 'aac', '-b:a', '160k', '-shortest', str(part)],
                               stdin=subprocess.PIPE)
        pages, more = [pg], []
        for _ in range(a.jobs - 1):
            more.append(await p.chromium.launch(**kw))
            w = await more[-1].new_page(viewport={'width': sw + 40, 'height': sh + 100}, device_scale_factor=scale)
            w.set_default_timeout(a.timeout * 1000)
            w.on('pageerror', lambda e: errs.append(str(e)))
            missing(w, errs.append)
            pages.append(w)
        opened, last = {}, {}

        async def shoot(w, i, f):
            global STEP
            STEP = f"第 2 遍（画面），beat {info['beats'][i]['id']} 第 {f} 帧"
            if opened.get(w) != i:
                await open_beat(w, base, i); opened[w], last[w] = i, -1
                if a.captions:   # the page's own captions, drawn as a reader with captions on sees them
                    await w.add_style_tag(content='.paused-mark { display: none !important; }')
                    await w.evaluate('P.started = true; setCaptions(true, false)')
            # evalTo only runs forward and a tween takes its start value when first reached, so overlapping tweens
            # depend on the frames before: each browser steps every frame since its last shot, as one browser would
            # past a film ask's wait start the beat's clock stays at its end and the engine draws the wait (P.idleAt), so
            # the puppets breathe and blink through the hold as on the page
            await w.evaluate('([ts, wait]) => { for (const t of ts) { if (wait !== null && t > wait && P.idleAt) { P.t = wait; evalTo(wait); P.idleAt(t - wait); } else { P.t = t; evalTo(t); } } }',
                             [[g / a.fps for g in range(last[w] + 1, f + 1)], waits.get(info['beats'][i]['id'])])
            last[w] = f
            if a.captions:   # the engine sets the caption on its next animation frame
                await w.evaluate('new Promise(r => requestAnimationFrame(() => requestAnimationFrame(r)))')
            return await w.screenshot(clip=clip, type='jpeg', quality=92)

        jobs = [(k, i, f) for k, (i, _) in enumerate(beats) for f in range(counts[k])]
        frames, done = 0, 0
        try:
            for s in range(0, len(jobs), a.jobs):
                batch = jobs[s:s + a.jobs]
                for img in await asyncio.gather(*(shoot(pages[j], i, f) for j, (_, i, f) in enumerate(batch))):
                    enc.stdin.write(img)
                frames += len(batch)
                while done < len(beats) and frames >= sum(counts[:done + 1]):
                    print(f'{beats[done][1]}：{counts[done]} 帧', flush=True); done += 1
            if end_s:
                STEP = '片尾卡'
                await pg.evaluate(END_CARD, [a.link or '', asks])
                end = await pg.screenshot(clip=clip, type='jpeg', quality=92)
                for _ in range(end_s * a.fps):
                    enc.stdin.write(end)
            enc.stdin.close()
        except BrokenPipeError:   # the encoder stopped: its error is printed above
            pass
        enc.wait()
        shutil.rmtree(audio_dir, ignore_errors=True)
        for x in [b] + more:
            await x.close()
    with open(out / f'{a.chapter}.srt', 'w', encoding='utf-8') as f:
        rtl_film = 2 * sum(any(map(rtl_letter, line)) for _, _, line in cues) >= len(cues) > 0
        for k, (t0, t1, line) in enumerate(cues, 1):
            if k < len(cues): t1 = min(t1, cues[k][0])   # a cue ends where the next begins: video sites stack overlaps
            f.write(f'{k}\n{srt_time(t0)} --> {srt_time(t1)}\n{rtl_marked(line, rtl_film)}\n\n')
    if errs or enc.returncode:
        part.unlink(missing_ok=True)
        sys.exit(f'失败：{list(dict.fromkeys(errs))[:3]} 编码器 {enc.returncode}')
    part.replace(video)
    if a.lufs is not None:
        i2, tp2 = lv.measure(video)[:2]
        print(f'{video}：AAC 编码后 {i2:.1f} LUFS，{tp2:.1f} dBTP')
    print(f'{video}（{total / 60:.1f} min，{frames} 帧，{len(beats)} 个 beat{"; 已略过问题型 beat" if asks else ""}；'
          f'声音峰值 {peak:.2f}{f"，已整体调低到 0.98（x{.98 / peak:.2f}）以免削波" if peak > 1 else ""}）与 {a.chapter}.srt')
    if (mib := video.stat().st_size / 2 ** 20) > (a.mib or 25):
        print(f'{video} 是 {mib:.1f} MiB，超过 ' + (f'--mib {a.mib:g}：请用更低的 --mib 再导出' if a.mib else
              'Cloudflare Pages 托管的 25 MiB：要上网站，请用 --mib 25 再导出'))


if __name__ == '__main__':
    for stream in (sys.stdout, sys.stderr):
        stream.reconfigure(encoding='utf-8', errors='replace')
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('chapter', help='章目录（在 --url 之下），例如 ch12')
    ap.add_argument('--url', required=True, help='用 HTTP 提供的书，例如 http://localhost:8765/<book>/')
    ap.add_argument('--out', default='export', help='输出目录')
    ap.add_argument('--fps', type=int, default=30)
    ap.add_argument('--jobs', type=int, default=max(1, min(8, (os.cpu_count() or 2) // 2)),
                    help='同时截帧的浏览器数（默认：CPU 线程数的一半，最多 8）')
    ap.add_argument('--height', type=int, help='视频高度（默认横版 1080，竖屏 1920）')
    ap.add_argument('--link', help='互动课文的地址，显示在片尾卡上')
    ap.add_argument('--query', default='', help='额外的页面 query，例如 tags（来源与 AI 插画标签）')
    ap.add_argument('--lufs', default=-16.0, type=lambda v: None if v == 'off' else float(v),
                    help="视频声音的整体响度（默认 -16；off：按页面混音）")
    ap.add_argument('--to', metavar='BEAT', help='在这个 beat（它的 id）之后停下：片子的前一部分，例如检查一场戏')
    ap.add_argument('--no-tags', action='store_true', help="竖屏片子不带来源与 AI 标签（默认会显示）")
    ap.add_argument('--captions', action='store_true', help="把页面自己的字幕烧进帧里（.srt 也会写出）")
    ap.add_argument('--stems', action='store_true', help='另外把 voice、effects 与 music 分轨写成 WAV，按页面的电平')
    ap.add_argument('--mib', type=float, metavar='M',
                    help='用 libx264 把视频放进 M MiB（网站托管在 Cloudflare Pages 时用 25）')
    ap.add_argument('--timeout', type=float, default=120, metavar='S',
                    help='页面加载、脚本或截图最多可花多少秒才停下（默认 120）')
    args = ap.parse_args()
    QUERY = args.query + '&' if args.query else ''
    args.url = args.url.rstrip('/') + '/'
    try:
        asyncio.run(main(args))
    except PlaywrightTimeout as e:
        sys.exit(f'已停下：{STEP} 超过 {args.timeout:g} s（{str(e).splitlines()[0]}）。忙的机器画得慢：'
                 f'请用 --timeout {args.timeout * 2:g} 或更少的 --jobs（现在是 {args.jobs}）重跑；每次都在同一个 beat 卡住的页面则有它自己的错误')
