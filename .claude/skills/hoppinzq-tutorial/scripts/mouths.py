#!/usr/bin/env python3
"""根据 TTS 的词时间，为旁白的每一拍生成口型，供会说话的纸偶使用。

    python3 mouths.py content/<book>/chNN/narration.en.json site/<book>/chNN/audio/en

读取 tts.py（或 eleven.py）写在旁白文件旁的 .timings.json 缓存，写出 AUDIO_DIR/mouths.js
（window.MOUTHS = {beat: [[seconds, shape], ...]}）。口型沿用 Rhubarb 的卡通口型集：A 闭口（m b p），
B 齿音/多数辅音，C 张口（e i），D 咧嘴（a），E 圆唇（o），F 撮口（oo w u），G f/v，H l，X 休息。
每个词的字母在词的时间段内依次变成这些口型；词与词之间的停顿会闭嘴。字母按英语拼读理解；其他语言下
下面的规则只是粗略近似，没有拉丁字母的词（中文、日文）每个字开合一次。Edge 的词时间比声音早约 0.12 秒，
所以每个提示都相应后移（eleven.py 给的是实际听到的时间，保持不动）；当 AUDIO_DIR/<beat>.mp3 存在时，
嘴在声音停止处闭上，一个词持续到下一个词或该片段的下一个静音为止（所以拖长的 "anything" 会让嘴一直动）。
在 tts.py 之后运行（并在 join.py 之前，join.py 会移动它拼接的片段的提示）。需要 ffmpeg。
"""
import json, re, subprocess, sys, pathlib
if len(sys.argv) < 3 or sys.argv[1] in ('-h', '--help'):
    print(__doc__); sys.exit(0 if sys.argv[1:2] in (['-h'], ['--help']) else 2)
src, out = pathlib.Path(sys.argv[1]), pathlib.Path(sys.argv[2])
cache = json.loads(src.with_suffix('.timings.json').read_text(encoding='utf-8'))
RULES = [('oo', 'F'), ('ou', 'F'), ('ow', 'F'), ('th', 'B'), ('ee', 'C'), ('ea', 'C'), ('ai', 'C'), ('ay', 'C'),
         ('m', 'A'), ('b', 'A'), ('p', 'A'), ('f', 'G'), ('v', 'G'), ('w', 'F'), ('u', 'F'), ('o', 'E'), ('a', 'D'),
         ('e', 'C'), ('i', 'C'), ('y', 'C'), ('l', 'H')]
def shapes(word):
    w, i, s = re.sub(r'[^a-z]', '', word.lower()), 0, []
    while i < len(w):
        for k, v in RULES:
            if w.startswith(k, i): s.append(v); i += len(k); break
        else: s.append('B'); i += 1
    if not w: s = ['DCEBDCB'[k % 7] for k in range(max(1, len(re.sub(r'[\s、。，！？…ー・っッゃゅょャュョ]', '', word))))]
    out = [x for j, x in enumerate(s) if j == 0 or x != s[j - 1]]
    return out or ['B']
LAG = .12   # Edge's word times run ahead of the sound (join.py has the same)
from silence import speech_end, silences   # the mouth shuts where the sound stops, not .55 s after the last word starts
res = {}
for beat, e in cache.items():
    words, dur, cues, lag = e['words'], e['dur'], [], e.get('lag', LAG)   # eleven.py's heard times need no lag
    f = out / f'{beat}.mp3'
    gaps = [(a - lag, b - lag) for a, b in silences(f)] if f.exists() else []   # in word-time (a slow "anything" runs on)
    for j, (t, w) in enumerate(words):
        nxt = words[j + 1][0] if j + 1 < len(words) else dur - .1
        hush = next((a for a, b in gaps if a > t + .05), None)   # a word lasts until the next word or the next silence
        end = min(nxt, hush) if hush is not None else min(nxt, t + .55)
        sh = shapes(w); step = (end - t) / len(sh)
        cues += [[round(t + k * step, 3), x] for k, x in enumerate(sh)]
        if j + 1 < len(words) and words[j + 1][0] - end > .12: cues.append([round(end, 3), 'X'])   # a pause closes the mouth
    cues.append([round(min(dur, (words[-1][0] + .55) if words else 0), 3), 'X'])
    if f.exists():
        se = speech_end(f) - lag + .05   # (lag is added below)
        cues = [c for c in cues if c[0] < se] + [[round(se, 3), 'X']] if se < cues[-1][0] else cues
    res[beat] = [[round(t + lag, 3), k] for t, k in cues]
(out / 'mouths.js').write_text('window.MOUTHS = ' + json.dumps(res, separators=(',', ':')) + ';\n', encoding='utf-8')
print(len(res), '拍；', next(iter(res.items()), None))
