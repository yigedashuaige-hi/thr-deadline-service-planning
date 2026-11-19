"""A priori exact matched-binary sensitivity; no scenarios or planners imported."""
from functools import lru_cache
import json
import math


@lru_cache(None)
def critical(d, alpha):
    # Largest k for which twice the fair-binomial lower tail is <= alpha.
    total, answer = 0, -1
    for k in range(d // 2 + 1):
        total += math.comb(d, k)
        if 2 * total / 2 ** d <= alpha:
            answer = k
        else:
            break
    return answer


def pmf(n, p):
    if p == 0:
        return [1.] + [0.] * n
    if p == 1:
        return [0.] * n + [1.]
    return [math.exp(math.lgamma(n + 1) - math.lgamma(k + 1) - math.lgamma(n - k + 1)
                     + k * math.log(p) + (n - k) * math.log1p(-p)) for k in range(n + 1)]


def exact_power(n, left_only, right_only, alpha=.05):
    """D~Bin(n,b+c); K|D~Bin(D,b/(b+c)); exact two-sided McNemar."""
    q = left_only + right_only
    if not 0 <= q <= 1 or min(left_only, right_only) < 0:
        raise ValueError("Invalid discordant probabilities")
    if q == 0:
        return 0.
    total = 0.
    for d, weight in enumerate(pmf(n, q)):
        if weight < 1e-15:
            continue
        k = critical(d, alpha)
        if k >= 0:
            probabilities = pmf(d, left_only / q)
            total += weight * (sum(probabilities[:k + 1]) + sum(probabilities[d - k:]))
    return total


def required_n(b, c, alpha=.05, target=.8):
    # Balanced eight-cell family/topology blocks; exact-test discreteness means
    # report the first passing grid size, not a continuous normal approximation.
    for n in range(24, 6001, 24):
        if exact_power(n, b, c, alpha) >= target:
            return n
    return None


def sensitivity():
    alpha = .05 / 3  # conservative first Holm threshold for three nominal tests
    forward = [("prior-sized", .22, .06), ("moderate", .18, .08),
               ("higher-discordance", .20, .10), ("small", .14, .08),
               ("near-null", .12, .10)]
    external = [("small-positive", .10, .08), ("moderate-positive", .12, .08),
                ("symmetric-null", .08, .08), ("negative", .06, .10)]
    return dict(test="exact_two_sided_McNemar", target=.8, nominal_n=384,
                confidence=.95, alpha=.05, conservative_holm_alpha=alpha,
                assumptions="iid matched categorical probabilities; family heterogeneity not inferred",
                forward=[dict(label=label, left_only=b, right_only=c, difference=b-c,
                              power_at_384=exact_power(384,b,c,alpha),
                              required_n_80=required_n(b,c,alpha)) for label,b,c in forward],
                bm_mcts=[dict(label=label, left_only=b, right_only=c, difference=b-c,
                              power_at_384=exact_power(384,b,c,.05),
                              required_n_80=(None if b==c else required_n(b,c,.05)))
                         for label,b,c in external])


if __name__ == "__main__":
    print(json.dumps(sensitivity(), sort_keys=True))
