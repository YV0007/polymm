"""Builds research/s2/walkthrough.html: each S2 chart followed by what it measures, how it is computed
and how to read it, then the review points, as one self-contained page (images embedded). Run from the
repo root:  .venv/bin/python research/s2/make_walkthrough.py
"""
import base64
import pathlib
import sys

sys.path.insert(0, "research/s1")
R = pathlib.Path("research/s2")
img = lambda n: "data:image/png;base64," + base64.b64encode((R / n).read_bytes()).decode()  # noqa: E731

S = []
S.append(("0 · The contract in one picture", None, r"""
<p class="q"><b>What pays:</b> a BTC 15-minute "Up" token pays 1 USD if Chainlink's 60-second TWAP at the window's end is at least its value at the start. Gamma publishes both values: <code>priceToBeat</code> (start) and <code>finalPrice</code> (end).</p>
<p>Four oracle streams are recorded, each value stamped with the second it is for:</p>
<ul>
<li><b>Chainlink:</b> the BTC/USD price, once a second.</li>
<li><b>TWAP60:</b> Chainlink's own 60-second average. This is the stream that settles the market.</li>
<li><b>Pyth:</b> a second oracle.</li>
<li><b>RTDS:</b> another copy of Chainlink.</li>
</ul>
<p>S2 asks three things:</p>
<ol>
<li>What exactly is the paying number, and can we rebuild it?</li>
<li>What is Chainlink made of, and how far does it trail the exchanges?</li>
<li>How uncertain is the settlement $m$ seconds before the end?</li>
</ol>
<p>Data: 11-13 21:07 → 11-16 00:00 UTC, <b>202 resolved windows</b>, weekend only.</p>
"""))

S.append(("1 · What Chainlink and Pyth are made of", "oracle_anatomy.png", r"""
<p class="q"><b>Question:</b> when the exchanges move, when does that reach each oracle, and from which exchanges does the oracle take its price?</p>
<h4>Left panel: the lag kernel</h4>
<p>Take the oracle's change over one second, $(s-1, s]$. Regress it on the exchange composite's changes in 200 ms slices over the previous 3 seconds. The composite is the mean of Binance perp, OKX and Bybit, the S1 leaders.</p>
$$\Delta y_s = a + \sum_j b_j\,\Delta c_{\text{slice } j} + \varepsilon_s$$
<p>Each step of the curve is one $b_j$: <b>how much of the composite's move in that 200 ms slice shows up in this second of the oracle.</b> If the oracle were the composite delayed by exactly $\ell$, you would see a flat plateau of height 1, one second wide, centred at $\ell + 0.5$ s before the oracle's timestamp. So:</p>
<ul>
<li><b>Level lag</b> $\ell$ = the plateau's centre − 0.5 s. <b>Chainlink 0.57 s, Pyth 0.26 s.</b></li>
<li><b>Pass-through</b> = sum of the steps × 0.2: how much of a move eventually arrives. Chainlink 0.93, Pyth 0.95.</li>
<li><b>Shape:</b> Chainlink's curve is a hump about 1.5 s wide, not a sharp step. Chainlink <b>smooths</b>: one exchange move is spread over about two of its prints. Pyth's hump sits ~0.3 s to the right, closer to the composite.</li>
<li>The RTDS line lies exactly on Chainlink's. It is the same data arriving ~230 ms later.</li>
</ul>
<h4>Right panel: the venue mix</h4>
<p>Each exchange's 200 ms changes are filtered through the oracle's own lag curve, so the timing lines up. Then the oracle's change is regressed on all six filtered series, with the weights forced to be ≥ 0, and shown as shares summing to 1.</p>
<ul>
<li><b>Chainlink:</b> roughly equal parts Binance perp (0.22), Binance spot (0.23), Coinbase (0.22), Bybit (0.18) and OKX (0.15). <b>No Hyperliquid.</b> The same within ±0.05 on each of the three days.</li>
<li><b>Pyth</b> leans more on Binance and less on Coinbase (0.12).</li>
<li>Coinbase counts in Chainlink about as much as Binance, but in S1's price discovery it had only 0.06. Chainlink aggregates exchanges, US-dollar ones included; it does not follow the leader.</li>
</ul>
<p class="warn"><b>Caveat:</b> the exchanges are about 0.9 correlated, so treat the shares as ±0.05. Any one exchange alone explains 77–79 % of Chainlink's moves; the mix adds 2–3 points. For the nowcast, <b>Chainlink ≈ the exchange composite, lagged 0.57 s and smoothed</b>. Getting the lag and smoothing right matters more than the exact mix.</p>
"""))

S.append(("2 · Rebuilding the paying number", "twap_rebuild.png", r"""
<p class="q"><b>Question:</b> which Chainlink seconds does the published TWAP average, and can we reproduce Gamma's official prices from what we record?</p>
<h4>Left panel: the convention</h4>
<p>For every published TWAP value at second $s$, test which 60-second window of Chainlink prints reproduces it <b>exactly</b> (within 0.005 bp):</p>
$$\mathrm{TWAP}_s \stackrel{?}{=} \frac{1}{60}\sum_{k=s-d-59}^{s-d}\mathrm{CL}_k \qquad d = 0,1,\dots,6$$
<ul>
<li>$d = 3$ wins in 57 % of seconds and $d = 2$ in 31 %; 11 % match neither exactly.</li>
<li>Whether the next second has the same $d$ is a coin flip (50 %), with no pattern by hour.</li>
<li><b>Reading:</b> Chainlink computes the TWAP from its own sub-second reports, over a window that ends ~2.6 s before the label. Our whole-second prints fall on either side of that edge; the 11 % are prints the edge cuts through. Consistency check: the TWAP repeats its previous value in 25 % of seconds, which happens exactly when the window does not advance.</li>
</ul>
<h4>Right panel: rebuilding <code>finalPrice</code></h4>
<p>Error of each rebuild against Gamma's official end price, in bp:</p>
<ul>
<li><b>Our recorded TWAP stream at the end second:</b> exactly 0 on all 202 windows. So <b>the settlement value is a stream we already record live</b>.</li>
<li><b>The mean of our 1 s Chainlink prints, $d = 3$</b> (blue): median 0.001 bp. With the 3/2 mix (green): max 0.49 bp.</li>
<li><b>Exchanges only</b> (composite, lagged 0.57 s, level-matched by a trailing 15-min median): median 0.19 bp, max 1.28 bp. Not on the chart; see the table.</li>
<li><b>Chainlink at the end second, no averaging</b> (red, clipped at ±1.5): median 2.5 bp, worst <b>54 bp</b>. This is what you get if you think the market settles on the price at the end time.</li>
</ul>
<p><b>Checkpoint 1 passes:</b> the plan said "within a few bp, or stop". We are within 1 bp everywhere.</p>
"""))

S.append(("3 · How uncertain the settlement is near the end", "tau_eff.png", r"""
<p class="q"><b>Question:</b> $m$ seconds before the end, how far can the final TWAP still move? Does the averaging law hold on data?</p>
<h4>The law</h4>
<p>The TWAP averages Chainlink over $[T-62,\,T-3]$. At $t = T-m$, part of that window is already in the past and known. $n_f = \min(\max(m-3,0),60)$ seconds of it are still to come. Under a random walk, the best forecast replaces each future second by today's price:</p>
$$\hat F_m = \frac{1}{60}\Big(\sum_{\text{known seconds}}\mathrm{CL}_k + n_f\,\mathrm{CL}_t\Big)$$
<p>Its error comes only from the future seconds. The last one counts once, the one before it twice, and so on:</p>
$$\mathrm{Var} = \frac{\sigma^2}{3600}\sum_{i=1}^{n_f} i^2 + \sigma^2\max(m-63,0) = \sigma^2\,\tau_{\mathrm{eff}}(m)$$
<p><b>Example:</b> at $m = 63$ s the whole minute is still ahead, yet $\tau_{\mathrm{eff}} = 20.5$ s, not 60 s. Averaging cuts the remaining variance by a factor of ~3. At $m \le 3$, $\tau_{\mathrm{eff}} = 0$: the outcome is already fixed.</p>
<h4>Left panel: realised error vs the two laws</h4>
<ul>
<li><b>Black:</b> realised root-mean-square error of $\hat F_m$ against the true <code>finalPrice</code>, over the 202 windows.</li>
<li><b>Blue:</b> $\sigma\sqrt{\tau_{\mathrm{eff}}(m)}$, the averaging law. <b>Grey dotted:</b> $\sigma\sqrt{m}$, the law for a single price at $T$.</li>
<li>$\sigma$ comes from 1-minute Chainlink changes over the previous hour. It is known at the time, and 1-minute changes avoid the bias of Chainlink's own smoothing.</li>
<li><b>Red dashed:</b> the same forecast with the exchange composite as the "now" price. Only 1–10 % better: the remaining random walk dwarfs Chainlink's 0.6 s lag.</li>
<li>The black line follows the blue one, not the grey one. The flat part at 0.1 bp for $m \le 5$ is the 2-vs-3-second ambiguity from chart 2, not a failure of the law.</li>
</ul>
<h4>Right panel: the variance ratio</h4>
<p>$\text{VR}(m) = \text{mean}\big(\text{err}^2 / (\sigma^2\tau_{\mathrm{eff}})\big)$, with ±2 standard errors. <b>1 means the law holds.</b></p>
<ul>
<li>From 7 s to 5 min it sits at 0.9–1.5, within about two standard errors of 1.</li>
<li>The points at 4–5 s are the ambiguity floor divided by a variance near zero. They are shown at the top edge.</li>
<li>Against the single-price law the ratio is 0.002–0.3 in the last minute: that law overstates the variance 3–100×.</li>
</ul>
<h4>Why it is worth cents</h4>
<p>An at-the-money token moves $\phi(0)/(\text{SD in bp})$ per bp of settlement price:</p>
<table><tr><th>Seconds before the end</th><th>True ¢ per bp</th><th>What a single-price quoter believes</th></tr>
<tr><td>60</td><td>8</td><td>4</td></tr><tr><td>30</td><td><b>21</b></td><td>5.7</td></tr><tr><td>20</td><td>40</td><td>7</td></tr><tr><td>≤ 10</td><td>&gt; 100 (decided within a fraction of a bp)</td><td>10</td></tr></table>
<p><b>Checkpoint 2 passes.</b> A quoter using $\sigma\sqrt{m}$ reacts 2–4× too little in the last minute, and misses the part of the average that is already known. Whether the Polymarket book actually makes that mistake is S4's test.</p>
"""))

S.append(("4 · Points to settle together before S3", None, r"""
<ol>
<li><b>Ground truth.</b> We use the recorded TWAP stream as the settlement, and the $d = 3$ Chainlink rebuild only where we need a forecast. Agree?</li>
<li><b>The last 3 seconds.</b> The outcome is fixed ~3 s before the official end (up to 0.1 bp). What should quoting and cancelling do in those seconds?</li>
<li><b>The $\tau_{\mathrm{eff}}$ law.</b> Why averaging cuts the remaining variance, and why that makes the token <i>more</i> sensitive to the price near the end. It is the main idea of this stage.</li>
<li><b>Chainlink inside the nowcast.</b> Model it as composite + 0.57 s lag + smoothing kernel, rather than as one more witness?</li>
<li><b>The USDT/USD gap.</b> Composite minus Chainlink moved from +6.3 bp to +0.9 bp over two days. S3 decides how to treat it; S2 only measured it.</li>
<li><b>Weekend sample.</b> Rerun on weekdays (one command, ~40 s) before relying on the numbers.</li>
</ol>
"""))

css = pathlib.Path("research/s1/walkthrough.html").read_text().split("<style>")[1].split("</style>")[0]
body = "".join(f'<section><h2>{t}</h2>' + (f'<img src="{img(f)}" alt="{t}"/>' if f else "") + f"{txt}</section>" for t, f, txt in S)
html = f"""<!doctype html><html><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>S2 chart walkthrough</title>
<link rel="stylesheet" href="https://cdn.jsdelivr.net/npm/katex@0.16.11/dist/katex.min.css">
<script defer src="https://cdn.jsdelivr.net/npm/katex@0.16.11/dist/katex.min.js"></script>
<script defer src="https://cdn.jsdelivr.net/npm/katex@0.16.11/dist/contrib/auto-render.min.js" onload="renderMathInElement(document.body,{{delimiters:[{{left:'$$',right:'$$',display:true}},{{left:'$',right:'$',display:false}}]}})"></script>
<style>{css}</style></head><body><div class="w">
<h1>S2 · The settlement price: chart walkthrough</h1>
<p class="sub">BTC 15-minute markets, 202 resolved windows (11-13 → 11-15, weekend). Oracles on the second they are for, exchanges on their own timestamps (D-046). Note: <code>research/s2_settlement.md</code>.</p>
{body}</div></body></html>"""
(R / "walkthrough.html").write_text(html)
print(len(html))
