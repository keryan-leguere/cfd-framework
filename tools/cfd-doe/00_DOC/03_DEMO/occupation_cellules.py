"""Démo chiffrée : boîte globale vs bandes de Mach vs cellules visitées vs HDR temporel.

Chiffres de §4.1 du document 03. Lot synthétique de cfd-traj (200 tirs, graine 12345) :

    cfd-traj generer --sortie TRAJ --n-tirs 200
    python occupation_cellules.py TRAJ
"""
import glob, sys
import numpy as np, pandas as pd
d = sys.argv[1]
fs = sorted(glob.glob(f"{d}/tir_*.csv"))
df = pd.concat([pd.read_csv(f).assign(tir=i) for i, f in enumerate(fs)], ignore_index=True)
df["dt"] = df.groupby("tir")["time"].diff().fillna(0.25)
V = ["Mach", "alpha", "beta", "dm", "dn", "dl"]
print("points", len(df), "tirs", len(fs))
print(df[V].describe().loc[["min", "max"]].round(2).to_string())
# grilles de table (pas typiques)
mach_niv = np.array([0.1,0.3,0.5,0.7,0.8,0.9,0.95,1.0,1.05,1.1,1.2,1.5,2.0,2.5,3.0,3.5,4.0,4.7])
def niv(v, pas):
    lo, hi = np.floor(df[v].min()/pas)*pas, np.ceil(df[v].max()/pas)*pas
    return np.arange(lo, hi+pas/2, pas)
G = {"Mach": mach_niv, "alpha": niv("alpha", 2.5), "beta": niv("beta", 2.5),
     "dm": niv("dm", 2.5), "dn": niv("dn", 2.5), "dl": niv("dl", 2.5)}
for v in V: print(v, len(G[v]), "niveaux")
def run(vars_):
    n_box = np.prod([len(G[v]) for v in vars_])
    idx = np.stack([np.clip(np.searchsorted(G[v], df[v].values, side="right")-1, 0, len(G[v])-2) for v in vars_], 1)
    cells, inv = np.unique(idx, axis=0, return_inverse=True)
    inv = inv.ravel()
    # sommets des cellules visitées = noeuds nécessaires sans extrapolation
    off = np.array(np.meshgrid(*[[0,1]]*len(vars_), indexing="ij")).reshape(len(vars_), -1).T
    nodes = np.unique((cells[:, None, :] + off[None]).reshape(-1, len(vars_)), axis=0)
    # HDR temporel : cellules triées par temps passé, 99 % du temps de vol
    w = np.bincount(inv, weights=df["dt"].values); order = np.argsort(w)[::-1]
    cum = np.cumsum(w[order]) / w.sum()
    k99 = np.searchsorted(cum, 0.99) + 1
    nodes99 = np.unique((cells[order[:k99]][:, None, :] + off[None]).reshape(-1, len(vars_)), axis=0)
    # bandes de Mach (cfd-traj) : boîte par bande sur les niveaux
    bandes = [0.1, 0.8, 1.2, 2.0, 3.0, 4.7]; n_band = 0
    for lo, hi in zip(bandes[:-1], bandes[1:]):
        s = df[(df.Mach >= lo) & (df.Mach <= hi)]
        n = ((mach_niv >= lo) & (mach_niv <= hi)).sum()
        for v in vars_[1:]:
            g = G[v]; n *= ((g >= np.floor(s[v].min()/2.5)*2.5) & (g <= np.ceil(s[v].max()/2.5)*2.5)).sum()
        n_band += n
    print(f"{'+'.join(vars_):32s} boîte {n_box:>10,d} | bandes {n_band:>9,d} ({n_band/n_box:6.1%})"
          f" | cellules visitées → noeuds {len(nodes):>7,d} ({len(nodes)/n_box:6.2%}) | 99 % du temps {len(nodes99):>7,d} ({len(nodes99)/n_box:6.2%})")
run(["Mach", "alpha", "beta"])
run(["Mach", "alpha", "beta", "dm", "dn"])
run(["Mach", "alpha", "beta", "dm", "dn", "dl"])
# corrélation de trim
for a, b in [("alpha", "dm"), ("beta", "dn")]:
    c = np.polyfit(df[a], df[b], 1); r = df[b] - np.polyval(c, df[a])
    print(f"trim {b} ≈ {c[0]:.3f}·{a} + {c[1]:.3f}  résidu σ={r.std():.3f}°  plage {df[b].min():.1f}…{df[b].max():.1f}")
# où est l'incidence : par Mach
df["at"] = np.degrees(np.arctan2(np.hypot(np.sin(np.radians(df.beta)), np.sin(np.radians(df.alpha))*np.cos(np.radians(df.beta))), np.cos(np.radians(df.alpha))*np.cos(np.radians(df.beta))))
for lo, hi in zip([0.1,0.8,1.2,2,3],[0.8,1.2,2,3,4.7]):
    s = df[(df.Mach>=lo)&(df.Mach<hi)]
    print(f"M [{lo},{hi}[  temps {s.dt.sum()/df.dt.sum():5.1%}  αt q99.9 {s['at'].quantile(.999):5.1f}°  max {s['at'].max():5.1f}°")
