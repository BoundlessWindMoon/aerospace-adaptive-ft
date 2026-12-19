"""Query cost of selecting a safe partition. Run with assertions enabled."""
from functools import lru_cache
from itertools import combinations, product
from math import comb
from fractions import Fraction
from incidence_search import save


def capacity(q, pool, depth):
    # Max clique size minus one. A state with a guaranteed hit has this size.
    a = q - 1
    for _ in range(depth):
        a += min(pool, a)
    return a


@lru_cache(None)
def depths(n, q, pool):
    a = [q-1]
    while a[-1] < n - 1:
        a.append(a[-1] + min(pool, a[-1]))
    return a


def select(n, q, pool, query):
    """Maintain a candidate interval; a positive reply guarantees a hit in it."""
    a = depths(n, q, pool)
    lo, size, hit = 0, n, False
    for prev in reversed(a[:-1]):
        if size <= q - int(hit):
            break
        # Reserve prev slots on the negative branch (+1 if no guaranteed hit).
        take = size - prev - int(not hit)
        if take <= 0:
            continue
        assert take <= min(prev, pool) and take < size
        if query(lo, take):
            size, hit = take, True
        else:
            lo, size = lo+take, size-take
    assert size <= q - int(hit)
    # Singleton colors in the interval. After a hit the outside shares one
    # new color; with no hit it is cold, so it may share the first color.
    return lo, size, size if hit else 0


def audit(n, q, pool):
    worst = total = touches = 0
    for x, y in combinations(range(n), 2):
        d = mass = 0

        def query(lo, count):
            nonlocal d, mass
            mass += count
            d += 1
            return lo <= x < lo+count or lo <= y < lo+count

        lo, size, outside = select(n, q, pool, query)

        def color(v):
            return v-lo if lo <= v < lo+size else outside

        assert 0 <= color(x) < q and 0 <= color(y) < q and color(x) != color(y)
        worst, total, touches = max(worst, d), total+d, max(mass, touches)
    assert touches == n-q
    assert worst == len(depths(n, q, pool))-1
    assert capacity(q, pool, worst) >= n-1
    assert not worst or capacity(q, pool, worst-1) < n-1
    return dict(n=n, channels=q, max_pool=pool, pairs=comb(n, 2), worst=worst,
                mean_uniform=round(total/comb(n, 2), 6), max_total_pool_size=touches)


def minimax(n, q, pool):
    # Independent search. Each state is a bitset of possible unordered pairs.
    # All terminal colorings and all allowed tests are enumerated, with no
    # restriction to interval tests or to the recurrence used by select().
    edges = tuple(combinations(range(n), 2))
    universe = (1 << len(edges))-1
    cuts = {sum(1 << i for i, (x, y) in enumerate(edges) if c[x] != c[y])
            for c in product(range(q), repeat=n) if c[0] == 0}
    tests = {sum(1 << i for i, (x, y) in enumerate(edges) if s >> x & 1 or s >> y & 1)
             for s in range(1, 1 << n) if s.bit_count() <= pool}

    # A subset of a valid q-cut is also valid. Precompute the downward closure
    # with bit operations to keep the search independent of the analytic bound.
    import numpy as np
    terminal = np.zeros(universe+1, dtype=bool)
    terminal[list(cuts)] = True
    for i in range(len(edges)):
        z = terminal.reshape(-1, 2, 1 << i)
        z[:, 0] |= z[:, 1]

    @lru_cache(None)
    def value(g, budget):
        if terminal[g]:
            return True
        if not budget:
            return False
        for t in tests:
            if 0 < (g & t) < g and value(g & t, budget-1) and value(g & ~t, budget-1):
                return True
        return False

    result = next(d for d in range(n) if value(universe, d))
    assert result == len(depths(n, q, pool))-1
    return dict(n=n, channels=q, max_pool=pool, optimal=result, states=value.cache_info().currsize)


def mixed_cost(n, pool, k=8):
    """Optimize over arbitrary trees with leaf-specific channel counts."""
    edges = list(combinations(range(n), 2))
    full = (1 << len(edges)) - 1
    tests = {sum(1 << i for i, (x, y) in enumerate(edges) if s >> x & 1 or s >> y & 1)
             for s in range(1, 1 << n) if s.bit_count() <= pool}
    prices = (1, 5, 8, 11, 17, 100)
    # Enumerate colorings once and cache the optimum cost of stopping.
    cuts = {}
    for c in product(range(n), repeat=n):
        if c[0]:
            continue
        mask = sum(1 << i for i, (x, y) in enumerate(edges) if c[x] != c[y])
        cuts[mask] = k * len(set(c))
    colorings = sorted((cost, mask) for mask, cost in cuts.items())

    @lru_cache(None)
    def value(g):
        stop = next(cost for cost, mask in colorings if mask & g == g)
        opt = [stop]*len(prices)
        if stop > 2*k:
            for t in tests:
                if 0 < (t & g) < g:
                    yes, no = value(t & g), value(~t & g)
                    for j, price in enumerate(prices):
                        opt[j] = min(opt[j], price + max(yes[j], no[j]))
        return opt

    for price, result in zip(prices, value(full)):
        formula = min(k*q + price*(len(depths(n, q, pool))-1)
                      for q in range(2, n+1))
        assert formula == result
        yield dict(n=n, max_pool=pool, query_price=price,
                   variable_leaf_cost=result, fixed_budget_cost=formula)


def menu(n, bits):
    q = 2
    while q**(2**bits) < n:
        q += 1
    usage = [0]
    while q**len(usage) < n:
        usage.append(0)
    for x, y in combinations(range(n), 2):
        for j in range(len(usage)):
            if x // q**j % q != y // q**j % q:
                usage[j] += 1
                break
        else:
            raise AssertionError("unseparated pair")
    assert sum(usage) == comb(n, 2) and len(usage) <= 2**bits
    return dict(n=n, label_bits=bits, min_channels=q, gate_count_partition=8*q,
                actions=len(usage), pairs_per_action=str(usage))


def price(n, unit, k):
    # Expected optimum for uniform unknown pair, one query costs 'unit'.
    # dp[r] is the best expected cost if all previous tests are negative.
    dp = [None, None, 2*k]
    decisions = [False]*3
    for r in range(3, n+1):
        query = unit + Fraction(2, r)*2*k + Fraction(r-2, r)*dp[-1]
        decisions.append(query < k*r)
        dp.append(min(k*r, query))
    stop = n
    while decisions[stop]:
        stop -= 1
    def direct(q):
        # Commit to q channels on the negative path. Stop early upon a hit.
        probes = sum(comb(r, 2) for r in range(q+1, n+1))
        gates = 2*k*comb(n, 2) + (q-2)*k*comb(q, 2)
        return Fraction(unit*probes+gates, comb(n, 2))
    assert all(decisions[r] == (unit < k * Fraction(3*r-6, r))
               for r in range(3, n+1))
    assert dp[n] == direct(stop)
    assert dp[n] <= direct(2) and dp[n] <= direct(n)
    return dict(n=n, gate_cost_per_group=k, probe_price=str(unit),
                worst_opt=min(k*n, 2*k+(n-2)*unit), uniform_stop=stop,
                uniform_opt=round(float(dp[n]), 6))


if __name__ == "__main__":
    if not __debug__:
        raise RuntimeError("Assertions required")
    small = [minimax(n, q, l) for n in range(3, 8)
             for q in range(2, min(4, n-1)+1) for l in range(1, n+1)]
    print("minimax", len(small), sum(r["states"] for r in small), flush=True)
    save("range_minimax", small)
    save("range_mixed", [row for n in range(3, 7) for l in range(1, n+1)
                         for row in mixed_cost(n, l)])
    save("range_menu", [menu(512, b) for b in range(5)])
    save("range_queries", [audit(512, 2, l) for l in (1, 4, 16, 64, 512)])
    save("range_price", [price(512, u, 8) for u in (1, 7, 8, 12, 16, 23, 24, 32)])
