#!/usr/bin/env python3
"""把若干段旁白片段拼成每个场景一段，让整个场景作为一拍连续播放。

    python3 join.py site/<book>/chNN/audio/en scene1=s01,s02,s02b,hush1:4 scene2=s03,s04@2.1+1.5,s05
    python3 join.py ... --words content/<book>/chNN/narration.en.json   # 同时写出每个词的时间，供场景作者使用

每个参数是 SCENE=CLIP,CLIP,...；片段可以写成 CLIP@T+S@T+S：在片段的第 T 秒插入 S 秒静音（为台词中间的动作
留时间；T 可为 0，即在台词前留静音），也可以写 NAME:S 表示 S 秒纯静音、没有自己的片段（一句台词后的凝视或
提示；它的起点和片段一样记在 `parts` 里）。每个名字在一个场景里只能出现一次（起点与标记都以它为键），场景
也不能与片段同名。插入静音应落在一个词的声音结束之后，而不是下一个词开始处；若落在声音内部（与片段响亮部分
相差不足 30 dB），会给出警告，点名场景、片段与时间、所在的词（带 --words 时）以及最近的可移过去的停顿。每个
片段按文件自身长度排版；与 timings.js 里的 dur 相差超过 0.05 秒（在 tts.py 之后被裁剪或处理过）的片段会收到
警告，因为它的标记与提示可能也移动了。片段之间插入 0.35 秒的短停顿。写出 AUDIO_DIR/SCENE.mp3 与
AUDIO_DIR/shots.js：TIMINGS.SCENE = {dur, marks, cues, parts}，每个片段在 `parts` 里的起点（标记写成
"clip.mark"），字幕提示随之移动；带插入静音的片段的嘴型提示也会移动（MOUTHS.clip）。在 timings.js 与
mouths.js 之后加载 shots.js。命令行里没有的场景保留上一次运行写进 shots.js（以及词时间文件）的内容，所以可以
单独重拼一个场景；运行时会点名保留了哪些场景。字幕在 Edge 词时间之后 0.12 秒开始（声音也晚这么多；mouths.py
同样移动它的提示），到最后一个词之后第一个 0.45 秒以上的停顿结束——句中的停顿，或没有词时间的片段静音，都不会
提前结束它。带 --words 时，在旁白旁边写 NARRATION.words.txt（在 site 之外）：每个片段在拼接后场景片段里的起点、
插入的静音以及每个词实际听到的时间，场景作者据此对齐动作（拍的时钟是场景的 `pre` 加上这些时间）。把拼接命令留
在书旁的一个脚本里，改动后重跑。最后打印这些场景加起来在屏幕上至少多长：每个片段加上引擎在每一拍后追加的停顿
（0.6 秒，或章节的 <html data-hold="S">），不含任何场景的 pre。在 tts.py 与 mouths.py 之后运行；需要 ffmpeg。
"""
import array, json, math, re, subprocess, sys, pathlib, tempfile
if len(sys.argv) < 3 or sys.argv[1] in ('-h', '--help'):
    print(__doc__); sys.exit(0 if sys.argv[1:2] in (['-h'], ['--help']) else 2)
GAP = .35
LAG = .12   # Edge's word times run ~0.12–0.25 s ahead of the sound: captions (and mouths.py's cues) start this much later
from silence import speech_end, pauses, silences   # a caption ends at the pause after its words
from tts import duration, js_object
d = pathlib.Path(sys.argv[1]); T = js_object(d / 'timings.js')
args, words = sys.argv[2:], None
if '--words' in args:
    k = args.index('--words'); words = pathlib.Path(args[k + 1]); del args[k:k + 2]
WB = json.loads(words.with_suffix('.timings.json').read_text(encoding='utf-8')) if words else {}   # per-beat word times, to place caption ends
def level_at(f, ts):
    """The sound at each time in ts: the loudest 10 ms within 20 ms of it, in dB against the clip's loud level (its
    95th-percentile 10 ms). Between words a clip sits 30 dB or more under it (Millions of Cats: -33 to -54); inside a
    word, 0 to -25."""
    x = array.array('f', subprocess.run(['ffmpeg', '-v', 'error', '-i', str(f), '-ac', '1', '-ar', '16000', '-f', 'f32le', '-'],
                                        capture_output=True, check=True).stdout)   # ponytail: native byte order, little-endian machines
    fr = [10 * math.log10(sum(v * v for v in x[i:i + 160]) / 160 + 1e-12) for i in range(0, len(x) - 160, 160)]
    top = sorted(fr)[int(len(fr) * .95)] if fr else 0
    return [max(fr[max(0, round(t * 100) - 2):round(t * 100) + 3] or [-120]) - top for t in ts]
def silence(path, sec):
    subprocess.run(['ffmpeg', '-v', 'error', '-y', '-f', 'lavfi', '-i', 'anullsrc=r=24000:cl=mono', '-t', str(sec), '-b:a', '64k', str(path)], check=True)
out, H = {}, {}   # H: every shot's holes, for the mouths
for arg in args:
    shot, beats = arg.split('='); beats = beats.split(',')
    if shot in T and not T[shot].get('silent'):   # SCENE.mp3 would be written over the clip
        sys.exit(f"{shot}：timings.js 里已有同名的片段，场景的 {shot}.mp3 会把它覆盖：请给场景换个名字")
    names = [re.split(r'[@:]', b)[0] for b in beats]
    if dup := sorted({n for n in names if names.count(n) > 1}):   # its start in parts, its marks, would be overwritten
        sys.exit(f"{shot}：{', '.join(dup)} 出现了不止一次；场景里每个片段或静音都要有自己的名字"
                 "（重复的台词：单独再配一拍；静音：hush1:1、hush2:1）")
    holes = {}   # beat -> [(at, seconds)]: silences inserted inside a clip, room for action
    for n in names:   # the clip's own length lays the scene out: timings.js's dur is what tts.py measured back then
        if n in T and not T[n].get('silent') and (f := d / f'{n}.mp3').exists() and abs((real := duration(f)) - T[n]['dur']) > .05:
            print(f"警告 {shot}：{n}.mp3 实际长 {real:.2f} 秒，timings.js 里写的是 {T[n]['dur']} 秒（tts.py 之后被裁剪或"
                  f"处理过？）：按文件的 {real:.2f} 秒排版；它的标记与提示仍是 timings.js 的，所以如果开头被剪掉了，"
                  "就重新配音或移动它们，并把 timings.js 里的 dur 改成一致", file=sys.stderr)
            T[n] = {**T[n], 'dur': round(real, 3)}
    for i, b in enumerate(beats):
        if ':' in b:   # NAME:S, a stretch of silence
            name, sec = b.split(':'); beats[i] = name; holes[name] = []
            T[name] = {'dur': float(sec), 'marks': {}, 'cues': [], 'silent': True}; continue
        name, *ins = b.split('@'); beats[i] = name
        holes[name] = sorted(tuple(map(float, x.split('+'))) for x in ins)
        inner = [at for at, _ in holes[name] if 0 < at < T[name]['dur'] - .05]   # a hole at 0 or the end cuts no word
        for at, db in zip(inner, level_at(d / f'{name}.mp3', inner) if inner else []):
            if db > -30:   # a hole here splits a word ("la- [0.8 s] -st"), heard as the voice sticking
                said = [(t + (WB.get(name) or {}).get('lag', LAG), w) for t, w in (WB.get(name) or {}).get('words', [])]
                word = max((tw for tw in said if tw[0] <= at), default=None)
                near = min(silences(d / f'{name}.mp3', .1), key=lambda g: min(abs(g[0] - at), abs(g[1] - at)), default=None)
                print(f"警告 {shot}：{name}@{at} 落在片段的声音内部（与响亮部分相差 {db:+.0f} dB"
                      + (f"，位于 {word[1]!r} 中，听到于 {word[0]:.2f} 秒" if word else "") + ")"
                      + (f"；最近的停顿是 {near[0]:.2f}-{near[1]:.2f} 秒：把静音移到这里" if near else "；把它放进某个词之后的停顿里"),
                      file=sys.stderr)
    with tempfile.TemporaryDirectory() as tmp:
        def piece(b):   # the clip's file, cut at its holes with silence between
            if T[b].get('silent'):
                f = pathlib.Path(tmp) / f'{b}.mp3'; silence(f, T[b]['dur']); return [str(f)]
            if not holes[b]: return [str((d / f'{b}.mp3').resolve())]
            out, start = [], 0
            for k, (at, sec) in enumerate(holes[b] + [(None, 0)]):
                seg = pathlib.Path(tmp) / f'{b}-{k}.mp3'
                if at is None or at > start:   # a hole at 0 (or two at one place) has no sound before it
                    cmd = ['ffmpeg', '-v', 'error', '-y', '-i', str(d / f'{b}.mp3'), '-ss', str(start)] + (['-to', str(at)] if at is not None else []) + ['-c:a', 'libmp3lame', '-b:a', '64k', str(seg)]
                    subprocess.run(cmd, check=True); out.append(str(seg))
                if at is not None:
                    sil = pathlib.Path(tmp) / f'{b}-s{k}.mp3'
                    silence(sil, sec); out.append(str(sil)); start = at
            return out
        shift = lambda b, t: t + sum(sec for at, sec in holes[b] if t >= at)
        gap = pathlib.Path(tmp) / 'gap.mp3'; silence(gap, GAP)
        lst = pathlib.Path(tmp) / 'list.txt'
        q = lambda f: "file '" + str(f).replace("'", "'\\''") + "'\n"   # the concat list's quoting: ' becomes '\''
        lst.write_text(''.join(''.join(q(f) for f in piece(b)) + (q(gap) if i < len(beats) - 1 else '') for i, b in enumerate(beats)), encoding='utf-8')
        subprocess.run(['ffmpeg', '-v', 'error', '-y', '-f', 'concat', '-safe', '0', '-i', str(lst), '-c:a', 'libmp3lame', '-b:a', '64k', str(d / f'{shot}.mp3')], check=True)
    parts, cues, marks, at = {}, [], {}, 0
    for b in beats:
        parts[b] = round(at, 3)
        # a caption at 0 (a voice with no word timings) still belongs after a hole that opens the clip; each one ends
        # .3 s after its words do (the next caption, a hole between it and the next, or the clip's last sound), so it
        # does not hang over the action; a hole or a pause inside its own sentence keeps it up — a pause may close it
        # only once its final word has been heard (with word times; without them only the trusted ends close it)
        if T[b].get('silent'): at += T[b]['dur'] + GAP; continue
        cs, last, ps = T[b]['cues'], speech_end(d / f'{b}.mp3'), pauses(d / f'{b}.mp3')
        said = [t for t, _ in (WB.get(b) or {}).get('words', [])]
        for k, (t, c) in enumerate(cs):
            t = max(t, .1); nxt = cs[k + 1][0] if k + 1 < len(cs) else None
            lim = nxt or 1e9
            mine = [w for w in said if t <= w < lim]
            stop = min([last] + ([nxt] + [h for h, _ in holes[b] if t < h < nxt] if nxt is not None else [])
                       + [x for x in ps if t + .15 < x < lim and mine and x > max(mine) + .2])
            cues.append([round(shift(b, t) + at + (WB.get(b) or {}).get('lag', LAG), 3), c, round(shift(b, stop - 1e-3) + at + .3, 3)] + [1] * bool(T[b].get('forced')))
        marks.update({f'{b}.{k}': round(shift(b, v) + at, 3) for k, v in T[b]['marks'].items()})
        at += T[b]['dur'] + sum(sec for _, sec in holes[b]) + GAP
    dur = duration(d / f'{shot}.mp3')
    H.update(holes)
    out[shot] = {'dur': round(dur, 3), 'marks': marks, 'cues': cues, 'parts': parts}
# a clip with holes gets its mouth cues moved the same way (and shut at each hole), after mouths.js in the page
mp = d / 'mouths.js'; M = js_object(mp) if mp.exists() else {}
sh = lambda b, t: t + sum(sec for at, sec in H[b] if t >= at)
moved = {b: sorted([[round(sh(b, t), 3), k] for t, k in M[b]] + [[round(sh(b, at - 1e-3), 3), 'X'] for at, _ in H[b]])
         for b in H if H[b] and b in M}
# the scenes joined before and not in this run stay (rejoining one scene keeps the others), and so do the moved mouths
# of their clips; a clip of this run is moved afresh, or back to mouths.js's own cues when it has no holes now
sp, mine = d / 'shots.js', {b for b in H}
old = {}   # (TIMINGS or MOUTHS, name) -> value, as an earlier run wrote them
if sp.exists():
    for line in sp.read_text(encoding='utf-8').splitlines():
        if m := re.fullmatch(r'(TIMINGS|MOUTHS)\.(\w+) = (.*);', line): old[m[1], m[2]] = json.loads(m[3])
kept = [k for (w, k) in old if w == 'TIMINGS' and k not in out]
scenes = {**{k: v for (w, k), v in old.items() if w == 'TIMINGS' and k not in out}, **out}
mouths = {**{k: v for (w, k), v in old.items() if w == 'MOUTHS' and k not in mine}, **moved}
sp.write_text(''.join(f'TIMINGS.{k} = {json.dumps(v)};\n' for k, v in scenes.items()) + ''.join(f'MOUTHS.{b} = {json.dumps(v)};\n' for b, v in mouths.items()), encoding='utf-8')
if kept: print(f"从之前的 shots.js 保留（本次没有重拼）：{', '.join(kept)}")
if words:   # every word where it is heard in its scene clip
    W, lines = json.loads(words.with_suffix('.timings.json').read_text(encoding='utf-8')), []
    for sc, v in out.items():
        lines.append(f"{sc} 时长 {v['dur']}（场景片段内的时间；拍的时钟还要加上场景的 pre）")
        for b, p in v['parts'].items():
            hs = ' '.join(f'[静音 {round(p + sh(b, at - 1e-6), 2)}…{round(p + sh(b, at - 1e-6) + sec, 2)}]' for at, sec in H.get(b, []))
            ws = W.get(b, {}).get('words', [])
            lines.append(f"   {b} @{p} {hs} | " + (' '.join(f'{w}@{round(p + sh(b, t) + W.get(b, {}).get("lag", LAG), 2)}' for t, w in ws) or '(静音)'))
    wf = words.with_suffix('.words.txt')   # the earlier run's lines of the scenes kept in shots.js stay
    if wf.exists():
        blocks = re.split(r'\n(?=\S)', wf.read_text(encoding='utf-8').strip('\n'))
        lines = [x for x in blocks if x.split(' ', 1)[0] in kept] + lines
    wf.write_text('\n'.join(lines) + '\n', encoding='utf-8')
print({k: (v['dur'], v['parts']) for k, v in out.items()})
# what the reader sits through: every beat holds its last picture HOLD s after its voice (0.6, or <html data-hold>)
page = d.parent.parent / 'index.html'
m = re.search(r'<html[^>]*\sdata-hold="([\d.]+)"', page.read_text(encoding='utf-8')) if page.exists() else None
hold = float(m.group(1)) if m else .6
total = sum(v['dur'] for v in scenes.values()) + hold * len(scenes)
print(f"屏幕上：这 {len(scenes)} 个场景至少 {total:.1f} 秒，即每个片段加上它之后 {hold:g} 秒的停顿"
      f"{'（data-hold）' if m else ''}；每个场景的 pre 以及声音之后的补间还会再加长")
