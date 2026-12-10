"""Chronologically fitted model candidates and scoring for offline research."""
from collections import defaultdict
import math
import time

import numpy as np
from sklearn.ensemble import HistGradientBoostingClassifier, RandomForestClassifier
from sklearn.isotonic import IsotonicRegression
from sklearn.linear_model import LogisticRegression
from sklearn.pipeline import make_pipeline
from sklearn.preprocessing import StandardScaler

SEED = 20261210
FEATURES = {
    "market_ridge": ("market",),
    "threshold_ridge": ("market", "threshold"),
    "combined_ridge": ("market", "threshold", "momentum"),
    "minus_momentum": ("market", "threshold"),
    "minus_threshold": ("market", "momentum"),
    "minus_market": ("threshold", "momentum"),
    "bucket_ridge": ("market", "threshold", "momentum"),
    "forest": ("market", "threshold", "momentum"),
    "boosted": ("market", "threshold", "momentum"),
}
CHALLENGER = "combined_ridge_platt"


def clip(value):
    return np.clip(value, .001, .999)


def logit(value):
    p = clip(value)
    return np.log(p/(1-p))


def vector(row, groups, name):
    values = [value for group in groups for value in row[group]]
    if "market" in groups and name != "threshold_ridge":
        values.extend((float(logit(row["midpoint"])), row["spread"], row["midpoint"]*row["market"][0]))
    return values


def weights(rows):
    # One unit of effective weight per contract even with varying quote coverage.
    n = defaultdict(int)
    for row in rows:
        n[row["ticker"]] += 1
    result = np.asarray([1/n[row["ticker"]] for row in rows])
    return result / result.mean()


def mature_quotes(rows):
    return [row for row in rows if row["midpoint"] is not None]


def model_for(name):
    if name == "forest":
        return RandomForestClassifier(n_estimators=80, max_depth=5, min_samples_leaf=70,
                                      max_features=.75, n_jobs=1, random_state=SEED)
    if name == "boosted":
        return HistGradientBoostingClassifier(max_iter=70, max_leaf_nodes=10,
                                              min_samples_leaf=70, l2_regularization=4,
                                              early_stopping=False, random_state=SEED)
    return make_pipeline(StandardScaler(), LogisticRegression(C=.05, max_iter=500))


def model_fit(name, rows):
    x = np.asarray([vector(r, FEATURES[name], name) for r in rows])
    y = [r["label"] for r in rows]
    model = model_for(name)
    params = {"logisticregression__sample_weight": weights(rows)} if hasattr(model, "steps") else {"sample_weight": weights(rows)}
    return model.fit(x, y, **params)


def independent_cell_sizes(rows):
    cells = defaultdict(set)
    for row in rows:
        cells[row["band"], int(row[CHALLENGER]*5)].add(row["ticker"])
    return cells


class Forecast:
    def __init__(self, train, calibration):
        fit = mature_quotes(train)
        calibration = mature_quotes(calibration)
        if not fit or not calibration:
            raise ValueError("Missing point-in-time market quotes")
        self.fit_sizes = {}
        self.models = {}
        self.empirical = {}
        self.base = sum(row["label"] for row in {row["ticker"]:row for row in fit}.values())/len({r["ticker"] for r in fit})
        for band in range(5):
            residuals = [r["residual"] for r in fit if r["band"]==band and r["residual"] is not None]
            if not residuals:
                raise ValueError("No official benchmark residuals in a horizon")
            self.empirical[band] = np.sort(residuals)
        for name in FEATURES:
            start = time.perf_counter()
            if name == "bucket_ridge":
                self.models[name] = {}
                for band in range(5):
                    subset = [row for row in fit if row["band"] == band]
                    if len({r["ticker"] for r in subset}) < 100 or len({r["label"] for r in subset}) < 2:
                        raise ValueError("Insufficient fit coverage in time bucket")
                    self.models[name][band] = model_fit(name, subset)
            else:
                self.models[name] = model_fit(name, fit)
            self.fit_sizes[name] = round(time.perf_counter()-start, 4)
        if len({r["ticker"] for r in calibration})<100 or len({r["label"] for r in calibration})<2:
            raise ValueError("At least 100 independent calibration contracts and both labels required")
        self.calibrators = {}
        raw = self.raw(calibration)
        y = [row["label"] for row in calibration]
        w = weights(calibration)
        self.calibrators["combined_ridge_platt"] = LogisticRegression(C=1).fit(
            logit(raw["combined_ridge"]).reshape(-1,1), y, sample_weight=w)
        self.calibrators["combined_ridge_isotonic"] = IsotonicRegression(
            out_of_bounds="clip", y_min=.001,y_max=.999).fit(raw["combined_ridge"],y,sample_weight=w)
        scores = self.score_rows(calibration, with_uncertainty=False)
        self.cells = independent_cell_sizes(scores)

    def raw(self, rows):
        out = {"market_midpoint": np.asarray([r["midpoint"] for r in rows]), "unconditional":np.full(len(rows),self.base)}
        out["empirical_average"] = np.asarray([
            (len(self.empirical[r["band"]])-np.searchsorted(self.empirical[r["band"]],-r["normalized_distance"])+1) /
            (len(self.empirical[r["band"]])+2) for r in rows
        ])
        for name,groups in FEATURES.items():
            x = np.asarray([vector(r,groups,name) for r in rows])
            model = self.models[name]
            if name != "bucket_ridge":
                out[name] = model.predict_proba(x)[:,1]
                continue
            predictions = np.empty(len(rows))
            for band, estimator in model.items():
                indices = [i for i,row in enumerate(rows) if row["band"]==band]
                if indices:
                    predictions[indices] = estimator.predict_proba(x[indices])[:,1]
            out[name] = predictions
        out["equal_ensemble"] = np.mean([out[name] for name in ("market_midpoint","combined_ridge","boosted","forest")],axis=0)
        return out

    def score_rows(self, rows, with_uncertainty=True):
        rows = mature_quotes(rows)
        if not rows:
            return []
        raw = self.raw(rows)
        original = raw["combined_ridge"]
        raw["combined_ridge_platt"] = self.calibrators["combined_ridge_platt"].predict_proba(logit(original).reshape(-1,1))[:,1]
        raw["combined_ridge_isotonic"] = self.calibrators["combined_ridge_isotonic"].predict(original)
        output = []
        for i,row in enumerate(rows):
            scores = {key:float(clip(value[i])) for key,value in raw.items()}
            if with_uncertainty:
                cell = self.cells.get((row["band"],int(scores[CHALLENGER]*5)),())
                # Sampling buffer using distinct training-period calibration markets.
                # This is not a predictive interval and ignores temporal dependence.
                scores["buffer"] = min(.30, .98/math.sqrt(len(cell))) if len(cell)>=25 else None
            output.append(dict(row,**scores))
        return output


def metrics(rows, field):
    if not rows:
        return None
    p = np.asarray([row[field] for row in rows])
    y = np.asarray([row["label"] for row in rows])
    bins = []
    for low in range(10):
        mask = (p>=low/10) & (p<(low+1)/10)
        if mask.any():
            bins.append((low,int(mask.sum()),float(p[mask].mean()),float(y[mask].mean())))
    return dict(n=len(rows), contracts=len({r["ticker"] for r in rows}),
                brier=float(np.mean((p-y)**2)), log_loss=float(-np.mean(y*np.log(p)+(1-y)*np.log1p(-p))),
                accuracy=float(np.mean((p>=.5)==y)), sharpness=float(np.std(p)),
                ece=sum(n*abs(pred-obs) for _,n,pred,obs in bins)/len(y), reliability=bins)


def interval(blocks, *, iterations=800, mean=False):
    # Circular two-calendar-day blocks. Pointwise, not selection-adjusted.
    blocks = np.asarray(blocks)
    if len(blocks)<8:
        return None
    rng = np.random.default_rng(SEED)
    indices = rng.integers(0,len(blocks),size=(iterations,(len(blocks)+1)//2))
    draws = np.stack((indices,(indices+1)%len(blocks)),axis=2).reshape(iterations,-1)[:,:len(blocks)]
    sums = blocks[draws].sum(axis=1)
    if mean:
        sums = sums[sums[:,1]>0]
        if not len(sums):
            return None
    estimates = sums[:,0]/sums[:,1] if mean else sums[:,0]
    return [float(p) for p in np.quantile(estimates,[.025,.975])]


def calendar_blocks(daily):
    return [daily.get(day, (0,0)) for day in range(int(min(daily)),int(max(daily))+1)] if daily else []


def brier_delta(rows, field):
    daily = defaultdict(lambda:[0.,0])
    for row in rows:
        out = daily[row["opened"]//86400]
        y = row["label"]
        out[0]+=(row[field]-y)**2-(row["market_midpoint"]-y)**2
        out[1]+=1
    return interval(calendar_blocks(daily),mean=True)
