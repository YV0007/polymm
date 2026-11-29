"""L006 quick test, part 1 (sketch): what the pass-through surface G_c(h) looks like, with block SEs and the
dispersion test, on MADE-UP numbers shaped like what we know (body ≈ 1, minute 13 larger and faster).
Part 2 (real data) replaces the synthetic block with research/fv/conv_sums.parquet once step 0 exists.
Run: .venv/bin/python learning/L006_surface_method.py  →  learning/L006_surface_sketch.png + printed table.
"""
import numpy as np
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402

rng = np.random.default_rng(6)
TAU = ["0-30", "30-120", "120-300", "300-600", "600-780", "780-840", "840-900"]   # seconds in (τ bins, coarse)
Z = ["0-0.3", "0.3-0.7", "0.7-1.2", "1.2-2"]                                      # |z| bins
H = np.array([0.1, 0.25, 0.5, 1, 2, 5, 30, 60])

# ---- a synthetic "truth" and W windows of sums per cell --------------------------------------------
# Why synthetic here: the real sums file is step 0's output; the card is about reading it, so the shape is
# enough. Amplitude A(τ,|z|): ≈1 in the body, 1.6 in minute 13; speed: half-life 300 ms body, 150 ms minute 13.
A = np.array([[0.9, 0.95, 1.0, 1.0, 1.0, 1.6, 1.3]]).T * np.array([[1.0, 1.0, 0.9, 0.7]])   # τ × |z|
HL = np.array([0.4, 0.3, 0.3, 0.3, 0.3, 0.15, 0.2])                                        # s, by τ
W = 120                                                           # 15-min windows pooled per cell
REGIME = 0.25                                                     # window-to-window wobble of the true G (dependence)
n_cell = np.outer([6, 18, 36, 60, 36, 12, 12], [60, 60, 40, 20])  # rows per window per cell (τ × |z|, thin edges)

def sums(a, hl, n):
    """Per-window sufficient statistics for one cell: Sff, Sfy(h). Rows: f ~ N(0,1) bp, y = G(h) f + noise."""
    G = a * (1 - np.exp(-np.log(2) * H / hl))                      # the response curve of this cell
    out = []
    for _ in range(W):
        # Why a per-window shock: rows inside one 15-min window share a regime, so the true G wobbles between
        # windows. That is the dependence that breaks the i.i.d. √n and is what the block SE must see.
        Gw = G * (1 + REGIME * rng.normal())
        f = rng.normal(size=n)
        e = rng.normal(size=(n, len(H))) * 3.0                     # noise sd 3× the feature: R² ≈ 10 %, as ours
        y = Gw[None, :] * f[:, None] + e
        out.append((f @ f, f @ y, (f[:, None] ** 2 * e ** 2).sum(0)))   # Sff, Sfy, Σf²e² for the i.i.d. SE
    Sff = np.array([o[0] for o in out]); Sfy = np.array([o[1] for o in out]); Sfe = np.array([o[2] for o in out])
    return Sff, Sfy, Sfe

cells = {(i, j): sums(A[i, j], HL[i], n_cell[i, j]) for i in range(len(TAU)) for j in range(len(Z))}

def se_iid(Sff, Sfe):
    """The textbook SE that assumes independent rows: sqrt(Σ f²e²) / Σ f². Shown only to see how wrong it is."""
    return np.sqrt(Sfe.sum(0)) / Sff.sum(0)

def ratio_and_se(Sff, Sfy):
    """G = ΣSfy/ΣSff over windows; block jackknife SE by leaving one window out (subtraction, no refit)."""
    G = Sfy.sum(0) / Sff.sum(0)
    Gw = (Sfy.sum(0)[None, :] - Sfy) / (Sff.sum(0) - Sff)[:, None]
    se = np.sqrt((W - 1) / W * ((Gw - Gw.mean(0)) ** 2).sum(0))
    return G, se

# ---- marginal along τ (sum the sums over |z|) and the dispersion test ------------------------------
h30 = int(np.where(H == 30)[0][0])
marg = []
for i in range(len(TAU)):
    Sff = sum(cells[(i, j)][0] for j in range(len(Z))); Sfy = sum(cells[(i, j)][1] for j in range(len(Z)))
    marg.append(ratio_and_se(Sff, Sfy))
Sff, Sfy, Sfe = cells[(3, 0)]
print(f"body ATM cell at 30 s: block SE = {ratio_and_se(Sff, Sfy)[1][h30]:.3f}, i.i.d. SE = {se_iid(Sff, Sfe)[h30]:.3f} "
      f"(ratio {ratio_and_se(Sff, Sfy)[1][h30] / se_iid(Sff, Sfe)[h30]:.1f}×)")
Gm = np.array([m[0][h30] for m in marg]); SEm = np.array([m[1][h30] for m in marg])
Gbar = np.sum(Gm / SEm**2) / np.sum(1 / SEm**2)                   # precision-weighted pooled value
Q = np.sum((Gm - Gbar) ** 2 / SEm**2)
print(f"τ marginal at 30 s: Q = {Q:.1f} against B-1 = {len(TAU)-1}  (flat would be ≈ {len(TAU)-1})")
for t, g, s in zip(TAU, Gm, SEm):
    print(f"  τ {t:>8s}: G = {g:.3f} ± {s:.3f}")

# ---- figure ----------------------------------------------------------------------------------------
grid = np.array([[ratio_and_se(*cells[(i, j)][:2])[0][h30] for j in range(len(Z))] for i in range(len(TAU))])
gse = np.array([[ratio_and_se(*cells[(i, j)][:2])[1][h30] for j in range(len(Z))] for i in range(len(TAU))])
fig, ax = plt.subplots(1, 3, figsize=(15, 4.6))
x = np.arange(len(TAU))
ax[0].axhspan(1 - 2 * SEm.mean(), 1 + 2 * SEm.mean(), color="#9e9e9e", alpha=0.18, lw=0, label="null band ≈ 1 ± 2 SE")
ax[0].axhline(1, color="#616161", lw=0.8, ls=":")
ax[0].errorbar(x, Gm, yerr=2 * SEm, fmt="o", color="#1f77b4", ms=5, capsize=3, lw=1.4, label="marginal G(τ) ± 2 SE")
ax[0].set_xticks(x); ax[0].set_xticklabels(TAU, rotation=35, fontsize=8); ax[0].set_xlabel("seconds into the window (τ bin)")
ax[0].set_ylabel("G at h = 30 s  (realised / theory)")
ax[0].set_title(f"1. marginal along one axis\nQ = {Q:.0f} vs B−1 = {len(TAU)-1}: the axis carries structure", fontsize=10)
ax[0].legend(fontsize=8, loc="upper left")
im = ax[1].imshow(grid, cmap="Blues", vmin=0.4, vmax=1.8, aspect="auto")
for i in range(len(TAU)):
    for j in range(len(Z)):
        ax[1].text(j, i, f"{grid[i, j]:.2f}\n±{gse[i, j]:.2f}", ha="center", va="center", fontsize=7, color="k" if grid[i, j] < 1.3 else "w")
ax[1].set_xticks(range(len(Z))); ax[1].set_xticklabels(Z, fontsize=8); ax[1].set_xlabel("|z| bin (book moneyness)")
ax[1].set_yticks(range(len(TAU))); ax[1].set_yticklabels(TAU, fontsize=8); ax[1].set_ylabel("τ bin")
ax[1].set_title("2. two-way cell table at h = 30 s\n(each cell: G ± block SE; thin cells have wide SE)", fontsize=10)
fig.colorbar(im, ax=ax[1], shrink=0.8, label="G")
for (i, j), c, lab in (((3, 0), "#1f77b4", "body, at the money"), ((5, 0), "#d62728", "minute 13, at the money")):
    G, se = ratio_and_se(*cells[(i, j)][:2])
    ax[2].errorbar(H, G, yerr=2 * se, fmt="-o", color=c, ms=4, lw=1.6, capsize=2, label=lab)
ax[2].set_xscale("log"); ax[2].axhline(1, color="#616161", lw=0.8, ls=":")
ax[2].set_xlabel("horizon h (s, log)"); ax[2].set_ylabel("G_c(h)")
ax[2].set_title("3. response curve of one cell\nplateau = amplitude, rise = speed (read jointly)", fontsize=10)
ax[2].legend(fontsize=8, loc="upper left")
fig.suptitle("The pass-through surface G_c(h) and how it is read  —  ILLUSTRATION on made-up numbers, not data", fontsize=11)
fig.tight_layout()
fig.savefig("learning/L006_surface_sketch.png", dpi=130)
print("wrote learning/L006_surface_sketch.png")
