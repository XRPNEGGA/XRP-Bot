import os
import json
import logging
import threading
import time
from datetime import datetime, timezone
from pathlib import Path

from market_analysis import get_market_snapshot
from historical_collector import CollectionCancelled, FEATURE_LAG_SECONDS, collect_historical_data, history_stop
from backtest import run_chronological_backtest
from timing_research import compare_entry_timing

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s %(levelname)s %(message)s",
    force=True
)

POLL_SECONDS = 30
HISTORICAL_LOOKBACK_DAYS = 60
HISTORICAL_INCREMENTAL_DAYS = 1
HISTORICAL_REFRESH_SECONDS = 6 * 60 * 60
HISTORICAL_RETRY_SECONDS = 15 * 60

historical_lock = threading.Lock()
historical_cache = []
historical_last_collected = None
historical_loading = False
historical_backtest_report = None


def _merge_and_trim_history(existing, new_rows):
    cutoff_ts = int(datetime.now(timezone.utc).timestamp()) - (
        HISTORICAL_LOOKBACK_DAYS * 86400
    )
    combined = {}
    for row in list(existing or []) + list(new_rows or []):
        ticker = str(row.get("market_ticker") or "")
        timestamp = int(row.get("market_close_ts") or row.get("timestamp") or 0)
        if ticker and timestamp >= cutoff_ts:
            combined[ticker, row.get("feature_timestamp")] = row
    return sorted(
        combined.values(),
        key=lambda row: int(
            row.get("market_close_ts") or row.get("timestamp") or 0
        )
    )


def _history_quality_summary(rows):
    rows = list(rows or [])
    count = len(rows)
    if not count:
        return {
            "historical_rows_with_outcome": 0,
            "historical_rows_with_kalshi_candle": 0,
            "historical_binance_coverage_avg": None,
            "historical_kalshi_candle_age_avg_seconds": None
        }

    binance_coverages = [
        float(row["binance_coverage"])
        for row in rows
        if row.get("binance_coverage") is not None
    ]
    kalshi_ages = [
        float(row["kalshi_candle_age_seconds"])
        for row in rows
        if row.get("kalshi_candle_age_seconds") is not None
    ]

    return {
        "historical_rows_with_outcome": sum(
            1 for row in rows if row.get("outcome") in ("yes", "no")
        ),
        "historical_rows_with_kalshi_candle": sum(
            1 for row in rows if row.get("kalshi_candle_available")
        ),
        "historical_binance_coverage_avg": (
            round(sum(binance_coverages) / len(binance_coverages), 4)
            if binance_coverages else None
        ),
        "historical_kalshi_candle_age_avg_seconds": (
            round(sum(kalshi_ages) / len(kalshi_ages), 1)
            if kalshi_ages else None
        )
    }


def historical_research_worker():
    global historical_cache, historical_last_collected
    global historical_loading, historical_backtest_report

    logging.info(
        "Historical research starting: rebuilding %s days in memory.",
        HISTORICAL_LOOKBACK_DAYS
    )

    while True:
        try:
            with historical_lock:
                is_initial_load = not historical_cache
                historical_loading = is_initial_load

            lookback = (
                HISTORICAL_LOOKBACK_DAYS
                if is_initial_load
                else HISTORICAL_INCREMENTAL_DAYS
            )
            data = collect_historical_data(lookback_days=lookback)

            with historical_lock:
                historical_cache = _merge_and_trim_history(
                    historical_cache, data
                )
                historical_last_collected = datetime.now(
                    timezone.utc
                ).isoformat()
                historical_loading = False
                count = len(historical_cache)
                quality = _history_quality_summary(historical_cache)
                rows_for_backtest = list(historical_cache)

            logging.info(
                "IN-MEMORY HISTORICAL RESEARCH READY: %s observations "
                "retained from the last %s days; latest refresh returned %s.",
                count,
                HISTORICAL_LOOKBACK_DAYS,
                len(data)
            )
            logging.info("HISTORICAL CACHE QUALITY: %s", json.dumps(quality))

            try:
                reference_rows = [
                    row for row in rows_for_backtest
                    if row["market_close_ts"] - row["feature_timestamp"] == FEATURE_LAG_SECONDS
                ]
                backtest_report = run_chronological_backtest(reference_rows)
                timing_report = compare_entry_timing(rows_for_backtest)
                with historical_lock:
                    historical_backtest_report = dict(backtest_report, entry_timing=timing_report)
                logging.info(
                    "HISTORICAL ENTRY TIMING: %s",
                    json.dumps(timing_report, allow_nan=False, separators=(",", ":")),
                )
                logging.info(
                    "HISTORICAL BACKTEST REPORT: %s",
                    json.dumps(backtest_report, allow_nan=False, separators=(",", ":"))
                )
                logging.info(
                    "HISTORICAL BACKTEST SUMMARY: %s",
                    json.dumps({
                        "status": backtest_report.get("status"),
                        "usable_rows": backtest_report.get("usable_rows"),
                        "split": backtest_report.get("split"),
                        "temporal_integrity": backtest_report.get("temporal_integrity"),
                        "results_research_usable": backtest_report.get("results_research_usable"),
                        "test_logistic_brier_beats_kalshi_midpoint": backtest_report.get(
                            "test_logistic_brier_beats_kalshi_midpoint"
                        ),
                        "probability_model_validated": backtest_report.get(
                            "probability_model_validated"
                        ),
                        "live_trading_enabled": backtest_report.get(
                            "live_trading_enabled"
                        ),
                    }, separators=(",", ":"))
                )
                for partition_name in ("validation", "test"):
                    partition = backtest_report.get("results", {}).get(
                        partition_name, {}
                    )
                    for model_name, metrics in partition.get("matched_model_comparison", {}).items():
                        logging.info(
                            "MODEL COMPARISON %s %s: %s",
                            partition_name.upper(), model_name.upper(),
                            json.dumps(metrics, separators=(",", ":"), allow_nan=False)
                        )
                    logging.info(
                        "HISTORICAL BACKTEST %s: %s",
                        partition_name.upper(),
                        json.dumps(partition, separators=(",", ":"))
                    )
            except Exception:
                logging.exception(
                    "Historical backtest failed; collection remains available."
                )

            time.sleep(HISTORICAL_REFRESH_SECONDS)

        except Exception:
            with historical_lock:
                historical_loading = False
            logging.exception(
                "Historical research refresh failed; keeping existing "
                "in-memory observations and retrying in %s seconds.",
                HISTORICAL_RETRY_SECONDS
            )
            time.sleep(HISTORICAL_RETRY_SECONDS)


class OnDemandHistory:
    requires_fit = True

    def __init__(self, state_path=None):
        self.cache_path = Path(str(state_path)+".training.json") if state_path else None
        self.failed = False
        self.thread = None
        self.stop = threading.Event()
        self.rows = []
        self.completed = 0
        self.retry_at = 0

    def cancel(self):
        self.stop.set()
        self.rows = []
        self.completed = 0
        self.retry_at = 0
        self.failed = False

    def load(self, stop):
        token = history_stop.set(stop)
        try:
            cached = None
            if self.cache_path and self.cache_path.is_file():
                try:
                    cached = json.loads(self.cache_path.read_text())
                except (OSError, ValueError):
                    logging.warning("Paper training cache unavailable; rebuilding on demand")
            prior = cached.get("rows", []) if isinstance(cached, dict) else []
            collected = cached.get("collected", 0) if isinstance(cached, dict) else 0
            age = time.time() - collected
            if prior and 0 <= age < HISTORICAL_REFRESH_SECONDS:
                rows = prior
            else:
                days = min(HISTORICAL_LOOKBACK_DAYS, max(1, int(age // 86400)+1)) if prior and age >= 0 else HISTORICAL_LOOKBACK_DAYS
                data = collect_historical_data(lookback_days=days)
                rows = _merge_and_trim_history(prior, data)
                if rows and data and self.cache_path and not stop.is_set():
                    from demo_store import save_json
                    try:
                        save_json({"collected":time.time(), "rows":rows}, self.cache_path)
                    except OSError:
                        logging.warning("Paper training cache could not be saved; using in-memory data")
            if not stop.is_set():
                self.rows = rows
                self.failed = not rows
                if rows:
                    self.completed = time.monotonic()
        except CollectionCancelled:
            pass
        except Exception:
            if not stop.is_set():
                self.failed = True
            logging.exception("Paper history could not initialize")
        finally:
            history_stop.reset(token)

    def __call__(self):
        now = time.monotonic()
        if ((not self.thread or not self.thread.is_alive()) and now >= self.retry_at
                and (not self.completed or now-self.completed >= HISTORICAL_REFRESH_SECONDS)):
            self.stop = threading.Event()
            self.retry_at = now + HISTORICAL_RETRY_SECONDS
            self.thread = threading.Thread(target=self.load, args=(self.stop,), daemon=True)
            self.thread.start()
        return self.rows


def run_worker():
    logging.info("XRP background research worker starting.")
    logging.info(
        "SIMULATION MODE - NO ORDERS WILL BE PLACED. "
        "Live trading remains disabled."
    )

    if os.environ.get('PAPER_SERVICE_TOKEN'):
        from demo_service import PaperService
        from demo_worker import run_paper
        service = PaperService(os.environ['PAPER_STATE_PATH'], os.environ['PAPER_SERVICE_TOKEN'])
        server = service.server(int(os.environ.get('PAPER_PORT', '8080')))
        threading.Thread(target=run_paper, args=(service, OnDemandHistory(service.path)), daemon=True).start()
        key_id = os.environ.get("KALSHI_READ_KEY_ID")
        key_file = os.environ.get("KALSHI_READ_KEY_FILE")
        if key_id or key_file:
            from kalshi_read import monitor_account
            service.kalshi_account_status = "checking"
            threading.Thread(target=monitor_account, args=(service, key_id, key_file), daemon=True).start()
        logging.info('Paper control service available; engine waits for activation.')
        server.serve_forever()
        return

    research_thread = threading.Thread(
        target=historical_research_worker,
        daemon=True,
        name="historical-research"
    )
    research_thread.start()

    while True:
        try:
            snapshot = get_market_snapshot()
            binance = snapshot.get("binance", {})
            markets = snapshot.get("kalshi_markets", [])

            with historical_lock:
                historical_rows = list(historical_cache)
                historical_count = len(historical_rows)
                historical_date = historical_last_collected
                loading = historical_loading
                backtest = historical_backtest_report

            backtest_test = (
                backtest.get("results", {}).get("test", {})
                if isinstance(backtest, dict) else {}
            )
            backtest_test_model = backtest_test.get("logistic_model", {})
            backtest_test_market = backtest_test.get(
                "kalshi_midpoint_baseline", {}
            )

            report = {
                "timestamp": datetime.now(timezone.utc).isoformat(),
                "xrp_price": binance.get("price"),
                "xrp_change_1m": binance.get("change_1m"),
                "xrp_change_5m": binance.get("change_5m"),
                "xrp_volatility": binance.get("volatility_1m"),
                "kalshi_markets_found": len(markets),
                "historical_observations_cached": historical_count,
                "historical_window_days": HISTORICAL_LOOKBACK_DAYS,
                "historical_loading": loading,
                "historical_last_collected": historical_date,
                "historical_storage": "in_memory_rebuilt_on_restart",
                **_history_quality_summary(historical_rows),
                "backtest_status": backtest.get("status") if isinstance(backtest, dict) else None,
                "backtest_test_model_brier": backtest_test_model.get("brier_score"),
                "backtest_test_market_brier": backtest_test_market.get("brier_score"),
                "backtest_results_research_usable": (
                    backtest.get("results_research_usable", False)
                    if isinstance(backtest, dict) else False
                ),
                "backtest_temporal_integrity_status": (
                    backtest.get("temporal_integrity", {}).get("status")
                    if isinstance(backtest, dict) else None
                ),
                "probability_model_validated": False,
                "live_trading_enabled": False
            }

            logging.info("MARKET SNAPSHOT: %s", json.dumps(report))

        except Exception:
            logging.exception("Market research cycle failed. Will retry.")

        time.sleep(POLL_SECONDS)


if __name__ == "__main__":
    run_worker()
