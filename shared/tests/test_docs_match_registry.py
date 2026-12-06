"""文件與共用演算法表一致的測試（Day 12 T11）。

依據：workflow.md F18 的驗收標準「文件與程式支援狀態一致」；FN-DSA-PLAN.md 第 7 節完成標準
「文件標明：依 Falcon 第三輪規格實作、-54/-55 為暫定編號、FIPS 206 發布後需遷移」。
學弟妹最先讀的兩份文件是 README.md 與交接文件；共用演算法表（決策 D3）是唯一的資料來源，
所以表裡有的演算法，這兩份文件都必須寫到。之後若在表裡新增演算法而忘了更新文件，這個測試會失敗。
"""

from __future__ import annotations

import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from shared.pq_algorithms import ALGORITHMS  # noqa: E402

# 交接時一定要讀的文件（路徑相對於專案根目錄）
HANDOVER_DOCS = ["README.md", "codex/docs/FALCON_INTEGRATION_HANDOVER.md"]


@pytest.mark.parametrize("doc", HANDOVER_DOCS)
def test_handover_doc_lists_every_registry_algorithm(doc: str) -> None:
    """T11：文件裡要出現共用表每個演算法的名稱與 COSE 編號。

    輸入：文件路徑。檢查方式是字串包含：名稱（例如 FN-DSA-1024）與 COSE 編號（例如 -55）都要出現。
    """
    text = (ROOT / doc).read_text(encoding="utf-8")

    missing = [
        f"{algorithm.label}（{algorithm.cose_alg}）"
        for algorithm in ALGORITHMS
        if algorithm.label not in text or str(algorithm.cose_alg) not in text
    ]
    assert missing == [], f"{doc} 沒有寫到：{missing}"


@pytest.mark.parametrize("doc", HANDOVER_DOCS)
def test_handover_doc_states_fn_dsa_status(doc: str) -> None:
    """T11：文件要寫明 FN-DSA 的編號是暫定的，以及 FIPS 206 發布後需要遷移。

    依據：決策 D1（-54/-55 是 draft-ietf-cose-falcon 申請中的編號，IANA 尚未分配）；
    FN-DSA-PLAN.md 第 1 節（實作依 Falcon 第三輪規格，不是 FIPS 206）。
    """
    text = (ROOT / doc).read_text(encoding="utf-8")

    assert "暫定" in text
    assert "FIPS 206" in text
