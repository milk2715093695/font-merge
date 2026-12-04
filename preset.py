"""读取字体合并预设（TOML）。所有与具体字体相关的值都在 presets/*.toml 里。"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path

import tomllib

DEFAULT_PRESET = Path("presets/jbwenkai.toml")


@dataclass(frozen=True)
class StyleSpec:
    style: str
    weight: int
    overlay_style: str
    base: Path
    overlay: Path


@dataclass(frozen=True)
class Naming:
    """单一家族模型：Regular 是家族本体，其余字重自动拼接 " {style}"。"""

    family: str
    full_name: str
    postscript: str
    file_template: str
    version: str
    copyright_append: str

    def suffix(self, style: str) -> str:
        return "" if style == "Regular" else f" {style}"

    def legacy_family(self, style: str) -> str:
        return self.family + self.suffix(style)

    def full_name_for(self, style: str) -> str:
        return self.full_name + self.suffix(style)

    def postscript_name(self, style: str) -> str:
        return f"{self.postscript}-{style}"

    def file_name(self, style: str) -> str:
        return self.file_template.format(style=style)


@dataclass(frozen=True)
class Preset:
    path: Path
    name: str
    out_dir: Path
    search_dirs: tuple[Path, ...]
    styles: tuple[StyleSpec, ...]
    naming: Naming


def _expand(value: str, base_dir: Path) -> Path:
    path = Path(value).expanduser()
    return path if path.is_absolute() else base_dir / path


def _resolve_source(pattern: str, style: str, search_dirs: Sequence[Path]) -> Path:
    name = pattern.format(style=style)
    for directory in search_dirs:
        candidate = directory / name
        if candidate.is_file():
            return candidate
    raise FileNotFoundError(f"字体 {name} 未找到，已搜索: {[str(d) for d in search_dirs]}")


def load(
    path: Path,
    *,
    out_dir: Path | None = None,
    extra_search_dirs: Sequence[Path] = (),
) -> Preset:
    data = tomllib.loads(path.read_text(encoding="utf-8"))
    preset_dir = path.resolve().parent

    sources = data["sources"]
    dirs = [_expand(str(item), preset_dir) for item in sources["dirs"]]
    search_dirs = (*extra_search_dirs, *dirs)

    def style_spec(item: dict[str, object]) -> StyleSpec:
        style = str(item["style"])
        overlay_style = str(item.get("overlay_style", style))
        return StyleSpec(
            style=style,
            weight=int(item["weight"]),
            overlay_style=overlay_style,
            base=_resolve_source(sources["base"], style, search_dirs),
            overlay=_resolve_source(sources["overlay"], overlay_style, search_dirs),
        )

    styles = tuple(style_spec(item) for item in data["styles"])

    output = data["output"]
    return Preset(
        path=path.resolve(),
        name=data["name"],
        out_dir=Path(str(out_dir or data["out_dir"])).expanduser().resolve(),
        search_dirs=search_dirs,
        styles=styles,
        naming=Naming(
            family=output["family"],
            full_name=output["full_name"],
            postscript=output["postscript"],
            file_template=output["file"],
            version=output["version"],
            copyright_append=output["copyright_append"],
        ),
    )
