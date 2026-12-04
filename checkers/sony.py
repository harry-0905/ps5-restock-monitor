from __future__ import annotations

import re
from typing import Any

from checkers.base import (
    BaseChecker,
    DEFAULT_USER_AGENT,
    StockCheckResult,
    find_product_offer_from_json_ld,
    parse_price,
)


class SonyStoreChecker(BaseChecker):
    """Sony Store 台灣官方線上商店（store.sony.com.tw）庫存檢查器。"""

    platform_name = "sony"
    display_name = "Sony Store 台灣官網"

    PRODUCT_PAGE_URL = "https://store.sony.com.tw/product/{product_id}"

    _URL_PATTERN = re.compile(r"/product/([A-Za-z0-9._-]+)")
    _DATALAYER_PATTERN = re.compile(
        r'"price"\s*:\s*"([^"]+)"\s*,\s*"availability"\s*:\s*"([^"]+)"',
        re.I,
    )

    # Sony Store 台灣官網 DataLayer 常見 availability 值：
    # - "Add to cart" / "Pre-order"：線上可訂購
    # - "Instock notify"：缺貨（顯示「貨到通知我」）
    # - "Offline store only"：僅限直營門市，線上不可訂購
    _IN_STOCK_VALUES = {"add to cart", "pre-order", "preorder", "in stock"}

    def __init__(self, timeout: float = 15.0, user_agent: str = DEFAULT_USER_AGENT) -> None:
        super().__init__(timeout=timeout, user_agent=user_agent)
        self.session = self._create_html_session(referer="https://store.sony.com.tw/")

    @classmethod
    def resolve_product_id(cls, product_config: dict[str, Any]) -> str:
        raw_id = (product_config.get("product_id") or "").strip()
        raw_url = (product_config.get("url") or "").strip()

        if not raw_id and raw_url:
            match = cls._URL_PATTERN.search(raw_url)
            if match:
                raw_id = match.group(1)

        if not raw_id:
            raise ValueError("Sony Store 商品設定必須包含有效的 `product_id`（SKU）或商品 `url`。")
        return raw_id

    def check(self, product_config: dict[str, Any]) -> StockCheckResult:
        product_id = self.resolve_product_id(product_config)
        product_url = (product_config.get("url") or "").strip() or self.PRODUCT_PAGE_URL.format(
            product_id=product_id
        )
        product_name = (product_config.get("name") or "").strip() or product_id

        response = self.session.get(product_url, timeout=self.timeout)
        response.raise_for_status()
        html = response.text

        dl_match = self._DATALAYER_PATTERN.search(html)
        if not dl_match:
            raise ValueError(f"無法從 Sony Store 頁面解析商品販售狀態（SKU: {product_id}）")

        dl_price_raw, availability = dl_match.group(1), dl_match.group(2).strip()
        price = parse_price(dl_price_raw)
        if price is None:
            price, _ = find_product_offer_from_json_ld(html)

        in_stock = availability.lower() in self._IN_STOCK_VALUES

        return StockCheckResult(
            state_key=f"{self.platform_name}:{product_id}",
            product_id=product_id,
            name=product_name,
            platform=self.display_name,
            in_stock=in_stock,
            price=price,
            url=product_url,
            qty=None,
            status_detail=f"availability={availability}",
        )
