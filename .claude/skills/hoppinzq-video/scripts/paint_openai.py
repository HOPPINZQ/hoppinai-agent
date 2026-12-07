#!/usr/bin/env python3
"""直接调用 OpenAI 的图像 API（不经 OpenRouter）生成一张图。CLI、账本与思路同 paint.py。

    python3 paint_openai.py OUT.png "prompt" [ref.png ...] [--ar 16:9] [--q low|medium] [--bg transparent]
                     [--model gpt-image-2.5-flare] [--env /path/to/.env] --ledger books/<book>/art/costs.tsv [--force]
    python3 paint_openai.py --total books/<book>/art/costs.tsv      # 汇总花费账本，按模型与总计

宽高比映射到 OpenAI 的尺寸：16:9 -> 1536x1024，9:16 -> 1024x1536，其他 -> 1024x1024（发生时会说明）。
已有的 OUT（可能是一张已付费、已确认的图片）会保留：换个新名字，或用 --force 覆盖。
有参考图时走 /v1/images/edits（multipart），没有参考图时走 /v1/images/generations（JSON）。
质量只允许 low 或 medium：high 要贵好几倍，而且从来不需要，脚本会拒绝。
密钥依次读 $OPENAI_API_KEY、--env FILE、~/.config/hoppinzq-video/.env（旧路径 ~/.config/papermorph/.env 仍兼容）。

OpenAI 的响应报告用量 token，但不给美元费用，所以账本记录的是估算值（1536x1024 下 low 每张约 0.02 USD，
medium 每张约 0.05 USD）——准确数字请核对账单。付费前先把这批的价报给使用者：先试一张、再按上面的单价
估算整批。每次调用会打印用量，并在解码图片之前向账本追加一行（日期、章节、文件、模型、质量、费用；见
ledger.py）：调用即使没有返回图片也照样收费。
"""
import argparse, base64, json, os, pathlib, sys, urllib.request, urllib.error

API = "https://api.openai.com/v1"
SIZES = {"16:9": "1536x1024", "9:16": "1024x1536", "1:1": "1024x1024"}
EST = {"low": 0.02, "medium": 0.05}


from ledger import append, print_total

def total(path):
    print_total(path, '估算')


def env_value(v):
    """An .env value: surrounding whitespace, then matching outer quotes, removed."""
    v = v.strip()
    if len(v) >= 2 and v[0] == v[-1] and v[0] in ('"', "'"):
        v = v[1:-1]
    return v


def key(env):
    if os.environ.get("OPENAI_API_KEY"):
        return os.environ["OPENAI_API_KEY"]
    for f in ([pathlib.Path(env)] if env else []) + [pathlib.Path("~/.config/hoppinzq-video/.env").expanduser(), pathlib.Path("~/.config/papermorph/.env").expanduser()]:
        if f.exists():
            for line in f.read_text(encoding='utf-8').splitlines():
                if line.startswith("OPENAI_API_KEY="):
                    k = env_value(line.split("=", 1)[1])
                    if k:  # skip empty lines, keep looking
                        return k
    raise SystemExit("没有密钥：请设置 OPENAI_API_KEY，或用 --env FILE 指定含 OPENAI_API_KEY=... 的文件")


def post(url, key, data, headers):
    req = urllib.request.Request(url, data, {"Authorization": f"Bearer {key}", **headers})
    try:
        return json.load(urllib.request.urlopen(req, timeout=600))
    except urllib.error.HTTPError as e:
        body = e.read().decode(errors="replace").replace(key, "***")[:500]  # redact the whole body, then trim
        raise SystemExit(f"{e.code} {body}")


def multipart(fields, files):
    b = "----hoppinzq-video" + os.urandom(8).hex()
    def part(h, v): return f"--{b}\r\n{h}\r\n\r\n".encode() + (v if isinstance(v, bytes) else v.encode()) + b"\r\n"
    body = b"".join(part(f'Content-Disposition: form-data; name="{k}"', v) for k, v in fields.items())
    for name, fname, data in files:
        body += part(f'Content-Disposition: form-data; name="{name}"; filename="{fname}"\r\nContent-Type: image/png', data)
    return body + f"--{b}--\r\n".encode(), f"multipart/form-data; boundary={b}"


def main():
    if len(sys.argv) == 3 and sys.argv[1] == "--total":
        return total(sys.argv[2])
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("out", help="输出图片路径"); ap.add_argument("prompt", help="提示词"); ap.add_argument("refs", nargs="*", help="参考图片")
    ap.add_argument("--ar", default="16:9", help="宽高比（默认 16:9）"); ap.add_argument("--q", default="medium", choices=["low", "medium", "high"], help="质量（默认 medium；high 会被拒绝）")
    ap.add_argument("--bg", default="auto", choices=["auto", "transparent", "opaque"], help="背景（默认 auto）")
    ap.add_argument("--model", default="gpt-image-2.5-flare", help="图像模型")
    ap.add_argument("--env", default="", help="含 OPENAI_API_KEY=... 的 .env 文件路径")
    ap.add_argument("--ledger", required=True, help="制表符分隔的花费账本，例如 books/<book>/art/costs.tsv（必填）")
    ap.add_argument("--force", action="store_true", help="覆盖已存在的 OUT")
    a = ap.parse_args()
    if a.q == "high":
        raise SystemExit("quality high 已拒绝：请用 low 或 medium（high 贵好几倍且从来不需要）")
    if pathlib.Path(a.out).exists() and not a.force:
        raise SystemExit(f"{a.out} 已存在：换个新名字，或用 --force 覆盖")
    k = key(a.env)
    size = SIZES.get(a.ar, "1024x1024")
    if a.ar not in SIZES:
        print(f"--ar {a.ar}：OpenAI 没有这个尺寸；改画 {size}", file=sys.stderr)
    out = pathlib.Path(a.out); out.parent.mkdir(parents=True, exist_ok=True)

    if a.refs:
        fields = {"model": a.model, "prompt": a.prompt, "quality": a.q, "size": size}
        if a.bg != "auto":
            fields["background"] = a.bg
        body, ctype = multipart(fields, [("image[]", pathlib.Path(r).name, pathlib.Path(r).read_bytes()) for r in a.refs])
        r = post(f"{API}/images/edits", k, body, {"Content-Type": ctype})
    else:
        body = {"model": a.model, "prompt": a.prompt, "quality": a.q, "size": size, "output_format": "png"}
        if a.bg != "auto":
            body["background"] = a.bg
        r = post(f"{API}/images/generations", k, json.dumps(body).encode(), {"Content-Type": "application/json"})

    usage = r.get("usage") or {}
    cost = (usage.get("cost") if isinstance(usage, dict) else None) or EST[a.q]
    print(a.out, f"费用 {cost} USD（估算）", json.dumps(usage))
    append(a.ledger, a.out, a.model, a.q, f"{cost:.4f}")   # logged first: the call is paid for even if no picture came back
    try:
        png = base64.b64decode(r["data"][0]["b64_json"])
    except (KeyError, IndexError, TypeError, ValueError):
        raise SystemExit(f"响应里没有图片：{json.dumps(r).replace(k, '***')[:500]}")
    out.write_bytes(png)


if __name__ == "__main__":
    main()
