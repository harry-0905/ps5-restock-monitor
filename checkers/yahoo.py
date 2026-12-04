from __future__ import annotations

import re
from typing import Any

from checkers.base import (
    BaseChecker,
    DEFAULT_USER_AGENT,
    StockCheckResult,
    find_product_offer_from_json_ld,
)


class YahooBuyChecker(BaseChecker):
    """Yahoo 奇摩購物中心（tw.buy.yahoo.com）庫存檢查器（解析頁面 Schema.org JSON-LD）。"""

    platform_name = "yahoo"
    display_name = "Yahoo 奇摩購物中心"

    PRODUCT_PAGE_URL = "https://tw.buy.yahoo.com/gdsale/gdsale.asp?gdid={product_id}"

    _GDID_QUERY_PATTERN = re.compile(r"[?&]gdid=(\d+)")
    _GDID_SLUG_PATTERN = re.compile(r"-(\d+)\.html(?:[?#]|$)")
    _IN_STOCK_TOKENS = ("instock", "preorder", "limitedavailability")

    def __init__(self, timeout: float = 15.0, user_agent: str = DEFAULT_USER_AGENT) -> None:
        super().__init__(timeout=timeout, user_agent=user_agent)
        self.session = self._create_html_session(referer="https://tw.buy.yahoo.com/")

    @classmethod
    def resolve_product_id(cls, product_config: dict[str, Any]) -> str:
        raw_id = str(product_config.get("product_id") or "").strip()
        raw_url = (product_config.get("url") or "").strip()

        if not raw_id and raw_url:
            match = cls._GDID_QUERY_PATTERN.search(raw_url) or cls._GDID_SLUG_PATTERN.search(raw_url)
            if match:
                raw_id = match.group(1)

        if not raw_id:
            raise ValueError("Yahoo 購物中心商品設定必須包含有效的 `product_id`（gdid）或商品 `url`。")
        return raw_id

    def check(self, product_config: dict[str, Any]) -> StockCheckResult:
        product_id = self.resolve_product_id(product_config)
        product_url = (product_config.get("url") or "").strip() or self.PRODUCT_PAGE_URL.format(
            product_id=product_id
        )
        product_name = (product_config.get("name") or "").strip() or f"gdid={product_id}"

        response = self.session.get(product_url, timeout=self.timeout)
        response.raise_for_status()
        html = response.text

        price, availability = find_product_offer_from_json_ld(html)
        if availability is None:
            raise ValueError(f"無法從 Yahoo 購物中心頁面解析 JSON-LD 商品狀態（gdid: {product_id}）")

        avail_token = availability.rsplit("/", 1)[-1].strip()
        in_stock = avail_token.lower() in self._IN_STOCK_TOKENS

        return StockCheckResult(
            state_key=f"{self.platform_name}:{product_id}",
            product_id=product_id,
            name=product_name,
            platform=self.display_name,
            in_stock=in_stock,
            price=price,
            url=product_url,
            qty=None,
            status_detail=f"schema.availability={avail_token}",
        )
