#!/usr/bin/env python3
"""从一张静帧生成一段动片（经 OpenRouter 做图生视频：POST /api/v1/videos，轮询，下载）。

    python3 video.py OUT.mp4 FIRST_FRAME.png "prompt" --model kwaivgi/kling-v3.0-std --ledger books/<book>/art/costs.tsv
    ... [--duration 5] [--resolution 720p] [--aspect 1:1]
    ... --resume JOBID      # 同一条命令再跑一次：轮询那个任务，不再为开新任务付一次钱

静帧就是首帧；生成的动片没有声音。之后 frames.py 把它切成墨线精灵表，好让它像片子其余部分一样跑在节拍时钟上
（暂停、跳转与导出都能对上，而 <video> 做不到）。Kling 3.0 std、5 秒，约 $0.42，保住了版画风格；Veo 3.1 lite
拒绝 1:1。一个任务要几分钟；脚本每 20 秒轮询一次，最长 15 分钟。不是以 completed 结束的任务会让脚本停下；
超时或连接中断时会把任务 id 打出来，供 --resume 使用。密钥从 ~/.config/openrouter/key 或 $OPENROUTER_API_KEY 读取。

会打印 OpenRouter 报告的费用（回复里没有费用时，打印一个标着"估算"的估价），并向账本追加一行（日期、章节、
文件、模型、"video<N>s"、费用），与 paint.py 写的是同一本账，所以 `python3 paint.py --total LEDGER` 会把两边的
都合计进去。付费前先把这批的价报给使用者。
"""
import argparse, base64, json, mimetypes, pathlib, sys, time, urllib.error, urllib.request
from paint import key
from ledger import append

ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
ap.add_argument("out"); ap.add_argument("frame"); ap.add_argument("prompt")
ap.add_argument("--model", required=True); ap.add_argument("--duration", type=int, default=5); ap.add_argument("--resolution", default="720p")
ap.add_argument("--aspect", default="1:1")
ap.add_argument("--resume", metavar="JOBID", help="轮询这个任务（在超时或连接中断之后），而不是开一个新任务")
ap.add_argument("--ledger", required=True, help="制表符分隔的成本日志，例如 books/<book>/art/costs.tsv")
a = ap.parse_args()
k = key()
H = {"Authorization": f"Bearer {k}", "Content-Type": "application/json"}
jid = a.resume
again = lambda: f"；任务可能仍会完成：用 --resume {jid} 重跑" if jid else ""
def call(url, body=None):
    try:
        return urllib.request.urlopen(urllib.request.Request(url, json.dumps(body).encode() if body else None, H), timeout=300)
    except urllib.error.HTTPError as e:
        raise SystemExit(f"{e.code} {e.read().decode(errors='replace').replace(k, '***')[:500]}{again()}")
if not jid:
    img = f"data:{mimetypes.guess_type(a.frame)[0] or 'image/png'};base64," + base64.b64encode(pathlib.Path(a.frame).read_bytes()).decode()
    body = {"model": a.model, "prompt": a.prompt, "duration": a.duration, "resolution": a.resolution, "aspect_ratio": a.aspect,
            "generate_audio": False, "frame_images": [{"type": "image_url", "image_url": {"url": img}, "frame_type": "first_frame"}]}
    r = json.load(call("https://openrouter.ai/api/v1/videos", body)); jid = r.get("id")
    if not jid: raise SystemExit(f"回复里没有任务 id：{json.dumps(r).replace(k, '***')[:500]}")
print(a.model, "任务", jid, flush=True)
t0, fails = time.time(), 0
while True:
    time.sleep(20)
    try:
        s = json.load(call(f"https://openrouter.ai/api/v1/videos/{jid}"))
    except (urllib.error.URLError, TimeoutError, ConnectionError, ValueError) as e:   # the connection, not the job
        fails += 1
        if fails == 5: raise SystemExit(f"轮询失败 5 次（{e}）{again()}")
        print("轮询失败，重试：", e, file=sys.stderr); continue
    fails = 0
    if s.get("status") in ("completed", "failed", "cancelled", "expired"): break
    if time.time() - t0 > 900: raise SystemExit(f"15 分钟后仍是 {s.get('status')}{again()}")
if s["status"] != "completed": raise SystemExit(f"{s['status']}: {s.get('error')}")
out = pathlib.Path(a.out); out.parent.mkdir(parents=True, exist_ok=True)
out.write_bytes(call(f"https://openrouter.ai/api/v1/videos/{jid}/content?index=0").read())
cost, est = (s.get("usage") or {}).get("cost") or 0, ""
if not cost:   # no price in the answer: Kling 3.0 std's $0.42 for 5 s, so the ledger is not short by the whole clip
    cost, est = round(.084 * a.duration, 4), "（估算：回复里没有费用；按 Kling 3.0 std 的价）"
append(a.ledger, a.out, a.model, f"video{a.duration}s", cost)
print(a.out, f"费用 {cost} USD{est}")