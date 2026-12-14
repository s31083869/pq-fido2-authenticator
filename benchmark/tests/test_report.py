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


# ---------- 審查後補強（Day 14 獨立審查發現 1、2）----------
# 上面的抽樣測試只檢查數字「出現在某個儲存格」，抓不到放錯欄或錯列；以下逐格比對位置。

# 操作在表格中的英文標示（表格的操作欄為「中文（English）」）
_OP_TAGS = {
    "keygen": "KeyGen",
    "sign": "Sign",
    "verify": "Verify",
    "encaps": "Encaps",
    "decaps": "Decaps",
}
_OPS = {"sig": ["keygen", "sign", "verify"], "kem": ["keygen", "encaps", "decaps"]}


def _load(platform: str) -> dict:
    """讀某平台的量測結果 JSON。"""
    return json.loads((RESULTS / f"{platform}.json").read_text(encoding="utf-8"))


def _fmt(value: float) -> str:
    """報告約定的時間格式（附錄寫明）：一位小數、千分位逗號。"""
    return f"{value:,.1f}"


def _tables_with_header(doc: Document, header: list[str]) -> list[list[list[str]]]:
    """找出第一列等於 header 的所有表格，回傳每個表格的資料列（不含標題列）文字。"""
    found = []
    for table in doc.tables:
        rows = [[cell.text.strip() for cell in row.cells] for row in table.rows]
        if rows and rows[0] == header:
            found.append(rows[1:])
    return found


def _expected_rows():
    """依 algorithms.json 的順序列出（演算法名稱、操作）——表格應有的列順序。"""
    return [(alg["label"], op) for alg in algorithms() for op in _OPS[alg["kind"]]]


def _assert_row_identity(row: list[str], label: str, op: str) -> None:
    """確認這一列是指定的演算法與操作。"""
    assert row[0] == label, (row, label)
    assert f"（{_OP_TAGS[op]}）" in row[1], (row, op)


def test_comparison_table_cells_match_mean_of_each_platform(tmp_path):
    """T9 補強：5.1 比較表三平台都用平均（使用者決定：WASM 計時器解析度 5 µs，中位數有量化誤差），
    每一格都要等於對應平台、演算法、操作的平均（原生 C 為 QPC 換算平均，決策 A4）。"""
    doc = _generate(tmp_path)
    tables = _tables_with_header(
        doc, ["演算法", "操作", "Python 平均", "WASM 平均", "原生 C 平均"]
    )
    assert len(tables) == 1
    rows = tables[0]
    py, wasm, native = _load("python"), _load("wasm"), _load("native")
    assert len(rows) == len(_expected_rows())
    for row, (label, op) in zip(rows, _expected_rows(), strict=True):
        _assert_row_identity(row, label, op)
        assert row[2] == _fmt(py["algorithms"][label]["operations"][op]["mean"])
        assert row[3] == _fmt(wasm["algorithms"][label]["operations"][op]["mean"])
        assert row[4] == _fmt(
            native["algorithms"][label]["operations"][op]["qpcMeanUs"]
        )


def test_full_statistics_tables_cells_match_results(tmp_path):
    """T9 補強：5.2（Python）、5.3（WASM）、5.4（原生 C）完整統計表逐格比對。"""
    doc = _generate(tmp_path)
    stats_tables = _tables_with_header(
        doc, ["演算法", "操作", "中位數", "平均", "標準差", "p95", "最小", "最大"]
    )
    assert len(stats_tables) == 2  # 依序為 Python、WASM
    for rows, platform in zip(stats_tables, ["python", "wasm"], strict=True):
        data = _load(platform)
        for row, (label, op) in zip(rows, _expected_rows(), strict=True):
            _assert_row_identity(row, label, op)
            s = data["algorithms"][label]["operations"][op]
            assert row[2:] == [
                _fmt(s[k]) for k in ["median", "mean", "stdev", "p95", "min", "max"]
            ], (platform, label, op)

    native_tables = _tables_with_header(
        doc,
        ["演算法", "操作", "平均", "標準差", "工具平均", "中位數", "p95", "執行次數"],
    )
    assert len(native_tables) == 1
    native = _load("native")
    for row, (label, op) in zip(native_tables[0], _expected_rows(), strict=True):
        _assert_row_identity(row, label, op)
        s = native["algorithms"][label]["operations"][op]
        assert row[2:] == [
            _fmt(s["qpcMeanUs"]),
            _fmt(s["qpcStdevUs"]),
            _fmt(s["meanUs"]),
            "—",
            "—",
            f"{s['iterations']:,}",
        ]


# 每項需要亂數的運算呼叫 OQS_randombytes 的次數，依據 liboqs 0.16.0 原始碼（benchmark/.build/liboqs-src/src）：
# ML-DSA 金鑰產生 sig/ml_dsa/mldsa-native_ml-dsa-44_ref/mldsa/src/sign.c:414、簽章 :982（各 1 次）；
# ML-KEM 金鑰產生 kem/ml_kem/mlkem-native_ml-kem-768_ref/mlkem/src/kem.c:268、封裝 :354（各 1 次）；
# Falcon 金鑰產生 sig/falcon/pqclean_falcon-512_avx2/pqclean.c:60（1 次）、簽章 :177 與 :192（nonce 與種子，2 次）。
_RNG_CALLS = {
    ("ML-DSA", "keygen"): 1,
    ("ML-DSA", "sign"): 1,
    ("Falcon", "keygen"): 1,
    ("Falcon", "sign"): 2,
    ("ML-KEM", "keygen"): 1,
    ("ML-KEM", "encaps"): 1,
}


def test_rng_estimate_table_uses_call_counts_from_liboqs_source(tmp_path):
    """T9 補強（審查發現 2）：第 7 章的亂數成本估算表，取亂數次數要符合 liboqs 原始碼，
    估算值 = 原生 C 平均 −（次數 × 單次取亂數中位數），且明確標示為估算。"""
    doc = _generate(tmp_path)
    tables = _tables_with_header(
        doc,
        [
            "演算法",
            "操作",
            "原生 C 平均",
            "取亂數次數",
            "亂數時間（估算）",
            "扣除亂數後（估算）",
        ],
    )
    assert len(tables) == 1
    rows = tables[0]
    native = _load("native")
    rng = _load("python")["systemRandom"]["stats"]["median"]
    expected = [
        (alg["label"], op, calls)
        for alg in algorithms()
        for op in _OPS[alg["kind"]]
        if (calls := _RNG_CALLS.get((alg["label"].rsplit("-", 1)[0], op)))
    ]
    assert len(rows) == len(expected) == 16
    for row, (label, op, calls) in zip(rows, expected, strict=True):
        _assert_row_identity(row, label, op)
        mean = native["algorithms"][label]["operations"][op]["qpcMeanUs"]
        assert row[2:] == [
            _fmt(mean),
            str(calls),
            _fmt(calls * rng),
            _fmt(mean - calls * rng),
        ], (label, op)
