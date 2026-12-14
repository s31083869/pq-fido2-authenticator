"""讀取規格值表 benchmark/algorithms.json（Day 14）。

量測程式、報告產生器與測試都從這裡取得演算法清單與規格值，避免各自寫死而不一致。
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

# 規格值表的位置：與本檔同一個資料夾
SPEC_PATH = Path(__file__).resolve().parent / "algorithms.json"


def load_spec() -> dict[str, Any]:
    """讀取整份規格值表。

    輸入：無。輸出：dict，含 algorithms（8 個演算法，順序即報告中的順序）與 falconPadded。
    """
    return json.loads(SPEC_PATH.read_text(encoding="utf-8"))


def algorithms(kind: str | None = None) -> list[dict[str, Any]]:
    """取得演算法清單。

    輸入：kind 為 "sig"（簽章）、"kem"（金鑰封裝）或 None（全部）。
    輸出：符合條件的演算法 dict 清單，保持 algorithms.json 中的順序。
    """
    items = load_spec()["algorithms"]
    return [a for a in items if kind is None or a["kind"] == kind]
