#!/usr/bin/env bash
# 运行某一章（等价于参照工程的 `python sNN_xxx/code.py`）。
#
#   bin/run.sh s01_agent_loop
#   bin/run.sh s08_context_compact
#
# 首次运行会把依赖 jar 拷到 lib/，之后用 JDK 11+ 单文件源码模式直接启动该章
# ——不需要先 mvn compile。想一次编译全部 17 章做回归，用 `mvn -q compile`。
set -e
cd "$(dirname "$0")/.."

CH="${1:?用法: bin/run.sh sNN_章节目录 [传给该章的参数...]}"
SRC="$CH/$CH.java"
[ -f "$SRC" ] || { echo "找不到 $SRC（目录名应与 .java 文件名一致）" >&2; exit 1; }
shift || true

if [ ! -d lib ] || [ -z "$(ls lib 2>/dev/null)" ]; then
    echo "[run] 正在准备依赖到 lib/ …"
    mvn -q dependency:copy-dependencies -DoutputDirectory=lib
fi

exec java -Dfile.encoding=UTF-8 -cp "lib/*" "$SRC" "$@"
