# Ridge regression: gradient descent, eigenvalues as curvature, and what λ does

*Saved 2026-11-22 from the chat, word for word. Context: the fair-value harness fits
$\beta$ by weighted ridge regression (`src/polymm/fv/`); this note explains why the fit converges, how fast,
and what collinear feature columns do to it.*

Same six steps, written in the harness's own symbols: $F$ the feature matrix (row $t$ is $f_t$, the seven band values at that row), $y$ the targets $x_{t+h} - x_t$, $W$ the row weights, $\lambda$ the ridge penalty, $\eta$ the step size.

**0. Where we are.** The loss is

$$
L(\beta) = \sum_t w_t\,(y_t - \beta^\top f_t)^2 + \lambda\|\beta\|^2
$$

its gradient is $\nabla L(\beta) = -2F^\top W(y - F\beta) + 2\lambda\beta$, and the minimiser $\hat\beta$ solves $(F^\top W F + \lambda I)\hat\beta = F^\top W y$. Gradient descent is $\beta^{(k+1)} = \beta^{(k)} - \eta\nabla L(\beta^{(k)})$. The question is why it converges, how fast, and what collinear feature columns do to it.

**1. One feature column.** Suppose there is a single column, say $m_0$, so $F$ is $n \times 1$ and $\beta$ is a number. Then $F^\top W F = \sum_t w_t f_t^2$, the weighted sum of squares of the feature, and $F^\top W y = \sum_t w_t f_t y_t$, the weighted co-movement of feature and target. The loss is a parabola with vertex

$$
\hat\beta = \frac{\sum_t w_t f_t y_t}{\sum_t w_t f_t^2 + \lambda}
$$

Rewrite the gradient around the vertex: $\nabla L(\beta) = 2(F^\top WF + \lambda)(\beta - \hat\beta)$. Check it: at $\beta = \hat\beta$ it is zero, and it grows linearly with the distance. One descent step then does

$$
\beta^{(k+1)} - \hat\beta = \big(1 - 2\eta\,(F^\top WF + \lambda)\big)\,(\beta^{(k)} - \hat\beta)
$$

The distance to the vertex is multiplied by the same factor every step. It shrinks if the factor is between $-1$ and $1$, i.e. $\eta < 1/(F^\top WF + \lambda)$; past that the step overshoots to the other side and grows. The quantity $F^\top WF + \lambda$ is the second derivative of the loss divided by 2: the curvature of the parabola. A column with large values and many rows has large $F^\top WF$, a steep parabola, and every step removes a big share of the error. A column with small values has a flat parabola and each step removes a sliver.

**2. Seven columns.** Now $M = F^\top WF + \lambda I$ is a $7 \times 7$ matrix: its diagonal holds each column's weighted sum of squares, its off-diagonals the weighted co-movement of two columns, say $\sum_t w_t\, m_{0,t}\, m_{1,t}$ for the two freshest bands. The same algebra gives

$$
\beta^{(k+1)} - \hat\beta = (I - 2\eta M)\,(\beta^{(k)} - \hat\beta)
$$

The error vector is multiplied by a matrix each step. A matrix stretches different directions by different amounts and can turn a vector, so "multiplied by a constant" no longer holds as written. The question becomes: are there directions in which $M$ only stretches?

**3. Eigenvectors and eigenvalues.** A direction $v$ (a 7-vector, length 1) is an eigenvector of $M$ with eigenvalue $\mu$ if

$$
Mv = \mu v
$$

$M$ applied to $v$ gives $v$ back, scaled by $\mu$, with no turning. Because $M$ is symmetric and positive definite, it has seven such directions, mutually perpendicular, with $\mu_i > 0$. They are a rotated coordinate system for the space of coefficient vectors. Express the error in it, $\beta^{(k)} - \hat\beta = \sum_i e_i^{(k)} v_i$, and apply the step to each piece:

$$
(I - 2\eta M)\,v_i = (1 - 2\eta\mu_i)\,v_i
$$

so $e_i^{(k+1)} = (1 - 2\eta\mu_i)\,e_i^{(k)}$. Each eigen-direction behaves exactly like the one-column case of step 1, with $\mu_i$ in place of $F^\top WF + \lambda$. The seven-column problem is seven independent one-column problems, in rotated coordinates.

**4. Why an eigenvalue is a curvature.** Start at the vertex and walk a distance $s$ along $v_i$: $\beta = \hat\beta + s v_i$. The loss along the walk is

$$
L(\hat\beta + s v_i) = L(\hat\beta) + s^2\, v_i^\top M v_i = L(\hat\beta) + \mu_i s^2
$$

using $v_i^\top M v_i = v_i^\top(\mu_i v_i) = \mu_i$. A parabola in $s$ with curvature $\mu_i$. So the largest eigenvalue is the steepest direction of the bowl and the smallest is the flattest. In the widget, where the contour ellipses are long, that long axis is the small-$\mu$ direction.

**5. Step size and speed.** Every component must shrink, so $\eta < 1/\mu_{\max}$; the steepest direction is the first to overshoot. With $\eta$ chosen that way, the flattest direction shrinks by only $1 - 2\eta\mu_{\min} \approx 1 - \mu_{\min}/\mu_{\max}$ per step. The ratio $\mu_{\max}/\mu_{\min}$ is the condition number of the fit: the number of steps needed grows with it.

**6. Collinear columns, and what $\lambda$ does.** Take two columns with unit scale and correlation $\rho$, for instance two overlapping decaying states. Then $F^\top WF$ has eigenvalue $1 + \rho$ along the direction "both coefficients up together" and $1 - \rho$ along "one up, the other down". At $\rho = 0.99$ the second is 0.01: the loss hardly changes when weight moves from one column to the other, which is the flat valley. Descent crawls along it, and the closed form is unstable along it for the same reason, since a small change in $F^\top Wy$ from one day's noise moves the minimum far in a direction the bowl does not resist. Adding $\lambda I$ changes every eigenvalue to $\mu_i + \lambda$ with the eigenvectors untouched, because $(F^\top WF + \lambda I)v_i = (\mu_i + \lambda)v_i$. The valley gets a floor of height $\lambda$. For the solver that is faster convergence; for the estimate it is lower variance along the direction the data could not pin down. One fact, two views.

What to hold on to: the eigenvectors of $F^\top WF$ are the directions in which the features carry independent information, and the eigenvalues are how much. Age bands are close to orthogonal in time, so their $\mu_i$ are all of similar size and their coefficients are each pinned by data. Overlapping states share one strong direction and several near-zero ones, and those near-zero ones are where $\lambda$, not the data, decides.
