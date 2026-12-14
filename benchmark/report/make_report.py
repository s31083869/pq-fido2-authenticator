"""產生交給國防部的 Word 報告（Day 14）。

做什麼：讀 benchmark/algorithms.json（規格值）與 benchmark/results/ 的三個量測結果（python、wasm、native），
產生繁體中文 Word 文件與長條圖，章節依決策 Q17。
為什麼由程式產生：報告的每個數字都必須來自量測結果，不可手打（T9 檢查）；重新量測後重跑即可更新文件。
輸出位置預設為 benchmark/report/output/（已列入 .gitignore，決策 Q15：文件由使用者交給老師，不進 git）。

數字格式（附錄寫明）：時間以 µs 表示，保留一位小數、千分位加逗號；大小以 bytes 表示。

執行：uv run python -m benchmark.report.make_report
"""

from __future__ import annotations

import argparse
import json
import statistics
from pathlib import Path
from typing import Any

import matplotlib

matplotlib.use("Agg")  # 不開視窗，直接輸出圖檔（CI 與容器裡沒有螢幕）
import matplotlib.pyplot as plt  # noqa: E402
from docx import Document  # noqa: E402
from matplotlib.ticker import FuncFormatter, LogLocator, NullFormatter  # noqa: E402
from docx.enum.text import WD_ALIGN_PARAGRAPH  # noqa: E402
from docx.oxml.ns import qn  # noqa: E402
from docx.shared import Cm, Pt  # noqa: E402

from benchmark.spec import algorithms, load_spec  # noqa: E402

REPORT_NAME = "後量子演算法參數與效能量測報告.docx"

# 三個平台：鍵為結果檔名，值為報告中的名稱（順序即表格欄位順序）
PLATFORMS: list[tuple[str, str]] = [
    ("python", "① Python"),
    ("wasm", "② WASM（Chrome）"),
    ("native", "③ 原生 C"),
]

# 操作的中文名稱；簽章與 KEM 各三項（與量測程式的 OPERATIONS 相同）
OPERATION_NAMES = {
    "keygen": "金鑰產生（KeyGen）",
    "sign": "簽章（Sign）",
    "verify": "驗章（Verify）",
    "encaps": "封裝（Encaps）",
    "decaps": "解封裝（Decaps）",
}
OPERATIONS = {
    "sig": ["keygen", "sign", "verify"],
    "kem": ["keygen", "encaps", "decaps"],
}

# 長條圖的三個平台顏色：依 dataviz 參考色盤的類別色前三格（已用 validate_palette.js 檢查，light 模式全部通過；
# 對比度警告由第 5 章的完整數據表補足）
PLATFORM_COLORS = {"python": "#257de0", "wasm": "#f47230", "native": "#00b894"}
CHART_LABELS = {
    "python": "Python (liboqs-python)",
    "wasm": "WASM (Chrome)",
    "native": "Native C (liboqs speed tools)",
}
CHART_OPS = {
    "keygen": "KeyGen",
    "sign": "Sign",
    "verify": "Verify",
    "encaps": "Encaps",
    "decaps": "Decaps",
}

# 中文字型：Word 文件的東亞文字用微軟正黑體
EAST_ASIAN_FONT = "Microsoft JhengHei"


def fmt_us(value: float) -> str:
    """時間格式：µs、一位小數、千分位逗號（例如 6,002.0）。"""
    return f"{value:,.1f}"


def load_results(results_dir: Path) -> dict[str, dict[str, Any]]:
    """讀三個平台的量測結果。輸入：結果資料夾。輸出：{平台鍵: 結果 dict}。"""
    return {
        key: json.loads((results_dir / f"{key}.json").read_text(encoding="utf-8"))
        for key, _ in PLATFORMS
    }


def representative_us(platform: str, stats: dict[str, float]) -> float:
    """每個平台在比較表、長條圖與倍數計算中的代表值：三個平台都用平均。

    為什麼用平均（Day 14 審查後使用者決定）：WASM 的計時器解析度約 5 µs，單次時間與中位數都被量化成 5 的倍數，
    數十 µs 的運算誤差可達一至兩成；平均經 1000 次平均後受量化影響較小。原生 C 的官方工具本來就只有平均
    （決策 A2，以 QueryPerformanceCounter 換算，決策 A4），三欄用同一種統計量才能直接比較。
    輸入：平台鍵與該操作的統計 dict。輸出：µs。
    """
    return stats["qpcMeanUs"] if platform == "native" else stats["mean"]


# 每項需要亂數的運算呼叫 OQS_randombytes 的次數（liboqs 0.16.0 原始碼，路徑相對於 liboqs 的 src/）：
# ML-DSA 金鑰產生 sig/ml_dsa/mldsa-native_ml-dsa-*_ref/mldsa/src/sign.c:414、簽章 :982（各 1 次）；
# ML-KEM 金鑰產生 kem/ml_kem/mlkem-native_ml-kem-*_ref/mlkem/src/kem.c:268、封裝 :354（各 1 次）；
# Falcon 金鑰產生 sig/falcon/pqclean_falcon-*_avx2/pqclean.c:60（1 次）、簽章 :177 與 :192（nonce 與種子，2 次）。
# 驗章與解封裝不取亂數。用途：第 7 章估算「扣除取亂數時間後」的運算時間（審查發現 2）。
RNG_CALLS = {
    ("ML-DSA", "keygen"): 1,
    ("ML-DSA", "sign"): 1,
    ("Falcon", "keygen"): 1,
    ("Falcon", "sign"): 2,
    ("ML-KEM", "keygen"): 1,
    ("ML-KEM", "encaps"): 1,
}


def rng_calls(label: str, op: str) -> int:
    """某演算法某操作取亂數的次數；label 例如 "ML-DSA-44"，族名為最後一個「-」之前的部分。"""
    return RNG_CALLS.get((label.rsplit("-", 1)[0], op), 0)


# ---------- Word 排版小工具 ----------


def _set_fonts(doc: Document) -> None:
    """把內文與標題樣式的東亞字型設成微軟正黑體，西文用 Calibri，避免中文顯示成新細明體或缺字。"""
    for name in ["Normal", "Title", "Heading 1", "Heading 2", "Caption"]:
        style = doc.styles[name]
        style.font.name = "Calibri"
        rpr = style.element.get_or_add_rPr()
        rpr.get_or_add_rFonts().set(qn("w:eastAsia"), EAST_ASIAN_FONT)
    doc.styles["Normal"].font.size = Pt(10.5)


def _table(
    doc: Document,
    header: list[str],
    rows: list[list[str]],
    widths: list[float] | None = None,
) -> None:
    """新增一個有框線的表格：第一列為粗體標題，其餘為資料列。widths 為各欄寬度（公分）。"""
    table = doc.add_table(rows=1, cols=len(header))
    table.style = "Table Grid"
    for cell, text in zip(table.rows[0].cells, header, strict=True):
        cell.text = text
        for run in cell.paragraphs[0].runs:
            run.bold = True
    for row in rows:
        cells = table.add_row().cells
        for cell, text in zip(cells, row, strict=True):
            cell.text = text
    for row in table.rows:
        for cell in row.cells:
            for paragraph in cell.paragraphs:
                for run in paragraph.runs:
                    run.font.size = Pt(9)
    if widths:
        for row in table.rows:
            for cell, width in zip(row.cells, widths, strict=True):
                cell.width = Cm(width)
    doc.add_paragraph()


def _bullets(doc: Document, items: list[str]) -> None:
    """新增項目符號清單。"""
    for item in items:
        doc.add_paragraph(item, style="List Bullet")


# ---------- 各章內容 ----------


def _ratio_summary(
    results: dict[str, dict[str, Any]], platform: str, ops: set[str] | None = None
) -> tuple[float, float, float]:
    """某平台相對原生 C 的倍數（代表值 ÷ 原生 C 平均），回傳（最小、中位數、最大）。

    ops 為 None 時涵蓋全部 24 項操作；否則只看指定的操作（例如不需要亂數的 verify、decaps）。
    """
    ratios = []
    for alg in algorithms():
        for op in OPERATIONS[alg["kind"]]:
            if ops is not None and op not in ops:
                continue
            value = representative_us(
                platform,
                results[platform]["algorithms"][alg["label"]]["operations"][op],
            )
            base = results["native"]["algorithms"][alg["label"]]["operations"][op][
                "qpcMeanUs"
            ]
            ratios.append(value / base)
    return min(ratios), statistics.median(ratios), max(ratios)


def _wasm_faster_text(results: dict[str, dict[str, Any]]) -> str:
    """列出 WASM 平均比原生 C 平均快的運算，依演算法分組，例如「ML-DSA-44（金鑰產生、簽章）」。

    為什麼由數據產生：審查發現原本手寫的清單漏列 ML-DSA；改由結果計算，重新量測後也不會過時。
    """
    parts = []
    for alg in algorithms():
        ops = [
            OPERATION_NAMES[op].split("（")[0]
            for op in OPERATIONS[alg["kind"]]
            if representative_us(
                "wasm", results["wasm"]["algorithms"][alg["label"]]["operations"][op]
            )
            < results["native"]["algorithms"][alg["label"]]["operations"][op][
                "qpcMeanUs"
            ]
        ]
        if ops:
            parts.append(f"{alg['label']}（{'、'.join(ops)}）")
    return "、".join(parts) if parts else "（無）"


def chapter_summary(doc: Document, results: dict[str, dict[str, Any]]) -> None:
    """第 1 章：摘要與用語對應。"""
    doc.add_heading("1. 摘要與用語對應", level=1)
    doc.add_paragraph(
        "本報告提供 8 個後量子密碼演算法的參數、金鑰與簽章／密文大小，以及在三種程式語言與執行平台上的時間量測："
        "數位簽章 ML-DSA-44/65/87（Dilithium，FIPS 204）與 Falcon-512/1024（FN-DSA 的前身，Round 3 規格 v1.2），"
        "以及金鑰封裝機制 ML-KEM-512/768/1024（Kyber，FIPS 203）。三個平台都使用同一版 liboqs 0.16.0，"
        "在同一台電腦上量測。"
    )
    doc.add_paragraph(
        "用語說明：Falcon 與 ML-DSA 是數位簽章演算法，沒有「加密、解密、密文」；ML-KEM 是金鑰封裝機制，"
        "以公鑰「封裝」出一把共享秘密與一段密文，持有私鑰者再「解封裝」取回同一把秘密。"
        "需求中的用語依下表對應到各演算法實際的運算："
    )
    _table(
        doc,
        ["需求用語", "數位簽章（ML-DSA、Falcon）", "金鑰封裝（ML-KEM）"],
        [
            ["金鑰大小", "公鑰、私鑰大小", "封裝金鑰 ek、解封裝金鑰 dk 大小"],
            ["加密時間", "簽章時間（Sign）", "封裝時間（Encaps）"],
            ["密文大小", "簽章大小", "密文大小（ciphertext）"],
            ["解密時間", "驗章時間（Verify）", "解封裝時間（Decaps）"],
            [
                "（另外補上）",
                "金鑰產生時間（KeyGen）",
                "金鑰產生時間（KeyGen）、共享秘密大小",
            ],
        ],
        [3.0, 6.0, 6.5],
    )
    py = _ratio_summary(results, "python")
    wasm_no_rng = _ratio_summary(results, "wasm", {"verify", "decaps"})
    rng_us = results["python"]["systemRandom"]["stats"]["median"]
    doc.add_paragraph("主要結果（三個平台都以平均比較，理由見第 5 章）：")
    _bullets(
        doc,
        [
            "大小：所有實測的金鑰、簽章與密文大小都與規格書一致（第 4 章）；"
            "Falcon 的簽章長度每次不同，第 4 章列出其分布。",
            f"Python（liboqs-python 呼叫原生 liboqs）的時間為原生 C 的 {py[0]:.2f}–{py[2]:.2f} 倍"
            f"（中位數 {py[1]:.2f} 倍），兩者幾乎相同：Python 呼叫的就是同一份編譯好的 liboqs，"
            "呼叫 C 函式庫的額外開銷相對於運算時間很小。兩個平台的量測方式不同（Python 逐次計時、原生 C 工具連續執行），"
            "比值略低於 1 的項目屬於這類量測誤差。",
            f"WASM（Chrome）在不需要亂數的運算（驗章、解封裝）為原生 C 的 "
            f"{wasm_no_rng[0]:.2f}–{wasm_no_rng[2]:.2f} 倍（中位數 {wasm_no_rng[1]:.2f} 倍），兩者相當接近："
            "liboqs 在 Windows 上只對 Falcon 編入 AVX2 實作（ML-DSA、ML-KEM 的 AVX2 版本只在 Linux、macOS 編入），"
            "所以 ML-DSA、ML-KEM 的原生 C 與 WASM 執行的都是可攜式 C 程式碼；Falcon 則差距明顯（第 7 章）。",
            f"亂數成本：在這台電腦上，本專案的 liboqs（MinGW 編譯）每次取系統亂數約需 {fmt_us(rng_us)} µs。"
            "需要亂數的運算（金鑰產生、簽章、封裝）在 Python 與原生 C 都包含這段時間，"
            "因此部分運算的 WASM 數據反而較快；第 7 章說明原因，並列出扣除取亂數時間後的估算值。",
        ],
    )


def chapter_environment(doc: Document, results: dict[str, dict[str, Any]]) -> None:
    """第 2 章：測試環境（程式語言、執行平台、函式庫、編譯器、硬體與量測方式）。"""
    doc.add_heading("2. 測試環境", level=1)
    doc.add_paragraph(
        "三個平台在同一台電腦上量測；量測時接上電源、電源模式設為最佳效能，並關閉其他程式。"
    )
    env = {key: results[key]["environment"] for key, _ in PLATFORMS}
    cfg = {key: results[key]["config"] for key, _ in PLATFORMS}
    wasm_env = env["wasm"]
    # 同一台電腦的 QueryPerformanceCounter 頻率，由原生 C 平台記錄（決策 A4）
    qpc_hz = cfg["native"].get("qpcFrequencyHz")
    method = {
        "python": f"每項操作暖機 {cfg['python']['warmup']} 次、量測 {cfg['python']['runs']} 次，每次單獨計時",
        "wasm": f"每項操作暖機 {cfg['wasm']['warmup']} 次、量測 {cfg['wasm']['runs']} 次，每次單獨計時",
        "native": f"liboqs 官方工具，每項操作連續執行約 {cfg['native']['durationSecondsPerOperation']} 秒",
    }
    timer = {
        "python": "time.perf_counter_ns（Windows 上即 QueryPerformanceCounter"
        + (f"，解析度 {1e6 / qpc_hz:.1f} µs）" if qpc_hz else "）"),
        "wasm": f"performance.now()，實測解析度約 {wasm_env.get('timerResolutionUs', 0):.1f} µs"
        f"（跨來源隔離：{'已啟用' if wasm_env.get('crossOriginIsolated') else '未啟用'}）",
        "native": "QueryPerformanceCounter（工具的 cycles 欄位，換算為 µs，見第 8 章）",
    }
    message = {key: f"{cfg[key]['messageBytes']} bytes" for key, _ in PLATFORMS}
    rows = [
        ["程式語言", *[env[k]["language"] for k, _ in PLATFORMS]],
        ["執行環境", *[env[k]["runtime"] for k, _ in PLATFORMS]],
        ["密碼函式庫", *[env[k]["library"] for k, _ in PLATFORMS]],
        ["編譯器", *[env[k]["compiler"] for k, _ in PLATFORMS]],
        ["CPU", *[env[k]["cpu"] for k, _ in PLATFORMS]],
        ["作業系統", *[env[k]["os"] for k, _ in PLATFORMS]],
        ["量測方式", *[method[k] for k, _ in PLATFORMS]],
        ["計時器", *[timer[k] for k, _ in PLATFORMS]],
        ["簽章訊息長度", *[message[k] for k, _ in PLATFORMS]],
        ["量測時間（UTC）", *[results[k]["measuredAt"] for k, _ in PLATFORMS]],
    ]
    _table(doc, ["項目", *[name for _, name in PLATFORMS]], rows, [2.6, 4.4, 4.4, 4.4])


def chapter_parameters(doc: Document) -> None:
    """第 3 章：參數表（規格值，附出處）。"""
    doc.add_heading("3. 參數表", level=1)
    doc.add_paragraph(
        "下表為規格書所訂的參數與大小（單位 bytes）。Falcon 的簽章長度不固定，表中為上限。"
    )
    rows = []
    for alg in algorithms():
        sizes = alg["sizes"]
        params = "、".join(f"{k} = {v}" for k, v in alg["params"])
        if alg["kind"] == "sig":
            kind = "數位簽章"
            third = f"簽章 {sizes['signature']:,}" + (
                "（上限）" if not alg["signatureLengthFixed"] else ""
            )
        else:
            kind = "金鑰封裝"
            third = f"密文 {sizes['ciphertext']:,}；共享秘密 {sizes['sharedSecret']}"
        rows.append(
            [
                alg["label"],
                kind,
                str(alg["nistLevel"]),
                params,
                f"{sizes['publicKey']:,}",
                f"{sizes['privateKey']:,}",
                third,
                alg["source"],
            ]
        )
    _table(
        doc,
        [
            "演算法",
            "類型",
            "NIST 安全等級",
            "參數",
            "公鑰／ek",
            "私鑰／dk",
            "簽章／密文",
            "出處",
        ],
        rows,
        [2.2, 1.5, 1.3, 3.6, 1.4, 1.4, 2.2, 3.4],
    )
    padded = load_spec()["falconPadded"]
    doc.add_paragraph(
        "Falcon 另有固定長度（padded）格式："
        + "；".join(
            f"{p['label']} 簽章固定 {p['signatureBytes']:,} bytes" for p in padded
        )
        + f"（出處：{padded[0]['source']}）。本報告的時間數據使用不補滿（compressed）格式，與本專案實際使用的格式相同。"
    )


def chapter_sizes(doc: Document, results: dict[str, dict[str, Any]]) -> None:
    """第 4 章：金鑰、簽章與密文的實測大小（Python 與 WASM 兩個平台實際產生的 bytes 長度）。"""
    doc.add_heading("4. 金鑰、簽章與密文的實測大小", level=1)
    doc.add_paragraph(
        "單位 bytes。Python 的實測值為程式實際產生的資料長度；WASM 的金鑰、密文與共享秘密大小取自 liboqs "
        "回報的長度（liboqs 的 C 介面以這些固定長度輸出），簽章長度為實際產生的長度。原生 C 工具不輸出大小，"
        "故只列 Python 與 WASM。"
    )
    item_names = {
        "publicKey": "公鑰／ek",
        "privateKey": "私鑰／dk",
        "signature": "簽章（實測最大）",
        "ciphertext": "密文",
        "sharedSecret": "共享秘密",
    }
    rows = []
    for alg in algorithms():
        for item, spec_value in alg["sizes"].items():
            py = results["python"]["algorithms"][alg["label"]]["sizes"][item]
            wa = results["wasm"]["algorithms"][alg["label"]]["sizes"][item]
            if item == "signature" and not alg["signatureLengthFixed"]:
                ok = py <= spec_value and wa <= spec_value
                spec_text = f"≤ {spec_value:,}"
            else:
                ok = py == spec_value == wa
                spec_text = f"{spec_value:,}"
            rows.append(
                [
                    alg["label"],
                    item_names[item],
                    spec_text,
                    f"{py:,}",
                    f"{wa:,}",
                    "是" if ok else "否",
                ]
            )
    _table(
        doc,
        ["演算法", "項目", "規格值", "Python 實測", "WASM 實測", "符合規格"],
        rows,
        [2.6, 3.2, 2.2, 2.4, 2.4, 1.8],
    )

    doc.add_paragraph(
        f"Falcon 簽章長度分布（Python {results['python']['config']['runs']:,} 次、"
        f"WASM {results['wasm']['config']['runs']:,} 次簽章；不補滿格式的長度每次不同）："
    )
    rows = []
    for alg in algorithms("sig"):
        if alg["signatureLengthFixed"]:
            continue
        for key, name in PLATFORMS[:2]:
            dist = results[key]["algorithms"][alg["label"]]["signatureLength"]
            rows.append(
                [
                    alg["label"],
                    name,
                    f"{dist['min']:,}",
                    f"{dist['mean']:,.1f}",
                    f"{dist['max']:,}",
                    f"{alg['sizes']['signature']:,}",
                ]
            )
    _table(
        doc,
        ["演算法", "平台", "最小", "平均", "最大", "規格上限"],
        rows,
        [2.6, 3.4, 2.0, 2.0, 2.0, 2.4],
    )


def chapter_timing(doc: Document, results: dict[str, dict[str, Any]]) -> None:
    """第 5 章：時間數據。先列三平台比較表，再列各平台的完整統計。"""
    doc.add_heading("5. 時間數據", level=1)
    doc.add_paragraph(
        "單位 µs（微秒，百萬分之一秒）。比較表三個平台都取平均：WASM 的計時器解析度約 5 µs，"
        "中位數會被量化成 5 的倍數，平均受影響較小；原生 C 的官方工具也只提供平均（見第 8 章）。"
        "各平台的中位數與 p95 列在 5.2–5.4 節。「加密時間」對應簽章或封裝，「解密時間」對應驗章或解封裝（見第 1 章）。"
    )
    doc.add_heading("5.1 三平台比較", level=2)
    rows = []
    for alg in algorithms():
        for op in OPERATIONS[alg["kind"]]:
            row = [alg["label"], OPERATION_NAMES[op]]
            for key, _ in PLATFORMS:
                stats = results[key]["algorithms"][alg["label"]]["operations"][op]
                row.append(fmt_us(representative_us(key, stats)))
            rows.append(row)
    _table(
        doc,
        ["演算法", "操作", "Python 平均", "WASM 平均", "原生 C 平均"],
        rows,
        [2.6, 3.6, 2.8, 2.8, 2.8],
    )

    for index, (key, name) in enumerate(PLATFORMS[:2], start=2):
        doc.add_heading(f"5.{index} {name} 完整統計", level=2)
        rows = []
        for alg in algorithms():
            for op in OPERATIONS[alg["kind"]]:
                s = results[key]["algorithms"][alg["label"]]["operations"][op]
                rows.append(
                    [
                        alg["label"],
                        OPERATION_NAMES[op],
                        fmt_us(s["median"]),
                        fmt_us(s["mean"]),
                        fmt_us(s["stdev"]),
                        fmt_us(s["p95"]),
                        fmt_us(s["min"]),
                        fmt_us(s["max"]),
                    ]
                )
        _table(
            doc,
            ["演算法", "操作", "中位數", "平均", "標準差", "p95", "最小", "最大"],
            rows,
            [2.4, 3.4, 1.7, 1.7, 1.7, 1.7, 1.7, 1.7],
        )

    doc.add_heading(f"5.4 {PLATFORMS[2][1]} 完整統計", level=2)
    doc.add_paragraph(
        "liboqs 官方工具在固定時間內反覆執行同一運算。平均與標準差（母體）由 QueryPerformanceCounter 換算；"
        "「工具平均」是工具以總時間除以次數得到的平均，用來交叉核對；中位數與 p95 工具不提供，標為「—」。"
    )
    rows = []
    for alg in algorithms():
        for op in OPERATIONS[alg["kind"]]:
            s = results["native"]["algorithms"][alg["label"]]["operations"][op]
            rows.append(
                [
                    alg["label"],
                    OPERATION_NAMES[op],
                    fmt_us(s["qpcMeanUs"]),
                    fmt_us(s["qpcStdevUs"]),
                    fmt_us(s["meanUs"]),
                    "—",
                    "—",
                    f"{s['iterations']:,}",
                ]
            )
    _table(
        doc,
        ["演算法", "操作", "平均", "標準差", "工具平均", "中位數", "p95", "執行次數"],
        rows,
        [2.4, 3.4, 1.7, 1.7, 1.7, 1.5, 1.5, 1.9],
    )


def _draw_chart(results: dict[str, dict[str, Any]], kind: str, path: Path) -> None:
    """畫一張水平分組長條圖：每列是「演算法 + 操作」，三條長條是三個平台，時間軸用對數刻度。

    為什麼用對數刻度：同一張圖裡 ML-KEM 約數十 µs、Falcon 金鑰產生約數千至數萬 µs，線性刻度會讓小值看不見。
    圖中文字用英文，避免在沒有中文字型的環境（CI）缺字；中文說明放在 Word 的圖說。
    """
    labels: list[str] = []
    values: dict[str, list[float]] = {key: [] for key, _ in PLATFORMS}
    for alg in algorithms(kind):
        for op in OPERATIONS[kind]:
            labels.append(f"{alg['label']} {CHART_OPS[op]}")
            for key, _ in PLATFORMS:
                stats = results[key]["algorithms"][alg["label"]]["operations"][op]
                values[key].append(representative_us(key, stats))
    rows = len(labels)
    bar = 0.26
    fig, ax = plt.subplots(figsize=(7.2, 0.42 * rows + 1.4))
    for index, (key, _) in enumerate(PLATFORMS):
        positions = [r + (index - 1) * bar for r in range(rows)]
        ax.barh(
            positions,
            values[key],
            height=bar * 0.9,
            color=PLATFORM_COLORS[key],
            label=CHART_LABELS[key],
            zorder=2,
        )
    ax.set_yticks(range(rows))
    ax.set_yticklabels(labels, fontsize=8)
    ax.invert_yaxis()  # 第一個演算法放最上面，與表格順序一致
    ax.set_xscale("log")
    # 刻度標成一般數字（10、20、50、100…），不用 10 的次方表示法，方便閱讀
    ax.xaxis.set_major_locator(LogLocator(base=10, subs=(1.0, 2.0, 5.0)))
    ax.xaxis.set_major_formatter(FuncFormatter(lambda value, _pos: f"{value:,.0f}"))
    ax.xaxis.set_minor_formatter(NullFormatter())
    ax.set_xlabel("Time (µs, log scale, mean of each platform)", fontsize=8)
    ax.grid(axis="x", which="major", color="#dddddd", linewidth=0.6, zorder=0)
    for spine in ["top", "right"]:
        ax.spines[spine].set_visible(False)
    ax.tick_params(axis="x", labelsize=8)
    # 圖例放在圖的上方，避免蓋住長條
    ax.legend(
        fontsize=8, loc="lower left", bbox_to_anchor=(0, 1.0), ncol=3, frameon=False
    )
    fig.tight_layout()
    fig.savefig(path, dpi=200)
    plt.close(fig)


def chapter_charts(
    doc: Document, results: dict[str, dict[str, Any]], output_dir: Path
) -> None:
    """第 6 章：長條圖（數位簽章一張、金鑰封裝一張）。"""
    doc.add_heading("6. 長條圖", level=1)
    doc.add_paragraph(
        "時間軸為對數刻度（相同的距離代表相同的倍數），才能把數十 µs 與數萬 µs 的運算放在同一張圖。"
        "精確數值見第 5 章的表格。"
    )
    for kind, caption in [
        ("sig", "圖 1　數位簽章（ML-DSA、Falcon）的金鑰產生、簽章、驗章時間"),
        ("kem", "圖 2　金鑰封裝（ML-KEM）的金鑰產生、封裝、解封裝時間"),
    ]:
        path = output_dir / f"chart-{kind}.png"
        _draw_chart(results, kind, path)
        doc.add_picture(str(path), width=Cm(16))
        doc.paragraphs[-1].alignment = WD_ALIGN_PARAGRAPH.CENTER
        doc.add_paragraph(
            caption, style="Caption"
        ).alignment = WD_ALIGN_PARAGRAPH.CENTER


def chapter_observations(doc: Document, results: dict[str, dict[str, Any]]) -> None:
    """第 7 章：觀察與限制。觀察的數字由量測結果計算，限制為固定說明。"""
    doc.add_heading("7. 觀察與限制", level=1)

    def native(label: str, op: str) -> float:
        return results["native"]["algorithms"][label]["operations"][op]["qpcMeanUs"]

    rng = results["python"]["systemRandom"]
    rng_us = rng["stats"]["median"]

    def without_rng(label: str, op: str) -> float:
        """原生 C 平均扣除取亂數時間的估算值（次數 × 單次取亂數中位數）。"""
        return native(label, op) - rng_calls(label, op) * rng_us

    doc.add_paragraph(
        "觀察（以原生 C 的平均為準；括號內為扣除取亂數時間後的估算，估算方式見本章後段）："
    )
    _bullets(
        doc,
        [
            f"Falcon-512 金鑰產生約 {fmt_us(native('Falcon-512', 'keygen'))} µs，為 ML-DSA-44 的 "
            f"{native('Falcon-512', 'keygen') / native('ML-DSA-44', 'keygen'):.0f} 倍"
            f"（扣除取亂數後約 {without_rng('Falcon-512', 'keygen') / without_rng('ML-DSA-44', 'keygen'):.0f} 倍）；"
            "Falcon 的金鑰產生需要求解 NTRU 方程式（含浮點 FFT 運算），是它主要的成本。",
            f"驗章方面，Falcon-512 約 {fmt_us(native('Falcon-512', 'verify'))} µs、ML-DSA-44 約 "
            f"{fmt_us(native('ML-DSA-44', 'verify'))} µs；在 FIDO2 登入時由伺服器（RP）執行的就是驗章。",
            f"ML-KEM-768 的封裝約 {fmt_us(native('ML-KEM-768', 'encaps'))} µs"
            f"（其中約 {fmt_us(rng_us)} µs 是取亂數，扣除後約 {fmt_us(without_rng('ML-KEM-768', 'encaps'))} µs）、"
            f"解封裝約 {fmt_us(native('ML-KEM-768', 'decaps'))} µs（不取亂數）。",
        ],
    )

    def wasm_ratio(label: str, op: str) -> float:
        wasm = representative_us(
            "wasm", results["wasm"]["algorithms"][label]["operations"][op]
        )
        return wasm / native(label, op)

    def wasm_ratio_without_rng(label: str, op: str) -> float:
        wasm = representative_us(
            "wasm", results["wasm"]["algorithms"][label]["operations"][op]
        )
        return wasm / without_rng(label, op)

    doc.add_paragraph("WASM 的 Falcon 簽章特別慢：")
    _bullets(
        doc,
        [
            f"Falcon-512 簽章在 WASM 為原生 C 的 {wasm_ratio('Falcon-512', 'sign'):.1f} 倍、"
            f"Falcon-1024 為 {wasm_ratio('Falcon-1024', 'sign'):.1f} 倍，差距遠大於其他運算。"
            f"原生 C 的 Falcon 簽章每次取 2 次亂數（約 {fmt_us(2 * rng_us)} µs），WASM 不受此影響；"
            f"扣除後估算，運算本身的差距約為 {wasm_ratio_without_rng('Falcon-512', 'sign'):.1f} 倍與 "
            f"{wasm_ratio_without_rng('Falcon-1024', 'sign'):.1f} 倍。",
            "原因：Falcon 簽章大量使用浮點運算。liboqs 的可攜式 Falcon 實作（PQClean 的 clean 版本，fpr.h 中 "
            "typedef uint64_t fpr）以整數運算模擬浮點數，WASM 只能使用這個版本；原生 C 在支援 AVX2 的 CPU 上"
            "使用 AVX2 版本，直接以硬體浮點運算（fpr.h 中為 double）。",
        ],
    )
    doc.add_paragraph("亂數成本對數據的影響：")
    _bullets(
        doc,
        [
            f"實測 liboqs 的 OQS_randombytes 每次取 {rng['bytes']} bytes 的中位數為 "
            f"{fmt_us(rng['stats']['median'])} µs（Python 平台量測 {rng['stats']['n']:,} 次）。",
            "原因：liboqs 只有在以 MSVC 編譯時才使用 BCryptGenRandom"
            "（liboqs src/common/CMakeLists.txt 的 OQS_HAVE_BCRYPT）；本專案在 Windows 上以 MinGW 編譯，"
            "改走 CryptAcquireContext + CryptGenRandom 的舊路徑，每次呼叫都重新取得密碼服務提供者，成本明顯。"
            "Python 與原生 C 平台使用相同的編譯方式，都受影響。",
            "受影響的運算：金鑰產生、簽章、ML-KEM 封裝；各運算取亂數的次數依 liboqs 原始碼列在下表"
            "（Falcon 簽章取 nonce 與種子共 2 次，其餘 1 次）。驗章與解封裝不需要亂數，不受影響。",
            "WASM 的亂數由瀏覽器的 crypto.getRandomValues 提供，不受影響，因此下列運算 WASM 的平均反而比原生 C 快："
            + _wasm_faster_text(results)
            + "。",
            "這是本專案目前在 Windows 上的實際效能；若改以 MSVC 編譯 liboqs，這些運算可望明顯變快"
            "（已列為後續待辦，本報告未量測）。",
        ],
    )
    doc.add_paragraph(
        "下表估算扣除取亂數時間後的原生 C 運算時間：亂數時間 = 取亂數次數 × 單次取亂數的中位數"
        f"（{fmt_us(rng_us)} µs）。單次取亂數的時間在 Python 平台量測，含少量 Python 呼叫 C 的額外開銷，"
        "因此這是估算值，只用來說明亂數成本的比重，不是另一次量測。"
    )
    rows = []
    for alg in algorithms():
        for op in OPERATIONS[alg["kind"]]:
            calls = rng_calls(alg["label"], op)
            if not calls:
                continue
            rows.append(
                [
                    alg["label"],
                    OPERATION_NAMES[op],
                    fmt_us(native(alg["label"], op)),
                    str(calls),
                    fmt_us(calls * rng_us),
                    fmt_us(without_rng(alg["label"], op)),
                ]
            )
    _table(
        doc,
        [
            "演算法",
            "操作",
            "原生 C 平均",
            "取亂數次數",
            "亂數時間（估算）",
            "扣除亂數後（估算）",
        ],
        rows,
        [2.4, 3.4, 2.2, 2.0, 2.6, 2.8],
    )
    doc.add_paragraph("限制：")
    _bullets(
        doc,
        [
            "FIPS 206（FN-DSA）尚未公布。本報告的 Falcon 為 Round 3 規格 v1.2 的實作（liboqs 0.16.0），"
            "正式標準發布後，金鑰與簽章格式可能不同，數據需要重新量測。",
            "所有數據來自同一台筆記型電腦（見第 2 章）；不同 CPU、作業系統或電源設定下的絕對數值會不同，"
            "但平台之間的相對關係可作參考。",
            "liboqs 的 ML-DSA、ML-KEM AVX2 實作只在 Linux、macOS 編入（liboqs .CMake/alg_support.cmake）；"
            "在 Linux 上量測時，這兩個演算法的原生 C 與 Python 數據預期會更快，本報告的 Windows 數據未反映這一點。",
            "WASM 版本未啟用 WASM SIMD，也無法使用 AVX2。瀏覽器的計時器解析度較低（第 2 章列出實測值），"
            "WASM 的單次時間、中位數與 p95 都被量化成解析度的倍數，數十 µs 的運算誤差可達一至兩成；"
            "比較表與倍數因此改用平均，平均受量化影響較小，但仍不如另兩個平台精確。",
            "原生 C 使用 liboqs 官方工具：簽章訊息為 50 bytes（另兩個平台為 32 bytes，對時間影響很小）；"
            "工具以固定時間反覆執行，沒有中位數與 p95。",
            "Python 平台的時間包含 Python 呼叫 C 函式庫（ctypes）的額外開銷，反映的是實際應用程式中的使用成本。",
            "時間量測未包含網路傳輸、WebAuthn 流程或使用者驗證（Windows Hello）等系統層面的時間。",
        ],
    )


def chapter_appendix(doc: Document, results: dict[str, dict[str, Any]]) -> None:
    """第 8 章：附錄，量測方法與重現步驟。"""
    doc.add_heading("8. 附錄：量測方法與重現步驟", level=1)
    qpc = results["native"]["config"].get("qpcFrequencyHz")
    py_cfg = results["python"]["config"]
    seconds = results["native"]["config"]["durationSecondsPerOperation"]
    _bullets(
        doc,
        [
            f"Python 與 WASM：每項操作先暖機 {py_cfg['warmup']:,} 次（不計入），再量測 {py_cfg['runs']:,} 次，每次單獨計時。"
            "金鑰產生每次產生新的金鑰；簽章每次簽一則新的 32 bytes 隨機訊息；驗章逐一驗證這些簽章；"
            "封裝每次對同一把 ek 封裝；解封裝逐一解開這些密文。",
            "正確性檢查：每個被計時的簽章都必須驗章成功，每次解封裝取回的共享秘密都必須等於封裝時的共享秘密，"
            "否則程式中止，確保計時的是正確的運算。",
            "統計定義：中位數；平均；樣本標準差（除以 n−1）；p95 採 nearest-rank（排序後第 ⌈0.95·n⌉ 個）。",
            f"原生 C：liboqs 0.16.0 的 tests/speed_sig 與 tests/speed_kem，每項操作執行約 {seconds} 秒。在 Windows 上，"
            "工具的「Time (us)」欄以 GetSystemTime 計時（精度 1 ms），而「CPU cycles」欄實為 QueryPerformanceCounter 的計數；"
            f"本報告以計數 ÷ 頻率（{qpc:,} Hz）換算 µs。"
            if qpc
            else "原生 C：liboqs 0.16.0 的 tests/speed_sig 與 tests/speed_kem。",
            "數字格式：時間以 µs 表示，保留一位小數，千分位加逗號；大小以 bytes 表示。",
            "交叉驗證：WASM 產生的簽章與密文交由原生 liboqs 驗章與解封裝，確認兩者執行的是同一套演算法；"
            "所有實測大小與規格值的一致性由自動化測試檢查。",
        ],
    )
    doc.add_paragraph("重現步驟（於專案根目錄執行，詳見 benchmark/README.md）：")
    for command in [
        "uv run python -m benchmark.python.bench",
        "powershell -File benchmark\\native\\build-and-run.ps1",
        "bun benchmark/wasm/serve.ts（再以 Chrome 開啟 http://localhost:8787 並按「開始量測」）",
        "uv run python -m benchmark.report.make_report",
    ]:
        doc.add_paragraph(command, style="List Number")
    doc.add_paragraph("參考資料：")
    _bullets(
        doc,
        [
            "NIST FIPS 203, Module-Lattice-Based Key-Encapsulation Mechanism Standard（2024）",
            "NIST FIPS 204, Module-Lattice-Based Digital Signature Standard（2024）",
            "Falcon: Fast-Fourier Lattice-based Compact Signatures over NTRU, Specification v1.2（2020-10-01）",
            "Open Quantum Safe, liboqs 0.16.0（https://github.com/open-quantum-safe/liboqs）",
        ],
    )


def build_report(results_dir: Path, output_dir: Path) -> Path:
    """產生完整報告。

    輸入：量測結果資料夾（含 python.json、wasm.json、native.json）、輸出資料夾。
    輸出：產生的 Word 文件路徑（圖檔也放在輸出資料夾）。
    """
    results = load_results(results_dir)
    output_dir.mkdir(parents=True, exist_ok=True)
    doc = Document()
    _set_fonts(doc)
    for section in doc.sections:
        section.left_margin = section.right_margin = Cm(2.0)
    doc.add_heading("後量子密碼演算法參數與效能量測報告", level=0)
    doc.add_paragraph(
        "ML-DSA（Dilithium）、Falcon、ML-KEM（Kyber）｜liboqs 0.16.0｜Python、WebAssembly、C 三平台"
    )
    chapter_summary(doc, results)
    chapter_environment(doc, results)
    chapter_parameters(doc)
    chapter_sizes(doc, results)
    chapter_timing(doc, results)
    chapter_charts(doc, results, output_dir)
    chapter_observations(doc, results)
    chapter_appendix(doc, results)
    output = output_dir / REPORT_NAME
    doc.save(str(output))
    return output


def main() -> None:
    """命令列進入點。"""
    parser = argparse.ArgumentParser(description="產生後量子演算法量測報告（Word）")
    parser.add_argument("--results", type=Path, default=Path("benchmark/results"))
    parser.add_argument("--out", type=Path, default=Path("benchmark/report/output"))
    args = parser.parse_args()
    print(f"已產生 {build_report(args.results, args.out)}")


if __name__ == "__main__":
    main()
