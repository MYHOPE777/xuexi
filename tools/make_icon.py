#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""纯 Python 画一个 App 图标，不依赖任何图像库。"""
import os
import struct
import sys
import zlib

for _s in (sys.stdout, sys.stderr):
    try:
        _s.reconfigure(encoding="utf-8", errors="replace")
    except Exception:
        pass

SIZE = 180
OUT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "assets", "icon-180.png")


def lerp(a, b, t):
    return tuple(int(round(a[i] + (b[i] - a[i]) * t)) for i in range(3))


def make_pixels(n):
    bg_in = (26, 46, 71)      # 深蓝
    bg_out = (14, 17, 22)     # 近黑
    accent = (76, 154, 255)
    white = (240, 246, 255)

    half = (n - 1) / 2.0
    radius = n * 0.30         # 圆形底盘半径
    px = bytearray()

    # 播放三角的三个顶点（略微右移一点，视觉上才居中）
    tx = n * 0.06
    tri = [
        (n * 0.40 + tx, n * 0.30),
        (n * 0.40 + tx, n * 0.70),
        (n * 0.70 + tx, n * 0.50),
    ]

    def in_tri(x, y, a, b, c):
        def sign(p1, p2, p3):
            return (p1[0] - p3[0]) * (p2[1] - p3[1]) - (p2[0] - p3[0]) * (p1[1] - p3[1])
        d1 = sign((x, y), a, b)
        d2 = sign((x, y), b, c)
        d3 = sign((x, y), c, a)
        neg = (d1 < 0) or (d2 < 0) or (d3 < 0)
        pos = (d1 > 0) or (d2 > 0) or (d3 > 0)
        return not (neg and pos)

    for y in range(n):
        px.append(0)                       # PNG filter type 0
        for x in range(n):
            d = ((x - half) ** 2 + (y - half) ** 2) ** 0.5

            # 圆盘底色
            if d <= radius:
                t = max(0.0, min(1.0, d / radius))
                r, g, b = lerp(bg_in, (10, 12, 16), t * 0.85)
            else:
                t = max(0.0, min(1.0, (d - radius) / (n * 0.35)))
                r, g, b = lerp(bg_out, (8, 10, 13), t)

            # 圆盘外圈描边
            if radius - 2.5 < d <= radius:
                r, g, b = lerp((r, g, b), accent, 0.55)

            # 播放三角
            if in_tri(x, y, *tri):
                r, g, b = white

            px += bytes((r & 255, g & 255, b & 255))
    return bytes(px)


def main():
    os.makedirs(os.path.dirname(OUT), exist_ok=True)
    raw = make_pixels(SIZE)

    def chunk(tag, data):
        return (struct.pack(">I", len(data)) + tag + data
                + struct.pack(">I", zlib.crc32(tag + data) & 0xFFFFFFFF))

    ihdr = struct.pack(">IIBBBBB", SIZE, SIZE, 8, 2, 0, 0, 0)   # 8bit RGB
    png = (b"\x89PNG\r\n\x1a\n"
           + chunk(b"IHDR", ihdr)
           + chunk(b"IDAT", zlib.compress(raw, 9))
           + chunk(b"IEND", b""))

    with open(OUT, "wb") as f:
        f.write(png)
    print(f"  已生成 {OUT}  ({len(png)} 字节)")


if __name__ == "__main__":
    main()
