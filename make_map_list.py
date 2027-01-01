"""maps 内の問題 JSON 一覧を作成。問題追加・削除後に実行する。"""
import json
from pathlib import Path

base = Path(__file__).resolve().parent
maps = sorted(p.name for p in (base / "maps").glob("*.json")
              if p.name != "初期設定ファイル.json")
(base / "map_list.json").write_text(json.dumps(maps, ensure_ascii=False, indent=2), encoding="utf-8")
print(f"問題ファイル数: {len(maps)}")
