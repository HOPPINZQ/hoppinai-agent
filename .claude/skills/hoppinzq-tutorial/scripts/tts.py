"""用 Edge TTS 或 Kokoro 生成旁白音频与字级 mark 时间。

用法（在项目根目录运行；SKILL 是本 skill 的目录）：
    uv run --with edge-tts $SKILL/scripts/tts.py content/<book>/ch01/narration.en.json site/<book>/ch01/audio/en
    uv run --with edge-tts $SKILL/scripts/tts.py ... --lexicon pron.json   # 全局发音表，见下
    uv run --python 3.12 --with kokoro $SKILL/scripts/tts.py ...      # 旁白文件里写 "engine": "kokoro"

旁白文件指定引擎（"edge"，默认，或 "kokoro"）、音色与语速。Edge 需要联网。Kokoro（Apache 2.0）在本地运行：第一次
运行会下载模型（约 330 MB）和一份英语词典；音色名以口音的字母开头（am_michael、af_heart：美音；bm_george、bf_emma：
英音），它的字时间只覆盖英语。两者都需要 ffmpeg/ffprobe。

有多个角色的书把角色列在 "voices" 下（{name: {"voice", "rate", "pitch"}}），beat 写成
{"speaker": name, "text": ...}；纯字符串 beat（以及没有 speaker 的 beat）用文件自己的音色。pitch 只对 Edge 有效
（"+20Hz"）。角色还可以带 "af"，一个 ffmpeg 音频滤镜（带 [labels] 时是滤镜图），作用在它的每个 clip 上，与
eleven.py 一样："asetrate=24000*1.22,aresample=24000,atempo=1/1.22" 能升高音调而保持长度（两个引擎都输出 24 kHz）。
字与 mark 来自未处理的原始 clip，保存在旁白文件旁的 .tts/<narration>.<beat>.mp3；缓存会记下滤镜，所以重跑不会重复
处理同一个 clip，换了滤镜也会免费地重新处理留下的原始 clip。长度变化超过 0.06 s 的滤镜会被点名（只裁掉最后一个字之后
静音的滤镜会说明 mark 不受影响）。

用 {{shown|spoken}} 为声音改写一个词的读法：声音读 "spoken"，字幕显示 "shown"
（{{Safety-II|Safety Two}}、{{IT|I T}}、{{Luria|LOO-ree-uh}}）。缓存只认读出来的文字，所以把声音本来就读对的词这样
包起来不花任何代价。

用 --lexicon FILE 给一份全局发音表（JSON 对象，左→右）：{"还": "环", "get_id": "get id",
"user.dir": "user dot dir"}。每个词条在解析时展开成等价的 {{左|右}}：声音读右，字幕仍显示左，
与手写的 {{ }} 和 [[mark]] 走同一条通道，所以 mark 的时间定位不变；已经手写在 {{ }} 里的词不会被
再换一次。每个命中都单独成一对，同一词出现多次时沿用既有的"第 n 次整词出现"规则。英文/标识符键
按整词匹配（get_id 不会命中 forget_id），更长的键先匹配（"归还"不会被"还"抢先）。**单个汉字键是
全局替换**：一幕里每一个该字都会换，包括"还有"里想读 hái 的那一处——所以它不安全，多音字优先逐处
写 {{还|环}}。整份旁白里一次都没被用到的键会打 WARNING（过期项或拼写不同？）；读法为空、或与原文
相同的词条直接报错退出。Edge 不支持 SSML，也别写拼音：右侧写中文同音字或英文拼读。

旁白文字可以在一个词前放 [[mark]] 标签。输出的 timings.js 记录每个 clip 的时长，以及每个 mark 后面那个词开始的时间
（秒），页面动画就能等那个词，另外每句一条字幕 cue。只有文字或音色变了的 beat 会重新生成；读出的字时间有缓存，所以
改字幕与 mark 规则不需要新音频。

旁白文件在所有平台上都按 UTF-8 读取（允许字节顺序标记）。beat id 与 mark 名保持 ASCII：它们会变成文件名和 JS 键，
并打印到控制台。

Edge 有时对请求返回没有音频（NoAudioReceived），某些音色更常如此；这样的 beat 会以逐渐变长的间隔重试，最多
MAX_ATTEMPTS 次。仍然拿不到时，用同一音色读一句很短的测试语，判断是音色不可用还是这个 beat 的文字有问题，然后停下。
"""

import asyncio
import hashlib
import json
import re
import shutil
import subprocess
import sys
import tempfile
import unicodedata
from pathlib import Path


def _no_ffmpeg(kind, e, tb, prev=sys.excepthook):
    """Most scripts here import this file: a missing ffmpeg is named in one line, not after a traceback."""
    if issubclass(kind, FileNotFoundError) and getattr(e, "filename", None) in ("ffmpeg", "ffprobe"):
        sys.stderr.write(f"{e.filename} 未安装或不在 PATH 上，而这一步需要它：请安装 ffmpeg "
                         "（brew install ffmpeg、apt install ffmpeg、winget install ffmpeg）后重跑\n")
        return   # the exit status stays 1
    prev(kind, e, tb)


sys.excepthook = _no_ffmpeg

MARK = re.compile(r"\[\[(\w+)\]\]")
SAY = re.compile(r"\{\{([^|{}]+)\|([^{}]+)\}\}")   # {{shown|spoken}}: the voice reads "spoken", captions show "shown"
LEXICON_REGION = re.compile(r"\{\{[^{}]*\}\}|\[\[[^\]]*\]\]")   # hand-written pairs and marks: never rewritten by --lexicon
LEXICON_BAD = re.compile(r"[{}|\[\]]")   # would break {{shown|spoken}} or [[mark]] syntax
MAX_ATTEMPTS = 5          # requests per beat when Edge returns no audio
FIRST_RETRY_DELAY = 2     # seconds before the second request; doubles after each failure
PROBE_TEXT = "1, 2, 3."   # checks the voice after a beat fails; any voice reads digits in its own language


async def synth(text, voice, rate, mp3_path, pitch="+0Hz"):
    import edge_tts
    words = []  # (seconds, word)
    comm = edge_tts.Communicate(text, voice, rate=rate, pitch=pitch, boundary="WordBoundary")
    with open(mp3_path, "wb") as f:
        async for chunk in comm.stream():
            if chunk["type"] == "audio":
                f.write(chunk["data"])
            elif chunk["type"] == "WordBoundary":
                words.append((chunk["offset"] / 1e7, chunk["text"]))
    return words


async def synth_with_retries(beat, text, voice, rate, mp3_path, pitch):
    """synth(), requested again after NoAudioReceived; each attempt rewrites mp3_path from the start."""
    from edge_tts.exceptions import NoAudioReceived
    for attempt in range(1, MAX_ATTEMPTS + 1):
        try:
            return await synth(text, voice, rate, mp3_path, pitch)
        except NoAudioReceived:
            if attempt == MAX_ATTEMPTS:
                raise
            delay = FIRST_RETRY_DELAY * 2 ** (attempt - 1)
            print(f"{beat}：Edge 没有返回音频，{delay} 秒后重试（第 {attempt + 1} 次，共 {MAX_ATTEMPTS} 次）",
                  file=sys.stderr, flush=True)
            await asyncio.sleep(delay)


async def explain_no_audio(beat, voice, rate, work):
    """The message for a beat that ran out of attempts: whether the voice or this beat's text failed."""
    from edge_tts.exceptions import NoAudioReceived
    with tempfile.NamedTemporaryFile(dir=work, prefix=".probe-", suffix=".mp3", delete=False) as f:
        probe_path = Path(f.name)
    try:
        await synth(PROBE_TEXT, voice, rate, probe_path)  # default pitch
        voice_works = True
    except NoAudioReceived:
        voice_works = False
    finally:
        probe_path.unlink(missing_ok=True)
    if voice_works:
        return (f"{beat}：音色 {voice} 可用，但 Edge 对这个 beat 的文字连续 {MAX_ATTEMPTS} 次没有返回音频。"
                f"请检查文字里有没有不寻常的字符，或把这个 beat 拆开。")
    return (f"{beat}：音色 {voice} 连续 {MAX_ATTEMPTS} 次没有返回音频，读一句很短的测试语也一样，"
            "所以是 Edge 此刻没有这个音色；不是文字的问题。已完成的 beat 已保存。"
            "请稍后重跑，或给整本书换一个音色（uv run --with edge-tts edge-tts --list-voices）。")


async def edge_beat(beat, text, voice, rate, mp3_path, work, pitch):
    from edge_tts.exceptions import NoAudioReceived
    try:
        return await synth_with_retries(beat, text, voice, rate, mp3_path, pitch)
    except NoAudioReceived:
        raise SystemExit(await explain_no_audio(beat, voice, rate, work)) from None


KOKORO = {}   # one pipeline per accent, loaded once per run


def kokoro_beat(text, voice, rate, mp3_path):
    """Synthesize locally with Kokoro; word start times come from its predicted durations."""
    import numpy as np
    from kokoro import KPipeline
    lang = voice[0]
    if lang not in KOKORO:
        KOKORO[lang] = KPipeline(lang_code=lang, repo_id="hexgrad/Kokoro-82M")
    speed = 1 + float(rate.rstrip("%")) / 100 if rate else 1
    words, chunks, offset = [], [], 0.0
    for r in KOKORO[lang](text, voice=voice, speed=speed):
        audio = np.asarray(r.audio, dtype=np.float32)
        for tk in r.tokens or []:
            if tk.start_ts is not None and any(c.isalnum() for c in tk.text):
                words.append((round(offset + tk.start_ts, 3), tk.text))
        chunks.append(audio)
        offset += len(audio) / 24000
    pcm = (np.clip(np.concatenate(chunks), -1, 1) * 32767).astype("<i2").tobytes()
    subprocess.run(["ffmpeg", "-v", "error", "-y", "-f", "s16le", "-ar", "24000", "-ac", "1", "-i", "-",
                    "-b:a", "64k", str(mp3_path)], input=pcm, check=True)
    return words


def split_marks(raw):
    """Return the spoken text, {mark: char position in it} and [(spoken, shown, n)], the captions' respellings:
    each pair's spoken form is its n-th whole-word occurrence in the spoken text, counted from 0."""
    pairs = list(SAY.finditer(raw))
    for m in pairs:
        if MARK.search(m.group(0)):
            raise ValueError(f"{m.group(0)}：请把 [[mark]] 放在 {{{{ 之前，不要放在里面")
    raw_said = SAY.sub(lambda m: m.group(2), raw)
    if "{{" in raw_said or "}}" in raw_said:
        raise ValueError(f"{raw!r}：孤立的 {{{{ 或 }}}} 不是 {{{{shown|spoken}}}} 配对，声音会把它读出来")
    said = MARK.sub("", raw_said)
    if m := re.search(r"\[\[[^\]]*\]?\]?|\]\]", said):   # [[two words]], [[a-b]], [[ x]]: the voice would read it out
        raise ValueError(f"{raw!r} 里的 {m.group(0)!r} 不是 [[mark]]：mark 名只能由字母、数字和 _ 组成（[[two_words]]）")
    shown = []
    for m in pairs:
        at = len(MARK.sub("", SAY.sub(lambda x: x.group(2), raw[:m.start()])))   # where it starts in the spoken text
        shown.append((m.group(2), m.group(1), sum(x.start() < at for x in whole(m.group(2)).finditer(said))))
    raw = raw_said
    marks, clean, pos = {}, [], 0
    # MARK.split alternates text, name, text, name, ...
    for i, part in enumerate(MARK.split(raw)):
        if i % 2:
            if part in marks:
                raise ValueError(f"一个 beat 里有重复的 mark {part!r}")
            marks[part] = pos
        else:
            clean.append(part)
            pos += len(part)
    return "".join(clean), marks, shown


def load_lexicon(path):
    """Read and validate --lexicon: a JSON object mapping written text to what the voice should say."""
    p = Path(path)
    if not p.is_file():
        raise SystemExit(f"--lexicon：找不到文件 {path}")
    def unique(pairs):
        d = {}
        for k, v in pairs:
            if k in d:
                raise SystemExit(f"--lexicon {path}：键 {k!r} 重复了（JSON 里后一个会悄悄盖掉前一个）")
            d[k] = v
        return d
    try:
        data = json.loads(p.read_text(encoding="utf-8-sig"), object_pairs_hook=unique)
    except json.JSONDecodeError as e:
        raise SystemExit(f"--lexicon {path}：不是合法的 JSON：{e}") from None
    if not isinstance(data, dict):
        raise SystemExit(f"--lexicon {path}：要一个 JSON 对象，例如 {{\"还\": \"环\", \"get_id\": \"get id\"}}")
    for key, spoken in data.items():
        if not isinstance(key, str) or not isinstance(spoken, str):
            raise SystemExit(f"--lexicon {path}：键和值都要是字符串（{key!r}: {spoken!r}）")
        if not key.strip():
            raise SystemExit(f"--lexicon {path}：有一个空键")
        if not spoken.strip():
            raise SystemExit(f"--lexicon {path}：词条 {key!r} 的读法是空的；删掉它，或写成要读的文字")
        if spoken == key:
            raise SystemExit(f"--lexicon {path}：词条 {key!r} 的读法与原文相同，这条没有作用；删掉它")
        if LEXICON_BAD.search(key) or LEXICON_BAD.search(spoken):
            raise SystemExit(f"--lexicon {path}：词条 {key!r}: {spoken!r} 里有 {{ }} | [ ]；这些字符会破坏旁白语法")
    return data


def word_bounded(key):
    """Latin and identifier keys need word edges: get_id must not hit forget_id, user.dir must not hit xuser.dir.
    A key with any CJK character is matched literally (Chinese has no spaces to bound a word by)."""
    return (bool(re.search(r"[A-Za-z0-9]", key)) and not re.search(rf"[{CJK}]", key)
            and bool(re.fullmatch(r"[A-Za-z0-9_.%+\-/# ']+", key)))


def lexicon_pattern(lexicon):
    """One alternation for every key, longest first: a longer word wins over a single character at the same spot."""
    parts = []
    for key in sorted(lexicon, key=lambda k: (-len(k), k)):
        p = re.escape(key)
        if word_bounded(key):
            p = rf"(?<![A-Za-z0-9_]){p}(?![A-Za-z0-9_])"
        parts.append(p)
    return re.compile("|".join(parts))


def apply_lexicon(raw, lexicon, used):
    """Expand each lexicon hit into its own {{shown|spoken}} pair, outside hand-written pairs and [[mark]]s.

    The expansion reuses split_marks' existing channel instead of a second caption rewriter, so marks keep
    pointing at the spoken word and each hit gets the usual n-th-occurrence caption swap. A word the author
    already respelled in {{shown|spoken}} is left alone (not respelled twice); `used` collects the keys that
    actually fired, for the stale-entry warning."""
    if not lexicon:
        return raw
    pattern = lexicon_pattern(lexicon)
    def plain(text):
        def hit(m):
            key = m.group(0)
            used.add(key)
            return f"{{{{{key}|{lexicon[key]}}}}}"
        return pattern.sub(hit, text)
    out, last = [], 0
    for region in LEXICON_REGION.finditer(raw):   # the regions keep their text; only the gaps go through the table
        out.append(plain(raw[last:region.start()]))
        out.append(region.group(0))
        last = region.end()
    out.append(plain(raw[last:]))
    return "".join(out)


def bare(text):
    """The text without vowel marks (Arabic harakat, combining accents) or the Arabic stretch ـ."""
    return "".join(c for c in text if not unicodedata.category(c).startswith("M") and c != "ـ")


def cut_short(clean, last_spoken):
    """The word the text ends with, when the voice's last word is another one (a clip that stops early), else None.
    Words are compared without vowel marks, case or the punctuation around them (quotes, an ellipsis, the Arabic
    comma), and a word the voice says in parts ("twenty-one" ending "one") counts as said. A text that ends with a
    number should end the clip on that number: Edge names a number in its word list as it is written (1914, 50%,
    ١٩١٤), and sometimes as one entry with the numbers before it ("from 1914 to 1918"), so the last number in the
    voice's last entry must be that number ("from 15 to 5" stopping at "15" is cut). One that ends in a word should not end the clip on a number. No verdict for
    Chinese and Japanese, which have no spaces to find a last word by."""
    if re.search(f"[{CJK}]", clean):
        return None
    number = re.search(r"(\d[\d.,٫٬،]*\d|\d)\W*$", clean)
    if number:
        said = re.findall(r"\d[\d.,٫٬،]*\d|\d", last_spoken)
        digits = lambda n: re.sub(r"\D", "", n)
        return None if said and digits(said[-1]) == digits(number.group(1)) else number.group(1)
    word = r"[^\W\d_][\w'-]*"
    ends = [w.strip("'-") for w in re.findall(word, bare(clean[-40:]))]
    if not ends:
        return None
    spoken = [w.strip("'-") for w in re.findall(word, bare(last_spoken))]
    if not spoken:
        return ends[-1] if re.search(r"\d", last_spoken) else None
    end, said = ends[-1].lower(), spoken[-1].lower()
    return None if said == end or end.endswith("-" + said) else ends[-1]


def misread_numbers(clean):
    """[(number, how to write it or None)] for each number written with an Arabic separator, which Edge's Arabic voices
    misread:
    measured 2026-11-23, ar-EG-SalmaNeural says nothing for ١٬٠٠٠ or ١٫٥ (the clip is as long as without them),
    ar-SA-HamedNeural nothing for ١٬٠٠٠, and both read ١،٠٠٠ as two numbers. ١٠٠٠ and ١.٥ are read right. The way to
    write it is None when the separators do not make one number (١،٠٠٠،٥, ١٬٠٠٠٬٥, ١٬٠٠٠،٠٠٠)."""
    out = []
    for n in re.findall(r"\d+(?:[٫٬،]\d+)+", clean):
        if re.fullmatch(r"\d{1,3}([٬،])\d{3}(?:\1\d{3})*(?:٫\d+)?", n):   # thousands, one sign throughout, then a decimal part
            fixed = re.sub("[٬،]", "", n).replace("٫", ".")
        elif re.fullmatch(r"\d{1,3}(?:٬\d{3})+،(?!\d{3}$)\d+", n):   # ٬ groups, then ، before the decimal part
            fixed = n.replace("٬", "").replace("،", ".")
        elif re.fullmatch(r"\d+[٫،]\d+", n):   # a decimal part alone, or two numbers of a list (the warning says "if")
            fixed = re.sub("[٫،]", ".", n)
        else:
            fixed = None
        out.append((n, fixed))
    return out


def time_at(clean, words, estimate=False):
    """Return f(pos): start time of the first spoken word at or after char pos. The voice's word list can stop
    short of the text; with estimate, a position past its last word is timed at the speaking rate so far (seconds
    per character within sentences) plus the voice's mean pause at each sentence end on the way."""
    cursor, located = 0, []
    for t, w in words:
        i = clean.find(w, cursor)
        if i < 0:
            continue
        located.append((i, t))
        cursor = i + len(w)
    ends = lambda a, b: len(SENTENCE_END.findall(clean, a, b))
    pairs = list(zip(located, located[1:]))
    inner = [(i1 - i0, t1 - t0) for (i0, t0), (i1, t1) in pairs if not ends(i0, i1)]
    rate = sum(d for _, d in inner) / max(sum(c for c, _ in inner), 1) if inner else located[-1][1] / max(located[-1][0], 1) if located else 0
    gaps = [t1 - t0 - (i1 - i0) * rate for (i0, t0), (i1, t1) in pairs if ends(i0, i1)]
    pause = max(0, sum(gaps) / len(gaps)) if gaps else .4   # ponytail: a guess when the clip shows no sentence end
    def at(pos):
        t = next((t for i, t in located if i >= pos), None)
        if t is None and estimate and located:
            i, t = located[-1]
            t += (pos - i) * rate + ends(i, pos) * pause
        return None if t is None else round(t, 3)
    return at


def mark_times(clean, marks, words):
    at, out = time_at(clean, words), {}
    for name, pos in marks.items():
        out[name] = at(pos)
        if out[name] is None:
            raise SystemExit(f"mark {name!r} 没有匹配到读出的词")
    return out


def whole(said):
    # no word edges: Chinese has none, and counting the same text in the same order finds the same occurrence anyway;
    # any run of spaces, since eleven.py's captions close up double spaces
    return re.compile(r"\s+".join(map(re.escape, said.split())))


def respell(cues, shown, beat=""):
    """Show each {{shown|spoken}} pair's written form in the captions, at that pair's own occurrence only, so the same
    words said plainly elsewhere stay as said. A spoken form that no single caption holds whole (split by a sentence
    end) is named, since that caption keeps the spoken form."""
    for spoken, written, n in reversed(shown):   # last first: a swap never moves an earlier pair's count
        seen, hit = 0, False
        for cue in cues:
            def swap(m):
                nonlocal seen, hit
                seen += 1
                if seen - 1 == n:
                    hit = True
                    return written
                return m.group()
            cue[1] = whole(spoken).sub(swap, cue[1])
        if not hit:
            print(f"{beat}：WARNING {{{{{written}|{spoken}}}}} 没有完整出现在任何一条字幕里，所以字幕显示 {spoken!r}",
                  file=sys.stderr)
    return cues


# tts.py and eleven.py split narration with these, so their captions and marks cannot drift apart
SENTENCE_END = re.compile(r"(?<!\.\.)[.?!؟]\s+|[。！？]\s*")   # ؟ is the Arabic question mark; "I... I can't" is one line
CLAUSE_END = re.compile(r"(?<!\.\.)[.?!؟:؛]\s+|[。！？：]\s*")   # eleven.py's cues: a clause after a colon (or the Arabic ؛) too
ABBREV = re.compile(r"(?<![\w.])(?:Mr|Mrs|Ms|Dr|Prof|St|vs|approx|e\.g|i\.e|cf)\.$")
CJK = "　-ヿ㐀-䶿一-鿿豈-﫿＀-￯"   # kana, ideographs, CJK and full-width punctuation
TOKEN = re.compile(rf"[{CJK}]|[^\s{CJK}]+")


def tokens(text):
    """A text's words: the runs between spaces, and each Chinese or Japanese character on its own (those scripts put
    no spaces between words, so a character is the unit a mark can sit before and a transcript can be matched by)."""
    return TOKEN.findall(text)


def sentences(text, colon=False):
    """(start, end) of each sentence in text (with colon, of each clause after a colon too); the space after one goes
    with it. "Mr. Lee" and "e.g. a lot" go on."""
    spans, start = [], 0
    for m in list((CLAUSE_END if colon else SENTENCE_END).finditer(text)) + [None]:
        if m and ABBREV.search(text, 0, m.start() + 1):
            continue
        end = m.end() if m else len(text)
        if text[start:end].strip():
            spans.append((start, end))
        start = end
    return spans


def caption_cues(clean, words):
    """One cue per sentence: [start seconds, sentence]."""
    at = time_at(clean, words, estimate=True)
    return [[at(s) or 0, clean[s:e].strip()] for s, e in sentences(clean)]


def duration(mp3):
    """An audio file's (or URL's) length in seconds, the one ffprobe reading every script uses; a file ffprobe cannot
    read stops the run with its name rather than passing on a length of 0."""
    r = subprocess.run(
        ["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", str(mp3)],
        capture_output=True, text=True)
    try:
        return round(float(r.stdout), 3)
    except ValueError:
        raise SystemExit(f"{mp3}：ffprobe 读不出时长（{r.stderr.strip()[:300] or r.stdout.strip() or '无输出'}）") from None


def treat(mp3, af, beat, ar=44100, bitrate="128k"):
    """A speaker's own treatment (its "af" in the narration file's voices), in place, written at ar Hz and bitrate;
    warns when it changes the length, since the marks come from the untreated clip. eleven.py and tts.py share it."""
    from silence import speech_end   # silence.py imports this file
    tmp, d0, e0 = mp3.with_suffix(".part"), duration(mp3), speech_end(mp3)
    flt = ["-filter_complex", af] if "[" in af else ["-af", af]   # a chain with labels is a filter graph
    r = subprocess.run(["ffmpeg", "-y", "-v", "error", "-i", str(mp3), *flt, "-ar", str(ar), "-b:a", bitrate, "-f", "mp3", str(tmp)],
                       capture_output=True, text=True)
    if r.returncode: sys.exit(f"{beat}：它的 speaker 的 \"af\" 没能在 ffmpeg 里运行：{r.stderr.strip().splitlines()[-1] if r.stderr.strip() else '无输出'}")
    tmp.replace(mp3)
    if abs((d1 := duration(mp3)) - d0) > .06 and abs(speech_end(mp3) - e0) <= .06:   # a trim of the silence at the end
        print(f"{beat}：它的处理只在结尾改变了长度 {d0:.2f} -> {d1:.2f} s，就在最后一个字之后的静音里："
              "mark 与字幕不受影响")
    elif abs(d1 - d0) > .06:
        print(f"{beat}：WARNING 它的处理改变了长度 {d0:.2f} -> {d1:.2f} s：对齐在未处理的 clip 上的 mark 与字幕会偏移这么多"
              "（用 asetrate 改音高，再用 atempo 把长度还回来）", file=sys.stderr)


def js_object(path):
    """The one object a data file such as timings.js or mouths.js assigns (window.TIMINGS = {...};), read as JSON from
    its first { to its last }, so a comment before it does no harm."""
    t = Path(path).read_text(encoding="utf-8")
    return json.loads(t[t.index("{"):t.rindex("}") + 1])


def write_atomic(path, text):
    """Replace output only after its complete contents have been written."""
    with tempfile.NamedTemporaryFile(dir=path.parent, prefix=f".{path.name}-", delete=False) as f:
        tmp = Path(f.name)
    try:
        tmp.write_text(text, encoding="utf-8")
        tmp.replace(path)
    finally:
        tmp.unlink(missing_ok=True)


async def main(src, out_dir, lexicon_path=None):
    spec = json.loads(Path(src).read_text(encoding="utf-8-sig"))
    lexicon = load_lexicon(lexicon_path) if lexicon_path else {}
    used = set()   # lexicon keys that actually fired anywhere in this narration (for the stale-entry warning)
    out_dir = Path(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    cache_path = Path(src).with_suffix(".timings.json")  # build cache, kept out of the site
    cache = json.loads(cache_path.read_text(encoding="utf-8-sig")) if cache_path.exists() else {}
    engine, voices = spec.get("engine", "edge"), spec.get("voices", {})
    if engine not in ("edge", "kokoro"):
        raise SystemExit(f"未知引擎 {engine!r}：请用 edge 或 kokoro")
    result = {}
    public = lambda v: {k: v[k] for k in ("dur", "marks", "cues", "forced") if k in v}
    live = {b: public(v) for b, v in cache.items()
            if {"dur", "marks", "cues"} <= v.keys() and (out_dir / f"{b}.mp3").exists()}
    timings_path = out_dir / "timings.js"
    plain_dir = Path(src).parent / ".tts"   # a treated speaker's untreated clips, kept out of the site
    for beat, raw in spec["beats"].items():
        name = raw.get("speaker") if isinstance(raw, dict) else None
        if name is not None and name not in voices:
            raise SystemExit(f"{beat}：speaker {name!r} 不在旁白文件的 \"voices\" 里")
        who = voices[name] if name is not None else spec   # no speaker: the file's own voice
        sub = raw.get("sub") if isinstance(raw, dict) else None   # the line's subtitle, one cue for the whole clip
        raw = raw["text"] if isinstance(raw, dict) else raw
        raw = apply_lexicon(raw, lexicon, used)   # before split_marks: a hit becomes an ordinary {{shown|spoken}} pair
        if "voice" not in who:
            raise SystemExit(f"{beat}：没有 \"voice\"：请给旁白文件一个 \"voice\"（en-US-AndrewNeural）"
                             + (f"，或在它的 speaker {name!r} 下给一个" if name is not None else "，或给这一行一个 speaker"))
        voice, rate, pitch = who["voice"], who.get("rate", "+0%"), who.get("pitch", "+0Hz")
        af = who.get("af") if name is not None else None   # the speaker's own treatment, an ffmpeg filter
        if pitch != "+0Hz" and engine == "kokoro":
            raise SystemExit(f"{beat}：pitch 只有 Edge 支持")
        mp3 = out_dir / f"{beat}.mp3"
        old = cache.get(beat)
        try:
            clean, marks, shown = split_marks(raw)
        except ValueError as e:
            raise SystemExit(f"{beat}：{e}") from None
        for n, fixed in misread_numbers(clean) if engine == "edge" and voice.lower().startswith("ar-") else []:
            how = (f"写成 {fixed!r}，或用 {{{{{n}|{fixed}}}}} 在字幕里保留 {n!r}" if fixed else
                   "写成不带千位符、小数部分前用点的形式（١٠٠٠, ١٠٠٠.٥）")
            print(f"{beat}：WARNING Edge 的阿拉伯语音色会跳过 {n!r}，或把它读成几个数（它的写法用了 ٬、٫ 或 ،）："
                  f"如果它是一个数，{how}，然后重新合成")
        tag = "" if engine == "edge" else f"{engine}|"   # Edge keys stay as they were, so its audio is kept
        key = hashlib.sha1(f"{tag}{voice}|{rate}|{'' if pitch == '+0Hz' else pitch + '|'}{clean}".encode()).hexdigest()
        # Existing caches included [[marks]] in the key; reuse an unchanged old beat once,
        # then save its spoken-text key so future mark edits do not regenerate audio.
        legacy_key = hashlib.sha1(f"{voice}|{rate}|{raw}".encode()).hexdigest()
        reusable = old and old.get("key") in (key, legacy_key if engine == "edge" else key) and "words" in old and mp3.exists() and mp3.stat().st_size > 0
        plain = plain_dir / f"{Path(src).stem}.{beat}.mp3"   # this beat's take before its treatment
        treated = old.get("af") if reusable else None   # the treatment the clip in out_dir already has
        if treated and treated != af and not plain.exists():
            print(f"{beat}：它的未处理 clip {plain} 不见了，所以改过的 \"af\" 需要重新配音", file=sys.stderr)
            reusable, treated = False, None
        tmp = None
        if reusable:
            words = old["words"]
        if not reusable or treated != af:   # a new take, or a treatment added, changed or taken off
            plain_dir.mkdir(exist_ok=True)   # a take in progress waits beside the narration, not in the site a deploy uploads
            with tempfile.NamedTemporaryFile(dir=plain_dir, prefix=f".{beat}-", suffix=".mp3", delete=False) as f:
                tmp = Path(f.name)
        clip = tmp or mp3
        try:
            if not reusable:
                words = (kokoro_beat(clean, voice, rate, clip) if engine == "kokoro"
                         else await edge_beat(beat, clean, voice, rate, clip, plain_dir, pitch))
            elif tmp:
                shutil.copyfile(plain if treated else mp3, clip)   # the take as voiced, without its old treatment
            if tmp and af:   # the words came from the untreated take, so the marks hold if the length does
                plain_dir.mkdir(exist_ok=True)
                shutil.copyfile(clip, plain)
                treat(clip, af, beat, ar=24000, bitrate="64k")   # Edge and Kokoro both give 24 kHz
            entry = {"key": key, "dur": duration(clip), "words": words,
                     "marks": mark_times(clean, marks, words), "cues": [[0, sub]] if sub else respell(caption_cues(clean, words), shown, beat)}
            if af:
                entry["af"] = af
            # a line in another language than the book's (its voice's locale differs): the page shows its subtitle even
            # with captions off, as films do with foreign dialogue
            if sub and "-" in voice and voice.split("-")[0].lower() != Path(src).stem.split(".")[-1].lower():
                entry["forced"] = True
            if tmp:
                shutil.move(tmp, mp3)   # from .tts/ into the site, another disk perhaps
                print(f"{beat}：已合成{'并处理' if af else ''}" if not reusable else
                      f"{beat}：{'已处理' if af else '已去掉处理'}，没有新请求（如果之前整平过，请重新整平）")
            # Edge has returned clips that stop a sentence early: the last spoken word should end the text
            end = cut_short(clean, words[-1][1]) if words else None
            if end:
                print(f"{beat}：WARNING 声音的最后一个字是 {words[-1][1]!r}，但文字结尾是 {end!r}：clip 可能被截短了；"
                      "请听一遍，若是如此就重新合成（改一下它的缓存键）")
            result[beat] = entry
            cache[beat] = entry
            # A later failed beat must not discard the successful beats' cache.
            write_atomic(cache_path, json.dumps(cache, indent=1))
            # Keep the successful MP3's timings consistent even if a later beat fails.
            live[beat] = public(entry)
            write_atomic(timings_path, "window.TIMINGS = " + json.dumps(live, indent=1) + ";\n")
        finally:
            if tmp:
                tmp.unlink(missing_ok=True)
    if lexicon:   # a table entry that never fires is usually stale, or written differently from the narration
        if unused := sorted(set(lexicon) - used):
            print(f"WARNING --lexicon {lexicon_path}：词条 {', '.join(map(repr, unused))} 在这份旁白里一次都没有被用到"
                  "（过期项？与正文写法不一致？）", file=sys.stderr)
    write_atomic(cache_path, json.dumps(result, indent=1))
    js = {b: public(v) for b, v in result.items()}
    write_atomic(timings_path, "window.TIMINGS = " + json.dumps(js, indent=1) + ";\n")


def cli(argv):
    """(src, out_dir, lexicon_path) from the command line; --lexicon FILE may appear anywhere."""
    positional, lexicon, i = [], None, 0
    while i < len(argv):
        arg = argv[i]
        if arg in ("-h", "--help"):
            print(__doc__)
            sys.exit(0)
        if arg == "--lexicon":
            if i + 1 >= len(argv) or not argv[i + 1]:
                print(__doc__)
                sys.exit("--lexicon 后面要跟一个 JSON 文件")
            if lexicon is not None:
                print(__doc__)
                sys.exit("--lexicon 只能给一次")
            lexicon, i = argv[i + 1], i + 2
        elif arg.startswith("--lexicon="):
            if lexicon is not None:
                print(__doc__)
                sys.exit("--lexicon 只能给一次")
            lexicon, i = arg.split("=", 1)[1], i + 1
            if not lexicon:
                print(__doc__)
                sys.exit("--lexicon= 后面要跟一个 JSON 文件")
        elif arg.startswith("-"):
            print(__doc__)
            sys.exit(f"不认识的选项 {arg!r}")
        else:
            positional.append(arg)
            i += 1
    if len(positional) != 2:
        print(__doc__)
        sys.exit(2)
    return positional[0], positional[1], lexicon


if __name__ == "__main__":
    asyncio.run(main(*cli(sys.argv[1:])))
