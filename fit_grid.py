"""阶段 3：按来源缩放合并字体，用来对齐终端网格或补偿字重。

字形归属按名字判断：出现在 base 字体 glyph order 里的算 base，其余算 overlay。
base 里 Nerd Font 图标的 advance 也是 600（只是轮廓溢出格宽），所以跟拉丁一起缩放。
advance、left side bearing、GPOS 锚点与轮廓一起缩放；被缩放的字形如果带 TrueType
指令，hinting 会整体清掉。

输入  build/manifest.json，输出  <out>/<output> + <out>/fit.json
只会写产物目录，不会动 ~/Library/Fonts 里已安装的字体。
"""

from __future__ import annotations

import argparse
from collections import Counter
from collections.abc import Iterable
from dataclasses import dataclass
from pathlib import Path

from fontTools.pens.ttGlyphPen import TTGlyphPen
from fontTools.ttLib import TTFont

import manifest as manifest_io

HINT_TABLES = ("cvt ", "fpgm", "prep")
FULLWIDTH_PATCHES = (0xFF5B, 0xFF5D)

# advance 与整格之差在此比例内就吸附，超过则视为来源本身的刻意设计
SNAP_TOLERANCE = 0.02


@dataclass(frozen=True)
class ScaleConfig:
    base_scale: float = 1.0
    overlay_scale: float = 1.0
    fullwidth_patch: bool = False
    snap: bool = False


def parse_scale(text: str) -> float:
    """支持小数与分数写法（"0.833"、"5/6"）。"""

    if "/" in text:
        numerator, denominator = text.split("/", 1)
        return float(numerator) / float(denominator)
    return float(text)


def scale_outline(glyph, k: float) -> None:
    """把字形轮廓沿水平方向乘以 k。

    复合字形只缩放组件偏移与变换矩阵，组件本身由它所属的字形负责缩放。
    """

    if glyph.numberOfContours == 0:
        return

    if glyph.isComposite():
        for component in glyph.components:
            component.x = round(component.x * k)
            matrix = getattr(component, "transform", None)
            if matrix:
                (a, b), (c, d) = matrix
                component.transform = [[a * k, b], [c * k, d]]
    else:
        coordinates = glyph.coordinates
        for i in range(len(coordinates)):
            x, y = coordinates[i]
            coordinates[i] = (round(x * k), y)

    glyph.xMin = round(glyph.xMin * k)
    glyph.xMax = round(glyph.xMax * k)


def patch_fullwidth(font: TTFont, overlay: TTFont, codepoints: Iterable[int]) -> list[str]:
    """用 overlay 的全角字形替换 base 的半角设计，返回被替换的字形名。"""

    target_cmap = font.getBestCmap()
    overlay_cmap = overlay.getBestCmap()
    overlay_glyphs = overlay.getGlyphSet()
    target_glyf = font["glyf"]
    patched: list[str] = []

    for codepoint in codepoints:
        name = target_cmap.get(codepoint)
        source = overlay_cmap.get(codepoint)
        if not name or not source:
            continue
        pen = TTGlyphPen(None)
        overlay_glyphs[source].draw(pen)
        glyph = pen.glyph()
        glyph.recalcBounds(target_glyf)
        target_glyf[name] = glyph
        font["hmtx"][name] = overlay["hmtx"][source]
        patched.append(name)
    return patched


def glyph_sources(
    font: TTFont,
    base_names: set[str],
    base_scale: float,
    overlay_scale: float,
    exclude: Iterable[str] = (),
) -> dict[str, float]:
    """字形名 → 缩放系数，只保留需要缩放的字形。"""

    hmtx = font["hmtx"]
    skipped = set(exclude)
    plan: dict[str, float] = {}
    for name in font.getGlyphOrder():
        k = base_scale if name in base_names else overlay_scale
        if name in skipped or k == 1.0 or hmtx[name][0] == 0:
            continue
        plan[name] = k
    return plan


def scale_anchors(font: TTFont, plan: dict[str, float]) -> int:
    """缩放 GPOS MarkBase / MarkMark 挂在被缩放字形上的锚点，返回改动数量。"""

    gpos = font.get("GPOS")
    if not gpos or not gpos.table.LookupList:
        return 0

    touched = 0
    for lookup in gpos.table.LookupList.Lookup:
        if lookup.LookupType not in (4, 6):
            continue
        for subtable in lookup.SubTable:
            coverage = getattr(subtable, "BaseCoverage", None) or getattr(
                subtable, "Mark1Coverage", None
            )
            records = getattr(subtable, "BaseArray", None) or getattr(
                subtable, "Mark2Array", None
            )
            if not coverage or not records:
                continue
            anchors = getattr(records, "BaseRecord", None) or getattr(
                records, "Mark2Record", None
            )
            for glyph_name, record in zip(coverage.glyphs, anchors or ()):
                k = plan.get(glyph_name)
                if not k:
                    continue
                marks = getattr(record, "BaseAnchor", None) or getattr(
                    record, "Mark2Anchor", None
                )
                for anchor in marks or ():
                    if anchor is not None:
                        anchor.XCoordinate = round(anchor.XCoordinate * k)
                        touched += 1
    return touched


def has_hints(font: TTFont, names: Iterable[str]) -> bool:
    glyf = font["glyf"]
    for name in names:
        program = getattr(glyf[name], "program", None)
        if program is not None and program.getBytecode():
            return True
    return False


def strip_hints(font: TTFont) -> int:
    """删除所有字形指令与全局 hinting 表，返回清空指令的字形数量。"""

    glyf = font["glyf"]
    cleared = 0
    for name in font.getGlyphOrder():
        program = getattr(glyf[name], "program", None)
        if program is not None and program.getBytecode():
            program.fromBytecode(b"")
            cleared += 1
    for tag in HINT_TABLES:
        del font[tag]
    font["maxp"].maxSizeOfInstructions = 0
    font["head"].flags &= ~0x0008  # 不再有「指令依赖字号」的保证
    return cleared


def snap_advances(font: TTFont) -> int:
    """把接近整格的 advance 吸附到整格并保持视觉居中，返回吸附数量。

    整格取空格宽度，偏差超过 SNAP_TOLERANCE 的不动。
    """

    hmtx = font["hmtx"]
    cell = hmtx[font.getBestCmap()[0x20]][0]

    snapped = 0
    for name in font.getGlyphOrder():
        advance, lsb = hmtx[name]
        if advance <= 0:
            continue
        target = round(advance / cell) * cell
        if target == advance or abs(target - advance) / cell > SNAP_TOLERANCE:
            continue
        hmtx[name] = (target, lsb + (target - advance) // 2)
        snapped += 1
    return snapped


def refresh_metrics(font: TTFont) -> None:
    """按缩放后的实际轮廓与字宽重算字体级度量。"""

    glyf = font["glyf"]
    order = font.getGlyphOrder()
    widths = [font["hmtx"][name][0] for name in order]
    font["OS/2"].xAvgCharWidth = round(sum(widths) / len(widths))
    font["hhea"].advanceWidthMax = max(widths)

    outlines = [glyf[name] for name in order if glyf[name].numberOfContours != 0]
    font["head"].xMin = min(glyph.xMin for glyph in outlines)
    font["head"].xMax = max(glyph.xMax for glyph in outlines)


def scale_font(
    font: TTFont, base_names: set[str], config: ScaleConfig, exclude: Iterable[str] = ()
) -> dict[str, object]:
    plan = glyph_sources(
        font, base_names, config.base_scale, config.overlay_scale, exclude
    )
    hmtx = font["hmtx"]
    glyf = font["glyf"]

    for name, k in plan.items():
        scale_outline(glyf[name], k)
        advance, lsb = hmtx[name]
        hmtx[name] = (round(advance * k), round(lsb * k))

    anchors = scale_anchors(font, plan)
    snapped = snap_advances(font) if config.snap else 0

    if has_hints(font, plan):
        hints_cleared = strip_hints(font)
    else:
        hints_cleared = 0

    if plan or snapped:
        refresh_metrics(font)

    widths = Counter(hmtx[name][0] for name in font.getBestCmap().values())
    return {
        "scaled_glyphs": len(plan),
        "anchors_scaled": anchors,
        "snapped_glyphs": snapped,
        "hints_cleared": hints_cleared,
        "advance_histogram": {str(adv): n for adv, n in sorted(widths.items())},
    }


def process_style(
    entry: manifest_io.StyleEntry,
    source_dir: Path,
    out_dir: Path,
    config: ScaleConfig,
) -> dict[str, object]:
    src = source_dir / str(entry["output"])
    dst = out_dir / src.name

    with TTFont(Path(str(entry["base"]))) as base:
        base_names = set(base.getGlyphOrder())

    with TTFont(src) as font:
        patched: list[str] = []
        if config.fullwidth_patch:
            with TTFont(Path(str(entry["overlay"]))) as overlay:
                patched = patch_fullwidth(font, overlay, FULLWIDTH_PATCHES)
        stats = scale_font(font, base_names, config, exclude=patched)
        font.save(dst)

    return {
        "style": str(entry["style"]),
        "output": dst.name,
        "base_scale": config.base_scale,
        "overlay_scale": config.overlay_scale,
        "patched_fullwidth": patched,
        **stats,
    }


def main() -> None:
    parser = argparse.ArgumentParser(description="按来源缩放合并字体（默认不缩放）")
    parser.add_argument("--manifest", type=Path, default=Path("build/manifest.json"))
    parser.add_argument("--out", type=Path, default=Path("build/fit"))
    parser.add_argument(
        "--base-scale", type=parse_scale, default=1.0, help="base 字形缩放系数，支持 5/6"
    )
    parser.add_argument(
        "--overlay-scale", type=parse_scale, default=1.0, help="overlay 字形缩放系数"
    )
    parser.add_argument(
        "--fullwidth-patch",
        action="store_true",
        help="把 base 的半角全角花括号换成 overlay 的全角字形",
    )
    parser.add_argument(
        "--snap", action="store_true", help="把接近整格的 advance 吸附到整格（容差 2%%）"
    )
    args = parser.parse_args()
    config = ScaleConfig(
        base_scale=args.base_scale,
        overlay_scale=args.overlay_scale,
        fullwidth_patch=args.fullwidth_patch,
        snap=args.snap,
    )

    manifest = manifest_io.load(args.manifest.resolve())
    source_dir = manifest_io.output_dir(manifest)
    out_dir = args.out.expanduser().resolve()
    if out_dir == source_dir:
        raise SystemExit(f"--out 不能是产物目录本身：{out_dir}")
    out_dir.mkdir(parents=True, exist_ok=True)

    report: list[dict[str, object]] = []
    for entry in manifest["styles"]:
        record = process_style(entry, source_dir, out_dir, config)
        report.append(record)
        print(
            f"[{record['style']}] {record['output']} "
            f"base×{args.base_scale:g} overlay×{args.overlay_scale:g} "
            f"scaled={record['scaled_glyphs']} snapped={record['snapped_glyphs']} "
            f"hints_cleared={record['hints_cleared']} "
            f"patched={record['patched_fullwidth']}",
            flush=True,
        )

    manifest_io.dump(
        {
            "base_scale": args.base_scale,
            "overlay_scale": args.overlay_scale,
            "styles": report,
        },
        out_dir / "fit.json",
    )
    print(f"报告: {out_dir / 'fit.json'}", flush=True)


if __name__ == "__main__":
    main()
