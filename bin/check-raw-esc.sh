#!/usr/bin/env bash
# 裸 ESC 字节门禁：任何 .java 源里出现 0x1B 字节即失败。
#
# 背景：Java 源里的 ANSI 颜色码必须是字面文本 \u001b（反斜杠-u-0-0-1-b 五个字符），
# 由 Java 编译器在字符串常量里解码；如果用会解码 \uXXXX 的工具直接写源文件，
# 会把裸 ESC 控制字符（0x1B）写进源码，编译报"非法转义/未结束的字符文字"或产生乱码输出。
# 本脚本守住这最后一道门（可挂 git pre-commit / CI）。
#
# 用法：bash bin/check-raw-esc.sh
set -uo pipefail

cd "$(dirname "$0")/.."

ESC=$'\x1b'
hits=$(grep -rl "$ESC" --include='*.java' hoppinzq-module-agent-*/src 2>/dev/null || true)

if [ -n "$hits" ]; then
    echo "$hits"
    echo ""
    echo "[FAIL] 以上 .java 源含裸 ESC 字节（0x1B）。颜色码必须写成字面文本 反斜杠u001b；"
    echo "       修复方式：用 python 字节级替换裸 ESC 为字面转义序列，或重写该行（勿用会解码 \\uXXXX 的工具）。"
    exit 1
fi
echo "[OK] 无裸 ESC 字节"
