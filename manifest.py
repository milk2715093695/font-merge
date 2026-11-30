"""`manifest.json`：阶段 1 写给阶段 2、3 的构建清单。"""

from __future__ import annotations

import json
from pathlib import Path

MANIFEST_NAME = "manifest.json"

StyleEntry = dict[str, object]
Manifest = dict[str, object]


def load(path: Path) -> Manifest:
    return json.loads(path.read_text(encoding="utf-8"))


def dump(payload: object, path: Path) -> None:
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def output_dir(manifest: Manifest) -> Path:
    return Path(str(manifest["out_dir"]))
