#!/usr/bin/env python3
"""一部片子的整条音乐：把一段录音剪到片子的长度、让最后一个音正好落在片尾；检查人声停顿里的铺底；并检查每句台词在
它下面播放的声音之上都听得见。

    uv run --with playwright python music.py cut SRC OUT chNN --url http://localhost:8765/<book>/ [--video] [--rests] [--even] [--lufs -16]
    uv run --with playwright --with numpy python music.py gaps chNN --url http://localhost:8765/<book>/ [--mp4 OUT/chNN.mp4]
    uv run --with playwright --with numpy python music.py mix chNN --url http://localhost:8765/<book>/

--url 是书，与其他脚本一样，后面接章；直接给章自己的 URL（…/<book>/chNN/）而不给章也可以。页面加载失败时，脚本以
第一条页面错误停下。

cut：片长是每个 beat 在屏幕上的时长之和（页面的 P.end，不是它 clip 的 dur），在无头页面里读取（或用 --length 给出）；
带 --video 时是导出的 MP4 的长度（export.py 会略过 `video: false` 的 beat，把 `video: S` 的在 S 处结束，并保留片子的
等待），所以最后一个音落在视频结尾。两者不同时，运行会把两个都打印出来。录音的最后一个音落在入点之后那么久的位置：
它响度落在本体（中位数）10 LU 以内的最后时刻，所以它之后很长的衰减会响过片尾，而不是让片尾卡近乎无声（--end 可以
手动给出；运行还会打印声音本身在哪里结束）。--from S 改为从选定的一点剪出一段：从录音的 S 秒起取片长那么久，在它
之后 2 秒内淡出（录音剩下的不足 2 秒就按剩下的，运行会说明；不到半秒则停下）；带 --rests 时 S 之后的休止会被剪掉，
这一段就相应往后延伸。这样一部片子的几段可以取自同一段长录音的各个乐章，而不是都取它的尾奏。音轨比片子多跑 2 秒，
这样它的余响不会被切掉；--shift -1 让它提前一秒开始，最后一个音的余响就比最后一帧多响一秒。--at T：音乐在片子
T 秒处进入（在一个作为音效播放的开场之后）：剪出的开头是 T 秒静音，录音填满其余部分。录音到它的最后一个音不够长
时会停下并说明差多少；这时 --fit [K] 会把它放慢来凑，最多放慢 K（默认 0.05，即百分之五；音高不变）。先是一个短
淡入，然后：
  --rests [DB]   剪掉录音里的休止（低于 -40 dB，或 DB，持续 0.25 s 及以上；古典录音里有，落在人声停顿里的休止听起来
                 像一次刻意的停顿），用 0.15 s 交叉淡化；入点相应提前被剪掉的长度，最后一个音仍然落在片尾
  --af FILTER    作用在剪出的 clip 上的 ffmpeg 滤镜，例如在人声频段挖一个坑（equalizer=f=1800:t=q:w=1.2:g=-4）
  --even         拉平动态：先 dynaudnorm，再一个温和的压缩器，这样轻声的乐句结尾不会留下空洞
  --lift T[:DB]  把 T 秒附近的剪出的 clip 抬高 DB dB（默认 6），在约 2 秒内渐入渐出；T 是剪出录音自己的时钟，在 --at
                 的静音之前（片子的 T 秒减去 --at），与 gaps 的时间一样：--even 和 --rests 留下的空洞（没有休止的
                 乐句结尾）可以用 gaps 点名，重复给出即可处理多处
  --lufs L       把文件整平到 L LUFS 整体响度（默认 -16），真峰值低于 --peak（默认 -1.5），与 level.py 一样测量并重做；
                 页面 music() 的增益是相对这个的，所以两个都要说
把 OUT 写成 MP3，并打印入点、剪掉的休止和电平。

gaps：铺底在人声空白处（beat 的 clip 按各 beat 的开始加其 `pre` 摆放后，安静 0.4 s 及以上的地方）听起来怎样。不带
--mp4 时，它按引擎播放的样子测量铺底：每条 music() 音轨在自己的 beat 下按自己的增益（或 --bed 与 --gain，一个文件在
每个 beat 下），摆在它之前各 beat 的长度加 beat 时钟处，并按片子需要反复循环，MUSIC_OFF 为真的地方静音，处于 30 %
的 ducking 之下（交叉淡化与 MUSIC_UP_IN_PRE 的提前进入没有建模）。片子为读者保留的等待不在这条时间线上：音乐会在
等待期间继续走，所以运行会点名这些等待，并说明每经过一个等待音轨就比这里测得更靠后。带 --mp4 时测量导出的混音，
按视频的时间线（export.py 的 `video` 与 `hold`）。打印每个空隙最安静的瞬时响度（400 ms）与空隙中位数比较，标出
空洞（比中位数低 8 LU 或更多）以及中位数本身；然后按同样方式标出最后一个词之后的结尾（衰减的音轨会让片尾卡无声）；
当页面的音轨在所有 beat 下播放时，还会说明它是否按这部片子的长度剪过：任何长度变化后都会说明需要重剪。
一个人声空白处如果有一半或更多时间在播 sfx()（档案录音上的无词开场、一段铺底），会说明那是该音效的，而不是空洞：
那里音乐本来就该低。

mix：每一句字幕台词对照它下面播放的声音，按页面播放的电平：音乐（按 gaps 构建的方式）、循环的音效铺底与一次性
音效，各自给出比该句人声低多少 dB，以及音乐和铺底合在一起。它唯一标出的问题是可能听不清的人声：音乐和铺底合起来
在该句 4 dB 以内（已通过的《小马》里最近的句子高出 5 dB），或某个音效最响的时刻在该句的 6 dB 以内。音乐和铺底落在
这个范围内的哪里是品味（references/films/effects-and-music.md 给出了参考片子的数字），所以只打印各列，不作评判。
短于 1 s 的句子按它第一秒测量，它的人声按最响的窗口，所以一个词的句子测在词上，而不是后面的安静处。打印中位数、
最近的那句，以及音乐在句子之间升高了多少；排在 beat 结束之后、永远不会播放的音效会被点名。

--selftest 在合成录音上检查剪接与入点。需要 ffmpeg。
"""
import argparse, asyncio, json, math, pathlib, re, statistics, subprocess, sys, tempfile
import level as lv
from browsers import answers, exe
from tts import duration

XF, TAIL, DUCK, OFF_HZ = .15, 2.0, .3, 20
EVEN = "dynaudnorm=f=400:g=21:p=0.6:m=8,acompressor=threshold=-24dB:ratio=2.5:attack=40:release=400:makeup=2"


def chapter_url(url, ch):
    """The chapter's URL: --url is the book with the chapter given, or the chapter itself."""
    url = url.rstrip("/") + "/"
    if ch: return f"{url}{ch}/"
    if not re.search(r"/ch\d+/$", url): sys.exit(f"--url {url}：请在后面给出章（music.py gaps chNN --url BOOK/），或直接给章自己的 URL")
    return url


async def timeline(url):
    """[(beat id, P.end, pre, silent, MUSIC_OFF at every 1/OFF_HZ s, ask, video, hold, up at every 1/OFF_HZ s, effects,
    cues)] for every beat (silent: { dur }, no clip; up: the music comes up there, in a MUSIC_UP_IN_PRE lead-in or a
    MUSIC_UP moment; effects: its sfx() calls as {at, name, vol, loop, to, src}; cues: its caption cues), the chapter's
    language, its music() tracks [(file, gain, beats)], whether it is a film, and MUSIC_LEVELS ({} by default). A beat
    lists its effects only once it is built, so each beat is opened in turn."""
    from playwright.async_api import async_playwright
    answers(url)
    async with async_playwright() as p:
        b = await p.chromium.launch(**exe()); pg = await b.new_page()
        errs = []; pg.on("pageerror", lambda e: errs.append(str(e)))
        async def ask(js):
            try: return await pg.evaluate(js)
            except Exception as e: sys.exit(f"{url}：页面没有加载：{errs[0] if errs else e}")
        await pg.goto(f"{url}?beat=0&t=0")
        n, lang, bgm, film, levels = await ask("[BEATS.length, CHAPTER.language || 'en', SND.bgm.map(m => [m.a.src, m.gain, m.beats]), !!CHAPTER.film, window.MUSIC_LEVELS || {}]")
        beats = []
        for i in range(n):
            await pg.goto(f"{url}?beat={i}&t=0"); await pg.wait_for_timeout(300)
            beats.append(tuple(await ask(f"""(() => {{ const b = BEATS[P.i];
              return [b.id, P.end, b.pre || 0, !!TIMINGS[b.id].silent,
                      Array.from({{length: Math.ceil(P.end * {OFF_HZ})}}, (_, f) => !!window.MUSIC_OFF?.[b.id]?.(f / {OFF_HZ})),
                      !!b.ask, b.video ?? null, b.hold ?? null,
                      Array.from({{length: Math.ceil(P.end * {OFF_HZ})}}, (_, f) => {{ const t = f / {OFF_HZ}, up = window.MUSIC_UP_IN_PRE;
                        return (up === true || !!up?.includes?.(b.id)) && t < (b.pre || 0) || !!window.MUSIC_UP?.[b.id]?.(t); }}),
                      SND.sfx.filter(e => e.beat === b.id).map(e => ({{at: e.at, name: e.name, vol: e.vol, loop: !!e.loop, to: e.to ?? null,
                        src: new URL(`audio/sfx/${{e.name}}.mp3`, location.href).href}})),
                      TIMINGS[b.id].cues || []]; }})()""")))
        await b.close()
    if errs: print(f"页面错误：{'; '.join(sorted(set(errs))[:3])}", file=sys.stderr)
    return beats, lang, bgm, film, levels


def video_timeline(beats, film):
    """timeline()'s beats as export.py cuts the video: a beat with `video: false` (or a lesson's question) left out,
    `video: S` ended S s into its clock, a film's wait held for its `hold` (1.5 s by default)."""
    out = []
    for bid, end, pre, silent, off, ask, video, hold, *rest in beats:
        if video is False or ask and not film: continue
        if isinstance(video, (int, float)) and not isinstance(video, bool): end = min(end, video)
        elif ask: end += 1.5 if hold is None else hold
        out.append((bid, end, pre, silent, off, ask, video, hold, *rest))
    return out


def silences(src, db, d, ss=0.0, t=None):
    """(start, end) of each stretch under db dB for d s or more, in the recording's own seconds; an open end is None."""
    cmd = ["ffmpeg", "-hide_banner", "-nostats", "-ss", f"{ss:.3f}", "-i", str(src)] + (["-t", f"{t:.3f}"] if t else [])
    log = subprocess.run(cmd + ["-af", f"silencedetect=n={db}dB:d={d}", "-f", "null", "-"], capture_output=True, text=True).stderr
    out = []
    for m in re.finditer(r"silence_start: (-?[\d.]+)|silence_end: ([\d.]+)", log):
        if m[1]: out.append([float(m[1]) + ss, None])
        elif out: out[-1][1] = float(m[2]) + ss
    return [tuple(x) for x in out]


def sound_end(src):
    """Where the recording's trailing silence (under -50 dB) starts, or its end."""
    s = silences(src, -50, .5)
    dur = duration(src)
    return s[-1][0] if s and (s[-1][1] is None or s[-1][1] > dur - .1) else dur


def last_note(src):
    """The last moment the recording is within 10 LU of its body (median momentary loudness)."""
    M = [(t, m) for t, m in momentary(src) if not math.isnan(m)]
    if not any(m > -70 for _, m in M): sys.exit(f"{src}：没有高于 -70 LUFS 的声音可用来找最后一个音（是静音，或者不是录音？）")
    body = statistics.median(m for _, m in M if m > -70)
    return max(.0, max(t for t, m in M if m >= body - 10) - .2)   # the 400 ms window of frame t ends at t + .1: an abrupt end reads .2 s late


def spans(end, at, rests):
    """The recording's spans to keep so that `end` falls `at` s into the cut, rests taken out with XF crossfades;
    returns (spans, rests used). Taking a rest out moves the in-point earlier, which can bring in another one."""
    used = []
    for _ in range(8):
        start = end - at - sum(b - a for a, b in used) - XF * len(used)
        now = [(a, b) for a, b in rests if b is not None and start + .5 < a and b < end - .05]
        if now == used: break
        used = now
    edges = [start] + [x for r in used for x in r] + [None]
    return list(zip(edges[::2], edges[1::2])), used


def spans_from(start, at, rests):
    """--from: the spans from a fixed in-point `start` that fill `at` s with rests taken out; returns (spans, rests used,
    the recording's end). Each rest taken out moves the end later, which can only bring in more: it settles."""
    used = []
    for _ in range(len(rests) + 1):
        end = start + at + sum(b - a for a, b in used) + XF * len(used)
        now = [(a, b) for a, b in rests if b is not None and start + .5 < a and b < end - .05]
        if now == used: break
        used = now
    edges = [start] + [x for r in used for x in r] + [None]
    return list(zip(edges[::2], edges[1::2])), used, end


def cut(a):
    if a.length is None:
        beats, _, _, film, _ = asyncio.run(timeline(a.url))
        page, video = sum(b[1] for b in beats), sum(b[1] for b in video_timeline(beats, film))
        a.length = video if a.video else page
        if abs(page - video) > .05:   # listen-and-find stops, `video` cuts, a film's holds: the MP4 is another length
            print(f"页面的 beat 共 {page:.2f} s，导出的视频 {video:.2f} s（export.py 的 `video` 与 `hold`）：按"
                  + ("视频剪" if a.video else "页面剪；--video 会改为按 MP4 剪，让最后一个音落在 MP4 的结尾"))
    at = a.length - a.shift - a.at   # where the last note falls in the recording's part of the cut (after --at's silence)
    if a.start is not None:   # a part from a chosen point: the in-point is given, the end falls where the length does
        found = silences(a.src, a.rests, .25, a.start) if a.rests is not None else []
        keep, used, end = spans_from(a.start, at, found)
        if end + .5 > (dur := duration(a.src)):   # the part, and at least half a second to fade out
            sys.exit(f"从 {a.start:g} s 起录音只有 {dur - a.start:.1f} s，比这一段加淡出需要的 {end - a.start + .5:.1f} s 差 {end + .5 - dur:.1f} s"
                     + ("（已把它的休止剪掉）" if used else "") + "：请提前开始，或在页面里循环它（music() 会循环较短的音轨）")
        ends, fade = None, min(TAIL, dur - end)   # the fade-out runs past the part on what the recording has left
    else:
        end, ends = (a.end, None) if a.end is not None else (last_note(a.src), sound_end(a.src))
    if end < at and a.fit:   # too short: slowed (or a long one sped up) by at most --fit, pitch kept
        k = end / at
        if 1 - k > a.fit: sys.exit(f"录音到最后一个音是 {end:.1f} s，比要填满的 {at:.1f} s 短 {at - end:.1f} s："
                                   f"放慢 {1 / k - 1:.1%} 超过了 --fit {a.fit:.0%}；请在页面里循环它（music() 会循环），或找一段更长的")
        tmp = pathlib.Path(tempfile.mkdtemp()) / "fit.wav"
        subprocess.run(["ffmpeg", "-v", "error", "-y", "-i", str(a.src), "-af", f"atempo={k:.5f}", str(tmp)], check=True)
        print(f"录音到最后一个音是 {end:.2f} s，片子需要 {at:.2f} s：已放慢 {1 / k - 1:.1%}（atempo {k:.4f}，音高不变）")
        a.src, end, ends = tmp, end / k, (ends / k if ends else None)
    if a.start is None:
        found = silences(a.src, a.rests, .25, max(0, end - at - 120), at + 120) if a.rests is not None else []   # ponytail: rests up to 2 min before the in-point, enough for a few short ones
        keep, used = spans(end, at, found)
    if keep[0][0] < 0: sys.exit(f"录音到最后一个音是 {end:.1f} s，比片子的 {at:.1f} s 短 {at - end:.1f} s"
                                + (f"（在 --at {a.at:g} 之后）" if a.at else "") + f"：--fit {math.ceil((1 - end / at) * 100) / 100:.2f} 会放慢 "
                                f"{at / end - 1:.1%} 来凑（音高不变），或在页面里循环它（music() 会循环较短的音轨）")
    f = [f"[0]atrim={x:.3f}" + (f":{y:.3f}" if y is not None else "") + f",asetpts=PTS-STARTPTS[s{i}]" for i, (x, y) in enumerate(keep)]
    last = "s0"
    for i in range(1, len(keep)):
        f.append(f"[{last}][s{i}]acrossfade=d={XF}:c1=tri:c2=tri[x{i}]"); last = f"x{i}"
    lifts = [(float(x), float(y or 6)) for x, _, y in (l.partition(":") for l in a.lift)]
    lift = "volume='pow(10,(" + "+".join(f"{db}*exp(-pow((t-{t})/0.9,2))" for t, db in lifts) + ")/20)':eval=frame" if lifts else ""
    fade_out = f"afade=t=out:st={at:.3f}:d={fade:.3f}" if a.start is not None else ""   # from the part's end (`end` in the recording, --shift counted)   # a part ends mid-phrase: fade over the tail
    chain = ",".join(filter(None, [f"atrim=0:{(at + fade) if a.start is not None else (a.length - a.at + TAIL):.3f}", a.af, EVEN if a.even else "", lift, "afade=t=in:d=0.4", fade_out]))
    out = pathlib.Path(a.out); out.parent.mkdir(parents=True, exist_ok=True)
    seen = []
    def render(gain, lim=None):   # one encode from the recording: each MP3 generation loses some loudness, so none is levelled twice
        # --at: the cut opens with that much silence (the bed enters after an opener), joined by concat (adelay into
        # libmp3lame fails on some ffmpeg builds: "inadequate AVFrame plane padding")
        body = f"[{last}]{chain}{',' + lv.limiter(gain, lim) if lim is not None else ''},aformat=sample_rates=44100:channel_layouts=stereo"
        tail = (f"[b];anullsrc=r=44100:cl=stereo,atrim=0:{a.at:.3f}[z];[z][b]concat=n=2:v=0:a=1[o]" if a.at else "[o]")
        subprocess.run(["ffmpeg", "-y", "-v", "error", "-i", str(a.src), "-filter_complex", ";".join(f + [body + tail]),
                        "-map", "[o]", "-ar", "44100", "-ac", "2", "-b:a", "160k", str(out)], check=True)
        seen.append(lv.measure(out)[:2]); return seen[-1]
    # levelled by level.py's own loop (the limiter lowered while the peak is over, the best try kept)
    i, tp, g, _ = lv.level_to(render, a.lufs, a.peak, 0.0) if a.lufs is not None else (*render(0.0), 0.0, None)
    i0 = seen[0][0]
    print(f"片子 {a.length:.2f} s；" + (f"先 {a.at:g} s 静音，然后" if a.at else "") + f"录音从 {keep[0][0]:.2f} s 起，"
          + (f"取到 {end:.2f} s 的一段，在它之后 {fade:.2f} s 内淡出" + (f"（录音到此结束，不足 {TAIL:g} s 的淡出）" if fade < TAIL else "") if a.start is not None else f"它的最后一个音（{end:.2f} s）落在剪出的 clip 的 {at + a.at:.2f} s")
          + (f"；它的声音在 {ends:.2f} s 结束（改用 --end {ends:.2f} 可把它落在片尾）" if ends and ends - end > .5 else ""))
    if a.rests is not None:
        print(f"剪掉的休止：{', '.join(f'{x:.2f}-{y:.2f}' for x, y in used) or '无'}")
    print(f"{out}：{i:.1f} LUFS，{tp:.1f} dBTP" + (f"（整平前 {i0:.1f}，{g:+.1f} dB）" if a.lufs is not None else "")
          + (f"：WARNING 距 --lufs {a.lufs:g} 有 {a.lufs - i:+.1f} LU" if a.lufs is not None and abs(a.lufs - i) > .5 else "")
          + (f"：WARNING 峰值超过 --peak {a.peak:g}" if a.lufs is not None and tp > a.peak else ""))
    return keep, used


def momentary(src, gain=1.0):
    """[(t, momentary loudness of the 400 ms up to t)] of a file's sound."""
    log = subprocess.run(["ffmpeg", "-nostats", "-i", str(src), "-vn", "-af", f"volume={gain},ebur128=metadata=1,ametadata=print:key=lavfi.r128.M:file=-",
                          "-f", "null", "-"], capture_output=True, text=True).stdout
    return list(zip(map(float, re.findall(r"pts_time:([\d.]+)", log)), map(float, re.findall(r"r128\.M=(-?[\w.]+)", log))))


BR = 44100   # the bed in stereo at the file's rate, so its loudness reads as the track's own and the video's


def levels_of(levels):
    """The engine's two music levels as gains: under a voice (30 %) and up (70 %), or MUSIC_LEVELS' dB."""
    g = lambda k, d: 10 ** (levels[k] / 20) if levels.get(k) is not None else d
    return g("under", DUCK), g("open", .7)


def bed_track(beats, tracks, levels):
    """The music as the engine plays it, in stereo at BR: each track under its own beats at its gain, placed at the
    length of its earlier beats plus the clock and looping, silent where MUSIC_OFF is true, under the duck: 30 % (or
    MUSIC_LEVELS.under), coming up to 70 % (MUSIC_LEVELS.open) in MUSIC_UP_IN_PRE lead-ins and MUSIC_UP moments and
    moving between the two at 1 a second as the engine's does. Returns the bed, each file's length, each beat's length
    and a line saying how it was played. ponytail: the crossfades (0.8 s) between tracks are not modelled."""
    import numpy as np
    under, up = levels_of(levels)
    flags = [x for b in beats for x in (list(b[8]) + [False] * len(b[4]))[:len(b[4])]]   # up, at OFF_HZ, the whole film
    env, d = np.empty(len(flags), np.float32), DUCK   # the engine starts at 30 % whatever the levels
    for k, f in enumerate(flags):
        d += max(-1 / OFF_HZ, min(1 / OFF_HZ, (up if f else under) - d)); env[k] = d
    L = sum(b[1] for b in beats)
    bed, lens, end_of = np.zeros((int((L + 1) * BR), 2), np.float32), [], {b[0]: b[1] for b in beats}
    for src, g, tb in tracks:
        x = np.frombuffer(subprocess.run(["ffmpeg", "-v", "error", "-i", src, "-ac", "2", "-ar", str(BR), "-f", "f32le", "-"],
                                         capture_output=True, check=True).stdout, np.float32).reshape(-1, 2)
        lens.append(len(x) / BR); t0, e0 = 0.0, 0
        for bid, end, _, _, off, *_ in beats:
            if bid in tb:
                pos, n = sum(end_of.get(b, 0) for b in tb[:tb.index(bid)]), int(end * BR)
                gainf = np.repeat(env[e0:e0 + len(off)], BR // OFF_HZ)
                gainf = np.concatenate([gainf, np.full(max(0, n - len(gainf)), gainf[-1] if len(gainf) else under, np.float32)])[:n]
                seg = x[(int(pos * BR) + np.arange(n)) % len(x)] * g * gainf[:, None]
                mask = np.repeat(np.array(off, bool), BR // OFF_HZ)[:n]
                seg[:len(mask)][mask] = 0
                i = int(t0 * BR); bed[i:i + n] += seg[:len(bed) - i]
            t0 += end; e0 += len(off)
    lifted = any(flags)
    how = (f"压低到 {20 * math.log10(under):.1f} dB（{under:.0%}）" + (f"，在提前进入与 MUSIC_UP 时刻升到 "
           f"{20 * math.log10(up):.1f} dB（{up:.0%}）" if lifted else "") + ("（MUSIC_LEVELS）" if levels else ""))
    return bed, lens, end_of, how


def effect_spans(beats, dur=duration):
    """[(t0, t1, name)] of every sfx() on the film's timeline: a bed to its `to` or its beat's end, a one-shot for its
    file's length (an archival recording played as itself, a sting)."""
    out, t0 = [], 0.0
    for b in beats:
        for e in b[9]:   # as the engine plays it: from `at` inside the beat, stopped at the beat's end
            if not 0 <= e["at"] < b[1]: continue
            stop = (b[1] if e["to"] is None else min(b[1], e["to"])) if e["loop"] else min(b[1], e["at"] + dur(e["src"]))
            out.append((t0 + e["at"], t0 + stop, e["name"]))
        t0 += b[1]
    return out


def played(effects, g0, d):
    """The effect that covers at least half of the gap at g0 for d s, or None."""
    return next((n for a0, a1, n in effects if min(a1, g0 + d) - max(a0, g0) >= d / 2), None)


def gaps(a):
    import numpy as np
    beats, lang, bgm, film, levels = asyncio.run(timeline(a.url))
    if a.mp4:   # the video's timeline, as export.py cuts it
        beats = video_timeline(beats, film)
    elif film and (waits := [b[0] for b in beats if b[5]]):
        print(f"{', '.join(waits)} 在为读者等待：音乐在那里以 70 % 继续走，所以每经过一个等待，音轨就比这里测得更靠后"
              "（--mp4 测量视频，视频会保留或略过每个等待）")
    L, SR, hop, w = sum(b[1] for b in beats), 16000, 800, 6400   # 400 ms windows every 50 ms
    pcm = lambda src: np.frombuffer(subprocess.run(["ffmpeg", "-v", "error", "-i", src, "-ac", "1", "-ar", str(SR), "-f", "f32le", "-"],
                                                   capture_output=True, check=True).stdout, np.float32)
    voice, t0 = np.zeros(int((L + 1) * SR), np.float32), 0.0
    for bid, end, pre, silent, *_ in beats:
        if silent: t0 += end; continue   # no clip: all of it is a gap
        x = pcm(f"{a.url}audio/{lang}/{bid}.mp3")
        i = int((t0 + pre) * SR); x = x[:max(0, min(len(x), int((t0 + end) * SR) - i))]; voice[i:i + len(x)] += x; t0 += end
    quiet = [20 * np.log10(np.sqrt(np.mean(voice[i:i + w] ** 2)) + 1e-9) < -45 for i in range(0, len(voice) - w, hop)]
    runs, k = [], 0   # voice-free stretches: [first window's start, last window's end]
    while k < len(quiet):
        j = k
        while j < len(quiet) and quiet[j]: j += 1
        if j - k >= 8 and (j - 1) * .05 + .4 < L - .5: runs.append((k * .05, (j - 1) * .05 + .4))   # after the last word, the music's own ending
        k = j + 1
    ids = [b[0] for b in beats]
    tracks = [(a.bed, a.gain if a.gain is not None else .4, ids)] if a.bed else \
             [(src, a.gain if a.gain is not None else g, tb) for src, g, tb in bgm]
    if a.mp4:
        M, what = momentary(a.mp4), f"{a.mp4} 里的混音"
    else:
        if not tracks: sys.exit("页面没有 music()：请给 --bed FILE")
        bed, lens, end_of, duck = bed_track(beats, tracks, levels)
        with tempfile.TemporaryDirectory() as d:
            wav = pathlib.Path(d) / "bed.wav"
            subprocess.run(["ffmpeg", "-v", "error", "-f", "f32le", "-ar", str(BR), "-ac", "2", "-i", "-", str(wav)], input=bed.tobytes(), check=True)
            M = momentary(wav)
        what = "; ".join(f"{src.rsplit('/', 1)[-1]}（{ln:.1f} s{', 循环' if ln < sum(end_of[b] for b in tb if b in end_of) else ''}）"
                         f"增益 {g}，在 {len(tb)} 个 beat 下" for (src, g, tb), ln in zip(tracks, lens)) + f"，{duck}" + \
               ("，MUSIC_OFF 时刻静音" if any(any(b[4]) for b in beats) else "")
    silenced, t0 = [], 0.0   # MUSIC_OFF moments on the timeline: a gap there is meant, not a hole
    for b in beats:
        silenced += [t0 + f / OFF_HZ for f, x in enumerate(b[4]) if x]; t0 += b[1]
    meant = lambda g0, d: any(g0 <= t <= g0 + d for t in silenced)
    effects = effect_spans(beats)   # a gap an effect fills (a recording played as itself) is the effect's, not a hole
    rows = []
    for g0, g1 in runs:
        sel = [m for t, m in M if g0 + .4 <= t <= g1]   # windows wholly inside the gap
        if sel: rows.append((g0, g1 - g0, min(sel)))
    if not rows: sys.exit("没有 0.4 s 或更长的人声空白")
    med = statistics.median(r[2] for r in rows)
    print(f"片子 {L:.2f} s，{len(rows)} 处人声空白；{what}")
    for t, d, m in rows:
        fx = played(effects, t, d) if m <= med - 8 and not a.mp4 else None   # the MP4's mix has the effect in it already
        print(f"{t:6.2f} s 处空隙，持续 {d:4.2f} s：瞬时响度最低 {m:6.1f} LUFS（{m - med:+5.1f}）"
              + ("  <- MUSIC_OFF（页面在这里让音乐静音）" if meant(t, d) else
                 f"  <- 音效 '{fx}' 在这里播放（只有音乐时是安静的；请把两者一起听）" if fx else
                 "  <- 空洞" if m <= med - 8 else ""))
    print(f"空隙响度中位数 {med:.1f} LUFS；{sum(m <= med - 8 and not meant(t, d) and not (not a.mp4 and played(effects, t, d)) for t, d, m in rows)} 处空洞")
    loud = [i for i in range(0, len(voice) - w, hop) if 20 * np.log10(np.sqrt(np.mean(voice[i:i + w] ** 2)) + 1e-9) >= -45]
    last = (loud[-1] + w) / SR if loud else 0.0   # the end of the last word
    tail = [m for t, m in M if last + .4 <= t <= L and not math.isnan(m)]
    if tail and L - last >= .8:   # an end card, not the last word's own ring
        m = statistics.median(tail)
        print(f"结尾：最后一个词之后 {L - last:.2f} s，瞬时响度中位数 {m:6.1f} LUFS（{m - med:+5.1f}）"
              + ("  <- 结尾太静：音轨在片尾之前就衰减完了（music.py cut 按响度挑最后一个音；或用 --end）" if m <= med - 8 else ""))
    if not a.bed and len(bgm) == 1 and len(bgm[0][2]) == len(beats):   # the page's one track under every beat: was it cut for this length?
        dur = duration(bgm[0][0])
        if dur > L / 2 and abs(dur - TAIL - L) > .15:   # ponytail: a track under half the film is a loop, not a cut
            print(f"音轨是 {dur:.2f} s，是按 {dur - TAIL:.2f} s 的片子剪的；这一部是 {L:.2f} s：需要重剪（music.py cut{' --video' if a.mp4 else ''}）")
    return rows, med


# The one test is that the voice stays clear: the music and the beds together sit at least CLEAR dB under the line, and
# an effect's loudest moment at least UNDER_FX under the line's loudest. Where the music and a bed sit inside that is
# taste (effects-and-music.md's starting figures), not a fault: the approved Little Horse runs its river 9 to 15 dB under the voice, and its closest lines (a question
# over the river) sit 5 dB clear of music and river together and are heard.
CLEAR, UNDER_FX = 4, 6


def unclear(v, vmax, under, fx):
    """Why a line may not be heard (empty when it is): v the voice while it speaks, vmax its loudest window, under the
    music and beds together, fx the loudest effect, all momentary LUFS (None: nothing there)."""
    return [w for w, bad in ((f"人声不够清楚：音乐和铺底在它 {CLEAR} dB 以内", under is not None and v - under < CLEAR),
                             ("音效和这句一样响", fx is not None and vmax - fx < UNDER_FX)) if bad]


def mix(a):
    """Every caption line against what sounds under it, at the levels the page plays them: the music bed, the looping
    effect beds (rain, room tone) and the one-shot effects. Each in dB under the line's voice."""
    import numpy as np
    beats, lang, bgm, film, levels = asyncio.run(timeline(a.url))
    L = sum(b[1] for b in beats)
    stem = lambda: np.zeros((int((L + 1) * BR), 2), np.float32)
    voice, beds, shots = stem(), stem(), stem()
    dec = {}
    def pcm(src):
        if src not in dec:
            dec[src] = np.frombuffer(subprocess.run(["ffmpeg", "-v", "error", "-i", src, "-ac", "2", "-ar", str(BR), "-f", "f32le", "-"],
                                                    capture_output=True, check=True).stdout, np.float32).reshape(-1, 2)
        return dec[src]
    def put(track, at, x, g, stop):
        i, j = int(at * BR), min(len(track), int(at * BR) + len(x), int(stop * BR))
        if j > i: track[i:j] += x[:j - i] * g
    lines, t0, lost = [], 0.0, []
    for bid, end, pre, silent, off, ask, video, hold, up, fx, cues in beats:
        if not silent: put(voice, t0 + pre, pcm(f"{a.url}audio/{lang}/{bid}.mp3"), 1, t0 + end)
        for e in fx:   # as the engine plays them: half volume (vol 2 is full), a bed laid again every its length - 0.5 s
            x = pcm(e["src"]); g = .5 * e["vol"]
            if e["loop"]:
                stop, step, at = end if e["to"] is None else min(end, e["to"]), max(.5, len(x) / BR - .5), e["at"]
                while 0 <= at < stop: put(beds, t0 + at, x, g, t0 + stop); at += step
            elif 0 <= e["at"] < end: put(shots, t0 + e["at"], x, g, t0 + end)
            else: lost.append(f"{bid} {e['name']}@{e['at']}")
        for k, c in enumerate(cues):   # [t, line, end?] on the clip's clock
            stop = c[2] if len(c) > 2 and c[2] is not None else cues[k + 1][0] if k + 1 < len(cues) else end - pre
            if stop - c[0] >= .6: lines.append((t0 + pre + c[0], t0 + pre + stop, bid, c[1]))
        t0 += end
    tracks = [(src, g, tb) for src, g, tb in bgm]
    music, how = (bed_track(beats, tracks, levels)[::3] if tracks else (stem(), "no music()"))
    with tempfile.TemporaryDirectory() as d:
        M = {}
        for name, x in (("voice", voice), ("music", music), ("beds", beds), ("under", music + beds), ("effects", shots)):
            f = pathlib.Path(d) / f"{name}.wav"
            subprocess.run(["ffmpeg", "-v", "error", "-f", "f32le", "-ar", str(BR), "-ac", "2", "-i", "-", str(f)], input=x.tobytes(), check=True)
            M[name] = [(t, m) for t, m in momentary(f) if not math.isnan(m)]
    def span(name, t0, t1, f):   # f of the momentary loudness of the 400 ms windows inside [t0, t1], or None (silent)
        v = [m for t, m in M[name] if t0 + .4 <= t <= t1 and m > -70]
        return f(v) if v else None
    print(f"片子 {L:.2f} s，{len(lines)} 句；音乐 {how}。瞬时响度（400 ms）：人声取它说话时（响度在整句最响的 10 dB "
          "以内的窗口），音乐、铺底与两者合起来取整句上的中位数，音效取最响的时刻对照整句最响处。短于 1 s 的句子按它第一秒"
          "测量，它的人声按最响的窗口，所以一个词的句子（\"Yep.\"）测在词上，而不是后面的安静处")
    print("人声单位为 LUFS；其他列为相对人声的 dB（-12：比人声低 12 dB），fx 对照整句最响处")
    print(f"{'时刻':>7}  {'beat':10} {'人声':>6} {'音乐':>7} {'铺底':>7} {'合计':>7} {'fx':>7}  台词")
    rows, flags = [], 0
    for t0, t1, bid, text in lines:
        short, t1 = t1 - t0 < 1, max(t1, t0 + 1.0)
        vmax = span("voice", t0, t1, max)
        if vmax is None: continue
        # while it speaks, not its pauses; a word or two fills no more than a window or two, so its loudest is its level
        v = vmax if short else span("voice", t0, t1, lambda ms: statistics.median(m for m in ms if m > vmax - 10))
        mu, bd, un = (span(k, t0, t1, statistics.median) for k in ("music", "beds", "under"))
        fx = span("effects", t0, t1, max)
        why = unclear(v, vmax, un, fx)
        flags += bool(why)
        rel = lambda x, ref=v: f"{x - ref:+7.1f}" if x is not None else f"{'-':>7}"
        print(f"{t0:7.2f}  {bid:10} {v:6.1f} {rel(mu)} {rel(bd)} {rel(un)} {rel(fx, vmax)}  {text[:48]}" + (f"  <- {', '.join(why)}" if why else ""))
        rows.append((v, mu, bd, un))
    med = lambda xs: statistics.median(xs) if xs else None
    dm, db = med([v - mu for v, mu, _, _ in rows if mu is not None]), med([v - bd for v, _, bd, _ in rows if bd is not None])
    du = min((v - un for v, _, _, un in rows if un is not None), default=None)
    gap_mu = med([m for t, m in M["music"] if m > -70 and not any(a0 <= t <= a1 + .4 for a0, a1, *_ in lines)])
    line_mu = med([mu for _, mu, _, _ in rows if mu is not None])
    print(f"中位数：音乐比人声低 {dm:.1f} dB" if dm is not None else "台词下面没有音乐", end="")
    print(f"，铺底低 {db:.1f} dB" if db is not None else "", end="")
    print(f"；两者合起来每句至少低 {du:.1f} dB" if du is not None else "", end="")
    print(f"；句子之间的音乐比句子下面 {gap_mu - line_mu:+.1f} dB" if gap_mu is not None and line_mu is not None else "")
    print(f"{flags} 句被标出（音乐和铺底合起来比人声低不到 {CLEAR} dB，或音效最响的时刻在整句最响处 {UNDER_FX} dB 以内）："
          "被标出的句子可能不好听清，请听一遍；其余是品味问题，effects-and-music.md 的数字就是参考片子所在的位置")
    if lost: print(f"排在 beat 结束之后、永远不会播放的音效：{', '.join(lost)}")
    return rows


def selftest():
    """A 30 s recording: tone, two rests (0.5 s at 16 s, 0.4 s at 20 s), a last note ending at 28 s, then silence. Cut to
    a 14 s film with --rests: both rests found and taken out, the in-point earlier by them and the crossfades, the last
    note still at 14 s of the cut, the file levelled; without --rests the in-point is plain end minus length."""
    with tempfile.TemporaryDirectory() as d:
        src, out = pathlib.Path(d) / "rec.wav", pathlib.Path(d) / "cut.mp3"
        tone = "0.3*sin(2*PI*330*t)*(1-between(t,16,16.5))*(1-between(t,20,20.4))*lt(t,28)"
        subprocess.run(["ffmpeg", "-v", "error", "-f", "lavfi", "-i", f"aevalsrc='{tone}':d=30:s=44100", str(src)], check=True)
        assert abs(last_note(src) - 28) < .05, last_note(src)
        a = argparse.Namespace(src=src, out=out, url=None, length=14.0, video=False, end=None, start=None, shift=0.0, rests=-40.0, af="", even=False, lufs=-16.0, peak=-1.5, lift=[], at=0.0, fit=0.0)
        keep, used = cut(a)
        assert len(used) == 2 and abs(used[0][0] - 16) < .05 and abs(used[1][1] - 20.4) < .05, used
        assert abs(keep[0][0] - (28 - 14 - .9 - 2 * XF)) < .1, keep[0]
        i, tp, dur, _ = lv.measure(out)
        assert abs(i + 16) < .6 and tp <= -1.5 and abs(dur - 16) < .1, (i, tp, dur)
        rest = [s for s in silences(out, -40, .25) if s[0] < 13.9]   # the silence after the last note stays
        assert not rest, f"剪出的 clip 里还留着休止：{rest}"
        a.rests, a.lufs = None, None
        keep, _ = cut(a)
        assert abs(keep[0][0] - 14) < .05 and len(keep) == 1, keep
        # --at: 3 s of silence first, the last note still on the film's end; a 30 s film needs --fit (28 s to the note)
        a.at = 3.0; keep, _ = cut(a)
        assert abs(keep[0][0] - (28 - 11)) < .05, keep
        assert silences(out, -50, 2.5) and silences(out, -50, 2.5)[0][0] < .05 and 2.9 < silences(out, -50, 2.5)[0][1] < 3.2, silences(out, -50, 2.5)
        a.at, a.length, a.fit = 0.0, 29.0, .05; keep, _ = cut(a)
        assert keep[0][0] < .2 and abs(last_note(out) - 29) < .3, (keep, last_note(out))
        # --from: a part from a chosen point (the recording's opening, not its coda), rests taken out after it
        a.src, a.length, a.fit, a.start = src, 10.0, 0.0, 2.0; keep, _ = cut(a)   # --fit left a.src on its slowed copy
        assert abs(keep[0][0] - 2) < .01 and abs(lv.measure(out)[2] - 12) < .1, keep
        a.start, a.rests = 12.0, -40.0; keep, used = cut(a)
        assert abs(keep[0][0] - 12) < .05 and len(used) == 2, (keep, used)
        a.start, a.length = 15.0, 8.0; keep, used = cut(a)   # a rest just after the in-point: the start stays put
        assert keep[0][0] == 15 and len(used) == 2, (keep, used)
        a.start, a.length = 19.0, 10.6   # 10.6 s fits after 19 s, but not once the rests at 20 s and 28 s come out
        try: cut(a); raise AssertionError("把休止剪掉后就不够长的一段必须停下")
        except SystemExit as e: assert "已把它的休止剪掉" in str(e), e
        a.start, a.rests = 25.0, None
        try: cut(a); raise AssertionError("--from 超出录音长度的位置必须停下")
        except SystemExit as e: assert "比这一段加淡出需要的" in str(e), e
        a.start, a.length = 24.0, 5.0; keep, _ = cut(a)   # the recording ends 1 s after the part: a 1 s fade, said
        assert abs(lv.measure(out)[2] - 6) < .1, lv.measure(out)
        a.start = 25.3
        try: cut(a); raise AssertionError("没有空间淡出的一段必须停下")
        except SystemExit as e: assert "比这一段加淡出需要的" in str(e), e
    # the video's timeline: a listen-and-find stop out, `video: S` cut at S, a film's wait held, `video: true` as it is
    beats = [("a", 5, 0, False, [], False, None, None), ("find", 4, 0, False, [], True, False, None), ("mill", 6, 0, False, [], True, 3.6, None),
             ("fire", 2, 0, False, [], True, None, None), ("end", 3, 0, False, [], False, True, None)]
    assert [b[1] for b in video_timeline(beats, True)] == [5, 3.6, 3.5, 3], video_timeline(beats, True)
    assert [b[0] for b in video_timeline(beats, False)] == ["a", "end"], "课文的问题型 beat 应被略过"
    # gaps: a wordless opening filled by a recording played as an effect is named as the effect, not a hole
    fx = lambda at, name, loop=False, to=None: {"at": at, "name": name, "vol": 1, "loop": loop, "to": to, "src": name}
    beats = [("open", 10, 0, True, [], False, None, None, [], [fx(.5, "air-to-ground")], []),
             ("rain", 8, 0, False, [], False, None, None, [], [fx(0, "rain", True, 5)], [])]
    E = effect_spans(beats, dur=lambda src: 9.0)
    assert E == [(.5, 9.5, "air-to-ground"), (10, 15, "rain")], E
    short = [("a", 5, 0, False, [], False, None, None, [], [fx(4, "long"), fx(6, "late")], [])]   # a one-shot stops with its beat
    assert effect_spans(short, dur=lambda src: 20.0) == [(4, 5, "long")], effect_spans(short, dur=lambda src: 20.0)
    assert played(E, 0, 10.6) == "air-to-ground" and played(E, 14, 3) is None and played(E, 12, 2) == "rain"
    # mix: a river 9 dB under the voice is taste, not a fault; music and beds within 4 dB of it, or a loud effect, are flagged
    assert not unclear(-18, -15, -27, None) and not unclear(-18, -15, -23, -22), "清楚 5 dB 的句子应听得见"
    assert unclear(-18, -15, -20, None) and unclear(-18, -15, None, -17) and not unclear(-18, -15, None, None)
    print("music.py 自检通过")


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--selftest", action="store_true", help="在合成录音上检查剪接与入点")
    sub = ap.add_subparsers(dest="cmd")
    c = sub.add_parser("cut", help="把录音剪到片子的长度，结束在它的最后一个音上")
    c.add_argument("src", type=pathlib.Path); c.add_argument("out"); c.add_argument("chapter", nargs="?", help="chNN，配 --url 给书")
    c.add_argument("--url", help="用 HTTP 提供的书（http://localhost:8765/<book>/），或章自己的 URL")
    c.add_argument("--length", type=float, help="片子长度（秒），不读页面")
    c.add_argument("--video", action="store_true", help="剪到导出 MP4 的长度（export.py 的 `video` 与 `hold`），而不是页面的长度")
    c.add_argument("--end", type=float, help="录音最后一个音的位置（秒；默认：响度落在本体 10 LU 以内的最后时刻）")
    c.add_argument("--from", dest="start", type=float, metavar="S", help="从录音的 S 秒起取一段，长片子的（或 --length 的）秒数，在结尾淡出，而不是结束在最后一个音上")
    c.add_argument("--shift", type=float, default=0.0, help="把入点移动这么多秒（-1：最后一个音比片尾晚一秒）")
    c.add_argument("--at", type=float, default=0.0, metavar="T", help="音乐在片子 T 秒处进入（开场之后）：剪出的开头是 T 秒静音")
    c.add_argument("--fit", type=float, nargs="?", const=.05, default=0.0, metavar="K",
                   help="到最后一个音不够长的录音会被放慢来凑，最多 K（默认 0.05：5 %%），音高不变")
    c.add_argument("--rests", type=float, nargs="?", const=-40.0, metavar="DB", help="剪掉低于 DB（默认 -40）且持续 0.25 s 及以上的休止")
    c.add_argument("--af", default="", help="作用在剪出的 clip 上的 ffmpeg 滤镜，例如 EQ 挖坑或更温和的 dynaudnorm")
    c.add_argument("--even", action="store_true", help="dynaudnorm 加温和压缩器")
    c.add_argument("--lift", action="append", default=[], metavar="T[:DB]", help="把 T 秒附近的剪出的 clip 抬高 DB（默认 6）dB；可重复")
    c.add_argument("--lufs", type=float, default=-16.0, help="文件的整体响度（默认 -16）")
    c.add_argument("--peak", type=float, default=-1.5, help="真峰值上限，单位 dBTP（默认 -1.5）")
    x = sub.add_parser("mix", help="每一句字幕对照它下面的音乐、音效铺底与音效")
    x.add_argument("chapter", nargs="?", help="chNN，配 --url 给书")
    x.add_argument("--url", required=True, help="用 HTTP 提供的书（http://localhost:8765/<book>/），或章自己的 URL")
    g = sub.add_parser("gaps", help="人声空白处铺底的响度")
    g.add_argument("chapter", nargs="?", help="chNN，配 --url 给书")
    g.add_argument("--url", required=True, help="用 HTTP 提供的书（http://localhost:8765/<book>/），或章自己的 URL")
    g.add_argument("--mp4", help="改为测量这个导出的混音，而不是页面上的音轨")
    g.add_argument("--bed", help="改为测量这个音乐文件，而不是页面第一条 music() 音轨")
    g.add_argument("--gain", type=float, help="它的 music() 增益（默认：页面的，否则 0.4）")
    a = ap.parse_args()
    if a.selftest: return selftest()
    if a.cmd is None: ap.error("cut、gaps 或 mix（或 --selftest）")
    if a.url: a.url = chapter_url(a.url, a.chapter)
    if a.cmd == "cut" and a.url is None and a.length is None: ap.error("cut 需要 --url 或 --length")
    {"cut": cut, "gaps": gaps, "mix": mix}[a.cmd](a)


if __name__ == "__main__":
    main()
