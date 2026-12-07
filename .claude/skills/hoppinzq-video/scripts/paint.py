#!/usr/bin/env python3
"""用图像模型（OpenRouter /images）生成一张图，输入提示词与可选参考图。

    python3 paint.py OUT.png "prompt" [ref.png ...] [--ar 16:9] [--q low|medium] [--bg transparent]
                     [--model openai/gpt-image-2.5-flare] --ledger books/<book>/art/costs.tsv
    python3 paint.py --total books/<book>/art/costs.tsv      # 汇总花费账本，按模型与总计

参考图会影响构图与角色（烘焙好的布景草图是很好的构图参考，见 bake_sets.py）。质量只允许 low 或 medium：
high 要贵好几倍，而且从来不需要，脚本会拒绝。--bg transparent 要求抠图（道具、角色）；否则由模型自行决定。
密钥从 ~/.config/openrouter/key 或 $OPENROUTER_API_KEY 读取。OpenRouter 在账户余额低于 $1.00 时拒绝图片
请求，所以一批任务开始前先充值；因余额被拒时会打印剩余余额。配音（eleven.py）花的是同一笔余额：几个任务
共用时，先把图片做完。

每次调用会打印 OpenRouter 报告的费用（报告里没有时，打印标着"估算"的估价），并向账本追加一行（日期、章节、
文件、模型、质量、费用，制表符分隔，见 ledger.py；账本及其目录会自动创建）。付费前先把这批的价报给使用者：
先用最便宜的质量试一张，再在整批前后各汇总一次账本，花的钱才清楚。已有的 OUT 绝不覆盖（它可能是一张已
确认、已付费的图片），除非给了 --force。
"""
import argparse, base64, json, mimetypes, os, pathlib, sys, urllib.request, urllib.error

from ledger import append, print_total

total = print_total

def key():
    f = pathlib.Path("~/.config/openrouter/key").expanduser()
    k = os.environ.get("OPENROUTER_API_KEY") or (f.read_text(encoding='utf-8').strip() if f.exists() else "")
    if not k:
        raise SystemExit("没有密钥：请写进 ~/.config/openrouter/key，或设置 OPENROUTER_API_KEY")
    return k


def balance(k):
    """The account's credit left in USD, or None when OpenRouter does not say."""
    try:
        d = json.load(urllib.request.urlopen(urllib.request.Request("https://openrouter.ai/api/v1/credits",
                                                                    headers={"Authorization": f"Bearer {k}"}), timeout=30))["data"]
        return d["total_credits"] - d["total_usage"]
    except Exception:
        return None


def main():
    if len(sys.argv) == 3 and sys.argv[1] == "--total":
        return total(sys.argv[2])
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("out", help="输出图片路径"); ap.add_argument("prompt", help="提示词"); ap.add_argument("refs", nargs="*", help="参考图片")
    ap.add_argument("--ar", default="16:9", help="宽高比（默认 16:9）"); ap.add_argument("--q", default="medium", choices=["low", "medium", "high"], help="质量（默认 medium；high 会被拒绝）")
    ap.add_argument("--bg", default="auto", choices=["auto", "transparent", "opaque"], help="背景（默认 auto）")
    ap.add_argument("--model", default="openai/gpt-image-2.5-flare", help="图像模型")
    ap.add_argument("--ledger", required=True, help="制表符分隔的花费账本，例如 books/<book>/art/costs.tsv（必填）")
    ap.add_argument("--force", action="store_true", help="覆盖已存在的 OUT")
    a = ap.parse_args()
    if a.q == "high":
        raise SystemExit("quality high 已拒绝：请用 low 或 medium（high 贵好几倍且从来不需要）")
    if pathlib.Path(a.out).exists() and not a.force:
        raise SystemExit(f"{a.out} 已存在：换个新名字，或用 --force 覆盖")
    body = {"model": a.model, "prompt": a.prompt, "aspect_ratio": a.ar, "output_format": "png"}
    if a.model.startswith("openai/"):
        body.update(quality=a.q, background=a.bg)
    else:
        body["resolution"] = "2K"
    if a.refs:
        body["input_references"] = [{"type": "image_url", "image_url": {"url": f"data:{mimetypes.guess_type(r)[0] or 'image/png'};base64," + base64.b64encode(pathlib.Path(r).read_bytes()).decode()}} for r in a.refs]
    k = key()
    req = urllib.request.Request("https://openrouter.ai/api/v1/images", json.dumps(body).encode(),
                                 {"Authorization": f"Bearer {k}", "Content-Type": "application/json"})
    try:
        r = json.load(urllib.request.urlopen(req, timeout=600))
    except urllib.error.HTTPError as e:
        err = e.read().decode(errors="replace").replace(k, "***")[:500]  # redact the whole body, then trim
        if e.code == 402 or "credit" in err.lower() or "balance" in err.lower():
            left = balance(k)
            err += (f"\nOpenRouter 在余额低于 $1.00 时拒绝图片请求（剩余："
                    f"{'未知' if left is None else f'${left:.2f}'}）。请到 https://openrouter.ai/settings/credits 充值；"
                    "多个任务共用这笔余额时，先做图片再做配音（eleven.py 也花这笔钱）。费用请先报给使用者。")
        raise SystemExit(f"{e.code} {err}")
    usage = r.get("usage") or {}
    cost, est = usage.get("cost") or 0, ""
    if not cost:   # OpenRouter left the price out: a 0 would make the ledger look cheaper than the month was
        cost, est = round({"low": .004, "medium": .03}.get(a.q, .03) + .011 * len(a.refs or []), 4), "（估算：响应里没有费用；价格见 core/style.md）"
    print(a.out, f"费用 {cost} USD{est}", json.dumps(usage))
    append(a.ledger, a.out, a.model, a.q, cost)   # logged first: the call is paid for even if no picture came back
    try:
        png = base64.b64decode(r["data"][0]["b64_json"])
    except (KeyError, IndexError, TypeError):
        raise SystemExit(f"响应里没有图片：{json.dumps(r).replace(k, '***')[:500]}")
    out = pathlib.Path(a.out); out.parent.mkdir(parents=True, exist_ok=True)
    out.write_bytes(png)


if __name__ == "__main__":
    main()
