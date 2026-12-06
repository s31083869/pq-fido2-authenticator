"""liboqs 版本一致的測試（Day 12 T5）。

依據：Day 12 的決策 Q2（Decision Log 第 69 條）：Python 端升級為原生 liboqs 0.16.0 + liboqs-python 0.16.0.2；
liboqs-python 自己在兩者主次版本不同時只會發出警告（oqs.py 的版本檢查），不會失敗，
所以由這個測試把「版本不一致」與「沒有照決策升級」變成測試失敗。
版本號同時寫在 pyproject.toml、uv.lock、docker/Dockerfile、scripts/setup-windows.ps1 與 CI，
之後升級時要一起改，並修改這裡的 EXPECTED_MAJOR_MINOR（需經使用者同意，CLAUDE.md「已核准的測試不能被改弱」）。
"""

from __future__ import annotations

import importlib.metadata

import oqs

# 預期的主次版本，取自 Day 12 的決策 Q2，不是從程式輸出抄來
EXPECTED_MAJOR_MINOR = (0, 16)


def _major_minor(version: str) -> tuple[int, int]:
    """把 "0.16.0"、"0.16.0.2" 這類版本字串轉成 (主版本, 次版本)。"""
    major, minor = version.split(".")[:2]
    return int(major), int(minor)


def test_native_liboqs_matches_decided_version() -> None:
    """T5：載入的原生 liboqs（oqs.oqs_version()）是決策指定的 0.16。"""
    assert _major_minor(oqs.oqs_version()) == EXPECTED_MAJOR_MINOR


def test_liboqs_python_matches_native_liboqs() -> None:
    """T5：liboqs-python 套件的主次版本和原生 liboqs 相同，也等於決策指定的 0.16。"""
    package_version = importlib.metadata.version("liboqs-python")

    assert _major_minor(package_version) == EXPECTED_MAJOR_MINOR
    assert _major_minor(package_version) == _major_minor(oqs.oqs_version())
