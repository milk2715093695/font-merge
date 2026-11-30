# font-merge

用 overlay 字体补上 base 缺失的码位，产出一份合并字体的小工具。

与具体字体相关的值在 `presets/<name>.toml`。仓库自带一个生产用例：JetBrainsMono NFM + LXGWWenKaiMono → `JBWenKaiMono NFM`。

## 使用方式

依赖 fontforge 在 PATH、Python ≥ 3.10（uv 管理）。阶段 1 跑在 fontforge 自带的解释器里，其余用 uv 环境：

```bash
fontforge -lang=py -script build_ff.py --preset presets/jbwenkai.toml --out build
uv sync
uv run fix_names.py --manifest build/manifest.json
```

`--fonts-dir` 覆盖源字体目录，`--out` 覆盖产物目录；产物与 `manifest.json` 默认在 `build/`。阶段 1 打印的 `lost=` 应为 0——base 的码位合并后一个不少。

## 预设

```toml
name = "example"

[sources]
dirs = ["~/Library/Fonts"]                      # 依次查找，第一个命中生效
base = "BaseFontMono-{style}.ttf"
overlay = "OverlayFontMono-{style}.ttf"

[output]
family = "Merged NFM"                           # name id1 / id16
full_name = "Merged Nerd Font Mono"             # id4
postscript = "Merged"                           # id6
file = "MergedNerdFontMono-{style}.ttf"
version = "Version 1.000; OverlayFont 1.000"
copyright_append = "Merged with OverlayFont (OFL) for CJK coverage."

[[styles]]
style = "Regular"
weight = 400
```

- `{style}` 在 `base` / `overlay` / `file` 中展开；`Regular` 不带样式后缀，其余字重自动加 `<style>`。
- `[sources].dirs` 与 `base` / `overlay` 的相对路径按预设文件所在目录解析；`out_dir` / `--out` 按当前工作目录解析。

## 可选：网格缩放

`fit_grid.py` 接受两个独立系数，默认 1.0（原样）：

```bash
uv run fit_grid.py --manifest build/manifest.json --out build/grid \
    --base-scale 5/6 --fullwidth-patch --snap     # 拉丁缩到 500
uv run fit_grid.py --manifest build/manifest.json --out build/grid-cjk \
    --overlay-scale 6/5 --snap                    # 全角扩到 1200
```

报告写入 `<out>/fit.json`。

## 许可

工具代码以 MIT 发布，见 `LICENSE`。产物字体是 OFL 1.1 的修改版本，许可全文见 `LICENSES/`：

- base：JetBrains Mono（OFL 1.1，含 Nerd Fonts 补丁），无保留字体名。
- overlay：霞鹜文楷 LXGW WenKai（OFL 1.1），保留字体名 `霞鹜` `霞鶩` `落霞孤鹜` `落霞孤鶩` `LXGW`。

产物的 family 名不含任何保留字体名；其附加许可（允许重编译版本继续使用保留名）只覆盖未改源码的重编译与网页子集，不适用于合并字体。`name` 表 id0 依次写入 base 版权、overlay 版权与修改说明，id7 保留 JetBrains Mono 商标声明。
