#!/usr/bin/env python3
"""本地预览，不经过浏览器缓存，所以改过的引擎或章节不会被旧副本遮住。

    python3 serve.py 8765 site        # 然后打开 http://localhost:8765/<book>/

python3 -m http.server 不发送 Cache-Control，连接排队只有 5（一个页面同时打开很多文件时会丢连接），
而且忽略 Range 请求（于是 Chrome 每次跳转都会让音频从 0 重来，跳转看起来就不同步了）。这个服务器发送
no-store，排队上限 128，支持字节范围请求，并且只监听本机。
"""
import errno, functools, http.server, os, re, subprocess, sys

class NoStore(http.server.SimpleHTTPRequestHandler):
    def end_headers(self):
        self.send_header("Cache-Control", "no-store")
        self.send_header("Accept-Ranges", "bytes")
        super().end_headers()

    def send_head(self):   # a byte range of a file: 206 with just those bytes
        m = re.fullmatch(r"bytes=(\d*)-(\d*)", self.headers.get("Range", ""))
        path = self.translate_path(self.path)
        if not m or m.groups() == ("", "") or not os.path.isfile(path):
            return super().send_head()
        size = os.path.getsize(path)
        a, b = m.groups()
        start, end = (max(size - int(b), 0), size - 1) if not a else (int(a), min(int(b) if b else size - 1, size - 1))
        if start >= size or start > end:
            self.send_response(416); self.send_header("Content-Range", f"bytes */{size}"); self.end_headers(); return None
        f = open(path, "rb"); f.seek(start)
        self.send_response(206)
        self.send_header("Content-Type", self.guess_type(path))
        self.send_header("Content-Range", f"bytes {start}-{end}/{size}")
        self.send_header("Content-Length", str(end - start + 1))
        self.end_headers()
        self._left = end - start + 1
        return f

    def copyfile(self, source, outputfile):
        left, self._left = getattr(self, "_left", None), None
        if left is None:
            return super().copyfile(source, outputfile)
        while left > 0 and (chunk := source.read(min(65536, left))):
            outputfile.write(chunk); left -= len(chunk)

class Server(http.server.ThreadingHTTPServer):
    request_queue_size = 128
    daemon_threads = True

if __name__ == "__main__":
    if len(sys.argv) != 3:
        print(__doc__)
        sys.exit(0 if sys.argv[1:] in (["-h"], ["--help"]) else 2)
    port, root = int(sys.argv[1]), sys.argv[2]
    try:
        server = Server(("127.0.0.1", port), functools.partial(NoStore, directory=root))
    except OSError as e:
        if e.errno != errno.EADDRINUSE: raise
        try:   # who holds it, where lsof is at hand (macOS, most Linux)
            who = subprocess.run(["lsof", "-nP", f"-iTCP:{port}", "-sTCP:LISTEN"], capture_output=True, text=True).stdout.strip()
        except OSError:
            who = ""
        sys.exit(f"端口 {port} 已被占用，所以那里的页面来自另一个服务器（也许是另一棵树里的 site/）；"
                 f"请换个空闲端口，或把那个停掉。\n{who}")
    print(f"正在把 {root} 提供在 http://localhost:{port}/（no-store，支持字节范围）", flush=True)
    server.serve_forever()
