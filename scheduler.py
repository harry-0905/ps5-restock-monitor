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


def sleep_seconds(seconds: float) -> bool:
    """分段休眠指定秒數，支援即時回應中斷訊號。回傳 False 代表已中止。"""
    end_mono = time.monotonic() + max(0.0, seconds)
    while _running:
        remaining = end_mono - time.monotonic()
        if remaining <= 0:
            return True
        time.sleep(min(remaining, 0.5))
    return False


def _execute_round(logger: logging.Logger) -> None:
    try:
        run_once()
    except Exception as exc:  # noqa: BLE001
        logger.exception("排程執行單次檢查時發生未預期錯誤（將於下個週期重試）：%s", exc)


def run_interval_scheduler(
    interval_seconds: int,
    duration_seconds: int | None = None,
    immediate: bool = True,
    enable_file_log: bool = True,
) -> None:
    """
    固定秒數間隔模式（例如每 30 秒檢查一次），可選填總執行時長上限（適合 GitHub Actions 迴圈）。
    """
    if interval_seconds < 1:
        raise ValueError("interval_seconds 必須大於等於 1。")
    if duration_seconds is not None and duration_seconds < 1:
        raise ValueError("duration_seconds 必須大於等於 1。")

    if enable_file_log:
        setup_file_logging()
    logger = logging.getLogger(__name__)

    signal.signal(signal.SIGINT, _handle_stop_signal)
    signal.signal(signal.SIGTERM, _handle_stop_signal)

    duration_desc = f"，最長執行 {duration_seconds} 秒" if duration_seconds else ""
    logger.info(
        "PS5 補貨定時迴圈已啟動：每 %d 秒執行一次檢查%s。",
        interval_seconds,
        duration_desc,
    )

    start_mono = time.monotonic()
    deadline_mono = (start_mono + duration_seconds) if duration_seconds is not None else None
    round_num = 0

    if not immediate:
        if deadline_mono is not None and (time.monotonic() + interval_seconds) >= deadline_mono:
            logger.info("設定的執行時長不足以等待首輪間隔，結束排程。")
            return
        if not sleep_seconds(interval_seconds):
            return

    while _running:
        round_start = time.monotonic()
        round_num += 1
        logger.info("===== 排程第 %d 輪檢查開始 =====", round_num)
        _execute_round(logger)

        if not _running:
            break

        next_tick = round_start + interval_seconds
        now_mono = time.monotonic()
        wait_sec = max(0.0, next_tick - now_mono)

        if deadline_mono is not None and (now_mono + wait_sec) >= deadline_mono:
            elapsed = now_mono - start_mono
            logger.info(
                "已達本批次時長上限（共完成 %d 輪，總耗時 %.1f 秒），正常結束以銜接下次排程。",
                round_num,
                elapsed,
            )
            break

        if wait_sec > 0:
            logger.info("等待 %.1f 秒後執行第 %d 輪檢查...", wait_sec, round_num + 1)
            if not sleep_seconds(wait_sec):
                break

    logger.info("PS5 補貨定時迴圈已停止。")


def run_scheduler(
    target_second: int = 1,
    interval_minutes: int = 1,
    enable_file_log: bool = True,
) -> None:
    if enable_file_log:
        setup_file_logging()
    logger = logging.getLogger(__name__)

    signal.signal(signal.SIGINT, _handle_stop_signal)
    signal.signal(signal.SIGTERM, _handle_stop_signal)

    logger.info(
        "PS5 補貨自動排程已啟動：每 %d 分鐘的第 %02d 秒自動執行檢查（日誌寫入 %s）。",
        interval_minutes,
        target_second,
        LOG_PATH if enable_file_log else "stdout",
    )

    while _running:
        now = datetime.now()
        next_run = compute_next_run(now, target_second=target_second, interval_minutes=interval_minutes)
        wait_seconds = (next_run - now).total_seconds()
        logger.info("下次檢查時間：%s（約 %.1f 秒後）", next_run.strftime("%Y-%m-%d %H:%M:%S"), wait_seconds)

        if not sleep_until(next_run):
            break

        _execute_round(logger)

    logger.info("PS5 補貨自動排程已停止。")


def main() -> None:
    parser = argparse.ArgumentParser(description="台灣電商 PS5 補貨定時排程器")
    parser.add_argument(
        "--second",
        type=int,
        default=1,
        help="分鐘對齊模式下每週期觸發的秒數（0-59，預設為第 1 秒）",
    )
    parser.add_argument(
        "--interval-minutes",
        type=int,
        default=1,
        help="分鐘對齊模式下每隔幾分鐘執行一次（預設 1 分鐘）",
    )
    parser.add_argument(
        "--interval-seconds",
        type=int,
        default=None,
        help="改用固定秒數間隔模式（例如 30 代表每 30 秒執行一次）",
    )
    parser.add_argument(
        "--duration-seconds",
        type=int,
        default=None,
        help="固定秒數模式下的最長執行總秒數（適合 GitHub Actions 迴圈，例如 275）",
    )
    parser.add_argument(
        "--immediate",
        action="store_true",
        help="啟動後立即執行第 1 輪（固定秒數模式適用）",
    )
    parser.add_argument(
        "--no-file-log",
        action="store_true",
        help="僅輸出至標準輸出，不寫入 monitor.log（適合雲端 CI 環境）",
    )
    args = parser.parse_args()

    try:
        if args.interval_seconds is not None:
            run_interval_scheduler(
                interval_seconds=args.interval_seconds,
                duration_seconds=args.duration_seconds,
                immediate=args.immediate,
                enable_file_log=not args.no_file_log,
            )
        else:
            run_scheduler(
                target_second=args.second,
                interval_minutes=args.interval_minutes,
                enable_file_log=not args.no_file_log,
            )
    except ValueError as exc:
        print(f"參數錯誤：{exc}", file=sys.stderr)
        raise SystemExit(2) from exc


if __name__ == "__main__":
    main()
