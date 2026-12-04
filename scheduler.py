from __future__ import annotations

import argparse
import logging
import signal
import sys
import time
from datetime import datetime, timedelta
from logging.handlers import RotatingFileHandler
from pathlib import Path

from main import BASE_DIR, run_once

LOG_PATH = BASE_DIR / "monitor.log"

_running = True


def _handle_stop_signal(signum: int, _frame: object) -> None:
    global _running
    logging.getLogger(__name__).info("收到停止訊號（%s），排程將在目前作業結束後停止。", signum)
    _running = False


def setup_file_logging() -> None:
    root_logger = logging.getLogger()
    for handler in root_logger.handlers:
        if isinstance(handler, RotatingFileHandler) and Path(handler.baseFilename) == LOG_PATH:
            return

    file_handler = RotatingFileHandler(
        LOG_PATH,
        maxBytes=5 * 1024 * 1024,
        backupCount=3,
        encoding="utf-8",
    )
    file_handler.setFormatter(
        logging.Formatter(
            "%(asctime)s [%(levelname)s] %(message)s",
            datefmt="%Y-%m-%d %H:%M:%S",
        )
    )
    root_logger.addHandler(file_handler)


def compute_next_run(now: datetime, target_second: int, interval_minutes: int) -> datetime:
    """計算下一次觸發時間（對齊每 interval_minutes 分鐘的第 target_second 秒）。"""
    if not 0 <= target_second <= 59:
        raise ValueError("target_second 必須介於 0 到 59 之間。")
    if interval_minutes < 1:
        raise ValueError("interval_minutes 必須大於等於 1。")

    aligned_minute = (now.minute // interval_minutes) * interval_minutes
    candidate = now.replace(minute=aligned_minute, second=target_second, microsecond=0)
    while candidate <= now:
        candidate += timedelta(minutes=interval_minutes)
    return candidate


def sleep_until(target: datetime) -> bool:
    """分段休眠至指定時間點，支援即時回應中斷訊號。回傳 False 代表已中止。"""
    while _running:
        remaining = (target - datetime.now()).total_seconds()
        if remaining <= 0:
            return True
        time.sleep(min(remaining, 0.5))
    return False


def run_scheduler(target_second: int = 1, interval_minutes: int = 1) -> None:
    setup_file_logging()
    logger = logging.getLogger(__name__)

    signal.signal(signal.SIGINT, _handle_stop_signal)
    signal.signal(signal.SIGTERM, _handle_stop_signal)

    logger.info(
        "PS5 補貨自動排程已啟動：每 %d 分鐘的第 %02d 秒自動執行檢查（日誌寫入 %s）。",
        interval_minutes,
        target_second,
        LOG_PATH,
    )

    while _running:
        now = datetime.now()
        next_run = compute_next_run(now, target_second=target_second, interval_minutes=interval_minutes)
        wait_seconds = (next_run - now).total_seconds()
        logger.info("下次檢查時間：%s（約 %.1f 秒後）", next_run.strftime("%Y-%m-%d %H:%M:%S"), wait_seconds)

        if not sleep_until(next_run):
            break

        try:
            run_once()
        except Exception as exc:  # noqa: BLE001
            logger.exception("排程執行單次檢查時發生未預期錯誤（將於下個週期重試）：%s", exc)

    logger.info("PS5 補貨自動排程已停止。")


def main() -> None:
    parser = argparse.ArgumentParser(description="台灣電商 PS5 補貨定時排程器")
    parser.add_argument(
        "--second",
        type=int,
        default=1,
        help="每週期觸發的秒數（0-59，預設為第 1 秒）",
    )
    parser.add_argument(
        "--interval-minutes",
        type=int,
        default=1,
        help="每隔幾分鐘執行一次（預設 1 分鐘）",
    )
    args = parser.parse_args()

    try:
        run_scheduler(target_second=args.second, interval_minutes=args.interval_minutes)
    except ValueError as exc:
        print(f"參數錯誤：{exc}", file=sys.stderr)
        raise SystemExit(2) from exc


if __name__ == "__main__":
    main()
