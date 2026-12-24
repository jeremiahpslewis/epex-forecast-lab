# Independent reproduction of CF-MARKETS-001 trend7: own feature code from the DE price cache in $CF_SCRATCH (prices stay in scratch). Prints aggregates only.
# usage: python lab/research/cf/decomp/repro_trend7.py ll89 strict120   (panel_<name>.pkl / manifest_<name>.pkl in $CF_SCRATCH)
import sys, warnings, os; warnings.filterwarnings("ignore")
sys.path.insert(0,"lab/research/cf/decomp")
import pandas as pd, numpy as np, decomp as C, score as S
from datetime import date, timedelta
SP=os.environ["CF_SCRATCH"]
pr=pd.read_parquet(SP+"/labsp/cf_panel/prices_DE_LU.parquet")["price"].tz_convert("Europe/Berlin")
dm=pr.groupby(pr.index.date).mean()
def trend7(D):
    try: return dm[D-timedelta(1)]-np.mean([dm[D-timedelta(k)] for k in range(2,9)])
    except KeyError: return np.nan
out=[date(2026,12,d) for d in (3,4,5,6)]
for name in sys.argv[1:]:
    P=pd.read_pickle(f"{SP}/panel_{name}.pkl"); M=pd.read_pickle(f"{SP}/manifest_{name}.pkl"); M.index=pd.Index(M.index)
    P=P[~P.index.get_level_values(0).isin(out)]
    dd=sorted(set(P.index.get_level_values(0)))
    X=pd.DataFrame({"trend7":[trend7(d) for d in dd]},index=pd.Index(dd))
    # check vs CF-MARKETS correlation lead: corr with alpha*
    a=C.decompose(P)["a_star"]; print(name,"corr(trend7, alpha*)",round(X.trend7.reindex(a.index).corr(a),3), "n",len(a))
    o=S.compare(P,X,regime=1-M.icon_share_DE,min_train=28)
    print(S.compare_table(o))
    for tag,XX in (("lag0",X),("lag+1d",S.fragile(X))):
        r=S.walk_forward(P,XX,min_train=28).summary
        print(f"  {tag}: n {r['n_days']} vs none {C.fmt(r['gain_vs_none'])} vs M0 {C.fmt(r['gain_vs_m0'])}")
