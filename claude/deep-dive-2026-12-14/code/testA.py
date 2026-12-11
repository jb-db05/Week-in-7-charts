import json, glob, sys
import numpy as np, pandas as pd
from scipy import stats
D = sys.argv[1]; OUT = sys.argv[2]
def px(s):
    r = json.load(open(glob.glob(f"{D}/px_{s}_*.json")[0]))["chart"]["result"][0]
    idx = pd.to_datetime(r["timestamp"], unit="s").tz_localize("UTC").tz_convert("America/New_York").normalize().tz_localize(None)
    return pd.Series(r["indicators"]["adjclose"][0]["adjclose"], index=idx, name=s).dropna()
P = pd.concat([px(s) for s in ["NET", "QQQ", "IGV"]], axis=1).dropna()
P = P[P.index <= "2026-11-30"]
R = np.log(P).diff().dropna()
# rolling 250d betas, fit on t-250..t-1
res = pd.Series(np.nan, index=R.index); r2 = []
X = np.column_stack([np.ones(len(R)), R.QQQ, R.IGV]); y = R.NET.values
for i in range(250, len(R)):
    b, *_ = np.linalg.lstsq(X[i-250:i], y[i-250:i], rcond=None)
    fit = X[i-250:i] @ b; r2.append(1 - ((y[i-250:i]-fit)**2).sum()/((y[i-250:i]-y[i-250:i].mean())**2).sum())
    res.iloc[i] = y[i] - X[i] @ b
res = res.dropna()
days = res.index
# incidents -> trading day
inc = pd.DataFrame(json.load(open(glob.glob(f"{D}/incidents_*.json")[0])))
inc["t"] = pd.to_datetime(inc.created_at, utc=True).dt.tz_convert("America/New_York").dt.tz_localize(None)
inc["dur"] = (pd.to_datetime(inc.resolved_at, utc=True) - pd.to_datetime(inc.starts_at, utc=True)).dt.total_seconds()/3600
inc["ncomp"] = inc.components.apply(lambda c: len(c) if isinstance(c, list) else 0)
alld = R.index
def tday(ts):
    d = ts.normalize()
    if ts.hour >= 16: d = d + pd.Timedelta(days=1)
    i = alld.searchsorted(d)
    return alld[i] if i < len(alld) else pd.NaT
inc["day"] = inc.t.apply(tday); inc = inc.dropna(subset=["day"])
mc = inc.impact.isin(["major", "critical"])
g = lambda m, col=None: (inc[m].groupby("day").size() if col is None else inc[m].groupby("day")[col].sum()).reindex(alld, fill_value=0)
S = pd.DataFrame(index=alld)
S["S1_all"] = g(inc.impact.notna())
S["S2_majcrit"] = g(mc)
S["S3_critical"] = (g(inc.impact == "critical") > 0).astype(int)
S["S4_majcrit_hours"] = g(mc, "dur").fillna(0)
S["S5_ge5_components"] = g(inc.ncomp >= 5)
S["S6_majcrit_21d"] = S.S2_majcrit.rolling(21).sum()
S["S7_cluster_surprise"] = S.S6_majcrit_21d - S.S6_majcrit_21d.rolling(252).mean().shift(1)
S["S8_minor_placebo"] = g(inc.impact == "minor")
S = S.reindex(days)
e = res
car = lambda a, b: sum(e.shift(-k) for k in range(a, b+1))
W = {"before[-5,-1]": car(-5, -1), "at[0,+1]": car(0, 1), "after[+2,+10]": car(2, 10)}
def acf(x, k): x = x - x.mean(); return (x[:-k]*x[k:]).sum()/(x*x).sum()
def corr_p(x, y):
    x = np.asarray(x, float); y = np.asarray(y, float)
    r = np.corrcoef(x, y)[0, 1]
    s = 1 + 2*sum(acf(x, k)*acf(y, k) for k in range(1, min(len(x)//4, 12)+1))
    neff = max(3, min(len(x), len(x)/max(s, 1e-6)))
    t = r*np.sqrt((neff-2)/(1-r*r)); return r, 2*stats.t.sf(abs(t), neff-2), neff
splits = {"train": ("2019-09-13", "2023-12-31"), "val": ("2024-01-01", "2025-06-30")}
rows = []
for s in S.columns:
    for w, y in W.items():
        row = {"signal": s, "window": w}
        for nm, (a, b) in splits.items():
            df = pd.concat([S[s], y], axis=1).dropna().loc[a:b]
            r, p, ne = corr_p(df.iloc[:, 0], df.iloc[:, 1])
            row[f"{nm}_r"] = round(r, 3); row[f"{nm}_p"] = p; row[f"{nm}_n"] = len(df); row[f"{nm}_neff"] = round(ne)
        rows.append(row)
T = pd.DataFrame(rows)
# BH across 36 (24 A tests + 12 B tests counted as p=1, dropped)
p = np.r_[T.train_p.values, np.ones(12)]; m = len(p); o = np.argsort(p)
q = np.empty(m); q[o] = np.minimum.accumulate((p[o]*m/np.arange(1, m+1))[::-1])[::-1]
T["train_q_BH36"] = q[:len(T)]
T["K1"] = T.train_r <= -0.10
T["K2"] = (T.val_r <= -0.05)
T["K3"] = T.train_q_BH36 <= 0.05
# event study (train & val): major/critical event days, first day per 10-day cluster
ev = {}
for nm, (a, b) in splits.items():
    d = S.loc[a:b]; dd = d.index[d.S2_majcrit > 0]
    keep = []; last = None
    for x in dd:
        if last is None or (days.get_loc(x) - days.get_loc(last)) > 10: keep.append(x); last = x
    out = {}
    for w, y in W.items():
        v = y.reindex(keep).dropna()
        out[w] = (round(v.mean()*100, 2), round(stats.ttest_1samp(v, 0).statistic, 2), len(v))
    ev[nm] = out
# critical-only event study
evc = {}
for nm, (a, b) in splits.items():
    d = S.loc[a:b]; dd = d.index[d.S3_critical > 0]
    evc[nm] = {w: (round(y.reindex(dd).dropna().mean()*100, 2), round(stats.ttest_1samp(y.reindex(dd).dropna(), 0).statistic, 2) if len(y.reindex(dd).dropna()) > 1 else None, len(y.reindex(dd).dropna())) for w, y in W.items()}
pd.set_option("display.width", 250); pd.set_option("display.max_columns", 30)
print("avg rolling R2 (NET ~ QQQ+IGV):", round(np.mean(r2), 3), "| residual days:", len(res), res.index[0].date(), res.index[-1].date())
print("incidents mapped:", len(inc), "| train major/crit days:", int((S.loc[:'2023-12-31'].S2_majcrit > 0).sum()), "val:", int((S.loc['2024':'2025-06-30'].S2_majcrit > 0).sum()))
print(T[["signal", "window", "train_r", "train_p", "train_neff", "val_r", "val_p", "train_q_BH36", "K1", "K2", "K3"]].to_string())
print("\nEvent study, major/critical (declustered 10d): mean CAR % , t, n"); print(json.dumps(ev, indent=1))
print("\nEvent study, critical only:"); print(json.dumps(evc, indent=1))
T.to_csv(f"{OUT}/testA_results.csv", index=False)
res.to_csv(f"{OUT}/NET_residuals.csv"); S.to_csv(f"{OUT}/signals_daily.csv")
json.dump({"event_majcrit": ev, "event_crit": evc, "avg_r2": float(np.mean(r2))}, open(f"{OUT}/testA_events.json", "w"), indent=1)
