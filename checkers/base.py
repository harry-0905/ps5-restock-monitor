from __future__ import annotations

import json
import re
from abc import ABC, abstractmethod
from dataclasses import dataclass
from typing import Any

import requests


DEFAULT_USER_AGENT = (
    "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) "
    "AppleWebKit/537.36 (KHTML, like Gecko) "
    "Chrome/131.0.0.0 Safari/537.36"
)

_JSON_LD_PATTERN = re.compile(
    r'<script[^>]*type=["\']application/ld\+json["\'][^>]*>(.*?)</script>',
    re.S | re.I,
)


def parse_price(value: Any) -> int | None:
    """將價格欄位（字串/數字，含千分位或小數點）轉為整數新台幣。"""
    if value is None or isinstance(value, bool):
        return None
    if isinstance(value, (int, float)):
        price_int = int(round(value))
        return price_int if price_int > 0 else None

    cleaned = re.sub(r"[^\d.]", "", str(value))
    if not cleaned:
        return None
    try:
        price_int = int(round(float(cleaned)))
        return price_int if price_int > 0 else None
    except ValueError:
        return None


def extract_json_ld_objects(html: str) -> list[dict[str, Any]]:
    """從 HTML 頁面擷取所有可解析的 JSON-LD 物件（展平頂層 list 與 @graph）。"""
    results: list[dict[str, Any]] = []
    for raw_block in _JSON_LD_PATTERN.findall(html):
        block = raw_block.strip()
        if not block:
            continue
        try:
            data = json.loads(block)
        except json.JSONDecodeError:
            continue

        stack: list[Any] = [data]
        while stack:
            node = stack.pop(0)
            if isinstance(node, list):
                stack.extend(node)
            elif isinstance(node, dict):
                results.append(node)
                graph = node.get("@graph")
                if isinstance(graph, list):
                    stack.extend(graph)
    return results


def find_product_offer_from_json_ld(html: str) -> tuple[int | None, str | None]:
    """
    從頁面的 Schema.org JSON-LD 尋找 Product 對應的 (price, availability)。
    """
    for obj in extract_json_ld_objects(html):
        obj_type = obj.get("@type")
        is_product = obj_type == "Product" or (isinstance(obj_type, list) and "Product" in obj_type)
        if not is_product:
            continue

        offers = obj.get("offers")
        if isinstance(offers, list):
            offers = offers[0] if offers else None
        if not isinstance(offers, dict):
            continue

        price = parse_price(offers.get("price") or offers.get("lowPrice") or offers.get("highPrice"))
        availability = str(offers.get("availability") or "").strip() or None
        return price, availability

    return None, None


@dataclass
class StockCheckResult:
    """單一商品的庫存檢查結果。"""

    state_key: str
    product_id: str
    name: str
    platform: str
    in_stock: bool
    price: int | None
    url: str
    qty: int | None = None
    status_detail: str = ""


class BaseChecker(ABC):
    """各電商平台庫存檢查器的共用基底類別。"""

    platform_name: str = ""
    display_name: str = ""

    def __init__(self, timeout: float = 15.0, user_agent: str = DEFAULT_USER_AGENT) -> None:
        self.timeout = timeout
        self.user_agent = user_agent

    def _create_html_session(self, referer: str | None = None) -> requests.Session:
        session = requests.Session()
        headers = {
            "User-Agent": self.user_agent,
            "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
            "Accept-Language": "zh-TW,zh;q=0.9,en-US;q=0.8,en;q=0.7",
        }
        if referer:
            headers["Referer"] = referer
        session.headers.update(headers)
        return session

    @abstractmethod
    def check(self, product_config: dict[str, Any]) -> StockCheckResult:
        """根據 config.json 中的商品設定檢查庫存狀態。"""
        raise NotImplementedError
