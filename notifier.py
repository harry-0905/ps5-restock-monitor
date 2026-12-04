from __future__ import annotations

import logging
from datetime import datetime, timezone
from typing import Any

import requests

from checkers.base import StockCheckResult

logger = logging.getLogger(__name__)


def format_price(price: int | None) -> str:
    """將價格格式化為新台幣顯示字串。"""
    if price is None:
        return "未知"
    return f"NT$ {price:,}"


class DiscordNotifier:
    """透過 Discord Webhook 發送補貨通知（未設定 URL 時自動以模擬模式印出）。"""

    def __init__(self, webhook_url: str | None, timeout: float = 15.0) -> None:
        self.webhook_url = (webhook_url or "").strip()
        self.timeout = timeout

    @property
    def is_dry_run(self) -> bool:
        return not self.webhook_url

    @staticmethod
    def build_payload(result: StockCheckResult) -> dict[str, Any]:
        price_text = format_price(result.price)
        fields: list[dict[str, Any]] = [
            {"name": "電商平台", "value": result.platform, "inline": True},
            {"name": "目前價格", "value": price_text, "inline": True},
        ]
        if result.qty is not None and result.qty > 0:
            fields.append({"name": "目前庫存", "value": f"{result.qty} 件", "inline": True})

        fields.append(
            {
                "name": "商品直達連結",
                "value": f"[點此前往購買]({result.url})\n{result.url}",
                "inline": False,
            }
        )

        return {
            "username": "PS5 補貨監控小幫手",
            "content": f"🚨 **補貨通知！** {result.name} 目前有貨（{price_text}）\n{result.url}",
            "embeds": [
                {
                    "title": f"🎮 {result.name}",
                    "url": result.url,
                    "color": 0x00C853,
                    "fields": fields,
                    "footer": {"text": f"商品編號：{result.product_id}"},
                    "timestamp": datetime.now(timezone.utc).isoformat(),
                }
            ],
        }

    def send_restock_alert(self, result: StockCheckResult) -> bool:
        """
        發送補貨通知。
        回傳 True 代表發送成功（或模擬模式印出成功），False 代表發送失敗。
        """
        payload = self.build_payload(result)
        price_text = format_price(result.price)

        if self.is_dry_run:
            logger.info(
                "\n"
                "================ [模擬 Discord 通知 / DRY RUN] ================\n"
                "  通知類型：補貨通知（未設定 DISCORD_WEBHOOK_URL，僅印出預覽）\n"
                "  電商平台：%s\n"
                "  商品名稱：%s\n"
                "  目前價格：%s\n"
                "  目前庫存：%s\n"
                "  直達連結：%s\n"
                "===============================================================",
                result.platform,
                result.name,
                price_text,
                result.qty if result.qty is not None else "未知",
                result.url,
            )
            return True

        try:
            response = requests.post(
                self.webhook_url,
                json=payload,
                timeout=self.timeout,
            )
            if response.status_code in (200, 204):
                logger.info("已成功發送 Discord 補貨通知：%s", result.name)
                return True

            logger.error(
                "Discord Webhook 發送失敗（HTTP %s）：%s",
                response.status_code,
                response.text[:300],
            )
            return False
        except requests.RequestException as exc:
            logger.error("發送 Discord Webhook 時發生網路錯誤：%s", exc)
            return False
