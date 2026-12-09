"""Experimental XRP-only probability estimator; not a validated trading edge."""
import math
from backtest import _prepare_rows, _features, _fit_preprocessor, _transform, _fit_logistic, _predict
from historical_collector import FEATURE_LAG_SECONDS

class PaperProbabilityModel:
    def __init__(self):
        self.fitted = None

    def fit(self, rows, now):
        self.fitted = None
        eligible = [r for r in rows if isinstance(r.get("market_close_ts"), (int,float))
                    and isinstance(r.get("feature_timestamp"), (int,float))
                    and r["market_close_ts"] < now
                    and r["market_close_ts"]-r["feature_timestamp"] == FEATURE_LAG_SECONDS]
        prepared = _prepare_rows(eligible)
        if len(prepared) < 50 or len({r["label"] for r in prepared}) != 2:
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
            last = row["binance_last_candle_timestamp"]
            if not all(math.isfinite(x) for x in (feature,close,last,now)):
                return None
            if close-feature != FEATURE_LAG_SECONDS or not 0 <= now-feature <= 10 or not 0 <= feature-last <= 60:
                return None
            vector = _features(row)
            if vector is None or row.get("xrp_volume") is None:
                return None
            pre, model = self.fitted
            matrix = _transform([{"features":vector}],pre)
            return _predict([matrix[0][:4]],model)[0]
        except (KeyError,TypeError,ValueError,OverflowError):
            return None
