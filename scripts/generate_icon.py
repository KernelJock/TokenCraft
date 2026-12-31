#!/usr/bin/env python3
"""Generates a crisp macOS AppIcon.icns for TokenCraft using CoreGraphics/AppKit or PIL."""
import math
import os
import shutil
import subprocess
import sys

def draw_icon_png(size: int, out_path: str):
    # Use macOS AppKit / CoreGraphics via swift one-liner or sips-free pure RGBA PNG
    import struct
    import zlib

    w = h = size
    cx = cy = (size - 1) / 2.0
    radius = size * 0.42
    corner = size * 0.22

    rows = bytearray()
    for y in range(h):
        rows.append(0)  # filter type 0
        for x in range(w):
            # Rounded-rect SDF for macOS icon squircle approximation
            dx = max(abs(x - cx) - (cx - corner), 0.0)
            dy = max(abs(y - cy) - (cy - corner), 0.0)
            dist_rect = math.hypot(dx, dy) - corner
            if dist_rect > 1.0:
                rows.extend((0, 0, 0, 0))
                continue

            alpha = int(max(0.0, min(1.0, 1.0 - dist_rect)) * 255)
            # Subtle dark navy-slate gradient background
            t = y / max(1, h - 1)
            r = int(15 + 12 * (1 - t))
            g = int(23 + 18 * (1 - t))
            b = int(42 + 28 * (1 - t))

            # Circular gauge ring
            d_center = math.hypot(x - cx, y - cy)
            ring_r = size * 0.29
            ring_w = size * 0.055
            d_ring = abs(d_center - ring_r)
            if d_ring < ring_w:
                ang = math.atan2(y - cy, x - cx)  # -pi..pi
                # 270 deg arc from -135 deg
                norm_ang = (ang + math.pi * 0.75) % (2 * math.pi)
                if norm_ang < math.pi * 1.55:
                    # Emerald -> Blue gradient along arc
                    frac = norm_ang / (math.pi * 1.55)
                    r = int(16 + (59 - 16) * frac)
                    g = int(185 + (130 - 185) * frac)
                    b = int(129 + (246 - 129) * frac)
                else:
                    r, g, b = 51, 65, 85

            # Center glowing dot / core
            if d_center < size * 0.09:
                r, g, b = 96, 165, 250

            rows.extend((r, g, b, alpha))

    def chunk(tag: bytes, data: bytes) -> bytes:
        return struct.pack(">I", len(data)) + tag + data + struct.pack(">I", zlib.crc32(tag + data) & 0xFFFFFFFF)

    ihdr = struct.pack(">IIBBBBB", w, h, 8, 6, 0, 0, 0)
    idat = zlib.compress(bytes(rows), 6)
    png = b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", ihdr) + chunk(b"IDAT", idat) + chunk(b"IEND", b"")
    with open(out_path, "wb") as f:
        f.write(png)


def main():
    root = os.path.dirname(os.path.dirname(os.path.realpath(__file__)))
    iconset = os.path.join(root, "macos_hud", "AppIcon.iconset")
    icns_out = os.path.join(root, "macos_hud", "AppIcon.icns")
    if os.path.exists(iconset):
        shutil.rmtree(iconset)
    os.makedirs(iconset, exist_ok=True)

    sizes = [
        ("icon_16x16.png", 16),
        ("icon_16x16@2x.png", 32),
        ("icon_32x32.png", 32),
        ("icon_32x32@2x.png", 64),
        ("icon_128x128.png", 128),
        ("icon_128x128@2x.png", 256),
        ("icon_256x256.png", 256),
        ("icon_256x256@2x.png", 512),
    ]
    for name, px in sizes:
        draw_icon_png(px, os.path.join(iconset, name))

    subprocess.run(["iconutil", "-c", "icns", iconset, "-o", icns_out], check=True)
    shutil.rmtree(iconset)
    print(f"✅ Generated {icns_out}")


if __name__ == "__main__":
    main()
