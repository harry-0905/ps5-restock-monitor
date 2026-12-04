from __future__ import annotations

import re
from typing import Any

import requests

from checkers.base import BaseChecker, DEFAULT_USER_AGENT, StockCheckResult


class PChomeChecker(BaseChecker):
    """PChome 24h 購物庫存檢查器（使用輕量級官方商品 JSON API）。"""

    platform_name = "pchome"
    display_name = "PChome 24h"

    BUTTON_API_URL = "https://ecapi.pchome.com.tw/ecshop/prodapi/v2/prod/button&id={product_id}"
    PRODUCT_PAGE_URL = "https://24h.pchome.com.tw/prod/{base_id}"

    # 支援從 PChome 商品網址解析商品編號，例如：
    # https://24h.pchome.com.tw/prod/DGBJP7-A900JEEFQ
    # https://24h.pchome.com.tw/prod/DGBJP7-A900JEEFQ-000?fq=/S/DGBJP7
    _PROD_URL_PATTERN = re.compile(r"/prod/([A-Za-z0-9]+-[A-Za-z0-9]+(?:-[A-Za-z0-9]+)?)")
    _SPEC_ID_PATTERN = re.compile(r"^([A-Za-z0-9]+-[A-Za-z0-9]+)-([A-Za-z0-9]+)$")

    _IN_STOCK_BUTTON_TYPES = {"forsale", "ordernow"}

    def __init__(self, timeout: float = 15.0, user_agent: str = DEFAULT_USER_AGENT) -> None:
        super().__init__(timeout=timeout, user_agent=user_agent)
        self.session = requests.Session()
        self.session.headers.update(
            {
                "User-Agent": self.user_agent,
                "Accept": "application/json, text/plain, */*",
                "Accept-Language": "zh-TW,zh;q=0.9,en-US;q=0.8,en;q=0.7",
                "Referer": "https://24h.pchome.com.tw/",
            }
        )

    @classmethod
    def resolve_product_id(cls, product_config: dict[str, Any]) -> tuple[str, str]:
        """
        從設定中解析出 (查詢用 ID, 商品頁用 base_id)。
        支援只填 `product_id`、只填 `url`，或兩者皆填。
        """
        raw_id = (product_config.get("product_id") or "").strip()
        raw_url = (product_config.get("url") or "").strip()

        if not raw_id and raw_url:
            match = cls._PROD_URL_PATTERN.search(raw_url)
            if match:
                raw_id = match.group(1)

        if not raw_id:
            raise ValueError("PChome 商品設定必須包含有效的 `product_id` 或商品 `url`。")

        spec_match = cls._SPEC_ID_PATTERN.match(raw_id)
        base_id = spec_match.group(1) if spec_match else raw_id
        return raw_id, base_id

    @classmethod
    def _is_item_in_stock(cls, item: dict[str, Any]) -> bool:
        button_type = str(item.get("ButtonType") or "").strip().lower()
        qty = int(item.get("Qty") or 0)
        sale_status = int(item.get("SaleStatus") or 0)
        return button_type in cls._IN_STOCK_BUTTON_TYPES and qty > 0 and sale_status == 1

    @staticmethod
    def _extract_price(item: dict[str, Any]) -> int | None:
        price_obj = item.get("Price")
        if not isinstance(price_obj, dict):
            return None

        for key in ("P", "M"):
            val = price_obj.get(key)
            if val not in (None, "", 0, "0"):
                try:
                    return int(val)
                except (TypeError, ValueError):
                    continue
        return None

    def check(self, product_config: dict[str, Any]) -> StockCheckResult:
        query_id, base_id = self.resolve_product_id(product_config)
        product_url = (product_config.get("url") or "").strip() or self.PRODUCT_PAGE_URL.format(
            base_id=base_id
        )
        product_name = (product_config.get("name") or "").strip() or query_id

        api_url = self.BUTTON_API_URL.format(product_id=base_id)
        response = self.session.get(api_url, timeout=self.timeout)
        response.raise_for_status()

        try:
            payload = response.json()
        except ValueError as exc:
            raise ValueError(f"PChome API 回傳非有效 JSON 格式（ID: {query_id}）") from exc

        if not isinstance(payload, list):
            raise ValueError(f"PChome API 回傳格式非預期（型別：{type(payload).__name__}）")

        # 商品可能已下架或查無資料
        if not payload:
            return StockCheckResult(
                state_key=f"{self.platform_name}:{query_id}",
                product_id=query_id,
                name=product_name,
                platform=self.display_name,
                in_stock=False,
                price=None,
                url=product_url,
                qty=0,
                status_detail="查無商品資料（可能已下架）",
            )

        selected_item: dict[str, Any] | None = None

        # 若使用者指定了含規格後綴的完整 ID（例如 DGBJP7-A900JEEFQ-000），優先精準比對
        if query_id != base_id:
            for item in payload:
                if str(item.get("Id") or "").strip().upper() == query_id.upper():
                    selected_item = item
                    break

        # 否則若為多規格商品，優先挑選第一個有貨的規格；全部缺貨則取第一筆
        if selected_item is None:
            for item in payload:
                if self._is_item_in_stock(item):
                    selected_item = item
                    break
            if selected_item is None:
                selected_item = payload[0]

        in_stock = self._is_item_in_stock(selected_item)
        price = self._extract_price(selected_item)
        qty = int(selected_item.get("Qty") or 0)
        button_type = str(selected_item.get("ButtonType") or "Unknown")
        sale_status = int(selected_item.get("SaleStatus") or 0)

        status_detail = f"ButtonType={button_type}, Qty={qty}, SaleStatus={sale_status}"

        return StockCheckResult(
            state_key=f"{self.platform_name}:{query_id}",
            product_id=query_id,
            name=product_name,
            platform=self.display_name,
            in_stock=in_stock,
            price=price,
            url=product_url,
            qty=qty,
            status_detail=status_detail,
        )
