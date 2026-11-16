"""Builds research/s1/walkthrough.html: each S1 chart followed by what it measures, how it is computed
and how to read it, as one self-contained page (images embedded). Run from the repo root:
    .venv/bin/python research/s1/make_walkthrough.py
"""
import base64, pathlib
R = pathlib.Path("research/s1")
img = lambda n: "data:image/png;base64," + base64.b64encode((R / n).read_bytes()).decode()

sections = []

sections.append(("1 · Who moves first: Hayashi–Yoshida lead–lag", "hy_curves.png", r"""
<p class="q"><b>Question:</b> when Binance perp's price changes, how many milliseconds later (or earlier) does each other venue change?</p>
<h4>The metric</h4>
<p>For two venues, take every change of each one's mid price on its own timestamps (no grid). Shift venue Y's clock by $\theta$. Wherever a perp price interval and a shifted Y interval overlap, multiply their price changes and add everything up:</p>
$$U(\theta) = \sum_i \sum_j \Delta X_i\,\Delta Y_j\;\mathbf 1\{I_i \cap (J_j-\theta)\neq\emptyset\},\qquad \rho(\theta)=\frac{U(\theta)}{\sqrt{RV_X\,RV_Y}}$$
<p>$\rho(\theta)$ is a correlation; $RV$ is each venue's realized variance from 1-second changes. The shift with the highest correlation, $\theta^\ast$, is the lag. <b>$\theta^\ast&gt;0$ means the venue moves after the perp.</b></p>
<h4>How it was computed</h4>
<ul>
<li>8 hours chosen from the S0 volatility table: two days × busy Asia, quiet, US open, late.</li>
<li>$\theta$ from −1.5 s to +1.5 s in 10 ms steps (to +5 s for Polymarket); only clean stretches of both feeds.</li>
<li>Each Polymarket 15-minute window is its own stretch, so the jump when one token ends and the next starts never counts as a price move.</li>
</ul>
<p><b>Why no grid:</b> putting prices on a 100 ms grid lumps every move inside one bin together and makes lags under 100 ms invisible. This is the Epps effect.</p>
<h4>How to read it</h4>
<ul>
<li><b>Thin lines</b> are single hours, the <b>bold line</b> is their mean, and the <b>dashed line</b> marks $\theta^\ast$ of the mean.</li>
<li>The <b>shape</b> matters as much as the peak. A sharp peak with nothing on the left is a pure follower. Mass on the left means the venue sometimes moves first.</li>
</ul>
<h4>What it shows</h4>
<ul>
<li><b>OKX (−20 ms) and Bybit (0 ms):</b> sharp peak at zero with a heavy left side. Simultaneous with the perp, and sometimes ahead. These are co-leaders.</li>
<li><b>Binance spot (+30 ms):</b> follows the perp, but by less than the ±10–25 ms error of its reconstructed timestamp.</li>
<li><b>Coinbase (+80 ms):</b> the textbook follower. Flat before 0, sharp peak at +80 ms, lag between 70 and 90 ms in all 8 hours.</li>
<li><b>Hyperliquid (+480 ms):</b> a broad hump, because it updates in blocks.</li>
<li><b>Polymarket (+150 ms):</b> a broad peak, because its mid changes only ~6 000 times an hour against the perp's 30–90 000.</li>
</ul>
<p class="warn"><b>Caveats:</b> venue clocks agree to about ±10 ms, so anything under ~20 ms counts as simultaneous. A few thin lines sit high across every $\theta$: those are quiet hours where a slow trend inflates the normaliser. That moves the level, never the peak's position.</p>
"""))

sections.append(("2 · How a move travels: cross-venue response curves", "response_curves.png", r"""
<p class="q"><b>Question:</b> when one venue jumps, how much of that jump shows up at another venue, and when?</p>
<h4>The metric (an event study)</h4>
<p>An <b>event</b> is a venue's mid moving at least 1 bp within one 100 ms bin of its own clock: 38 724 events for the perp. For target venue $j$ at horizon $h$:</p>
$$R_j(h) = \frac{\text{mean over events of } s_e\,\big(p_j(t_e+h)-p_j(t_e-100\,\text{ms})\big)}{\text{mean }|\text{event move}|}$$
<p>$s_e = \pm1$ is the event's direction, so up and down moves both count positively. <b>1.0 means the target has moved by the full size of the event.</b></p>
<h4>How it was computed</h4>
<ul>
<li>Every venue on a 100 ms grid of its <b>own</b> timestamps; $h$ from −1 s to +5 s.</li>
<li>Averaged within each hour, then across the 51 hours. The band is ±2 standard errors <b>across hours</b>: hours are the independent samples, events inside one hour are not.</li>
</ul>
<h4>How to read it</h4>
<ul>
<li><b>Top row:</b> the perp jumps, and the coloured line is the other venue. <b>Bottom row:</b> the other venue jumps, and the red line is the perp. Red in the top row is the perp's own path.</li>
<li><b>Below zero before 0 s:</b> the target was already moving in that direction, so it partly leads.</li>
<li><b>How fast it rises after 0:</b> the lag.</li>
<li><b>Level at 5 s:</b> the pass-through. Above 1 means the move kept going.</li>
</ul>
<h4>What it shows</h4>
<ul>
<li><b>OKX and Bybit</b> reach 0.8 in the same 100 ms bin. They had already moved about a quarter of the jump in the second before it, so they move with the perp, not after it.</li>
<li><b>Spot</b> reaches 0.50 in the same bin and 0.76 by +100 ms. <b>Coinbase</b> is at 0.31 in the bin and 0.78 by +100 ms: an 80 ms lag.</li>
<li><b>Hyperliquid</b> is at 0.02 in the bin, 0.53 at +500 ms and 0.95 at 1 s.</li>
<li><b>Bottom row, the reverse.</b> When Coinbase jumps, the perp had already done 83 % of that jump in the second before; for spot it is 50 %, for Hyperliquid more than 100 %. Their jumps are catching up, not news.</li>
<li><b>Momentum.</b> The perp's own curve climbs from 0.99 to 1.26: a 1 bp jump is followed by about another 0.26 bp in the same direction within 5 s. Every venue shows it, so the nowcast must treat a jump as the start of a move.</li>
</ul>
"""))

sections.append(("3 · The Polymarket book's response time (the speed edge)", "pm_response.png", r"""
<p class="q"><b>Question:</b> after a perp move, how long until the Polymarket 15-minute book reflects it? That time minus our own delay is our window.</p>
<h4>Left panel: the mid's path</h4>
<p>The same event study as chart 2, with the target being the Polymarket 15-minute Up mid in cents, divided by the perp move in bp. The unit is <b>¢ per bp</b>.</p>
<ul>
<li>Polymarket is on its own server timestamp.</li>
<li>The first 30 s and last 60 s of each window are left out, because the token's sensitivity to BTC changes sharply there. The window roll is never crossed.</li>
<li>Lines for perp moves of at least 1, 2 and 5 bp. The dashed line is our median feed delay (133 ms): the moment we have the move.</li>
</ul>
<p>For moves of at least 1 bp, the full response is <b>1.45 ¢ per bp</b>. The book has ~15 % of it when our feed arrives, 43 % at 300 ms, <b>half at 400 ms</b> and 80 % at 900 ms. That held on all three days, with a per-hour range of 300–500 ms.</p>
<p>Bigger moves look smaller and slower <b>per bp</b>: 0.98 ¢ at 2 bp, 0.37 ¢ at 5 bp. Big moves cluster in volatile hours, where the token reacts less to each bp, and some of them reverse. The 5 bp line is only 195 events in 4 hours.</p>
<h4>Middle panel: has the book moved yet?</h4>
$$\text{excess}(h) = P\big(\text{mid changed by } t+h \mid \text{event}\big) - P\big(\text{mid changed by } t+h \mid \text{random moment}\big)$$
<p>This rises to half its peak by +200 ms and peaks around +500 ms. So <b>the first quotes adjust early, and most of the price adjustment follows later.</b> It falls again at long horizons because by then the mid has usually changed anyway.</p>
<h4>Right panel: the reverse test</h4>
<p>Here the event is the Polymarket mid moving at least 1 ¢; we plot the perp, in bp, signed by the book's move. The perp had already risen about 1 bp in the second <b>before</b>; the small drift after it matches the perp's own momentum. <b>The book does not lead BTC.</b></p>
<h4>The speed edge</h4>
$$\text{window} \approx t_{50}^{\text{book}} - \text{our perp delay} \approx 400 - 133 \approx 270\ \text{ms}$$
<p>Minus about 25 ms for our order to reach Polymarket, that leaves ~240 ms. On a typical 1 bp move, about 1.2 ¢ of stale price is still in the book when we know, on ~760 such moves an hour. <b>That is a window, not a profit.</b> S4 tests whether it pays after fills, queue position and fees.</p>
"""))

sections.append(("3b · BTC and the book on one chart: where we could act", "pm_vs_btc.png", r"""
<p class="q"><b>Question:</b> put the BTC jump and the book's response side by side. When could we act, and how much stale price is left at that moment?</p>
<h4>What is plotted</h4>
<ul>
<li><b>Top panel.</b> The same ≥ 1 bp jumps as chart 3. Two lines, each as a share of where it ends 5 s later (1.0 = its final level). <b>Red:</b> Binance perp's own path. <b>Pink:</b> the Polymarket 15-minute Up mid. They share one axis because bp and ¢ are different units, and a second y-scale would invite meaningless comparisons.</li>
<li><b>Bottom panel.</b> Cents per bp of BTC move still missing from the book: $1.45\ \text{¢} - \text{book's move so far}$. That is the stale price on the table at each moment.</li>
</ul>
<h4>The marks</h4>
<ul>
<li><b>Black dashed, 133 ms:</b> our server has the Binance jump (median feed delay, S0).</li>
<li><b>Green dashed, ~158 ms:</b> our order could reach Polymarket (+ ~25 ms one way; the server-to-Polymarket round trip is ~50 ms, D-031).</li>
<li><b>Pink dotted, ~360 ms:</b> the book has done half its move. Chart 3's 400 ms is the first whole 100 ms step past half-way; this one is interpolated.</li>
<li><b>Green area:</b> the window we could act in.</li>
</ul>
<h4>What it shows</h4>
<ul>
<li>BTC does 79 % of its move in the jump itself, then drifts a little further.</li>
<li>When our order could land, <b>BTC is 86 % done and the book only 19 %</b>. About <b>1.17 ¢ per bp</b> is still missing from the book; by the half-way point it is 0.73 ¢.</li>
<li>Example: on a 2 bp jump, about 2.4 ¢ of the token's fair move is not yet in the book when we could act. A taker can buy those stale offers. A maker whose quote is the stale one gets picked off, unless they cancel inside this window.</li>
</ul>
<p class="warn"><b>Caveat:</b> this is the average mid. It does not yet say how much size sits at the stale price, or whether faster traders take it first. S4 measures that, with fills and fees.</p>
"""))

sections.append(("4 · Who carries the information: VECM information shares", "information_shares.png", r"""
<p class="q"><b>Question:</b> not who is first, but whose moves stick. Which venue's innovations end up in the permanent BTC price?</p>
<h4>The model</h4>
<p>All venues price the same BTC, so their gaps must close (they are cointegrated). On the 100 ms grid of each venue's own timestamps, with log mids in bp, fitted by OLS hour by hour:</p>
$$\Delta p_t = \alpha\,(\beta' p_{t-1}) + \sum_{k=1}^{10}\Gamma_k\,\Delta p_{t-k} + e_t,\qquad \beta'p = (p_j - p_{\text{perp}})_j$$
<p>$\alpha$ says who corrects when a gap opens. <b>The venue that does not correct is the leader.</b> The direction $\alpha$ cannot touch, $\alpha_\perp$, gives the common efficient price, with weights $\psi$.</p>
<h4>The two shares</h4>
<ul>
<li><b>Hasbrouck information share:</b> $IS_i = ([\psi F]_i)^2/(\psi\Omega\psi')$, where $F$ is the Cholesky factor of the residual covariance $\Omega$. It depends on the order of the venues, so we compute all 720 orderings and report the <b>min–max bounds</b> and their <b>average</b>. The averages sum to 1; the midpoints of the bounds do not.</li>
<li><b>Gonzalo–Granger component share:</b> $CS_i = \alpha_{\perp,i}/\sum_j\alpha_{\perp,j}$, each venue's weight in the common price. It doesn't depend on the ordering.</li>
<li><b>Information leadership share</b> (bottom-right panel): combines the two to remove quote noise. It is shown but <b>not used</b>, because it is unstable when the information-share bounds are this wide.</li>
</ul>
<h4>How to read the four panels</h4>
<ul>
<li><b>Top-left:</b> information-share midpoint per hour. The pink band is the perp's own bounds, from 0.03 to 0.86. That width is the main message: at 100 ms the three perps' surprises are 0.72–0.75 correlated, because they move inside the same bin, so their order cannot be resolved. Hasbrouck can't order moves that land in the same bin.</li>
<li><b>Top-right:</b> component share per hour. Bybit is highest here, but that is an artifact. Its feed is a 100 ms snapshot that lines up with the grid. On a 20 ms clock, Bybit's share drops to 0.04.</li>
<li><b>Bottom-left:</b> by session. Coinbase rises from ~0.07 in Asian hours to 0.15–0.18 in Europe, US and late hours. The perps stay flat.</li>
<li><b>Bottom-right:</b> the leadership share, perp against each venue. It says the perp leads Hyperliquid and Coinbase; against spot it contradicts every other test, which is why it isn't used.</li>
</ul>
<h4>Main numbers (averaged over orderings, all 51 hours)</h4>
<table><tr><th>Venue</th><th>100 ms</th><th>20 ms (8 hours)</th></tr>
<tr><td>Binance perp</td><td>0.25</td><td>0.35</td></tr><tr><td>OKX perp</td><td>0.26</td><td>0.28</td></tr>
<tr><td>Bybit perp</td><td>0.32</td><td>0.04</td></tr><tr><td>Binance spot</td><td>0.10</td><td>0.32 (not trusted: its timestamp is reconstructed)</td></tr>
<tr><td>Coinbase</td><td>0.06</td><td>0.02</td></tr><tr><td>Hyperliquid</td><td>0.002</td><td>—</td></tr></table>
<p class="warn"><b>Takeaway:</b> this chart answers <i>who is in the leading group</i>: the three perps together carry about 80 %. The order <i>within</i> the group comes from chart 1 and the 20 ms run, not from these midpoints.</p>
"""))

css = """
:root{--bg:#fff;--fg:#1d1d1f;--mut:#5b5b66;--card:#f6f6f8;--line:#e3e3e8;--acc:#2f6fd0;--warn:#a05a00}
@media (prefers-color-scheme:dark){:root{--bg:#141416;--fg:#ececf0;--mut:#a0a0aa;--card:#1d1d21;--line:#2c2c33;--acc:#6aa8ff;--warn:#f0b35a}}
body{background:var(--bg);color:var(--fg);font:15px/1.6 -apple-system,BlinkMacSystemFont,"Segoe UI",sans-serif;margin:0}
.w{max-width:980px;margin:0 auto;padding:24px 16px 64px}
h1{font-size:24px;margin:0 0 4px} .sub{color:var(--mut);margin:0 0 24px}
section{border-top:1px solid var(--line);padding-top:20px;margin-top:28px}
h2{font-size:19px;margin:0 0 12px} h4{margin:18px 0 6px;font-size:15px;color:var(--acc)}
img{width:100%;border-radius:8px;border:1px solid var(--line);background:#fff}
.q{background:var(--card);padding:10px 14px;border-radius:8px}
.warn{color:var(--warn)} ul{padding-left:20px} li{margin:4px 0}
table{border-collapse:collapse;margin:8px 0} td,th{border-bottom:1px solid var(--line);padding:4px 12px;text-align:left}
"""
body = "".join(f'<section><h2>{t}</h2><img src="{img(f)}" alt="{t}"/>{txt}</section>' for t, f, txt in sections)
html = f"""<!doctype html><html><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>S1 chart walkthrough</title>
<link rel="stylesheet" href="https://cdn.jsdelivr.net/npm/katex@0.16.11/dist/katex.min.css">
<script defer src="https://cdn.jsdelivr.net/npm/katex@0.16.11/dist/katex.min.js"></script>
<script defer src="https://cdn.jsdelivr.net/npm/katex@0.16.11/dist/contrib/auto-render.min.js" onload="renderMathInElement(document.body,{{delimiters:[{{left:'$$',right:'$$',display:true}},{{left:'$',right:'$',display:false}}]}})"></script>
<style>{css}</style></head><body><div class="w">
<h1>S1 · Price discovery: chart walkthrough</h1>
<p class="sub">BTC 15-minute markets, data 11-13 → 11-15 (weekend). Every series on the venue's own timestamp (D-046). Each chart is followed by what it measures, how it is computed, how to read it and what it shows.</p>
{body}</div></body></html>"""
pathlib.Path("research/s1/walkthrough.html").write_text(html)
print(len(html))
