#!/usr/bin/env python3
"""片子的音效，用 numpy 合成（不用采样）：按名字配方写出单声道 44.1 kHz 的 MP3。

    uv run --with numpy python sfx.py site/<book>/ch01/audio/sfx knock door rain   # 这些音效，OUT_DIR/<name>.mp3
    uv run --with numpy python sfx.py site/<book>/ch01/audio/sfx all               # 所有配方
    uv run --with numpy python sfx.py --list                                       # 名字加一行说明
    uv run --with numpy python sfx.py OUT_DIR splat --recipes books/<book>/sfx_recipes.py   # 加上书自己的配方
    uv run --with numpy python sfx.py --selftest                                   # 检查 --recipes 的加载

需要 ffmpeg。每个文件都做淡入淡出（5 ms）并归一化到峰值 -3 dBFS；每个配方以自己的名字为随机种子，所以同一个名字
总是渲染出同一个声音。在章节里用 sfx(beat, seconds, 'name', volume) 播放（引擎的 sfx()，任何片子都可用：绘本片或
纪录片），它会在人声之下以一半音量播放。之后用 level.py 把人声与音效的电平整平。

书自己的配方：--recipes FILE.py（可重复）导入 FILE；文件里每个不需要参数、名字不以 _ 开头的顶层函数都成为一个配方
（名字里的下划线变成连字符；docstring 的第一行就是它 --list 的那一行；书的配方会替换同名的内置配方）。用本模块来写
（`from sfx import SR, t_of, unit, place, smooth, lp1, hp1, bpf, pluck, pink, drops, noise`；随机性从 `noise(n)` 或
`sfx.rng` 取，每个配方单独播种），并把它们放在书的目录里，而不是复制一份本脚本。

在这里加配方：写一个返回 SR 采样率浮点数组的函数，用下面这些小工具搭出来（t_of、unit、place、smooth、lp1/hp1/bpf
滤波器、pluck、pink、drops），并列进 RECIPES。保持柔和自然：刺耳的高频嘶声会被听成"吓人的雨"，光秃秃的正弦会被
听成电话，所以在点击声下叠一个低频闷响，给每个声音加上衰减包络，用之前先听。配方：sting growl gulp door tick bell
whoosh fly violin crickets chair（角色与屋里的声音），knock chop bang bonk thud crash（木头、斧头、玻璃、柜门），
clack chalk page（放下棋子、粉笔线、翻页），plop sniff chomp burp lick slurp hmph bark（吃、喝、鼻子、狗），laugh
applause（一个人笑、一小群观众鼓掌），splash pop boing（水、瓶塞、弹簧），chime beep card coin（便利店），rain 与
rain-short（细雨），creak latch sash shutter flap clang scrape（门、窗、卷帘、纸板、钢碗），inhale inhale-short（吸气），
patter patter1 step1（轻脚步、一步、大人的鞋），honk gulls gull1（企鹅或鹅、海鸥、一只海鸥），crack clop（鞭子、马蹄），
bark-big woof-mf yip（大狗、闷住的吠叫、小狗），以及铺底：wind（8 s）、surf（30 s）、room（3 s 的房间底噪，每 2.5 s
一铺）、birds（10 s 有远处鸟鸣的公园；0.4 s 淡入淡出，每 9.5 s 一铺）、rumble（6 s 引擎或火箭的低鸣，重量在
60-200 Hz，手机扬声器也还能放出来）。
用 sfx(..., { loop: true }) 播放的铺底，每隔"它的长度减去引擎 0.5 s 的 BED_OVERLAP"再铺一次。
"""
import math
import os
import subprocess
import sys
import tempfile
import wave
import zlib

import numpy as np

SR = 44100
rng = np.random.default_rng(1019)   # replaced per recipe in main(), seeded by the recipe's name


def t_of(dur):
    return np.arange(int(round(dur * SR))) / SR


def unit(x):
    return x / np.max(np.abs(x))


def place(y, x, t0):
    i = int(t0 * SR)
    n = min(len(x), len(y) - i)
    y[i:i + n] += x[:n]


def lp1(x, fc):
    """One-pole low-pass."""
    a = math.exp(-2 * math.pi * fc / SR)
    out, s = [], 0.0
    for v in x.tolist():
        s = a * s + (1 - a) * v
        out.append(s)
    return np.array(out)


def hp1(x, fc):
    return x - lp1(x, fc)


def bpf(x, fc, q=5.0):
    """RBJ constant-peak band-pass; fc may be a per-sample array."""
    fcs = np.broadcast_to(np.asarray(fc, float), x.shape).tolist()
    out, x1, x2, y1, y2 = [], 0.0, 0.0, 0.0, 0.0
    for v, f in zip(x.tolist(), fcs):
        w = 2 * math.pi * f / SR
        al, c = math.sin(w) / (2 * q), math.cos(w)
        y = (al * (v - x2) + 2 * c * y1 - (1 - al) * y2) / (1 + al)
        out.append(y)
        x2, x1, y2, y1 = x1, v, y1, y
    return np.array(out)


def pluck(f, dur, decay=0.996):
    """Karplus-Strong string with a two-point average (lowpass) in the loop."""
    n = int(round(SR / f - 0.5))
    buf = rng.uniform(-1, 1, n).tolist()
    out = []
    for i in range(int(dur * SR)):
        j = i % n
        s = buf[j]
        out.append(s)
        buf[j] = decay * 0.5 * (s + buf[(j + 1) % n])
    return np.array(out)


def pink(n):
    """1/f noise: white noise shaped in the frequency domain."""
    f = np.fft.rfftfreq(n, 1 / SR)
    f[0] = 1
    return np.fft.irfft(np.fft.rfft(rng.standard_normal(n)) / np.sqrt(f), n)


def drops(n, rate, fc, q, decay, lo, hi):
    """Random short band-passed ticks (rain on stone or fabric): `rate` per second, pitch near fc."""
    y = np.zeros(n)
    for _ in range(rng.poisson(rate * n / SR)):
        m = int(decay * 6 * SR)
        s = np.arange(m) / SR
        d = bpf(rng.standard_normal(m), fc * rng.uniform(.8, 1.25), q) * np.exp(-s / decay)
        place(y, d * rng.uniform(lo, hi), rng.uniform(0, n / SR - decay * 6))
    return y


def noise(n):
    return rng.standard_normal(n)


def smooth(x, n=40):
    """Moving average over n samples: a soft, cheap low-pass that keeps the length."""
    return np.convolve(x, np.ones(n) / n, mode="same")


def sting():
    """四音拨弦的华丽开场，最后落成一个和弦（标题或笑点落地）。"""
    dur, y = 2.5, np.zeros(int(2.5 * SR))
    for f, t0 in [(146.83, 0.00), (196.00, 0.18), (246.94, 0.36), (293.66, 0.54)]:
        place(y, pluck(f, 0.9), t0)
    for k, f in enumerate([98.00, 123.47, 146.83, 196.00, 246.94, 392.00]):
        place(y, pluck(f, dur - 0.80), 0.80 + k * 0.015)
    return y


def growl():
    """低沉、颤动的咆哮。"""
    t = t_of(1.4)
    brown = hp1(np.cumsum(rng.standard_normal(len(t))), 20)
    y = bpf(brown, 110 + 30 * np.sin(2 * np.pi * 1.1 * t), q=6)
    rate = 6 + 0.8 * np.sin(2 * np.pi * 0.4 * t)  # tremolo 5-7 Hz
    trem = 0.35 + 0.65 * (0.5 + 0.5 * np.sin(2 * np.pi * np.cumsum(rate) / SR))
    swells = np.interp(t, np.arange(0, 1.6, 0.3), rng.uniform(0.5, 1, 6))
    return unit(y) * trem * swells


def gulp():
    """三声快速的吞咽。"""
    y = np.zeros(int(1.0 * SR))
    for t0 in (0.0, 0.3, 0.6):
        t = t_of(0.2)
        tt = np.minimum(t, 0.12)
        phase = 2 * np.pi * (320 * tt - 100 * tt ** 2 / 0.12 + 120 * np.maximum(t - 0.12, 0))
        glug = np.sin(phase) * np.exp(-t / 0.045)
        click = rng.standard_normal(len(t)) * np.exp(-t / 0.002) * 0.15
        place(y, glug + click, t0)
    return y


def door():
    """门重重关上：一声低沉的闷响加一声钝响。"""
    t = t_of(0.6)
    bang = lp1(lp1(rng.standard_normal(len(t)), 400), 400) * np.exp(-t / 0.05)
    thump = np.sin(2 * np.pi * 70 * t) * np.exp(-t / 0.08)
    return unit(bang) * 0.7 + unit(thump) * 0.9


def tick():
    """一声细小的干点击。"""
    t = t_of(0.1)
    click = np.zeros(len(t))
    n = int(0.002 * SR)
    click[:n] = hp1(rng.standard_normal(n), 2000) * np.exp(-t[:n] / 0.0008)
    m = int(0.010 * SR)
    sine = np.zeros(len(t))
    sine[:m] = np.sin(2 * np.pi * 3000 * t[:m]) * np.exp(-t[:m] / 0.003)
    return unit(click) * 0.6 + unit(sine) * 0.8


def bell():
    """学校铃声：锤击般的鸣响，持续三秒。"""
    dur, t = 3.0, t_of(3.0)
    y = np.zeros(len(t))
    partials = [(1000, 1.0, 0.12), (2410, 0.5, 0.08), (3920, 0.25, 0.05)]
    for ts in np.arange(0, dur, 1 / 22):  # hammer strikes at ~22 Hz
        i0 = int(ts * SR)
        seg = np.arange(min(int(0.5 * SR), len(t) - i0)) / SR
        for f, a, tau in partials:
            y[i0:i0 + len(seg)] += a * np.exp(-seg / tau) * np.sin(2 * np.pi * f * seg)
    env = np.clip((dur - t) / 0.3, 0, 1)  # full 2.7 s, then 0.3 s release
    return unit(y) * env


def whoosh():
    """飞快掠过：滤波噪声向上扫过。"""
    dur = 0.45
    t = t_of(dur)
    y = bpf(rng.standard_normal(len(t)), 400 * (2500 / 400) ** (t / dur), q=2.5)
    return unit(y) * np.sin(np.pi * t / dur) ** 2


def fly():
    """一只苍蝇盘旋：220 Hz 的嗡鸣锯齿波，带颤音。"""
    dur = 3.0
    t = t_of(dur)
    f = 220 + 12 * np.sin(2 * np.pi * 8 * t)  # 8 Hz vibrato, +-12 Hz
    phase = 2 * np.pi * np.cumsum(f) / SR
    saw = np.zeros(len(t))
    for k in range(1, 69):  # band-limited sawtooth, harmonics below ~15 kHz
        saw += np.sin(k * phase) / k
    wander = lp1(rng.standard_normal(len(t)), 0.7)  # circling amplitude
    y = unit(saw) * (0.65 + 0.35 * unit(wander))
    y = hp1(hp1(y, 150), 150)
    return y * np.minimum(t / 0.3, 1) * np.minimum((dur - t) / 0.3, 1)


def violin():
    """一段悲伤的四音小提琴乐句，带一点回声。"""
    dur, out = 3.5, np.zeros(int(3.5 * SR) + int(0.2 * SR))
    t0 = 0.0
    for f, d in [(440.0, 0.7), (392.0, 0.7), (349.23, 0.7), (329.63, 1.4)]:
        t = t_of(d)
        vib = np.where(t > 0.15, 0.006 * np.sin(2 * np.pi * 5.5 * t) * np.minimum((t - 0.15) / 0.2, 1), 0)
        phase = 2 * np.pi * np.cumsum(f * (1 + vib)) / SR
        wave_ = sum(np.sin(k * phase) / k for k in range(1, 13))
        env = np.minimum(t / 0.08, 1) * np.minimum((d - t) / 0.05, 1)
        place(out, wave_ * env * 0.5, t0)
        t0 += d
    for _ in range(2):  # ~3 kHz low-pass, two one-poles
        out = lp1(out, 3000)
    echo = out.copy()
    for delay, gain in [(0.060, 10 ** (-10 / 20)), (0.110, 10 ** (-16 / 20))]:
        d = int(delay * SR)
        echo[d:] += gain * out[:-d]
    return echo[:int(dur * SR)]


def crickets():
    """傍晚的蟋蟀。"""
    dur, y = 3.0, np.zeros(int(3.0 * SR))
    pulse_len = int(0.012 * SR)
    s = np.arange(pulse_len) / SR
    pulse_env = np.sin(np.pi * s / 0.012) ** 2
    for f, off, gain in [(4500, 0.0, 1.0), (4800, 0.27, 0.6)]:
        for b0 in np.arange(off, dur, 0.6):
            amp = gain * rng.uniform(0.8, 1.0)
            for p in range(3):  # three pulses at 30 Hz
                place(y, amp * np.sin(2 * np.pi * f * s) * pulse_env, b0 + p / 30)
    return y


def chair():
    """椅子在地上刮擦。"""
    t = t_of(0.5)
    y = bpf(rng.standard_normal(len(t)), 700, q=6)
    jitter = np.repeat(rng.uniform(0.3, 1, int(np.ceil(0.5 / 0.01))), int(0.01 * SR))[:len(t)]
    return unit(y) * jitter


def knock():
    """指节敲木门。"""
    t = t_of(.18)
    return unit(bpf(noise(len(t)), 190, q=3) * np.exp(-t / .02)) * .8 + unit(np.sin(2 * np.pi * 95 * t) * np.exp(-t / .03)) * .7


def chop():
    """斧头劈进木头：裂响、木头的共鸣、低闷响。"""
    t = t_of(.32)
    crack = hp1(noise(len(t)), 2500) * np.exp(-t / .004)
    wood = bpf(noise(len(t)), 620, q=2.5) * np.exp(-t / .045)
    thump = np.sin(2 * np.pi * 120 * t) * np.exp(-t / .06)
    return unit(crack) * .5 + unit(wood) * .8 + unit(thump) * .7


def bang():
    """门被甩到墙上，然后是咔嗒声。"""
    t = t_of(.6)
    y = unit(lp1(noise(len(t)), 500) * np.exp(-t / .07)) * .7 + unit(np.sin(2 * np.pi * 68 * t) * np.exp(-t / .1)) * .9
    for k, at in enumerate((.11, .17, .21)):
        place(y, unit(bpf(noise(int(.03 * SR)), 900, q=4)) * np.exp(-t_of(.03) / .006) * (.35 - .1 * k), at)
    return y


def bonk():
    """伞敲在头上：空心的音高向下掉。"""
    t = t_of(.4)
    f = 560 * np.exp(-t / .25)
    tone = np.sin(2 * np.pi * np.cumsum(f) / SR) * np.exp(-t / .12)
    return unit(tone) + unit(hp1(noise(len(t)), 1500) * np.exp(-t / .003)) * .4


def thud():
    """轻轻摔在地板上。"""
    t = t_of(.4)
    return unit(lp1(lp1(noise(len(t)), 180), 180) * np.exp(-t / .08)) * .8 + unit(np.sin(2 * np.pi * 58 * t) * np.exp(-t / .12)) * .8


def crash():
    """窗玻璃：撞击、玻璃的嘶声，然后碎片叮当落下。"""
    t = t_of(1.6)
    y = unit(hp1(noise(len(t)), 1800) * np.exp(-t / .07)) * .9
    y += unit(bpf(noise(len(t)), 4200, q=1.5) * np.exp(-t / .3)) * .35
    y += unit(lp1(noise(len(t)), 300) * np.exp(-t / .05)) * .5
    for _ in range(46):
        at = rng.uniform(0, 1.1) ** 1.6
        d = t_of(rng.uniform(.03, .12))
        ping = np.sin(2 * np.pi * rng.uniform(2600, 7500) * d) * np.exp(-d / (d[-1] / 3))
        place(y, ping * rng.uniform(.15, .45) * (1 - at / 1.3), at)
    return y


def plop():
    """一声单独的咕嘟，像水滴落进碗里。"""
    dur = 0.35
    t = t_of(dur)
    f = 400 + 500 * np.minimum(t / 0.04, 1)  # pitch rises 400 -> 900 Hz in 40 ms
    bloop = np.sin(2 * np.pi * np.cumsum(f) / SR) * np.exp(-t / 0.06)
    n = int(0.002 * SR)
    tick = np.zeros(len(t))
    tick[:n] = hp1(rng.standard_normal(n), 2000) * np.exp(-t[:n] / 0.0008)
    return unit(bloop) + 0.12 * unit(tick)


def sniff():
    """三声短促的吸鼻。"""
    dur = 0.9
    y = np.zeros(int(dur * SR))
    n = int(0.10 * SR)
    s = np.arange(n) / SR
    env = np.minimum(s / 0.03, 1) * np.clip(1 - (s - 0.03) / 0.07, 0, 1)  # 30 ms rise, 70 ms fall
    for t0, fc, level in [(0.0, 2500, 1.0), (0.25, 2750, 0.8), (0.5, 2300, 0.9)]:
        noise = bpf(rng.standard_normal(n), fc, q=2)
        place(y, unit(noise) * env * level, t0)
    return y


def chomp():
    """咬一口脆的东西。"""
    dur = 0.4
    t = t_of(dur)
    thump = np.sin(2 * np.pi * 90 * t) * np.exp(-t / 0.06)
    crackle = hp1(rng.standard_normal(len(t)), 1500)
    gate = np.zeros(len(t))
    for _ in range(rng.integers(6, 11)):  # 6-10 tiny bursts in the first 200 ms
        i0 = int(rng.uniform(0, 0.2) * SR)
        n = int(rng.uniform(0.005, 0.015) * SR)
        n = min(n, len(t) - i0)
        gate[i0:i0 + n] = np.sin(np.pi * np.arange(n) / n)
    return unit(thump) + 0.6 * unit(crackle * gate)


def burp():
    """一声低而短的打嗝。"""
    dur = 0.8
    t = t_of(dur)
    f = 110 - 30 * t / dur  # 110 -> 80 Hz
    phase = 2 * np.pi * np.cumsum(f) / SR
    saw = sum(np.sin(k * phase) / k for k in range(1, 9))
    am = 0.6 + 0.4 * np.sin(2 * np.pi * 30 * t + 0.8 * np.sin(2 * np.pi * 3.7 * t))  # irregular 30 Hz
    y = saw * am
    y = lp1(lp1(y, 900), 900)
    env = np.minimum(t / 0.04, 1) * np.clip((dur - t) / 0.6, 0, 1)  # 40 ms rise, slow 0.6 s fade
    return unit(y) * env


def lick():
    """湿漉漉的一舔。"""
    dur = 0.5
    t = t_of(dur)
    n = len(t)
    fc = 800 + 2200 * np.minimum(t / 0.3, 1)  # centre sweeps 800 -> 3000 Hz
    wet = bpf(rng.standard_normal(n), fc, q=2)
    wobble = 0.7 + 0.3 * np.sin(2 * np.pi * 60 * t)
    env = np.minimum(t / 0.05, 1) * np.clip((dur - t) / 0.2, 0, 1)
    y = unit(wet) * wobble * env
    m = int(0.002 * SR)
    s = np.arange(m) / SR
    click = hp1(rng.standard_normal(m), 2000) * np.exp(-s / 0.0008)
    place(y, unit(click) * 0.4, 0.46)
    return y


def bark():
    """一只小狗叫一声。"""
    dur = 0.35
    t = t_of(dur)
    f = 420 - 120 * np.minimum(t / 0.15, 1)  # 420 -> 300 Hz
    phase = 2 * np.pi * np.cumsum(f) / SR
    tone = sum(np.sin(k * phase) / k for k in range(1, 7))
    breath = bpf(rng.standard_normal(len(t)), 1200, q=2)
    env = np.minimum(t / 0.01, 1) * np.exp(-t / 0.12)  # 10 ms attack, ~120 ms decay
    return (0.7 * unit(tone) + 0.3 * unit(breath)) * env


def chime():
    """两个柔和音符，先 E6 后 C6，第二个从 0.35 s 开始。"""
    y = np.zeros(int(1.6 * SR))
    for f, t0 in [(1318.51, 0.0), (1046.50, 0.35)]:
        t = t_of(1.25)
        env = np.minimum(t / 0.005, 1) * np.exp(-t / 0.2)
        tone = np.sin(2 * np.pi * f * t) + 0.2 * np.sin(2 * np.pi * 2 * f * t)
        place(y, tone * env, t0)
    return y


def beep():
    """条码扫描器：一声干净的 2.7 kHz 正弦，0.12 s，然后安静收尾。"""
    y = np.zeros(int(0.25 * SR))
    t = t_of(0.12)
    place(y, np.sin(2 * np.pi * 2700 * t) * 0.8, 0.0)
    return y


def card():
    """终端收款：两声短促的 1.8 kHz 蜂鸣，然后一个更柔和的上升音。"""
    y = np.zeros(int(0.62 * SR))
    t = t_of(0.08)
    beep_tone = np.sin(2 * np.pi * 1800 * t) * np.sin(np.pi * t / 0.08) ** 2
    place(y, beep_tone, 0.0)
    place(y, beep_tone, 0.20)
    t = t_of(0.24)
    f = np.linspace(2000, 2600, len(t))
    rise = np.sin(2 * np.pi * np.cumsum(f) / SR) * np.sin(np.pi * t / 0.24) ** 2 * 0.5
    place(y, rise, 0.36)
    return y


def coin():
    """100 日元硬币落在柜台上：非谐波的金属敲击、轻微的木头碰撞、小小的弹跳。"""
    y = np.zeros(int(0.9 * SR))
    partials = [(3200, 1.0, 0.12), (5100, 0.6, 0.10), (7400, 0.4, 0.08), (9800, 0.25, 0.06)]

    def metal(gain):
        t = t_of(0.4)
        tap = sum(a * np.exp(-t / tau) * np.sin(2 * np.pi * f * t) for f, a, tau in partials)
        click = rng.standard_normal(len(t)) * np.exp(-t / 0.001)
        return (tap + click * 0.3) * gain

    place(y, metal(1.0), 0.0)
    place(y, metal(0.3), 0.06)  # small second bounce, quieter
    t = t_of(0.05)
    knock = np.sin(2 * np.pi * 450 * t) * np.exp(-t / 0.015)
    place(y, lp1(knock + rng.standard_normal(len(t)) * np.exp(-t / 0.003) * 0.2, 2500) * 0.4, 0.0)
    return y


def rain(dur=5.0, fade=.35):
    """细雨：柔和的粉噪声铺底，人行道上的细密雨点，还有雨滴敲在伞上的声音。"""
    t = t_of(dur)
    n = len(t)
    wash = hp1(lp1(lp1(pink(n), 3500), 3500), 120)
    patter = drops(n, 90, 2200, 2.0, .004, .2, .6)
    taps = drops(n, 22, 700, 3.0, .012, .4, 1.0)
    y = unit(wash) * .75 + unit(patter) * .25 + unit(taps) * .3
    return y * np.minimum(t / fade, 1) * np.minimum((dur - t) / fade, 1)


def creak():
    """门轴吱呀着开了一条缝，1.1 s：不均匀的黏滑咔嗒声激起木头的共鸣，中段最响。"""
    y, at = np.zeros(int(1.1 * SR)), .02
    while at < 1.05:
        k = t_of(.03)
        click = bpf(noise(len(k)), 420, q=6) + .7 * bpf(noise(len(k)), 900, q=8)
        place(y, unit(click) * np.exp(-k / .008) * (.5 + .5 * np.sin(np.pi * at / 1.1)), at)
        at += 1 / (14 + 26 * np.sin(np.pi * at / 1.1) * (.7 + .3 * rng.random()))  # 14-40 clicks a second
    return y


def latch():
    """门闩咔嗒一声合上：两声小小的金属咔嗒。"""
    y = np.zeros(int(.25 * SR))
    for at, g in [(0, 1), (.06, .6)]:
        t = t_of(.05)
        place(y, unit(bpf(noise(len(t)), 3200, q=3)) * np.exp(-t / .006) * g, at)
    return y


def clang():
    """空钢碗掉在石头上：明亮的余响，然后随着落定发出快速的碰响。"""
    y = np.zeros(int(.9 * SR))
    for at, g, d in [(0, 1, .35), (.16, .55, .18), (.27, .35, .12), (.34, .2, .08)]:
        t = t_of(d)
        ring = sum(np.sin(2 * np.pi * f * t) * a for f, a in [(1180, 1), (1730, .6), (2610, .4), (3300, .25)])
        place(y, unit(ring + .3 * hp1(noise(len(t)), 2000) * np.exp(-t / .004)) * np.exp(-t / (d / 3)) * g, at)
    return y


def shutter():
    """卷帘门哗啦落下（1 s 的叶片声）并砸到地上。"""
    y = np.zeros(int(1.3 * SR))
    for i in range(22):
        t = t_of(.05)
        place(y, unit(bpf(noise(len(t)), 1500 + 300 * (i % 3), q=4)) * np.exp(-t / .01) * (.35 + .3 * (i % 2)), i * .045)
    t = t_of(.3)
    place(y, (unit(bpf(noise(len(t)), 300, q=1)) + unit(np.sin(2 * np.pi * 90 * t))) * np.exp(-t / .07) * .7, 1.0)
    return y


def wind():
    """柔和冷风，8 s 铺底：500 Hz 附近的低噪声在缓慢阵风中涨落。"""
    t = t_of(8.0)
    n = len(t)
    f = np.fft.rfftfreq(n, 1 / SR)
    f[0] = 1
    w = np.fft.irfft(np.fft.rfft(noise(n)) / np.sqrt(f) * np.exp(-((np.log(f) - np.log(500)) ** 2) / 1.2), n)
    return unit(w) * (.45 + .55 * np.sin(np.pi * t / 4) ** 2) * np.minimum(t / 1.0, 1) * np.minimum((8 - t) / 1.2, 1)


def room():
    """房间底噪，3 s：低频铺底之下的抽风机嗡鸣（100 Hz）；0.4 s 淡入淡出，所以每 2.5 s 一铺能平滑衔接。"""
    t = t_of(3.0)
    n = len(t)
    f = np.fft.rfftfreq(n, 1 / SR)
    f[0] = 1
    wash = np.fft.irfft(np.fft.rfft(noise(n)) / f * (f > 40) / (1 + (f / 600) ** 2), n)
    hum = np.sin(2 * np.pi * 100 * t) + .4 * np.sin(2 * np.pi * 200 * t + 1)
    return (unit(wash) * .8 + unit(hum) * .25) * np.minimum(t / .4, 1) * np.minimum((3 - t) / .4, 1)


def rumble():
    """引擎或火箭的低鸣，6 s 铺底：在 90 Hz 附近达到峰值的低噪声，带缓慢的搏动与 55 Hz 的持续音；0.4 s 淡入淡出。"""
    t = t_of(6.0)
    n = len(t)
    f = np.fft.rfftfreq(n, 1 / SR)
    f[0] = 1
    body = np.fft.irfft(np.fft.rfft(noise(n)) * np.exp(-((np.log(f) - np.log(90)) ** 2) / .6) * (f > 30), n)   # most a phone can play is above 60 Hz
    drone = np.sin(2 * np.pi * 55 * t) + .5 * np.sin(2 * np.pi * 110 * t + .7) + .2 * np.sin(2 * np.pi * 165 * t + 2)
    throb = .8 + .2 * np.sin(np.pi * t / 1.1) ** 2   # 1.1 s a throb: five between tiles laid every 5.5 s, so they keep the beat
    return (unit(body) * .75 + unit(drone) * .3) * throb * np.minimum(t / .4, 1) * np.minimum((6 - t) / .4, 1)


def inhale(dur=1.4):
    """鼻子深吸一口气：带通噪声涨起并升高（500 -> 1500 Hz），然后 0.12 s 淡出。"""
    t = t_of(dur)
    return unit(bpf(noise(len(t)), 500 + 1000 * t / dur, q=1.5)) * np.minimum(t / (dur * .8), 1) ** 1.5 * np.minimum((dur - t) / .12, 1)


def scrape():
    """金属刮擦，0.28 s：一声短促的摩擦激起钢碗的共鸣（2.1 / 3.4 / 5 kHz）。"""
    t = t_of(.28)
    n = noise(len(t)) * (1 + .6 * np.sin(2 * np.pi * 28 * t))
    v = bpf(n, 2100, q=8) + .7 * bpf(n, 3400, q=10) + .4 * bpf(n, 5000, q=10) + .3 * bpf(n, 900, q=1)
    return unit(v) * np.sin(np.pi * t / .28) ** .8


def flap():
    """纸板翻片落回：一声钝钝的纸响，0.15 s。"""
    t = t_of(.15)
    return unit(bpf(noise(len(t)), 420, q=1.2)) * np.minimum(t / .004, 1) * np.exp(-t / .035)


def sash():
    """推上推拉窗：木头滑动（带通噪声升高），最后一声碰撞。"""
    t = t_of(.5)
    y = unit(bpf(noise(len(t)), 500 + 900 * t / .5, q=2)) * np.minimum(t / .05, 1) * (.4 + .6 * t / .5)
    k = t_of(.08)
    place(y, unit(bpf(noise(len(k)), 700, q=3)) * np.exp(-k / .02), .42)
    return y


def honk():
    """企鹅（或鹅）的粗哑叫声：鼻音锯齿从 470 Hz 落到 300 Hz，带快速颤动，经过两个共振峰；两声。"""
    y = np.zeros(int(.75 * SR))
    for at, d, f0 in [(0, .16, 470), (.2, .42, 420)]:
        t = t_of(d)
        f = f0 - 120 * t / d + 18 * np.sin(2 * np.pi * 24 * t)
        s = 2 * ((np.cumsum(f) / SR) % 1) - 1  # naive saw
        v = bpf(s, 950, q=3) + .6 * bpf(s, 2300, q=4) + .2 * s
        place(y, unit(v) * np.sin(np.pi * np.minimum(t / d, 1)) ** .6 * (.7 if at == 0 else 1), at)
    return y


def gulls():
    """三声远处的海鸥叫，3 s：下行的 'kee-ow' 带一点沙哑，被距离柔化。"""
    y = np.zeros(3 * SR)
    for at, f0, g in [(.1, 1900, 1), (.55, 1750, .8), (1.9, 2000, .6)]:
        t = t_of(.38)
        f = f0 - 700 * (t / .38) ** 1.5 + 40 * np.sin(2 * np.pi * 30 * t)
        ph = np.cumsum(f) / SR
        v = np.sin(2 * np.pi * ph) + .35 * np.sin(4 * np.pi * ph) + .05 * noise(len(t))
        place(y, lp1(v, 3000) * np.sin(np.pi * t / .38) ** .8 * g, at)
    return y


def surf(dur=30.0, fade_in=1.0, fade_out=1.5):
    """柔和的海浪，30 s：低噪声涨起又退去，每 3 s 一次。

    一个长文件覆盖整个场景（把几段单独播放做成短循环，每次接缝都会出现空档或重叠）；在频域里塑形，所以没有滤波器的启动过渡。"""
    t = t_of(dur)
    n = len(t)
    f = np.fft.rfftfreq(n, 1 / SR)
    f[0] = 1
    w = np.fft.irfft(np.fft.rfft(noise(n)) / np.sqrt(f) / (1 + (f / 1100) ** 2) * (f > 60), n)
    return unit(w) * (.4 + .6 * np.sin(np.pi * t / 3) ** 2) * np.minimum(t / fade_in, 1) * np.minimum((dur - t) / fade_out, 1)


def patter(steps=12, gap=1 / 6):
    """石头上的轻脚步（小动物或小孩）：扁平的小拍击，每秒六下，2 s。"""
    y = np.zeros(int((.06 + steps * gap) * SR))
    for k in range(steps):
        d = t_of(.06)
        hit = unit(bpf(noise(len(d)), 900 + 150 * (k % 2), q=1.5) * np.exp(-d / .012)) * .6 + unit(np.sin(2 * np.pi * 180 * d) * np.exp(-d / .02)) * .4
        place(y, hit * (.75 + .25 * (k % 2)), .02 + k * gap)
    return y


def step1():
    """一个大人穿鞋踩在路面，0.2 s：短促钝钝的摩擦下有一声柔和的低频闷响（比 patter 低）。"""
    y, d = np.zeros(int(.2 * SR)), t_of(.14)
    thud = unit(np.sin(2 * np.pi * (130 - 60 * d / .14) * d) * np.exp(-d / .035))
    scuff = unit(bpf(noise(len(d)), 1500, q=1.2) * np.exp(-d / .02) * np.minimum(d / .004, 1))
    place(y, .6 * thud + .5 * scuff, .01)
    return y


def crack():
    """鞭子：短促的嗖声，然后一声尖锐的抽响带一点空间余响，0.5 s。"""
    y = np.zeros(int(.5 * SR))
    sw = t_of(.16); place(y, unit(bpf(noise(len(sw)), 1400, q=1.2) * np.sin(np.pi * sw / sw[-1]) ** 2) * .25, 0)
    s = t_of(.34); place(y, unit(hp1(noise(len(s)), 3000) * np.exp(-s / .006)) + unit(bpf(noise(len(s)), 2200, q=3) * np.exp(-s / .05)) * .3, .16)
    return y


def clop():
    """土路上四声缓慢的马蹄（2 s）：钝钝的敲击，略微不齐。"""
    y = np.zeros(int(2.0 * SR))
    for k, at in enumerate((.05, .52, 1.0, 1.47)):
        d = t_of(.12)
        hit = unit(bpf(noise(len(d)), 380 + 40 * (k % 2), q=2) * np.exp(-d / .02)) * .7 + unit(np.sin(2 * np.pi * 150 * d) * np.exp(-d / .03)) * .5
        place(y, hit * (.8 + .2 * (k % 2)), at)
    return y


def gull1():
    """一声远处的海鸥叫（gulls 的最后一声），给第二只海鸥用，免得是同一段。"""
    return gulls()[int(1.85 * SR):int(2.4 * SR)]


def yip():
    """小狗细细的一声叫：快速的高音吱声 900 -> 1300 -> 800 Hz，0.2 s。"""
    t = t_of(.2)
    ph = 2 * np.pi * np.cumsum(900 + 400 * np.sin(np.pi * t / .2)) / SR
    return unit(np.sin(ph) + .3 * np.sin(2 * ph)) * np.sin(np.pi * t / .2) ** .5


def bark_big(k=1.0, dur=.32, rough=.4):
    """大狗的一声 'WOOF'：粗粝的起音，然后是粗糙的浊音 'wuh'，音高先跳上去再落下（200-320 Hz），经过口腔共振峰（550 / 1150 / 2500 Hz），尾巴带气声。"""
    t = t_of(dur)
    f = k * (200 + 120 * np.sin(np.pi / 2 * np.minimum(t / .05, 1)) - 140 * np.maximum(t - .05, 0) / dur)
    f = f * (1 + .02 * noise(len(t)).cumsum() / np.sqrt(np.arange(1, len(t) + 1)))
    ph = 2 * np.pi * np.cumsum(f) / SR
    src = sum(np.sin(h * ph) / h ** 1.1 for h in range(1, 18)) * (1 + rough * np.sin(2 * np.pi * 35 * t))
    voiced = bpf(src, 550, q=2) + .8 * bpf(src, 1150, q=3) + .35 * bpf(src, 2500, q=4)
    env = np.minimum(t / .008, 1) * np.where(t < .07, 1, np.exp(-(t - .07) / (dur / 3.2)))
    return (unit(voiced) * .8 + unit(bpf(noise(len(t)), 1300, q=1.2)) * .25 * np.exp(-t / .2)
            + unit(hp1(noise(len(t)), 1500) * np.exp(-t / .012)) * .35) * env


def woof_mf():
    """被爪子捂住的吠叫：大狗吠声的开头，闷闷的，然后是合着嘴的 'mf'，0.45 s。"""
    b = bark_big(.95)[:int(.15 * SR)]
    b = lp1(lp1(b, 700), 700) * np.minimum((.15 - t_of(.15)) / .03, 1)
    t = t_of(.25)
    y = np.zeros(int(.45 * SR)); place(y, unit(b), 0); place(y, lp1(np.sin(2 * np.pi * 140 * t) * np.exp(-t / .08) * .6, 400), .14)
    return y


def clack():
    """木质棋子放在木板上：一声干点击、一段短促的空心共鸣、一次细小的落定，0.25 s。"""
    y, t = np.zeros(int(.25 * SR)), t_of(.12)
    click = unit(smooth(hp1(noise(len(t)), 1800), 4) * np.exp(-t / .0012))
    ring = unit(bpf(noise(len(t)), 1250, q=9) * np.exp(-t / .022))
    body = unit(np.sin(2 * np.pi * 520 * t) * np.exp(-t / .018))
    place(y, .55 * click + .7 * ring + .35 * body, .005)
    place(y, .18 * ring[:int(.05 * SR)] * np.exp(-t[:int(.05 * SR)] / .01), .04)   # the felt base settles
    return y


def chalk():
    """木头或黑板上的粉笔线，0.55 s：粗糙的刮擦，上面骑着一丝细微的吱声。"""
    t = t_of(.55)
    grit = smooth(bpf(noise(len(t)), 2000, q=2.2), 10) * np.repeat(rng.uniform(.35, 1, int(np.ceil(.55 / .006))), int(.006 * SR))[:len(t)]
    f = 2300 + 260 * np.sin(2 * np.pi * 3 * t) + 80 * noise(len(t)).cumsum() / SR
    squeak = np.sin(2 * np.pi * np.cumsum(f) / SR) * (.5 + .5 * np.sin(2 * np.pi * 45 * t)) ** 2
    env = np.minimum(t / .03, 1) * np.minimum((.55 - t) / .08, 1)
    return (unit(grit) * .8 + unit(squeak) * .22) * env


def slurp():
    """吸一口热的东西，0.7 s：带气声的吸水声音高上升，带一点气泡感。"""
    t = t_of(.7)
    air = bpf(noise(len(t)), 700 + 1300 * (t / .7) ** .7, q=2.5)
    bub = .55 + .45 * np.sign(np.sin(2 * np.pi * np.cumsum(32 + 20 * rng.random(len(t))) / SR))
    return unit(smooth(air * bub)) * np.sin(np.pi * t / .7) ** .7


def hmph():
    """鼻子发出的一声小小不悦的 'hmph'，0.4 s：呼气下面一声短促的低哼。"""
    t = t_of(.4)
    s = 2 * ((np.cumsum(175 - 55 * t / .4) / SR) % 1) - 1
    hum = bpf(s, 260, q=2) + .25 * bpf(s, 1100, q=4)
    breath = smooth(bpf(noise(len(t)), 650, q=1.6), 24)
    return (unit(hum) * .7 + unit(breath) * .6) * np.minimum(t / .012, 1) * np.exp(-t / .11)


def birds(dur=10.0):
    """午后的公园，10 s 铺底：柔和的远处铺底与几声远鸟；0.4 s 淡入淡出，所以每 9.5 s 一铺能衔接。"""
    t = t_of(dur)
    n = len(t)
    f = np.fft.rfftfreq(n, 1 / SR)
    f[0] = 1
    wash = unit(np.fft.irfft(np.fft.rfft(noise(n)) / np.sqrt(f) * (f > 60) / (1 + (f / 900) ** 2), n)) * .35
    y = np.zeros(n)
    for _ in range(int(.9 * dur)):   # phrases of two to five chirps
        at, f0, g = rng.uniform(.3, dur - 1), rng.uniform(3000, 4800), rng.uniform(.25, .6)
        for k in range(rng.integers(2, 6)):
            d = rng.uniform(.05, .11)
            c = t_of(d)
            sweep = f0 * (1 + .25 * np.sin(np.pi * c / d)) * rng.uniform(.92, 1.08)
            place(y, np.sin(2 * np.pi * np.cumsum(sweep) / SR) * np.sin(np.pi * c / d) ** 2 * g, min(at + k * rng.uniform(.12, .2), dur - .3))
    y = bpf(y, 3800, q=.8)   # distance takes the edge off
    return (wash + unit(y) * .5) * np.minimum(t / .4, 1) * np.minimum((dur - t) / .4, 1)


def laugh():
    """一阵温暖的笑声，1.2 s：五声带气的 'ha'，音高渐降、声音渐轻。"""
    y = np.zeros(int(1.2 * SR))
    for k in range(5):
        d = .13 - .008 * k
        t = t_of(d)
        ph = np.cumsum(240 - 18 * k - 40 * t / d) / SR
        src = 2 * (ph % 1) - 1
        voiced = bpf(src, 750, q=3) + .7 * bpf(src, 1200, q=4) + .25 * bpf(src, 2600, q=5)
        h = bpf(noise(len(t)), 1400, q=1) * np.exp(-t / .02)   # the breathy 'h' at each onset
        env = np.minimum(t / .015, 1) * np.minimum((d - t) / .04, 1)
        place(y, (unit(voiced) + .5 * unit(h)) * env * (1 - .13 * k), .02 + k * .19)
    return y


def applause(dur=3.0):
    """一小群观众鼓掌，3 s：许多只手各按自己的节奏，涨起再散去。"""
    t = t_of(dur)
    y = np.zeros(len(t))
    for _ in range(18):   # 18 people clapping 3-5 times a second
        rate, at, fc = rng.uniform(3, 5), rng.uniform(0, .4), rng.uniform(1100, 2200)
        while at < dur - .1:
            c = t_of(.05)
            place(y, unit(bpf(noise(len(c)), fc, q=1.3)) * np.exp(-c / .008) * rng.uniform(.5, 1), at)
            at += rng.normal(1 / rate, .02)
    return y * np.minimum(t / .3, 1) * np.minimum((dur - t) / 1.2, 1)


def splash():
    """什么东西掉进水里，0.9 s：低沉的下落、一片水花噪声，还有落回的水滴。"""
    t = t_of(.9)
    n = len(t)
    plunge = lp1(noise(n), 400) * np.exp(-t / .08)
    spray = bpf(noise(n), 1800, q=.8) * np.minimum(t / .01, 1) * np.exp(-t / .18)
    y = unit(plunge) * .7 + unit(spray) * .6 + unit(drops(n, 40, 1500, 6, .01, .3, 1)) * .3 * np.exp(-t / .5)
    return y


def page():
    """翻过一页，0.5 s：纸的沙沙声升起，最后轻轻一响落下。"""
    t = t_of(.5)
    crinkle = np.repeat(rng.uniform(.4, 1, int(np.ceil(.5 / .008))), int(.008 * SR))[:len(t)]
    swish = unit(bpf(noise(len(t)), 1200 + 2400 * t / .5, q=1.1)) * crinkle * np.sin(np.pi * t / .5) ** 1.5
    k = t_of(.06)
    place(swish, unit(bpf(noise(len(k)), 500, q=1.2)) * np.exp(-k / .015) * .6, .42)
    return swish


def pop():
    """瓶塞或气泡爆开，0.2 s：一声咔哒，然后音高快速空心地掉下去。"""
    t = t_of(.2)
    tone = np.sin(2 * np.pi * np.cumsum(700 * np.exp(-t / .03) + 250) / SR) * np.exp(-t / .03)
    return unit(tone) + .5 * unit(hp1(noise(len(t)), 2500) * np.exp(-t / .0015))


def boing():
    """弹簧，0.8 s：低声的弹响，音高快速抖动后稳定下来。"""
    t = t_of(.8)
    f = 170 * (1 + .35 * np.exp(-t / .25) * np.sin(2 * np.pi * 11 * t))
    ph = 2 * np.pi * np.cumsum(f) / SR
    return unit(np.sin(ph) + .3 * np.sin(2 * ph)) * np.minimum(t / .005, 1) * np.exp(-t / .3)


RECIPES = {name: globals()[name] for name in (
    "sting growl gulp door tick bell whoosh fly violin crickets chair knock chop bang bonk thud crash plop sniff "
    "chomp burp lick bark chime beep card coin rain creak latch clang shutter sash flap scrape inhale wind room rumble "
    "honk gulls surf patter step1 crack clop gull1 yip clack chalk slurp hmph birds laugh applause splash page pop "
    "boing").split()}
RECIPES["bark-big"] = bark_big
RECIPES["woof-mf"] = woof_mf
RECIPES["rain-short"] = lambda: rain(1.15, .12)
RECIPES["rain-short"].__doc__ = "同样雨声的约一秒，用于快速切换。"
RECIPES["inhale-short"] = lambda: inhale(.85)
RECIPES["inhale-short"].__doc__ = "更快的一次吸气，0.85 s。"
RECIPES["patter1"] = lambda: patter(1)
RECIPES["patter1"].__doc__ = "同样脚步声的一步轻踏。"


def write_mp3(path, y):
    fade = int(0.005 * SR)
    ramp = np.linspace(0, 1, fade)
    y = y.copy()
    y[:fade] *= ramp
    y[-fade:] *= ramp[::-1]
    y *= 10 ** (-3 / 20) / np.max(np.abs(y))
    pcm = (np.clip(y, -1, 1) * 32767).astype("<i2")
    with tempfile.TemporaryDirectory() as d:
        wav = os.path.join(d, "x.wav")
        with wave.open(wav, "wb") as w:
            w.setnchannels(1)
            w.setsampwidth(2)
            w.setframerate(SR)
            w.writeframes(pcm.tobytes())
        try:
            subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-i", wav, "-ac", "1", "-ar", str(SR),
                            "-b:a", "128k", str(path)], check=True)
        except FileNotFoundError:
            sys.exit("ffmpeg 未安装或不在 PATH 上，而这一步需要它：请安装 ffmpeg（brew install ffmpeg、apt install ffmpeg、winget install ffmpeg）后重跑")


def load_recipes(path):
    """Import a book's recipe file and add its recipes to RECIPES; returns their names."""
    import importlib.util
    import inspect
    sys.modules.setdefault("sfx", sys.modules[__name__])   # `import sfx` in the file gets this module, not a second copy
    spec = importlib.util.spec_from_file_location(f"sfx_book_{zlib.crc32(os.path.abspath(path).encode())}", path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    added = []
    for name, fn in vars(mod).items():
        if name.startswith("_") or not inspect.isfunction(fn) or fn.__module__ != mod.__name__:
            continue
        if any(p.default is p.empty and p.kind in (p.POSITIONAL_ONLY, p.POSITIONAL_OR_KEYWORD)
               for p in inspect.signature(fn).parameters.values()):
            continue   # a helper that needs arguments, not a recipe
        RECIPES[name.replace("_", "-")] = fn
        added.append(name.replace("_", "-"))
    return added


def render(name):
    global rng
    rng = np.random.default_rng(zlib.crc32(name.encode()))
    return RECIPES[name]()


BOOK_TEST = '''import numpy as np
from sfx import SR, t_of, unit, noise
def _hidden():
    return np.zeros(10)
def helper(x):
    return x
def tap_tap(dur=.1):
    "Two taps."
    return unit(noise(len(t_of(dur))))
def knock():
    "A book's own knock."
    return np.ones(SR // 10)
'''


def selftest():
    """--recipes: a book file's recipes register (helpers and imports do not), override built-ins, render repeatably."""
    with tempfile.TemporaryDirectory() as d:
        f = os.path.join(d, "book.py")
        with open(f, "w", encoding="utf-8") as fh:
            fh.write(BOOK_TEST)
        assert load_recipes(f) == ["tap-tap", "knock"]
        assert "helper" not in RECIPES and "_hidden" not in RECIPES and "unit" not in RECIPES
        a, b = render("tap-tap"), render("tap-tap")
        assert len(a) == 4410 and np.array_equal(a, b)
        assert np.all(render("knock") == 1)
    print("sfx 自检通过")


def main(argv):
    import argparse
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("out", nargs="?", help="<name>.mp3 的目录（这一章的 audio/sfx）")
    ap.add_argument("names", nargs="*", help="配方名，或 all")
    ap.add_argument("--recipes", action="append", default=[], metavar="FILE.py", help="书自己的配方")
    ap.add_argument("--list", action="store_true", help="打印配方名与一行说明")
    ap.add_argument("--selftest", action="store_true", help="检查 --recipes 的加载")
    a = ap.parse_args(argv)
    if a.selftest:
        return selftest()
    for f in a.recipes:
        load_recipes(f)
    if a.list:
        for name, fn in RECIPES.items():
            doc = (fn.__doc__ or "").strip().splitlines()
            print(f"{name:14s}{doc[0] if doc else ''}")
        return
    if not a.out or not a.names:
        ap.error("请给出输出目录与配方名（或 all）")
    names = list(RECIPES) if a.names == ["all"] else a.names
    unknown = [n for n in names if n not in RECIPES]
    if unknown:
        sys.exit(f"未知：{', '.join(unknown)}（sfx.py --list）")
    os.makedirs(a.out, exist_ok=True)
    for name in names:
        write_mp3(os.path.join(a.out, name + ".mp3"), render(name))
        print("已写出", name)


if __name__ == "__main__":
    main(sys.argv[1:])
