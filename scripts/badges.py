#!/usr/bin/env python3
"""有効な資格のバッジを蜂の巣状に並べ、スライドに貼れる透過PNGを作る（Pillow が必要）。

バッジは色も形も変えず、大きさをそろえて並べるだけにしている。
"""
import io
import json
import math
from functools import lru_cache

from PIL import Image

from update import CERTS, ROOT, dt, get, JST, split_certs

CELL = 400  # バッジ1個の幅（px）
GAP = 10  # バッジの間隔（px）
SHAPE = 2.0  # 仕上がりの横÷縦の目安
FILES = {
    "AWS認定": "badges-aws.png",
    "AWSマイクロクレデンシャル": "badges-aws-micro.png",
    "Claude認定": "badges-claude.png",
}
HEX = math.sqrt(3) / 2  # 正六角形の 幅÷高さ


def rows_for(count):
    """隣り合う段の個数が1つ違いになる並べ方のうち、横長で下が広いものを選ぶ。"""

    @lru_cache(None)
    def plans(rest, last):
        if rest == 0:
            return ((),)
        nexts = range(1, rest + 1) if last is None else (last - 1, last + 1)
        return tuple((n, *p) for n in nexts if 0 < n <= rest for p in plans(rest - n, n))

    def score(plan):
        width = max(plan) * HEX
        height = 1 + 0.75 * (len(plan) - 1)
        shrink = sum(b < a for a, b in zip(plan, plan[1:]))
        return abs(math.log(width / height / SHAPE)) + 0.2 * shrink, plan

    return min(plans(count, None), key=score)


def load(cert):
    image = Image.open(io.BytesIO(get(cert["image"]))).convert("RGBA")
    return image.crop(image.getchannel("A").point(lambda a: 255 if a > 8 else 0).getbbox())


def honeycomb(images):
    cell_h = CELL / HEX
    step_x, step_y = CELL + GAP, cell_h * 0.75 + GAP * HEX
    plan = rows_for(len(images))
    width = round(max(plan) * step_x - GAP)
    height = round(cell_h + step_y * (len(plan) - 1))
    sheet = Image.new("RGBA", (width, height))
    rest = iter(images)
    for r, n in enumerate(plan):
        left = (width - (n * step_x - GAP)) / 2
        for i in range(n):
            image = next(rest)
            # 六角形は枠いっぱい、丸や多角形のバッジは重ならないよう幅に合わせる
            scale = min(CELL / image.width, cell_h / image.height)
            if abs(image.width / image.height - HEX) > 0.03:
                scale = CELL / max(image.size)
            size = (round(image.width * scale), round(image.height * scale))
            x = left + i * step_x + (CELL - size[0]) / 2
            y = r * step_y + (cell_h - size[1]) / 2
            sheet.alpha_composite(image.resize(size, Image.LANCZOS), (max(0, round(x)), max(0, round(y))))
    return sheet.crop(sheet.getbbox())


def grid(images, per_row=5):
    """形がばらばらのバッジは、かみ合わせずに横に並べる。"""
    gap = GAP * 3
    count = math.ceil(len(images) / per_row)
    width = min(len(images), per_row) * (CELL + gap) - gap
    sheet = Image.new("RGBA", (width, count * (CELL + gap) - gap))
    for r in range(count):
        row = images[r * per_row : (r + 1) * per_row]
        left = (width - (len(row) * (CELL + gap) - gap)) // 2
        for i, image in enumerate(row):
            scale = CELL / max(image.size)
            size = (round(image.width * scale), round(image.height * scale))
            x = left + i * (CELL + gap) + (CELL - size[0]) // 2
            y = r * (CELL + gap) + (CELL - size[1]) // 2
            sheet.alpha_composite(image.resize(size, Image.LANCZOS), (x, y))
    return sheet.crop(sheet.getbbox())


def main():
    certs = json.loads(CERTS.read_text(encoding="utf-8"))
    groups, _ = split_certs(certs, dt.datetime.now(JST).date().isoformat())
    for group, name in FILES.items():
        path = ROOT / "assets" / name
        targets = [c for c in groups.get(group, []) if c.get("image")]
        if not targets:
            path.unlink(missing_ok=True)
            continue
        layout = grid if group == "Claude認定" else honeycomb
        sheet = layout([load(c) for c in targets])
        sheet.save(path, optimize=True)
        print(f"{name}: {len(targets)}個 {sheet.width}x{sheet.height}")


if __name__ == "__main__":
    main()
