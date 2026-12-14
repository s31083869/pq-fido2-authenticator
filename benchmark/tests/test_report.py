"""Word 報告內容的測試（Day 14 T9）。

依據：決策 Q17（文件的 8 個章節）、Q1／Q10（用語對應表）、今日目標 3（數據、程式語言、執行平台）；
CLAUDE.md「避免球員兼裁判」延伸到報告：文件的數字必須來自量測結果，不可手打。
做法：用 benchmark/results/ 的三個 JSON 產生報告到暫存資料夾，再用 python-docx 讀回檢查。
數字格式依報告的約定（附錄寫明）：時間以 µs 表示，保留一位小數，千分位加逗號。
"""

from __future__ import annotations

import json
import random
from pathlib import Path

from docx import Document

from benchmark.report.make_report import build_report
from benchmark.spec import algorithms

RESULTS = Path(__file__).resolve().parents[1] / "results"

# 決策 Q17 的 8 個章節（標題文字照開工文件）
CHAPTERS = [
    "1. 摘要與用語對應",
    "2. 測試環境",
    "3. 參數表",
    "4. 金鑰、簽章與密文的實測大小",
    "5. 時間數據",
    "6. 長條圖",
    "7. 觀察與限制",
    "8. 附錄：量測方法與重現步驟",
]


def _generate(tmp_path: Path) -> Document:
    """產生報告並讀回。"""
    output = build_report(RESULTS, tmp_path)
    return Document(str(output))


def _all_cells(doc: Document) -> set[str]:
    """文件中所有表格儲存格的文字。"""
    return {
        cell.text.strip()
        for table in doc.tables
        for row in table.rows
        for cell in row.cells
    }


def test_report_has_the_eight_chapters_in_order(tmp_path):
    """T9：Q17 的 8 個章節依序出現（標題 1 樣式）。"""
    doc = _generate(tmp_path)
    headings = [p.text for p in doc.paragraphs if p.style.name == "Heading 1"]
    assert headings == CHAPTERS


def test_report_has_term_mapping_table_and_all_algorithms(tmp_path):
    """T9：有用語對應表（Q1、Q10），8 個演算法名稱與三個平台都出現。"""
    doc = _generate(tmp_path)
    cells = _all_cells(doc)
    for term in [
        "加密時間",
        "解密時間",
        "密文大小",
        "簽章時間（Sign）",
        "封裝時間（Encaps）",
        "驗章時間（Verify）",
    ]:
        assert term in cells, term
    text = "\n".join(p.text for p in doc.paragraphs) + "\n" + "\n".join(cells)
    for alg in algorithms():
        assert alg["label"] in text
    for platform in ["Python", "WASM", "原生 C"]:
        assert platform in text


def test_report_numbers_come_from_the_results(tmp_path):
    """T9：從三個 JSON 隨機抽 10 個時間數字（固定亂數種子），格式化後都要出現在報告的表格裡。"""
    doc = _generate(tmp_path)
    cells = _all_cells(doc)
    candidates: list[float] = []
    for platform, keys in [
        ("python", ["median", "mean", "p95"]),
        ("wasm", ["median", "mean", "p95"]),
    ]:
        data = json.loads((RESULTS / f"{platform}.json").read_text(encoding="utf-8"))
        for entry in data["algorithms"].values():
            for stats in entry["operations"].values():
                candidates += [stats[k] for k in keys]
    native = json.loads((RESULTS / "native.json").read_text(encoding="utf-8"))
    for entry in native["algorithms"].values():
        for stats in entry["operations"].values():
            candidates.append(stats["qpcMeanUs"])
    for value in random.Random(14).sample(candidates, 10):
        assert f"{value:,.1f}" in cells, value
