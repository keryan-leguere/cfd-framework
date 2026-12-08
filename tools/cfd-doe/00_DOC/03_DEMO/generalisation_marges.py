"""Généralisation (tirs tenus à l'écart), dilatation d'une cellule, pondération par q̄.

Chiffres de §4.2 et §4.3 du document 03. Lot synthétique de cfd-traj (200 tirs, graine 12345) :

    cfd-traj generer --sortie TRAJ --n-tirs 200
    python generalisation_marges.py TRAJ
"""
import glob, sys
import numpy as np, pandas as pd
d = sys.argv[1]
fs = sorted(glob.glob(f"{d}/tir_*.csv"))
df = pd.concat([pd.read_csv(f).assign(tir=i) for i, f in enumerate(fs)], ignore_index=True)
df["dt"] = df.groupby("tir")["time"].diff().fillna(0.25)
# q̄ = 0.7 p M² (ISA troposphère + stratosphère simplifiée)
h = df.Altitude.values
p = np.where(h < 11000, 101325*(1-2.25577e-5*h)**5.25588, 22632*np.exp(-(h-11000)/6341.6))
df["q"] = 0.7*p*df.Mach**2
mach_niv = np.array([0.1,0.3,0.5,0.7,0.8,0.9,0.95,1.0,1.05,1.1,1.2,1.5,2.0,2.5,3.0,3.5,4.0,4.7])
def niv(v, pas):
    return np.arange(np.floor(df[v].min()/pas)*pas, np.ceil(df[v].max()/pas)*pas+pas/2, pas)
V = ["Mach", "alpha", "beta", "dm", "dn"]
G = {"Mach": mach_niv, **{v: niv(v, 2.5) for v in V[1:]}}
def cellule(s):
    return np.stack([np.clip(np.searchsorted(G[v], s[v].values, side="right")-1, 0, len(G[v])-2) for v in V], 1)
n_box = np.prod([len(G[v]) for v in V])
off = np.array(np.meshgrid(*[[0,1]]*len(V), indexing="ij")).reshape(len(V), -1).T
def noeuds(cells): return np.unique((cells[:, None, :] + off[None]).reshape(-1, len(V)), axis=0)
def dilater(cells):
    o = np.array(np.meshgrid(*[[-1,0,1]]*len(V), indexing="ij")).reshape(len(V), -1).T
    hi = np.array([len(G[v])-2 for v in V])
    return np.unique(np.clip((cells[:, None, :] + o[None]).reshape(-1, len(V)), 0, hi), axis=0)
rng = np.random.default_rng(0)
for n_app in (25, 50, 100, 150):
    taux = []; taux_d = []; nn = []; nd = []
    for rep in range(5):
        perm = rng.permutation(len(fs)); app = set(perm[:n_app]); test = perm[150:]
        a = df[df.tir.isin(app)]; t = df[df.tir.isin(test)]
        ca = np.unique(cellule(a), axis=0); cd = dilater(ca)
        sa = {tuple(c) for c in ca}; sd = {tuple(c) for c in cd}
        ct = [tuple(c) for c in cellule(t)]
        taux.append(np.mean([c in sa for c in ct])); taux_d.append(np.mean([c in sd for c in ct]))
        nn.append(len(noeuds(ca))); nd.append(len(noeuds(cd)))
    print(f"{n_app:4d} tirs appris : noeuds {np.mean(nn):7.0f} → couverture tirs inconnus {np.mean(taux):6.2%}"
          f" | dilaté 1 cellule : noeuds {np.mean(nd):7.0f} ({np.mean(nd)/n_box:.2%} boîte) → {np.mean(taux_d):6.2%}")
# pondération temps vs q̄ : où est l'incidence forte ?
df["at"] = np.hypot(df.alpha, df.beta)
for nom, w in (("temps", df.dt), ("q̄·dt (impulsion aéro)", df.q*df.dt)):
    for seuil in (10, 15, 20):
        print(f"  part {nom:24s} à αt > {seuil:2d}° : {w[df['at']>seuil].sum()/w.sum():.3%}")
c = cellule(df); cells, inv = np.unique(c, axis=0, return_inverse=True); inv = inv.ravel()
for nom, w in (("temps", df.dt.values), ("q̄·dt", (df.q*df.dt).values)):
    ww = np.bincount(inv, weights=w); o = np.argsort(ww)[::-1]; cum = np.cumsum(ww[o])/ww.sum()
    for niveau in (0.99, 0.999):
        k = np.searchsorted(cum, niveau)+1
        print(f"  {niveau:.1%} du {nom:6s} : {k:5d} cellules / {len(cells)}  → {len(noeuds(cells[o[:k]])):6d} noeuds")
print("--- dilatation sélective (150 tirs appris)")
def dilater_axes(cells, axes):
    o = [np.zeros(len(V), int)]
    for a in axes:
        for s in (-1, 1):
            e = np.zeros(len(V), int); e[a] = s; o.append(e)
    o = np.array(o); hi = np.array([len(G[v])-2 for v in V])
    return np.unique(np.clip((cells[:, None, :] + o[None]).reshape(-1, len(V)), 0, hi), axis=0)
for nom, axes in (("Mach", [0]), ("alpha,beta", [1, 2]), ("tous, en croix (pas en diagonale)", [0,1,2,3,4])):
    tx = []; nn = []
    for rep in range(5):
        perm = rng.permutation(len(fs)); a = df[df.tir.isin(perm[:150])]; t = df[df.tir.isin(perm[150:])]
        cd = dilater_axes(np.unique(cellule(a), axis=0), axes); sd = {tuple(c) for c in cd}
        tx.append(np.mean([tuple(c) in sd for c in cellule(t)])); nn.append(len(noeuds(cd)))
    print(f"  dilatation {nom:34s}: noeuds {np.mean(nn):7.0f} → couverture {np.mean(tx):6.2%}")
