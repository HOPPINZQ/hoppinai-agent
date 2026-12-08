#!/usr/bin/env python3
"""把各 clip（人声、音效）的电平整平：每个都带到同一个响度，并让峰值压在限制器之下。

    python3 level.py site/<book>/ch01/audio/en/*.mp3                  # 每个 clip 整到 -18 LUFS，就地写回
    python3 level.py site/<book>/ch01/audio/en/o1.mp3 o2.mp3 --gain 3 # 这些 clip 加 3 dB（不幂等）
    python3 level.py CLIPS --lufs -16 --peak -1.5 --out OUT_DIR       # 把结果写到 OUT_DIR 而不是就地替换

需要 ffmpeg。每个 clip 先测量（EBU R128 整体响度与真峰值），升高或降低到 --lufs（默认 -18，适合耳机与笔记本扬声器
的说话声），再过一遍带前视的限制器并补偿其延迟，所以 clip 长度不变、每个字都停在 timings.js 说的位置；编码后的结果再
测一次，并从原片重做（最多六次），直到真峰值不超过 --peak dBTP（默认 -1）、响度与目标相差 0.3 LU 以内，保留最好的
一次。clip 如果本来就在目标 0.5 dB 以内、峰值也不超过 --peak，就不动它；重做也带不近的那次同样不动（即"原样保留"），
所以重跑永远不会让 clip 变差、再跑一次什么也不改，重跑只碰 tts.py 重新生成的 clip（包括 join.py 的 scene*.mp3）：把它
放在这一集音频脚本里 tts.py 之后、join.py 之前（join.py 负责拼接整平后的 clip）。短于 0.4 s 的 clip（一声 tick、
clack、pop）没有整体响度，原样保留并加一句说明（--gain 仍然对它生效）。sfx.py 的音效是按峰值归一的，不是按响度
匹配的；如果一组音效听起来不齐，用它们自己的 --lufs 整平。先打印整平的目标（是默认值时也会说明），然后逐个 clip 打印
整平前后的响度与峰值（不是 .mp3 的 clip会点名并原样保留），峰值仍超过 --peak 或响度偏离目标超过 0.5 LU 时打印
WARNING（限制器会把尖峰 clip压住；第二次跑常常更接近）。--selftest 用合成 clip 检查以上全部。
"""
import argparse, json, math, os, re, subprocess, sys, tempfile
from pathlib import Path
from tts import duration


def measure(f):
    """Integrated loudness (LUFS), true peak (dBTP), duration (s) and bit rate of a clip."""
    r = subprocess.run(["ffmpeg", "-hide_banner", "-nostats", "-i", str(f), "-vn", "-af", "loudnorm=print_format=json",
                        "-f", "null", "-"], capture_output=True, text=True)
    m = re.search(r"\{[^{}]*\"input_i\"[^{}]*\}", r.stderr)
    if r.returncode or not m:
        sys.exit(f"{f}：ffmpeg 测不出它的响度（{r.stderr.strip().splitlines()[-1] if r.stderr.strip() else '无输出'}）")
    m = json.loads(m.group(0))
    rate = subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=bit_rate", "-of", "csv=p=0", str(f)],
                          capture_output=True, text=True).stdout.strip()
    return float(m["input_i"]), float(m["input_tp"]), duration(f), int(rate) if rate.isdigit() else 64000


def limiter(gain, lim):
    """The gain and the lookahead limiter (its delay compensated, so no word moves) every levelling uses."""
    return f"volume={gain:.2f}dB,alimiter=limit={10 ** (lim / 20):.4f}:level=0:latency=1"


def level_to(render, lufs, peak, gain):
    """The one levelling loop (this script, export.py's mix and music.py cut): render(gain dB, limiter ceiling dBFS)
    encodes the result from the original and returns its measure (LUFS, dBTP, ...). The limiter starts 0.3 dB under
    `peak` (encoding overshoots it); while the peak is over it goes lower, and while the loudness is more than 0.3 LU off
    `lufs` (None: the gain stays as given) the gain takes up what the limiter took. Up to six tries; the best one is
    kept (its peak under `peak` first, then nearest the target), never simply the last, which can be the worst when
    the limiter and the gain chase each other (a low-rate MP3's peak jumps by a dB or more between ceilings 0.4 dB
    apart, so no rule walks straight to the target). Returns the kept try's measure plus its gain and ceiling."""
    lim, tries = peak - .3, []
    for _ in range(6):
        m = render(gain, lim)
        off = 0 if lufs is None else lufs - m[0]
        tries.append(((m[1] > peak, abs(off)), m, gain, lim))
        if m[1] <= peak and abs(off) <= .3: break
        if m[1] > peak: lim -= m[1] - peak + .2
        if abs(off) > .3: gain += off   # the limiter took some of the loudness
    best = min(tries, key=lambda x: x[0])
    if best is not tries[-1]: best = (best[0], render(best[2], best[3]), best[2], best[3])   # the same encode again
    return (*best[1], best[2], best[3])


def one(f, dest, a):
    """Level clip f into dest (may be f itself); returns the line to print."""
    i, tp, dur, rate = measure(f)
    g = a.gain if a.gain is not None else a.lufs - i
    head = f"{f.name:16s} {i:6.1f} LUFS {tp:5.1f} dBTP"
    skip = ("太短，测不出响度，原样保留" if not math.isfinite(g) else
            "电平已合适" if a.gain is None and abs(g) < .6 and tp <= a.peak + .05 else None)
    if skip:   # an unmeasurable clip gets no gain; a level one is not encoded again
        if dest != f: dest.write_bytes(f.read_bytes())
        return f"{head}  {skip}"
    tmp = dest.with_name(f".{dest.stem}.level.tmp")   # beside dest, then replaced in one step
    def render(gain, lim):
        subprocess.run(["ffmpeg", "-v", "error", "-y", "-i", str(f), "-af", limiter(gain, lim),
                        "-b:a", f"{max(32, round(rate / 1000))}k", "-f", "mp3", str(tmp)], check=True)
        return measure(tmp)
    try:
        i2, tp2, dur2, _, g, _ = level_to(render, None if a.gain is not None else a.lufs, a.peak, g)
        # a clip the tries bring no nearer than it was (a rerun on a clip already as near as its limiter allows) stays
        # as it is: a rerun never makes a clip worse, and the one after it changes nothing
        if a.gain is None and (tp2 > a.peak, abs(a.lufs - i2)) >= (tp > a.peak, abs(a.lufs - i)):
            if dest != f: dest.write_bytes(f.read_bytes())
            return f"{head}  原样保留：整平没有再接近（最好时 {i2:.1f} LUFS，{tp2:.1f} dBTP）"
        os.replace(tmp, dest)
    finally:
        tmp.unlink(missing_ok=True)
    warn = f"  WARNING 长度 {dur:.3f} -> {dur2:.3f} s" if abs(dur2 - dur) > .03 else ""
    warn += f"  WARNING 峰值 {tp2:.1f} 超过 {a.peak}" if tp2 > a.peak else ""
    warn += f"  WARNING 距 {a.lufs:g} 有 {a.lufs - i2:+.1f} LU：被限制器压住了" if a.gain is None and abs(a.lufs - i2) > .5 else ""
    return f"{head} -> {i2:6.1f} LUFS {tp2:5.1f} dBTP ({g:+.1f} dB){warn}"


def selftest():
    """A 0.1 s tick, a 3 s clip whose clicks the limiter must hold, and a quiet one: the tick untouched, the others at target and under the ceiling with
    their lengths kept, and a rerun leaves every file as it was."""
    with tempfile.TemporaryDirectory() as d:
        d = Path(d)
        for name, src in (("tick", "sine=f=2000:d=0.1"), ("spiky", "aevalsrc='0.1*sin(2*PI*220*t)+0.95*lt(mod(t,0.5),0.003)':d=3"),
                          ("quiet", "sine=f=220:d=2.5,volume=-30dB")):
            subprocess.run(["ffmpeg", "-v", "error", "-f", "lavfi", "-i", src, "-ac", "1", "-ar", "44100", "-b:a", "64k",
                            str(d / f"{name}.mp3")], check=True)
        clips = sorted(d.glob("*.mp3"))
        before = {f: (f.read_bytes(), measure(f)) for f in clips}
        a = argparse.Namespace(lufs=-18, gain=None, peak=-1)
        print("\n".join(one(f, f, a) for f in clips))
        assert (d / "tick.mp3").read_bytes() == before[d / "tick.mp3"][0], "短 clip 应原样保留"
        after = {f: f.read_bytes() for f in clips}
        for f in clips:
            i, tp, dur, _ = measure(f)
            assert abs(dur - before[f][1][2]) < .03, (f.name, "长度")
            if f.stem != "tick": assert abs(i + 18) < .6 and tp <= -1, (f.name, i, tp)
        print("\n".join(one(f, f, a) for f in clips))
        assert all(f.read_bytes() == after[f] for f in clips), "重跑应什么也不改"
        assert not list(d.glob(".*")), "不应留下临时文件"
    # tries whose peaks jump about (a low-rate MP3): the best one is kept and encoded again, not the last
    got, calls = iter([(-14.2, -1.0), (-14.5, -1.7), (-13.0, -0.4), (-15.5, -0.9), (-16.0, -0.2), (-13.5, -0.6)]), {}
    render = lambda g, lim: calls[(g, lim)] if (g, lim) in calls else calls.setdefault((g, lim), next(got))
    i, tp, g, lim = level_to(render, -14, -1.5, .5)
    assert (i, tp) == (-14.5, -1.7) and calls[(g, lim)] == (i, tp), (i, tp, calls)
    print("level.py 自检通过")


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("clips", nargs="*", type=Path)
    ap.add_argument("--lufs", type=float, default=-18, help="目标整体响度（默认 -18）")
    ap.add_argument("--gain", type=float, help="加这么多 dB，而不是匹配 --lufs")
    ap.add_argument("--peak", type=float, default=-1, help="编码后真峰值的上限，单位 dBTP（默认 -1）")
    ap.add_argument("--out", type=Path, help="写到这里，而不是替换原 clip")
    ap.add_argument("--selftest", action="store_true", help="用合成 clip 检查整平")
    a = ap.parse_args()
    if a.selftest: return selftest()
    if not a.clips: ap.error("请给出要整平的 clip")
    if a.out:
        a.out.mkdir(parents=True, exist_ok=True)
    if a.gain is None:   # the target in force, so a film's voice levelled at the picture book's default shows at once
        dflt = (a.lufs, a.peak) == (-18, -1)
        print(f"目标 {a.lufs:g} LUFS，峰值 {a.peak:g} dBTP" + (
            "（默认值：绘本片的场景 clip；纪录片的旁白用 --lufs -14 --peak -1.5，"
            "课文片 Edge 的 clip用 --lufs -21；见 core/sound.md 的 Levels 一节）" if dflt else ""), flush=True)
    for f in a.clips:
        if f.suffix.lower() != ".mp3":   # the result is encoded as MP3, which a .wav name would hide
            print(f"{f.name:16s} 不是 .mp3，原样保留：level.py 写 MP3；请先把它转成 MP3", flush=True); continue
        print(one(f, (a.out / f.name) if a.out else f, a), flush=True)


if __name__ == "__main__":
    main()
