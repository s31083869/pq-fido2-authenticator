"""benchmark/tests 的共用設定（Day 14）。

把專案根目錄放進 sys.path，讓測試可以用 `benchmark.python.stats` 這種套件路徑匯入量測程式；
做法與 shared/tests 相同（那裡是在每個檔案開頭各自插入）。
"""

from __future__ import annotations

import sys
from pathlib import Path

# 專案根目錄：benchmark/tests/conftest.py 往上兩層
ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))
