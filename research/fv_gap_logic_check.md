# The gap feature: my reasoning, checked (2026-11-21)

*Yehor's own chain of logic for the Binance → Polymarket feature, confirmed with three sharpenings. Full picture:
`research/fv_gap_synthesis.md`.*

## The chain, as I reasoned it

1. At the time of a jump we know the jump and the current book, nothing more.
2. We want to predict where the book will be at each horizon and at the plateau; the plateau is the fair price.
3. The implied destination of the book is the jump converted through the digital-option slope, $s_t J$, times a
   pass-through $\pi$ that the model fits (how much the book actually reacts per unit of implied move).
4. A linear model, over many rows, learns the average best weight per column; that is how it "learns the structure".
5. So the features should show the jump and how the gap gets filled over time, e.g. the gap at several lookbacks.

All five hold. Three sharpenings:

## Sharpening 1: absorption is indexed by age, the own move is a proxy

How much of a jump is already in the book is a function of its age: $F(a)$, half-time 400 ms, done by ~2 s. The
book's own move since the jump is a noisy proxy for the same quantity, and own moves do not revert (β ≈ 0 at the
plateau). So: age is the primary key, and the own move enters as its own column with a free coefficient. Subtracting
it one-for-one inside the gap was the false restriction that halved the first feature's weight.

## Sharpening 2: one column cannot carry an age-dependent response

A constant coefficient on a single column learns the average response over whatever ages that column mixes. A 2 s
window mixes five half-times of ages, so the fitted plateau was a quarter of a fresh move's (0.1 vs ~0.5). Two ways
out, and only two:

- separate the ages into columns (age bands, or gaps at several lookbacks whose differences are the bands) and let the
  fit give each its weight; the coefficients then read as $\pi\,\overline{F(a+h) - F(a)}$ per cell;
- build the kernel into one column (the Kalman state); then the kernel's shape is assumed, not learned.

Research uses the first to measure the shape, the engine uses the second once the shape is known.

## Sharpening 3: "further gaps" means gaps as known at the row

At row $t$ the model sees the gap now, 0.2 s ago, 0.5 s ago, … These were future at the jump but are past at $t$,
so they are legal. The model never sees anything after the row it predicts from; the target is $x_{t+h} - x_t$.

## Rule

The feature must separate what the coefficient must not average over. Here that is the age of the BTC increment
(and the own move from the BTC move). Everything else, the horizon shape and the pass-through, the fit handles.
