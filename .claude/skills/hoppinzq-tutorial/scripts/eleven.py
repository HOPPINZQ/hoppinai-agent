#!/usr/bin/env python3
"""用 OpenRouter 的 ElevenLabs 音色做旁白；mark 与字幕 cue 来自本地字对齐（faster-whisper）。

    uv run --with faster-whisper --with numpy python eleven.py content/<book>/ch01/narration.en.json site/<book>/ch01/audio/en
    ... [--model elevenlabs/eleven-v4] [--voice george] [--only beat,beat] [--dry] [--ledger books/<book>/art/costs.tsv]
    ... [--lufs -14] [--peak -1.5] [--no-level] [--max-pause 0.3] [--tempo 1.1]

输入与输出和 tts.py 相同：旁白文件的 beat（里面带 [[mark]] 标签）进，<beat>.mp3 与 timings.js（每个 beat 的
{dur, marks, cues}）出，页面分不出两者。音色与模型来自参数，否则来自旁白文件（"voice"、"model"），再否则是
george 与 eleven-v4；OpenRouter 提供 21 个预设音色。一个 beat 可以是 {"speaker": 名字, "text": ...}，角色音色写在
文件的 "voices" 下，与 tts.py 一样（没有 speaker：用文件的音色）；还可以有 "sub"：另一种语言的一行，它的字幕就是
它唯一的 caption cue，即使关了字幕也显示（forced）；Whisper 会检测那一行的语言。

ElevenLabs 不返回字时间，所以每个 clip 在本地转写（faster-whisper 的 base.en，其他语言用 base，语言来自文件名
narration.<lang>.json；第一次运行会下载模型），再把脚本里的词按顺序匹配到听到的词（中文与日文词间没有空格，按字
匹配）；每个 [[mark]] 是它后面那个词开始的时间，每句一条字幕 cue（。！？也算一句），冒号后的分句也各一条，按
tts.py 自己的规则切分（"Mr." 与 "e.g." 不算句末）。Whisper 会把读出的数字写成阿拉伯数字（"a hundred and twenty"
听成 "120"）：数字的第一个词会匹配到这样的听到数字，所以放在它上面的 mark 落在数字开头。重跑时会打印相对旧
timings.js 移动超过 0.1 s 的 mark。每个听到的词的时间也会写进旁白文件旁的 .timings.json（与 tts.py 写的一样），
所以绘本片的 mouths.py 与 join.py --words 也能用这些 clip。Whisper 在停顿里开始的词（常常如此，最多提前 0.7 s）会
移到声音恢复的位置，运行时会打印出来。音频用 ffmpeg 解码，不用 PyAV（faster-whisper 的 PyAV 版本会冲突）。需要
ffmpeg。

v4 的音频标签如 [cackles] 或 [whispers] 是表演：它们会被演出来，不会读出来，也不进字幕。
价格：约每字符 $0.00008（十分钟片子约 $0.65）。付费之前，运行时会打印要合成的字符数与估算成本；--dry 到此为止。
--ledger 把本次合成的字符数（中途停下时也算，比如因余额 402：timings.js 这时有已完成的 beat，没轮到的 beat 保留旧
时间，因为它们的 clip 没变，运行时会点名每个仍用旧 take 或还没配音的 beat）与估算成本追加到 paint.py 写的那本账
（OpenRouter 不为语音报告成本）。

每个 beat 的 clip 缓存在旁白文件旁的 .eleven/<beat>.<hash>.mp3（模型、音色与文字的 hash），所以移动 mark 或重跑永远
不会付两次钱。--only 重新取列出的 beat（新的一次付费 take，即使文字没变），其他 beat 的 mp3 与 timings 保持不动。
就地整平过的 clip（level.py）会被之后的运行保留，直到它的 take 改变：.eleven/takes.json 记录每个输出 clip（按文件夹
和名字，en/open.mp3）是从哪个 take 复制来的。密钥从 ~/.config/openrouter/key 或 $OPENROUTER_API_KEY 读取。

ElevenLabs 输出约 -23 LUFS，在音乐下会沉下去，所以每个输出 clip 都按 level.py 整平到 --lufs（默认 -14）、真峰值
不超过 --peak（默认 -1.5 dBTP），运行时打印每个 clip 整平前后的响度；已经合适电平的 clip 原样保留，所以重跑什么也不改。
--no-level 保留服务给出的电平（之后用 level.py --lufs 整平）。--max-pause S 把 clip 内部（低于 -38 dB，不含首尾静音）
长于 S 的每个停顿缩短到 S，两侧各留 S/2：短视频的时长藏在声音自己的句间停顿里（0.4 到 1.0 s）。它在对齐之前运行，
所以 mark 与 cue 来自缩短后的 clip；缩短过的 clip已经没有可缩短的停顿，重跑会保留它。所有 beat 的所有停顿用同一个
上限；一个该保持很长的停顿（片子的转折）需要那个 beat 不带它单独跑。ffmpeg 缩短失败的 clip 保留它的停顿，运行时会
点名。

一个 speaker 还可以在 "voice" 旁带 "af"：一个 ffmpeg 音频滤镜（带 [labels] 时是滤镜图），在 tempo 与停顿之后、
整平之前作用在它的每个 clip 上，用来做假声或机器人声。它属于 take（takes.json 会记录），所以重跑不会把 clip 处理两次，
改了滤镜也会免费地重新处理缓存的 take；字在未处理的 clip 上对齐，保存在 .eleven/<beat>.untreated.mp3，长度变化超过
0.06 s 的滤镜会被点名，只裁掉最后一个字之后静音的滤镜会说明 mark 不受影响。

--tempo K（或旁白文件里的 "tempo": K，重跑时不用再给参数）把每个 clip 加速（1.1：快十分之一）或放慢，音高不变
（ffmpeg atempo，0.5 到 2），在停顿、整平和对齐之前，所以 mark、cue 和响度都来自实际听到的 clip。takes.json 把
tempo 与 take 一起记录，所以重跑会保留加速过的 clip，改 tempo 会从缓存的 take 重做（不付新的 take 钱）。
"""
import argparse, atexit, hashlib, json, pathlib, re, subprocess, sys, urllib.error, urllib.request
from paint import key
from ledger import append
from tts import split_marks, mark_times, duration, write_atomic, tokens, sentences, js_object, treat, respell
from silence import silences
import level as lv

TAG = re.compile(r"(?<!\[)\[[^\[\]]+\](?!\])")   # a v4 audio tag, not a [[mark]]
PRICE = 0.00008   # USD per character

ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
ap.add_argument("narration"); ap.add_argument("out")
ap.add_argument("--model"); ap.add_argument("--voice")
ap.add_argument("--only", default="", help="要重新取的 beat，逗号分隔")
ap.add_argument("--dry", action="store_true", help="打印将要合成的文字与成本，然后停下")
ap.add_argument("--ledger", help="把估算追加到制表符分隔的成本日志，例如 books/<book>/art/costs.tsv")
ap.add_argument("--lufs", type=float, default=-14, help="把每个 clip 整平到这个整体响度（默认 -14）")
ap.add_argument("--peak", type=float, default=-1.5, help="整平后 clip 的真峰值上限，单位 dBTP（默认 -1.5）")
ap.add_argument("--no-level", action="store_true", help="保留语音服务给出的电平")
ap.add_argument("--max-pause", type=float, metavar="S", help="把 clip 内长于 S 秒的停顿缩短到 S")
ap.add_argument("--tempo", type=float, metavar="K", help="把 clip 速度改为 K（1.1），音高不变（默认：旁白文件的 \"tempo\"，否则 1）")
a = ap.parse_args()
spec = json.loads(pathlib.Path(a.narration).read_text(encoding="utf-8-sig"))
tempo = a.tempo or spec.get("tempo", 1)
if not .5 <= tempo <= 2: sys.exit(f"--tempo {tempo}：请给 0.5 到 2")
model = a.model or spec.get("model", "elevenlabs/eleven-v4")
lang = pathlib.Path(a.narration).stem.split(".")[-1]
if not re.fullmatch(r"[a-z]{2,3}", lang):   # Whisper is told the language: "narration" would stop it with a ValueError
    sys.exit(f"{a.narration}：请把文件命名为 narration.<language>.json（narration.en.json、narration.zh.json）；转写的语言取自文件名")
out = pathlib.Path(a.out); out.mkdir(parents=True, exist_ok=True)
cache = pathlib.Path(a.narration).parent / ".eleven"; cache.mkdir(exist_ok=True)
only = set(filter(None, a.only.split(",")))
if only - spec["beats"].keys():
    sys.exit(f"--only：没有 beat {', '.join(sorted(only - spec['beats'].keys()))}")


# libmp3lame in ffmpeg 9 refuses the odd-sized frames a trim, a concat or atempo hands it ("inadequate AVFrame plane
# padding ... Error encoding a frame"): whole 1152-sample frames go in instead (music.py meets the same bug in adelay)
FRAMES = "asetnsamples=n=1152:p=0"


def encode(mp3, args):
    """Re-encode mp3 in place through ffmpeg args; on a failure the clip stays as it was and ffmpeg's last line is returned."""
    tmp = mp3.with_suffix(".part")
    r = subprocess.run(["ffmpeg", "-y", "-v", "error", "-i", str(mp3), *args, "-b:a", "128k", "-f", "mp3", str(tmp)],
                       capture_output=True, text=True)
    if r.returncode:
        tmp.unlink(missing_ok=True)
        return (r.stderr.strip().splitlines() or [f"ffmpeg 退出码 {r.returncode}"])[-1]
    tmp.replace(mp3)


def tighten(mp3, cap):
    """Shorten the pauses inside mp3 longer than cap to cap, in place; returns the seconds cut (0 when ffmpeg failed,
    which is printed: the clip keeps its pauses)."""
    dur, cuts = duration(mp3), []
    for x, y in silences(mp3, .3, -38):
        if x > .05 and y < dur - .05 and y - x > cap + .05:   # inside the clip; one already near the cap stays
            cuts.append((x + cap / 2, y - cap / 2))
    if not cuts: return 0.0
    keep = list(zip([0.0] + [y for _, y in cuts], [x for x, _ in cuts] + [None]))
    parts = "".join(f"[0]atrim={x:.3f}{'' if y is None else f':{y:.3f}'},asetpts=N/SR/TB[p{i}];" for i, (x, y) in enumerate(keep))
    err = encode(mp3, ["-filter_complex", parts + "".join(f"[p{i}]" for i in range(len(keep))) + f"concat=n={len(keep)}:v=0:a=1,{FRAMES}"])
    if err:
        print(f"{mp3.name}：WARNING 停顿没有缩短，clip 保留原样：ffmpeg 说 {err!r}", file=sys.stderr)
        return 0.0
    return sum(y - x for x, y in cuts)


def atempo(mp3, k):
    err = encode(mp3, ["-filter:a", f"atempo={k},{FRAMES}"])
    if err: sys.exit(f"{mp3}：--tempo {k} 没能生效：ffmpeg 说 {err!r}")


def speak(text, voice, dst):
    body = json.dumps({"model": model, "input": text, "voice": voice, "response_format": "mp3"}).encode()
    k = key()
    req = urllib.request.Request("https://openrouter.ai/api/v1/audio/speech", body,
                                 {"Authorization": f"Bearer {k}", "Content-Type": "application/json"})
    try:
        data = urllib.request.urlopen(req, timeout=300).read()
    except urllib.error.HTTPError as e:
        sys.exit(f"{e.code} {e.read().decode(errors='replace').replace(k, '***')[:500]}")
    if not data.startswith(b"ID3") and not (data[:1] == b"\xff" and len(data) > 1 and data[1] & 0xE0 == 0xE0):
        sys.exit(f"不是音频：{data[:300]!r}")
    tmp = dst.with_suffix(".part"); tmp.write_bytes(data); tmp.replace(dst)   # a half-written take is never a cached one


norm = lambda w: re.sub(r"\W", "", w.lower())
NUM = re.compile("(?:zero|one|two|three|four|five|six|seven|eight|nine|ten|eleven|twelve|thirteen|fourteen|fifteen|sixteen|"
                 "seventeen|eighteen|nineteen|twenty|thirty|forty|fifty|sixty|seventy|eighty|ninety|hundred|thousand|million|billion)+")
JOIN = {"a", "an", "and", "point", "half"}   # inside a number: "a hundred and twenty", "seven point one"
asr = {}
tf = out / "timings.js"
old = {}
if tf.exists():
    old = js_object(tf)
tk = cache / "takes.json"   # output clip -> the cached take it was copied from
clip_key = lambda f: "/".join(pathlib.Path(f).parts[-2:])   # en/open.mp3: the same in any clone (older runs: the full path)
takes = {clip_key(k): v for k, v in json.loads(tk.read_text(encoding="utf-8")).items()} if tk.exists() else {}
takes0 = dict(takes)   # as the run found them: a clip whose take this run has not replaced still matches its old timings
beats = []
for beat, raw in spec["beats"].items():
    who = raw.get("speaker") if isinstance(raw, dict) else None
    if who is not None and who not in spec.get("voices", {}):
        sys.exit(f"{beat}：speaker {who!r} 不在旁白文件的 \"voices\" 里")
    voice = spec["voices"][who].get("voice") if who is not None else a.voice or spec.get("voice", "george")
    if not voice: sys.exit(f"{beat}：它的 speaker {who!r} 在旁白文件的 \"voices\" 下没有 \"voice\"")
    af = spec["voices"][who].get("af") if who is not None else None   # the speaker's own treatment, an ffmpeg filter
    sub = raw.get("sub") if isinstance(raw, dict) else None   # a foreign line's subtitle, its one cue
    raw = raw["text"] if isinstance(raw, dict) else raw
    try:
        clean, marks, shown = split_marks(raw)   # clean keeps audio tags: they go to the voice; shown: {{shown|spoken}}
    except ValueError as e:
        sys.exit(f"{beat}：{e}")
    cached = cache / f"{beat}.{hashlib.sha1(f'{model}|{voice}|{clean}'.encode()).hexdigest()[:12]}.mp3"
    fresh = beat in only if only else not cached.exists()   # --only takes its beats again, cached or not
    beats.append((beat, voice, sub, clean, marks, shown, cached, fresh, af))
todo = sum(len(b[3]) for b in beats if b[7])
print(f"{sum(b[7] for b in beats)} 个 beat 待合成，{todo} 个字符，约 ${todo * PRICE:.2f}", flush=True)
if a.dry:
    sys.exit()
timings, spent = {}, 0
wc_path = pathlib.Path(a.narration).with_suffix(".timings.json")   # every word's heard time, for mouths.py and join.py
wcache = json.loads(wc_path.read_text(encoding="utf-8")) if wc_path.exists() else {}


def charge():
    """Log what was paid for, once the takes are made: a run stopped partway logs only its finished takes."""
    if a.ledger and spent:
        append(a.ledger, a.out, model, f"tts{spent}c", f"{spent * PRICE:.4f}")


atexit.register(charge)   # at the end, or when a later step (a failed take, Whisper) stops the run
done = []


def save():
    """timings.js, takes and word times for every beat finished so far: a run stopped partway (a 402 for credit) keeps
    what it paid for usable, keeps the old timings of the beats it did not reach (their clips are the ones those
    timings were made on), and says what is missing."""
    stale = []
    for beat, *_, fresh, _af in beats:
        mp3 = out / f"{beat}.mp3"
        if beat not in timings and beat in old and mp3.exists() and takes.get(clip_key(mp3)) == takes0.get(clip_key(mp3)):
            timings[beat] = old[beat]; stale += [beat] if fresh else []
    if stale: print(f"WARNING {len(stale)} 个 beat 保留旧 take，没有重新配音：{', '.join(stale)}", file=sys.stderr)
    ordered = {b[0]: timings[b[0]] for b in beats if b[0] in timings}
    write_atomic(tf, "window.TIMINGS = " + json.dumps(ordered, indent=1, ensure_ascii=False) + ";\n")
    write_atomic(tk, json.dumps(takes, indent=1))
    write_atomic(wc_path, json.dumps(wcache, indent=1, ensure_ascii=False))
    left = [b[0] for b in beats if b[0] not in timings]
    if left: print(f"WARNING {len(left)} 个 beat 没有配音，已从 {tf} 中省去：{', '.join(left[:12])}{' …' if len(left) > 12 else ''}", file=sys.stderr)


atexit.register(lambda: done or save())   # stopped partway: keep the finished beats
for beat, voice, sub, clean, marks, shown, cached, fresh, af in beats:
    if only and beat not in only and beat in old:
        timings[beat] = old[beat]; continue   # --only leaves the other beats alone
    if not fresh and not cached.exists():
        print(f"{beat}：WARNING 不在 {tf} 里也没有缓存，已省去：不带 --only 运行才能生成它", file=sys.stderr); continue
    if fresh:
        speak(clean, voice, cached); spent += len(clean); print(f"{beat}：已合成")
    mp3 = out / f"{beat}.mp3"
    take = cached.name + (f"@{tempo:g}" if tempo != 1 else "") + (f"|af {hashlib.sha1(af.encode()).hexdigest()[:8]}" if af else "")
    new = fresh or not mp3.exists() or takes.get(clip_key(mp3)) != take   # else keep it: perhaps levelled since
    def untreated(dst):   # the take as heard before any treatment: tempo, then the pauses
        dst.write_bytes(cached.read_bytes())
        if tempo != 1: atempo(dst, tempo)
        return a.max_pause and tighten(dst, a.max_pause)
    raw = cache / f"{beat}.untreated.mp3"   # a treated speaker's words are aligned on this, not on the robot or the echo
    if new:
        cut = untreated(mp3); takes[clip_key(mp3)] = take
        if af: raw.write_bytes(mp3.read_bytes()); treat(mp3, af, beat)
    elif a.max_pause and not af: cut = tighten(mp3, a.max_pause)   # a treated clip keeps the pauses it was treated with
    else: cut = 0
    if af and not raw.exists(): untreated(raw)   # the clip itself stays as it is
    if cut: print(f"{beat}：超过 {a.max_pause} s 的停顿已缩短，-{cut:.2f} s")
    if not a.no_level: print(lv.one(mp3, mp3, argparse.Namespace(lufs=a.lufs, gain=None, peak=a.peak)), flush=True)
    heard_from = raw if af else mp3
    m = "base" if sub or lang != "en" else "base.en"
    if m not in asr:
        import numpy as np
        from faster_whisper import WhisperModel
        asr[m] = WhisperModel(m, device="cpu", compute_type="int8")
    pcm = subprocess.run(["ffmpeg", "-v", "error", "-i", str(heard_from), "-f", "f32le", "-ac", "1", "-ar", "16000", "-"],
                         capture_output=True, check=True).stdout
    segs, _ = asr[m].transcribe(np.frombuffer(pcm, np.float32), word_timestamps=True, language=None if sub else lang)
    heard = []   # each heard word; a Chinese or Japanese one split into characters spread over its time, as the script is
    for s in segs:
        for w in s.words:
            ts = [norm(t) for t in tokens(w.word) if norm(t)]
            heard += [(t, round(w.start + (w.end - w.start) * k / len(ts), 3)) for k, t in enumerate(ts)]
    # the script's words (audio tags blanked out, positions kept), matched to heard words in order with a small look-ahead
    spoken = TAG.sub(lambda m: " " * len(m.group()), clean)
    toks = [w for w in tokens(spoken) if norm(w)]
    ws, times, j, run = [norm(w) for w in toks], [], 0, None
    for i, w in enumerate(ws):
        win = range(j, min(j + 6, len(heard)))
        if run is not None and (NUM.fullmatch(w) or w in JOIN) and not re.search(r"[.,:;!?]$", toks[i - 1]):
            k = j if j < len(heard) and heard[j][0] == w else None   # the rest of a number heard as digits ("million")
            times.append(run if k is None else heard[k][1]); j = j if k is None else k + 1   # else at the digits' start
            continue
        k = next((k for k in win if heard[k][0] == w or len(w) >= 4 and heard[k][0].startswith(w[:4])), None)
        run = None
        if NUM.fullmatch(w) or w in JOIN and i + 1 < len(ws) and NUM.fullmatch(ws[i + 1]):   # a number's first word
            d = next((k for k in win if any(c.isdigit() for c in heard[k][0])), None)
            if d is not None and (k is None or d < k): k, run = d, heard[d][1]
        times.append(None if k is None else heard[k][1]); j = j if k is None else k + 1
    dur = duration(mp3)
    # Whisper starts a word that follows a pause inside the pause (up to 0.7 s early, the mouth moving in silence):
    # a word heard inside a silence starts where the sound comes back
    gaps = [(a, b) for a, b in silences(heard_from) if b < dur - .05]
    for i, v in enumerate(times):
        g = next(((a, b) for a, b in gaps if v is not None and a - .02 <= v < b - .02), None)
        if g:
            print(f"{beat}：{toks[i]!r} 从 {v:.2f} 移到停顿结束处 {g[1]:.2f}")
            times[i] = round(g[1], 3)
    # ... or puts the word after a pause before it ("river? Isn't it" heard as Isn't@0.54, pause 0.78-1.21, it@1.46):
    # when no word starts where a pause of 0.2 s or more ends and the next word comes later than 0.2 s after it,
    # (0.3 s missed "Nothing. I ran maintain.": a 0.29 s pause, "I" heard 0.47 s early)
    # the last word before the pause is the one spoken there
    for g0, g1 in gaps:   # (not a, b: `a` holds the arguments)
        if g1 - g0 < .2 or any(v is not None and abs(v - g1) < .03 for v in times): continue
        k = max((q for q, v in enumerate(times) if v is not None and v < g0), default=None)
        n = next((v for v in times[k + 1:] if v is not None), None) if k is not None else None
        if k is not None and k > 0 and n is not None and n > g1 + .2:
            print(f"{beat}：{toks[k]!r} 从 {times[k]:.2f} 越过停顿移到 {g1:.2f}")
            times[k] = round(g1, 3)
    for i, v in enumerate(times):   # words Whisper merged or split: halfway between their known neighbours
        if v is None:
            prev = next((times[q] for q in range(i - 1, -1, -1) if times[q] is not None), 0.0)
            nxt = next((times[q] for q in range(i + 1, len(times)) if times[q] is not None), dur)
            times[i] = round(prev + (nxt - prev) * .5, 3)
    words = list(zip(times, toks))
    # caption cues: one per sentence or clause after a colon (long documentary sentences), at its first word
    # (tts.py's own splitter, so "Mr. Lee" goes on, "I... I can't" stays one line and 。！？ end a sentence)
    cues, i = [], 0
    for s0, s1 in sentences(spoken, colon=True):   # spoken: a tag parts words
        n = len([w for w in tokens(spoken[s0:s1]) if norm(w)])
        if n: cues.append([round(times[i], 3) if i < len(times) else 0, re.sub(r"\s+", " ", spoken[s0:s1]).strip()]); i += n
    if cues: cues[0][0] = min(cues[0][0], .1)
    timings[beat] = {"dur": dur, "marks": mark_times(clean, marks, words), "cues": [[0, sub]] if sub else respell(cues, shown, beat)}
    if sub: timings[beat]["forced"] = True
    wcache[beat] = {"dur": dur, "words": [[t, w] for t, w in words], "lag": 0}   # heard times: no Edge lead to correct
    moved = [f"{k} {old[beat]['marks'][k]} -> {v}" for k, v in timings[beat]["marks"].items()
             if k in old.get(beat, {}).get("marks", {}) and abs(old[beat]["marks"][k] - v) > .1]
    if moved: print(f"{beat}：mark 移动了：{', '.join(moved)}")
    print(f"{beat}：{dur} s，{len(marks)} 个 mark")
save(); done.append(1)
print(f"{len(timings)} 个 beat 已写进 {tf}；合成 {spent} 个字符，约 ${spent * PRICE:.2f}")
if a.no_level:   # level.py's own default is a picture book's -18, not the -14 this run would have given
    print(f"--no-level：clip 保持服务给出的电平（约 -23 LUFS）。处理完后，请把它们整平到这里要的响度："
          f"level.py {out}/*.mp3 --lufs {a.lufs:g} --peak {a.peak:g}（level.py 单独使用时是 -18 LUFS）")
