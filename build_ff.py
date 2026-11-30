"""阶段 1：用 fontforge 把 overlay 字体并入 base 字体，写出 raw-<Style>.ttf。

语义固定为「缺失才补」：base 已有的码位保持原样，overlay 只填空缺。
fontforge 的 Python 绑定与 fontTools 同进程混用会串异常状态，本阶段保持纯 fontforge；
命名与元数据由 fix_names.py 规范。
"""

from __future__ import annotations

import argparse
from collections.abc import Iterable
from pathlib import Path

import fontforge

import manifest as manifest_io
from preset import DEFAULT_PRESET, Preset, StyleSpec, load


def codepoints(ff_font: fontforge.font) -> set[int]:
    return {glyph.unicode for glyph in ff_font.glyphs() if glyph.unicode != -1}


def render_version(preset: Preset, style: StyleSpec, base, overlay) -> str:
    return preset.naming.version.format(
        style=style.style,
        base_version=base.version,
        overlay_family=overlay.familyname,
        overlay_version=overlay.version,
        family=preset.naming.family,
    )


def manifest_names(preset: Preset, style: StyleSpec, version: str) -> dict[str, str]:
    naming = preset.naming
    return {
        "1": naming.legacy_family(style.style),
        "2": "Regular",
        "3": f"{naming.family} {style.style}:{version}",
        "4": naming.full_name_for(style.style),
        "5": version,
        "6": naming.postscript_name(style.style),
        "16": naming.family,
        "17": style.style,
    }


def merge_weight(preset: Preset, style: StyleSpec, out_dir: Path) -> dict[str, object]:
    raw_path = out_dir / f"raw-{style.style}.ttf"
    base_font = fontforge.open(str(style.base))
    overlay_font = fontforge.open(str(style.overlay))

    base_cps = codepoints(base_font)
    overlay_cps = codepoints(overlay_font)
    base_font.mergeFonts(overlay_font)
    merged_cps = codepoints(base_font)
    print(
        f"[{style.style}] base={len(base_cps)} overlay={len(overlay_cps)} "
        f"result={len(merged_cps)} added={len(merged_cps - base_cps)} "
        f"lost={len(base_cps - merged_cps)}",
        flush=True,
    )

    version = render_version(preset, style, base_font, overlay_font)
    naming = preset.naming

    base_font.familyname = naming.family
    base_font.fullname = naming.full_name_for(style.style)
    base_font.fontname = naming.postscript_name(style.style)
    base_font.weight = style.style
    base_font.version = version
    base_font.generate(str(raw_path), flags=("opentype",))
    print(f"wrote {raw_path}", flush=True)

    # mergeFonts 之后 overlay 句柄可能已失效，不显式 close，进程结束自然释放
    return {
        "style": style.style,
        "weight": style.weight,
        "base": str(style.base),
        "overlay": str(style.overlay),
        "raw": str(raw_path),
        "output": naming.file_name(style.style),
        "names": manifest_names(preset, style, version),
    }


def write_manifest(
    preset: Preset, out_dir: Path, records: Iterable[dict[str, object]]
) -> Path:
    payload = {
        "preset": str(preset.path),
        "out_dir": str(out_dir),
        "copyright_append": preset.naming.copyright_append,
        "styles": list(records),
    }
    path = out_dir / manifest_io.MANIFEST_NAME
    manifest_io.dump(payload, path)
    return path


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="阶段 1：fontforge 合并 base + overlay")
    parser.add_argument("--preset", type=Path, default=DEFAULT_PRESET)
    parser.add_argument("--out", type=Path, default=None, help="产物目录，默认取预设 out_dir")
    parser.add_argument(
        "--fonts-dir",
        type=Path,
        action="append",
        default=[],
        help="追加源字体搜索目录（可重复，优先于预设 dirs）",
    )
    return parser.parse_args()


def main() -> None:
    args = parse_args()
    preset = load(args.preset, out_dir=args.out, extra_search_dirs=args.fonts_dir)
    preset.out_dir.mkdir(parents=True, exist_ok=True)
    print(f"preset={preset.name} styles={[s.style for s in preset.styles]}", flush=True)

    records = [merge_weight(preset, style, preset.out_dir) for style in preset.styles]
    print(f"manifest={write_manifest(preset, preset.out_dir, records)}", flush=True)
    print("PHASE1 DONE")


if __name__ == "__main__":
    main()
