#!/usr/bin/env python3
"""Beat narration from Edge TTS without ffmpeg: MP3 clips + timings.js.

    uv run --no-project --with edge-tts python tools/agent-02-tooluse/make_tts.py \
        content/agent-02-tooluse/ch01/narration.zh.json site/agent-02-tooluse/ch01/audio/zh

The book's own script (not the kit's tts.py, which needs ffmpeg/ffprobe): it writes each beat's MP3 straight from
Edge's audio stream, derives the clip's duration from its MP3 frames, and writes window.TIMINGS with the [[mark]]
times and one caption cue per sentence, the same shape tts.py writes.
"""
import asyncio
import json
import re
import sys
from pathlib import Path

MARK = re.compile(r"\[\[(\w+)\]\]")
SENT = re.compile(r"[^。！？!?；;\n]+[。！？!?；;]?")

# MP3 frame tables (ISO 11172-3 / 13818-3)
BITRATES = {
    # (version_is_mpeg1, layer_is_3): table indexed by bitrate index 1..14
    (True, True): [0, 32, 40, 48, 56, 64, 80, 96, 112, 128, 160, 192, 224, 256, 320],
    (False, True): [0, 8, 16, 24, 32, 40, 48, 56, 64, 80, 96, 112, 128, 144, 160],
}
SAMPLE_RATES = {
    3: [44100, 48000, 32000],   # MPEG1
    2: [22050, 24000, 16000],   # MPEG2
    0: [11025, 12000, 8000],    # MPEG2.5
}


def mp3_duration(data: bytes) -> float:
    """Seconds in an MPEG Layer III stream, by summing its frames; 0.0 if no frame parses."""
    i = 0
    if data[:3] == b"ID3":
        # ID3v2 header: 10 bytes, then a syncsafe 28-bit size (footer flag adds 10)
        size = ((data[6] & 0x7F) << 21) | ((data[7] & 0x7F) << 14) | ((data[8] & 0x7F) << 7) | (data[9] & 0x7F)
        i = 10 + size + (10 if data[5] & 0x10 else 0)
    total, frames = 0.0, 0
    n = len(data)
    while i + 4 <= n:
        if data[i] != 0xFF or (data[i + 1] & 0xE0) != 0xE0:
            i += 1
            continue
        h1, h2, h3 = data[i + 1], data[i + 2], data[i + 3]
        ver = (h1 >> 3) & 3          # 3 MPEG1, 2 MPEG2, 0 MPEG2.5
        layer = (h1 >> 1) & 3        # 1 Layer III
        if ver == 1 or layer != 1:
            i += 1
            continue
        br_i = (h2 >> 4) & 0xF
        sr_i = (h2 >> 2) & 3
        pad = (h2 >> 1) & 1
        if br_i == 0 or br_i == 15 or sr_i == 3:
            i += 1
            continue
        mpeg1 = ver == 3
        bitrate = BITRATES[(mpeg1, True)][br_i] * 1000
        rate = SAMPLE_RATES[ver][sr_i]
        flen = (144 if mpeg1 else 72) * bitrate // rate + pad
        if flen <= 4:
            i += 1
            continue
        total += (1152 if mpeg1 else 576) / rate
        frames += 1
        i += flen
    return total if frames else 0.0


def clean_and_marks(text: str):
    """(spoken text without [[marks]], [(mark, character_index_in_clean), ...])."""
    out, marks, cursor = [], [], 0
    for m in MARK.finditer(text):
        out.append(text[cursor:m.start()])
        marks.append((m.group(1), sum(len(x) for x in out)))
        cursor = m.end()
    out.append(text[cursor:])
    return "".join(out), marks


def word_spans(clean: str, boundaries):
    """[(start_char, end_char, offset_seconds)] by locating each WordBoundary's text in the clean script."""
    spans, cursor = [], 0
    for b in boundaries:
        t = b.get("text") or ""
        idx = clean.find(t, cursor) if t else -1
        if idx < 0 and t.strip():
            idx = clean.find(t.strip(), cursor)
        if idx < 0:
            idx = cursor
        end = idx + len(t)
        spans.append((idx, end, b["offset"] / 1e7))
        cursor = max(cursor, end)
    return spans


def time_at(spans, char_at: float, default: float) -> float:
    for s, e, t in spans:
        if e > char_at:
            return t
    return spans[-1][2] if spans else default


def strip_id3(data: bytes) -> bytes:
    if data[:3] == b"ID3":
        size = ((data[6] & 0x7F) << 21) | ((data[7] & 0x7F) << 14) | ((data[8] & 0x7F) << 7) | (data[9] & 0x7F)
        return data[10 + size + (10 if data[5] & 0x10 else 0):]
    return data


async def synth_piece(text: str, voice: str, rate: str):
    """(MP3 bytes, boundaries) for one sentence, retried: a long beat is many short requests, not one fragile one."""
    import edge_tts
    last_err = None
    for attempt in range(1, 4):
        audio, boundaries = bytearray(), []
        try:
            comm = edge_tts.Communicate(text, voice, rate=rate, boundary="WordBoundary",
                                        receive_timeout=25, max_retries=0)
            async for chunk in comm.stream():
                if chunk["type"] == "audio":
                    audio += chunk["data"]
                elif chunk["type"] == "WordBoundary":
                    boundaries.append({"offset": chunk["offset"], "duration": chunk["duration"], "text": chunk.get("text", "")})
            if audio:
                return strip_id3(bytes(audio)), boundaries
            last_err = RuntimeError("Edge returned no audio")
        except Exception as e:
            last_err = e
            print(f"    attempt {attempt} failed: {type(e).__name__}: {e}", flush=True)
        if attempt < 3:
            await asyncio.sleep(1.5 * attempt)
    raise last_err


async def synth_beat(text: str, voice: str, rate: str, mp3_path: Path):
    clean, marks = clean_and_marks(text)
    audio, boundaries, cues, cum = bytearray(), [], [], 0.0
    for sm in SENT.finditer(clean):
        sentence = sm.group(0)
        if not sentence.strip():
            continue
        print(f"    sentence @{cum:6.2f}s: {sentence[:18]}…", flush=True)
        data, bounds = await synth_piece(sentence.strip(), voice, rate)
        dur = mp3_duration(data)
        if dur <= 0:
            last = bounds[-1] if bounds else {"offset": 0, "duration": 0}
            dur = (last["offset"] + last["duration"]) / 1e7 + .2
        for b in bounds:
            b["offset"] += int(round(cum * 1e7))
        first = bounds[0]["offset"] / 1e7 if bounds else cum
        cues.append([round(first, 3), sentence.strip()])
        boundaries.extend(bounds)
        audio += data
        cum += dur
    mp3_path.write_bytes(bytes(audio))
    dur = cum
    spans = word_spans(clean, boundaries)

    mark_times = {}
    for name, at in marks:
        mark_times[name] = round(time_at(spans, at, 0.0), 3)
    return dur, mark_times, cues


async def main():
    if len(sys.argv) != 3:
        sys.exit(__doc__)
    nar_path, out_dir = Path(sys.argv[1]), Path(sys.argv[2])
    nar = json.loads(nar_path.read_text(encoding="utf-8-sig"))
    voice, rate = nar.get("voice", "zh-CN-YunxiNeural"), nar.get("rate", "+0%")
    out_dir.mkdir(parents=True, exist_ok=True)
    timings = {}
    for beat, text in nar["beats"].items():
        dur, marks, cues = await synth_beat(text, voice, rate, out_dir / f"{beat}.mp3")
        timings[beat] = {"dur": round(dur, 3), "marks": marks, "cues": cues}
        print(f"{beat:10s} {dur:6.2f}s  marks={marks}  cues={len(cues)}", flush=True)
    (out_dir / "timings.js").write_text(
        "window.TIMINGS = " + json.dumps(timings, ensure_ascii=False, indent=1) + ";\n", encoding="utf-8")
    print("wrote", out_dir / "timings.js", flush=True)


if __name__ == "__main__":
    asyncio.run(main())