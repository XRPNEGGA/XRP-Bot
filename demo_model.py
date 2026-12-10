"""Experimental XRP-only probability estimator; not a validated trading edge."""
import math
from backtest import _prepare_rows, _features, _fit_preprocessor, _transform, _fit_logistic, _predict
from historical_collector import FEATURE_LAG_SECONDS

class PaperProbabilityModel:
    def __init__(self):
        self.fitted = None

    def fit(self, rows, now):
        self.fitted = None
        eligible = [
            row for row in rows
            if isinstance(row.get("market_close_ts"), (int, float))
            and isinstance(row.get("feature_timestamp"), (int, float))
            and row["market_close_ts"] - row["feature_timestamp"] == FEATURE_LAG_SECONDS
            and isinstance(row.get("settlement_ts", row["market_close_ts"]), (int, float))
            and max(row["market_close_ts"], row.get("settlement_ts", row["market_close_ts"])) < now
        ]
        prepared = _prepare_rows(eligible)
        if len(prepared) < 50 or len({row["label"] for row in prepared}) != 2:
            return False
        pre = _fit_preprocessor(prepared)
        matrix = [v[:4] for v in _transform(prepared,pre)]
        self.fitted = (pre,_fit_logistic(matrix,[r["label"] for r in prepared]))
        return True

    def predict(self, row, now):
        if self.fitted is None:
            return None
        try:
            feature = row["feature_timestamp"]
            close = row["market_close_ts"]
            opened = row["market_open_ts"]
            last = row["binance_last_candle_timestamp"]
            if not all(math.isfinite(x) for x in (opened,feature,close,last,now)):
                return None
            if not (opened < last <= feature <= now < close
                    and now-feature <= 10 and now-last <= 60):
                return None
            vector = _features(row)
            if vector is None or row.get("xrp_volume") is None:
                return None
            pre, model = self.fitted
            matrix = _transform([{"features":vector}],pre)
            return _predict([matrix[0][:4]],model)[0]
        except (KeyError,TypeError,ValueError,OverflowError):
            return None
