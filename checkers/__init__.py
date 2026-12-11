from __future__ import annotations

from checkers.acergaming import AcerGamingChecker
from checkers.bahamut import BahamutChecker
from checkers.base import BaseChecker, StockCheckResult
from checkers.myfone import MyfoneChecker
from checkers.pchome import PChomeChecker
from checkers.sony import SonyStoreChecker
from checkers.yahoo import YahooBuyChecker

CHECKER_REGISTRY: dict[str, type[BaseChecker]] = {
    "pchome": PChomeChecker,
    "pchome24h": PChomeChecker,
    "acergaming": AcerGamingChecker,
    "acer": AcerGamingChecker,
    "sony": SonyStoreChecker,
    "sonystore": SonyStoreChecker,
    "bahamut": BahamutChecker,
    "gamer": BahamutChecker,
    "yahoo": YahooBuyChecker,
    "yahoobuy": YahooBuyChecker,
    "myfone": MyfoneChecker,
}


def get_checker(platform: str) -> BaseChecker:
    """依據平台名稱取得對應的庫存檢查器實例。"""
    key = (platform or "").strip().lower()
    checker_cls = CHECKER_REGISTRY.get(key)
    if checker_cls is None:
        supported = ", ".join(sorted(CHECKER_REGISTRY.keys()))
        raise ValueError(f"不支援的電商平台：'{platform}'（目前支援：{supported}）")
    return checker_cls()


__all__ = [
    "AcerGamingChecker",
    "BahamutChecker",
    "BaseChecker",
    "MyfoneChecker",
    "PChomeChecker",
    "SonyStoreChecker",
    "StockCheckResult",
    "YahooBuyChecker",
    "CHECKER_REGISTRY",
    "get_checker",
]
