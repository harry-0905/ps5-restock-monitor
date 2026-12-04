from __future__ import annotations

import re
from typing import Any

from checkers.base import (
    BaseChecker,
    DEFAULT_USER_AGENT,
    StockCheckResult,
    extract_json_ld_objects,
    parse_price,
)


class AcerGamingChecker(BaseChecker):
    """宏碁遊戲官方線上商店（acergaming.com）庫存檢查器。"""

    platform_name = "acergaming"
    display_name = "宏碁遊戲官方線上商店"

    PRODUCT_PAGE_URL = "https://www.acergaming.com/product/detail/{product_id}"

    _URL_PATTERN = re.compile(r"/product/detail/([A-Za-z0-9._-]+)")
    _MAIN_QTY_PATTERN = re.compile(r'<main\b[^>]*\bdata-qty=["\'](\d+)["\']', re.I)
    _PRICE_ATTR_PATTERN = re.compile(r'\bprice=["\']([\d,]+)["\']', re.I)

    def __init__(self, timeout: float = 15.0, user_agent: str = DEFAULT_USER_AGENT) -> None:
        super().__init__(timeout=timeout, user_agent=user_agent)
        self.session = self._create_html_session(referer="https://www.acergaming.com/")

    @classmethod
    def resolve_product_id(cls, product_config: dict[str, Any]) -> str:
        raw_id = (product_config.get("product_id") or "").strip()
        raw_url = (product_config.get("url") or "").strip()

        if not raw_id and raw_url:
            match = cls._URL_PATTERN.search(raw_url)
            if match:
                raw_id = match.group(1)

        if not raw_id:
            raise ValueError("宏碁遊戲商品設定必須包含有效的 `product_id` 或商品 `url`。")
        return raw_id

    @classmethod
    def _extract_price(cls, html: str) -> int | None:
        # 1. 優先從 HTML 商品價格屬性擷取（例如 price="20,180"）
        price_match = cls._PRICE_ATTR_PATTERN.search(html)
        if price_match:
            parsed = parse_price(price_match.group(1))
            if parsed is not None:
                return parsed

        # 2. 備援：從頁面 JSON-LD 的 offers.lowPrice / price 擷取
        for obj in extract_json_ld_objects(html):
            offers = obj.get("offers")
            if isinstance(offers, dict):
                parsed = parse_price(offers.get("lowPrice") or offers.get("price"))
                if parsed is not None:
                    return parsed
        return None

    def check(self, product_config: dict[str, Any]) -> StockCheckResult:
        product_id = self.resolve_product_id(product_config)
        product_url = (product_config.get("url") or "").strip() or self.PRODUCT_PAGE_URL.format(
            product_id=product_id
        )
        product_name = (product_config.get("name") or "").strip() or product_id

        response = self.session.get(product_url, timeout=self.timeout)
        response.raise_for_status()
        html = response.text

        qty_match = self._MAIN_QTY_PATTERN.search(html)
        if not qty_match:
            raise ValueError(f"無法從宏碁遊戲商品頁面解析 data-qty 庫存屬性（ID: {product_id}）")

        qty = int(qty_match.group(1))
        in_stock = qty > 0
        price = self._extract_price(html)

        return StockCheckResult(
            state_key=f"{self.platform_name}:{product_id}",
            product_id=product_id,
            name=product_name,
            platform=self.display_name,
            in_stock=in_stock,
            price=price,
            url=product_url,
            qty=qty,
            status_detail=f"data-qty={qty}",
        )
