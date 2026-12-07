"""所有付费脚本共用的一本成本账：制表符分隔的行（日期、章、文件、模型、内容、美元成本）。

    from ledger import append, print_total
    append("books/<book>/art/costs.tsv", "books/<book>/art/ch04/vials.png", "openai/gpt-image-2.5-flare", "low", 0.004)

章号取自文件路径里第一个 chNN（例如 art/ch04/ 或 ch01-desk.png；没有就是 "-"），
这样并行制作的各集在同一本账里也分得清。更早的行没有章这一列（日期、文件、模型、内容、
成本）；print_total 两种都会合计。
"""
import datetime, pathlib, re


def append(path, file, model, what, cost):
    ch = re.search(r"(?<![A-Za-z])ch\d+", str(file))
    led = pathlib.Path(path); led.parent.mkdir(parents=True, exist_ok=True)
    with led.open("a", encoding="utf-8") as f:
        f.write(f"{datetime.date.today()}\t{ch[0] if ch else '-'}\t{file}\t{model}\t{what}\t{cost}\n")


def rows(path):
    """Parsed non-empty ledger rows; the model is r[-3] and the cost r[-1] in both layouts."""
    text = pathlib.Path(path).read_text(encoding="utf-8")
    return [l.rstrip("\n").split("\t") for l in text.splitlines() if l.strip()]


def print_total(path, note=""):
    """Per-model and overall USD sums; note appends e.g. ', estimated'."""
    rs = rows(path)
    by = {}
    for r in rs:
        by[r[-3]] = by.get(r[-3], 0) + float(r[-1])
    tail = f"  ({len(rs)} 行{', ' + note if note else ''})"
    for m, c in sorted(by.items()):
        print(f"{m:40s} {c:8.4f} USD")
    print(f"{'合计':40s} {sum(by.values()):8.4f} USD{tail}")
