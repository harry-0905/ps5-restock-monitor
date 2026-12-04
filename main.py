from __future__ import annotations

import argparse
import json
import logging
import os
import random
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from dotenv import load_dotenv

from checkers import BaseChecker, StockCheckResult, get_checker
from notifier import DiscordNotifier, format_price

BASE_DIR = Path(__file__).resolve().parent
CONFIG_PATH = BASE_DIR / "config.json"
STATE_PATH = BASE_DIR / "state.json"
ENV_PATH = BASE_DIR / ".env"

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(message)s",
    datefmt="%Y-%m-%d %H:%M:%S",
)
logger = logging.getLogger(__name__)


def load_json_file(path: Path, default: Any) -> Any:
    if not path.exists():
        return default
    with path.open("r", encoding="utf-8") as file:
        return json.load(file)


def save_state(path: Path, state: dict[str, Any]) -> None:
    tmp_path = path.with_suffix(".json.tmp")
    with tmp_path.open("w", encoding="utf-8") as file:
        json.dump(state, file, ensure_ascii=False, indent=2)
        file.write("\n")
    tmp_path.replace(path)


def resolve_delay_seconds(config: dict[str, Any]) -> float:
    env_delay = os.getenv("REQUEST_DELAY_SECONDS", "").strip()
    if env_delay:
        try:
            return max(0.0, float(env_delay))
        except ValueError:
            logger.warning("環境變數 REQUEST_DELAY_SECONDS='%s' 格式無效，改用設定檔數值。", env_delay)

    cfg_delay = config.get("request_delay_seconds", 1.5)
    try:
        return max(0.0, float(cfg_delay))
    except (TypeError, ValueError):
        return 1.5


def resolve_max_price(product: dict[str, Any]) -> int | None:
    raw = product.get("max_price")
    if raw in (None, ""):
        return None
    try:
        value = int(raw)
        return value if value > 0 else None
    except (TypeError, ValueError):
        logger.warning("商品 [%s] 的 max_price='%s' 格式無效，將忽略價格上限。", product.get("name"), raw)
        return None


def is_eligible_for_alert(result: StockCheckResult, max_price: int | None) -> bool:
    """
    判斷商品是否同時符合「有貨」與「價格上限（若有設定）」條件。
    """
    if not result.in_stock:
        return False
    if max_price is None:
        return True
    return result.price is not None and result.price <= max_price


def should_send_notification(previous_state: dict[str, Any] | None, current_eligible: bool) -> bool:
    """
    只有當狀態從「不符合（缺貨或超價）」或「初次偵測」變為「符合通知條件（有貨且符合價格上限）」
    時才發送通知，避免重複洗版。
    """
    if not current_eligible:
        return False
    if previous_state is None:
        return True
    # 向下相容舊版 state.json（若無 eligible 欄位則以 in_stock 判斷）
    was_eligible = previous_state.get("eligible")
    if was_eligible is None:
        was_eligible = previous_state.get("in_stock", False)
    return not bool(was_eligible)


def run_once() -> None:
    load_dotenv(dotenv_path=ENV_PATH)

    if not CONFIG_PATH.exists():
        logger.error("找不到設定檔：%s", CONFIG_PATH)
        return

    try:
        config = load_json_file(CONFIG_PATH, default={})
    except (OSError, json.JSONDecodeError) as exc:
        logger.error("讀取 config.json 失敗：%s", exc)
        return

    products = config.get("products")
    if not isinstance(products, list) or not products:
        logger.warning("config.json 中沒有設定任何監控商品。")
        return

    try:
        state: dict[str, Any] = load_json_file(STATE_PATH, default={})
        if not isinstance(state, dict):
            logger.warning("state.json 格式異常，將重置為空白狀態。")
            state = {}
    except (OSError, json.JSONDecodeError) as exc:
        logger.warning("讀取 state.json 失敗（將建立新狀態）：%s", exc)
        state = {}

    delay_seconds = resolve_delay_seconds(config)
    webhook_url = os.getenv("DISCORD_WEBHOOK_URL", "")
    notifier = DiscordNotifier(webhook_url=webhook_url)

    if notifier.is_dry_run:
        logger.info("未設定 DISCORD_WEBHOOK_URL，目前為模擬通知模式（Dry Run）。")

    checkers_cache: dict[str, BaseChecker] = {}
    checked_count = 0
    in_stock_count = 0
    notified_count = 0
    failed_count = 0

    logger.info("開始執行庫存檢查，共 %d 項商品...", len(products))

    for idx, product in enumerate(products):
        if idx > 0 and delay_seconds > 0:
            jitter = random.uniform(0.0, 0.5)
            sleep_time = delay_seconds + jitter
            logger.debug("等待 %.2f 秒後檢查下一項商品...", sleep_time)
            time.sleep(sleep_time)

        product_label = (
            product.get("name")
            or product.get("product_id")
            or product.get("url")
            or f"第 {idx + 1} 項商品"
        )
        platform = str(product.get("platform") or "").strip().lower()

        try:
            if platform not in checkers_cache:
                checkers_cache[platform] = get_checker(platform)
            checker = checkers_cache[platform]

            result: StockCheckResult = checker.check(product)
            checked_count += 1

            max_price = resolve_max_price(product)
            eligible = is_eligible_for_alert(result, max_price)

            status_label = "有貨" if result.in_stock else "缺貨"
            price_limit_text = f"（上限 {format_price(max_price)}）" if max_price is not None else ""
            logger.info(
                "[%s] %s | 狀態：%s | 價格：%s%s | 詳情：%s",
                result.platform,
                result.name,
                status_label,
                format_price(result.price),
                price_limit_text,
                result.status_detail,
            )

            if result.in_stock:
                in_stock_count += 1
                if not eligible and max_price is not None:
                    logger.info(
                        "商品 [%s] 目前有貨但價格（%s）超過設定上限（%s），略過通知。",
                        result.name,
                        format_price(result.price),
                        format_price(max_price),
                    )

            previous_entry = state.get(result.state_key)
            effective_eligible = eligible

            if should_send_notification(previous_entry, eligible):
                sent = notifier.send_restock_alert(result)
                if sent:
                    notified_count += 1
                else:
                    # 通知發送失敗時保留原狀態，確保下次執行仍會重試通知
                    if isinstance(previous_entry, dict):
                        effective_eligible = bool(
                            previous_entry.get("eligible", previous_entry.get("in_stock", False))
                        )
                    else:
                        effective_eligible = False
                    logger.warning(
                        "因通知發送失敗，暫不將 [%s] 標記為已通知狀態。",
                        result.name,
                    )
            elif eligible:
                logger.info("商品 [%s] 上次已通知過且持續符合條件，略過重複通知。", result.name)

            state[result.state_key] = {
                "name": result.name,
                "platform": platform,
                "product_id": result.product_id,
                "url": result.url,
                "in_stock": result.in_stock,
                "eligible": effective_eligible,
                "max_price": max_price,
                "last_price": result.price,
                "last_qty": result.qty,
                "status_detail": result.status_detail,
                "last_checked": datetime.now(timezone.utc).isoformat(),
            }

        except Exception as exc:  # noqa: BLE001
            failed_count += 1
            logger.error("檢查商品 [%s] 失敗（已略過，不影響其餘商品）：%s", product_label, exc)

    try:
        save_state(STATE_PATH, state)
    except OSError as exc:
        logger.error("寫入 state.json 失敗：%s", exc)

    logger.info(
        "檢查完成！成功：%d / %d，目前有貨：%d，發送通知：%d，失敗：%d。",
        checked_count,
        len(products),
        in_stock_count,
        notified_count,
        failed_count,
    )


def send_test_notification() -> None:
    """發送一則測試用 Discord 補貨通知（不影響 state.json）。"""
    load_dotenv(dotenv_path=ENV_PATH)
    webhook_url = os.getenv("DISCORD_WEBHOOK_URL", "")
    notifier = DiscordNotifier(webhook_url=webhook_url)

    sample = StockCheckResult(
        state_key="test:CFI-2118A01",
        product_id="CFI-2118A01",
        name="【測試通知】PS5 Slim 光碟版主機 (CFI-2118A01)",
        platform="系統測試（PChome / 宏碁 / Sony / 巴哈 / Yahoo）",
        in_stock=True,
        price=20180,
        url="https://store.sony.com.tw/product/CFI-2118A01",
        qty=1,
        status_detail="Test Notification",
    )
    ok = notifier.send_restock_alert(sample)
    if not ok:
        raise SystemExit(1)


def main() -> None:
    parser = argparse.ArgumentParser(description="台灣電商 PS5 補貨監控工具")
    parser.add_argument(
        "--test-notify",
        action="store_true",
        help="發送一則測試用 Discord 通知（不會改動 state.json）",
    )
    args = parser.parse_args()

    if args.test_notify:
        send_test_notification()
    else:
        run_once()


if __name__ == "__main__":
    main()
