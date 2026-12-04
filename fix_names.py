"""阶段 2：用 fontTools 按 manifest 规范化每个字重的 name / OS/2 / head。

输入  build/raw-<Style>.ttf + build/manifest.json
输出  build/<output>
"""

from __future__ import annotations

import argparse
from pathlib import Path

from fontTools.ttLib import TTFont

import manifest as manifest_io

# 清掉 italic/bold/regular 旧位，再按字重重新声明：400 是 regular，700 及以上是 bold
FS_SELECTION_KEEP = ~0b1100011
FS_SELECTION_REGULAR = 0b1000000
FS_SELECTION_BOLD = 0b100000
MAC_STYLE_BOLD = 0b1
WINDOWS_UNICODE_BMP = (3, 1, 0x409)
MAC_ROMAN = (1, 0, 0)


def source_copyright(path: Path) -> str:
    with TTFont(path) as font:
        for record in font["name"].names:
            if record.nameID == 0:
                return record.toUnicode().strip()
    return ""


def normalize(
    entry: manifest_io.StyleEntry, out_dir: Path, copyright_append: str
) -> None:
    style = str(entry["style"])
    weight_class = int(entry["weight"])
    dst = out_dir / str(entry["output"])
    names = {int(name_id): str(value) for name_id, value in dict(entry["names"]).items()}
    names[0] = "\n".join(
        (
            source_copyright(Path(str(entry["base"]))),
            source_copyright(Path(str(entry["overlay"]))),
            copyright_append,
        )
    )

    with TTFont(Path(str(entry["raw"]))) as font:
        name_table = font["name"]
        for record in list(name_table.names):
            if record.nameID in names:
                name_table.names.remove(record)
        for name_id, value in names.items():
            name_table.setName(value, name_id, *WINDOWS_UNICODE_BMP)
            if value.isascii():
                name_table.setName(value, name_id, *MAC_ROMAN)

        os2 = font["OS/2"]
        os2.usWeightClass = weight_class
        is_bold = weight_class >= 700
        os2.fsSelection = os2.fsSelection & FS_SELECTION_KEEP
        if weight_class == 400:
            os2.fsSelection |= FS_SELECTION_REGULAR
        elif is_bold:
            os2.fsSelection |= FS_SELECTION_BOLD
        # macStyle 的 bold 位要与 fsSelection 一致，否则 macOS 认不出粗体
        font["head"].macStyle = MAC_STYLE_BOLD if is_bold else 0

        font.save(dst)

    print(
        f"[{style}] {dst.name} usWeightClass={weight_class} "
        f"family={names[1]!r} typo={names[16]!r}/{names[17]!r}",
        flush=True,
    )


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="阶段 2：规范化命名与字重位")
    parser.add_argument("--manifest", type=Path, default=Path("build/manifest.json"))
    return parser.parse_args()


def main() -> None:
    args = parse_args()
    manifest = manifest_io.load(args.manifest.resolve())
    out_dir = manifest_io.output_dir(manifest)
    copyright_append = str(manifest["copyright_append"])
    for entry in manifest["styles"]:
        normalize(entry, out_dir, copyright_append)
    print("PHASE2 DONE")


if __name__ == "__main__":
    main()
