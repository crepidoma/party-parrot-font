"""party parrot GIF から COLR グリフ用のベクターフレームデータを抽出する。

入力 (すべてプロジェクト内のローカルファイル。ネットワークへはアクセスしない):
  - source/build-config.json の "parrot" 設定 (GIF パス・描画パラメータ)
  - parrot GIF 本体 (既定: source/parrot.gif)

出力:
  - build/intermediate/frames.json
    {
      "meta":    { 抽出条件・スケール情報 },
      "palette": [[r,g,b,a], ...],            # 全フレーム共通の CPAL パレット
      "frames":  [ { "layers": [ { "paletteIndex": i,
                                   "contours": [[[x,y], ...], ...] }, ... ] }, ... ]
    }

方針:
  - 同色ピクセルの「連結領域」を1つの閉ポリゴン (外周 + 穴) に統合する。
    1行ごとの矩形に分けないため、行間の継ぎ目 (hairline seam / 横線) が出ない。
    ドット絵の階段状エッジはそのまま保つ。外部トレーサは使わず純 Python で完結。
  - GIF のアンチエイリアスエッジ由来の少数派色は、フレーム内の主要色
    (MIN_LAYER_PIXELS 以上のピクセルを持つ色) のうち RGB 距離が最小のものへ丸める。
    これでレイヤー数がフレームあたり数個に収まり、COLR/glyf のサイズを抑える。
  - 座標は UPM=1000 のグリフ座標へスケールする。全フレームの不透明ピクセルの
    合併バウンディングボックスを基準に、高さ parrot.height でベースライン上に
    配置し、advance_width の中央へ寄せる。幅が advance_width * width_fill_ratio
    を超える場合は幅側に合わせて縮小する (隣の parrot と水平衝突させない)。
    ピクセル境界ごとに丸めた座標グリッドを全フレームで共有するため、
    隣接領域に丸め誤差による隙間はできない。

使い方:
    python scripts/extract_frames.py
"""

from __future__ import annotations

import json
import sys

from PIL import Image, ImageSequence

from common import INTERMEDIATE_DIR, PROJECT_ROOT

CONFIG_PATH = PROJECT_ROOT / "source" / "build-config.json"

# アンチエイリアス色をこのピクセル数以上の主要色へ丸める閾値
MIN_LAYER_PIXELS = 60


def load_frames_rgba(gif_path, alpha_threshold: int):
    """GIF の全フレームを「不透明ピクセルの (x, y) -> RGB」辞書の列にする。"""
    im = Image.open(gif_path)
    frames = []
    for frame in ImageSequence.Iterator(im):
        rgba = frame.convert("RGBA")
        px = rgba.load()
        w, h = rgba.size
        pixels: dict[tuple[int, int], tuple[int, int, int]] = {}
        for y in range(h):
            for x in range(w):
                r, g, b, a = px[x, y]
                if a >= alpha_threshold:
                    pixels[(x, y)] = (r, g, b)
        frames.append(pixels)
    return frames, im.size


def quantize_frame(pixels):
    """少数派色 (アンチエイリアスエッジ) をフレーム内の最寄り主要色へ丸める。"""
    counts: dict[tuple[int, int, int], int] = {}
    for color in pixels.values():
        counts[color] = counts.get(color, 0) + 1
    dominant = [c for c, n in counts.items() if n >= MIN_LAYER_PIXELS]
    if not dominant:  # 全色が少数派なら最多色だけを主要色にする
        dominant = [max(counts, key=counts.get)]

    def nearest(color):
        r, g, b = color
        return min(
            dominant,
            key=lambda d: (d[0] - r) ** 2 + (d[1] - g) ** 2 + (d[2] - b) ** 2,
        )

    remap = {c: (c if c in dominant else nearest(c)) for c in counts}
    return {pos: remap[c] for pos, c in pixels.items()}


def union_bbox(frames):
    xs = [x for pixels in frames for x, _ in pixels]
    ys = [y for pixels in frames for _, y in pixels]
    return min(xs), min(ys), max(xs) + 1, max(ys) + 1  # 右端・下端は排他


def trace_loops(cells: set[tuple[int, int]]) -> list[list[tuple[int, int]]]:
    """1色ぶんのセル集合の境界を閉ループ列 (格子頂点の列) にして返す。

    セル (x, y) は格子上の正方形 [x,x+1] x [y,y+1] (画像座標、y 下向き)。
    「進行方向の右手が内側」になる向きで境界の単位辺を集め、辺をたどって
    閉ループを構成する。この向き付けを全辺で統一しているため、外周と穴は
    自動的に逆巻きになり、non-zero winding で穴が正しく抜ける。

    市松模様状に対角で接する角 (頂点に出辺が2本ある地点) では、進入方向から
    右折を優先して選ぶ。これで対角接触の領域が2つの独立したループに分かれ、
    輪郭の自己交差を防ぐ。この選好は静的な辺集合から決まる全単射なので、
    辺ごとの後続をたどるだけでループへ一意に分解できる。
    """
    out_edges: dict[tuple[int, int], list[tuple[int, int]]] = {}

    def add(a, b):
        out_edges.setdefault(a, []).append(b)

    for x, y in cells:
        if (x, y - 1) not in cells:
            add((x, y), (x + 1, y))          # 上辺: 右へ
        if (x + 1, y) not in cells:
            add((x + 1, y), (x + 1, y + 1))  # 右辺: 下へ
        if (x, y + 1) not in cells:
            add((x + 1, y + 1), (x, y + 1))  # 下辺: 左へ
        if (x - 1, y) not in cells:
            add((x, y + 1), (x, y))          # 左辺: 上へ

    def successor(edge):
        a, b = edge
        outs = out_edges[b]
        if len(outs) == 1:
            return (b, outs[0])
        d = (b[0] - a[0], b[1] - a[1])
        right = (-d[1], d[0])  # 画像座標 (y 下向き) での右折方向

        def rank(c):
            dd = (c[0] - b[0], c[1] - b[1])
            if dd == right:
                return 0
            if dd == d:
                return 1
            return 2

        return (b, min(outs, key=rank))

    loops: list[list[tuple[int, int]]] = []
    used: set[tuple[tuple[int, int], tuple[int, int]]] = set()
    for a, outs in list(out_edges.items()):
        for b in outs:
            e0 = (a, b)
            if e0 in used:
                continue
            loop = []
            e = e0
            while e not in used:
                used.add(e)
                loop.append(e[0])
                e = successor(e)
            loops.append(loop)
    return loops


def simplify_loop(loop):
    """連続する共線頂点をマージして点数を減らす。

    trace_loops の出力は単位辺の列なので、各ステップは単位ベクトル。
    進行方向が変わる頂点 (角) だけを残せばよい。
    """
    out = []
    n = len(loop)
    for k in range(n):
        p0, p1, p2 = loop[k - 1], loop[k], loop[(k + 1) % n]
        d1 = (p1[0] - p0[0], p1[1] - p0[1])
        d2 = (p2[0] - p1[0], p2[1] - p1[1])
        if d1 != d2:
            out.append(p1)
    return out


def contours_for_color(pixels, color, gx, gy):
    """1色ぶんのピクセルを閉ポリゴン列 (フォント座標) へ変換する。"""
    cells = {pos for pos, c in pixels.items() if c == color}
    contours = []
    for loop in trace_loops(cells):
        simplified = simplify_loop(loop)
        pts = [[gx[i], gy[j]] for i, j in simplified]
        # グリッド丸めで潰れた縮退コンターは捨てる (128px 入力では起きない想定)
        if len({tuple(p) for p in pts}) >= 3:
            contours.append(pts)
    return contours


def main() -> int:
    with open(CONFIG_PATH, encoding="utf-8") as f:
        config = json.load(f)
    parrot = config["parrot"]
    gif_path = PROJECT_ROOT / parrot["gif"]
    if not gif_path.exists():
        raise SystemExit(f"parrot GIF がありません: {gif_path}")

    alpha_threshold = int(parrot.get("alpha_threshold", 128))
    target_height = int(parrot["height"])
    width_fill_ratio = float(parrot.get("width_fill_ratio", 0.94))
    advance = int(config["advance_width"])

    raw_frames, (img_w, img_h) = load_frames_rgba(gif_path, alpha_threshold)
    print(f"入力: {parrot['gif']} ({img_w}x{img_h}, {len(raw_frames)} フレーム)")

    frames_px = [quantize_frame(pixels) for pixels in raw_frames]

    bx0, by0, bx1, by1 = union_bbox(frames_px)
    # 基本は高さ合わせ。幅が収まらない場合は幅側に合わせて縮小する。
    scale = target_height / (by1 - by0)
    max_width = advance * width_fill_ratio
    if (bx1 - bx0) * scale > max_width:
        scale = max_width / (bx1 - bx0)
    # 合併 bbox の下端をベースライン (y=0) に、水平中央を advance/2 に合わせる
    x_offset = (advance - (bx1 - bx0) * scale) / 2 - bx0 * scale
    # 画像 y は下向きなので、下端 by1 が y=0 になるよう上向きへ反転する
    gx = [round(x_offset + px * scale) for px in range(img_w + 1)]
    gy = [round((by1 - py) * scale) for py in range(img_h + 1)]

    palette: list[list[int]] = []
    palette_index: dict[tuple[int, int, int], int] = {}
    frames_out = []
    total_contours = 0
    total_points = 0
    for idx, pixels in enumerate(frames_px):
        counts: dict[tuple[int, int, int], int] = {}
        for color in pixels.values():
            counts[color] = counts.get(color, 0) + 1
        layers = []
        # 面積の大きい色から下に敷く
        for color in sorted(counts, key=counts.get, reverse=True):
            if color not in palette_index:
                palette_index[color] = len(palette)
                palette.append([color[0], color[1], color[2], 255])
            contours = contours_for_color(pixels, color, gx, gy)
            total_contours += len(contours)
            total_points += sum(len(c) for c in contours)
            layers.append({"paletteIndex": palette_index[color], "contours": contours})
        frames_out.append({"layers": layers})
        print(
            f"フレーム {idx}: {len(layers)} レイヤー / "
            f"{sum(len(l['contours']) for l in layers)} コンター"
        )

    result = {
        "meta": {
            "source": parrot["gif"],
            "image_size": [img_w, img_h],
            "frame_count": len(frames_out),
            "alpha_threshold": alpha_threshold,
            "min_layer_pixels": MIN_LAYER_PIXELS,
            "target_height": target_height,
            "width_fill_ratio": width_fill_ratio,
            "advance_width": advance,
            "scale": scale,
            "union_bbox_px": [bx0, by0, bx1, by1],
        },
        "palette": palette,
        "frames": frames_out,
    }
    INTERMEDIATE_DIR.mkdir(parents=True, exist_ok=True)
    out_path = INTERMEDIATE_DIR / "frames.json"
    with open(out_path, "w", encoding="utf-8", newline="\n") as f:
        json.dump(result, f, ensure_ascii=False)
        f.write("\n")
    print(
        f"出力: {out_path} (パレット {len(palette)} 色 / {len(frames_out)} フレーム / "
        f"合計 {total_contours} コンター / {total_points} 点)"
    )
    return 0


if __name__ == "__main__":
    sys.exit(main())
