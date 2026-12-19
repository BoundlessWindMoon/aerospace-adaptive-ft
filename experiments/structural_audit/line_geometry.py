"""Sharp noise threshold for a known nonzero zero-sum error profile v.

For a square matrix, row hypotheses r,s have difference
    y = delta*v + u*(w.v), u=e_r-e_s, delta=w_r-w_s.
A column gives the same equation. Translation of w has no effect.
Discard coordinate o. Lift the remaining z to y by y[o]=-sum(z).
Then v=(y-u*(w.y)/(2*delta))/delta. Thus the largest infinity norm
G of these inverse maps gives EXACT worst-case separation 1/G per
unit infinity norm of v. With known v and adversarial additive noise
bounded by eta on each saved H component, all locations are distinguishable
iff ||v||inf > 2*eta*G in the worst case. Equality admits the midpoint.
This is NOT the runtime FP bound. There v is measured with error too.

For distinct weights separated by at least 1, a simple upper bound on G
is d-1 + sum_t |w[t]-w[o]|/2. Equally spaced weights and a median
omission minimize this upper bound. This need not minimize G among
arbitrary linear sketches. For a fixed ordered weight grid we can check
all omissions exactly. Only two rows of the lift change for each pair.
"""
from fractions import Fraction as F
from itertools import combinations
import csv
from pathlib import Path


def gain(d, o):
    # Exact row norms of (L-u*(w^T L)/(2*delta))/delta. w[t]=t.
    # w^T L has components t-o. Include the unmodified rows.
    spread = sum(abs(t-o) for t in range(d))
    best = F(0)
    for i, j in combinations(range(d), 2):
        gap = j-i
        norm = 2*gap*((d-1 if o not in (i,j) else 1) if d>2 else 0)
        for r, sign in [(i, 1), (j, -1)]:
            if r == o:
                a = sum(abs(-2*gap+sign*(t-o)) for t in range(d) if t!=o)
            else:
                a = spread - abs(r-o) + abs(2*gap+sign*(r-o))
            norm = max(norm,a)
        if norm*best.denominator > best.numerator*2*gap**2:
            best, pair = F(norm,2*gap**2), (i,j)
    return best, pair


def witness(d, o, pair, g):
    # Row-sum maximizer produces two real hypotheses with identical noisy H.
    i,j = pair
    delta = i-j
    u = [int(t==i)-int(t==j) for t in range(d)]
    basis = []
    for k in range(d):
        if k==o: continue
        y = [int(t==k)-int(t==o) for t in range(d)]
        basis.append([F(2*delta*b-a*(k-o),2*delta**2) for a,b in zip(u,y)])
    a = max(zip(*basis),key=lambda r:sum(map(abs,r)))
    v = [sum(b if x>=0 else -b for x,b in zip(a,r)) for r in zip(*basis)]
    assert sum(v)==0 and max(map(abs,v))==g
    moment = sum(t*x for t,x in enumerate(v))
    y = [delta*x+u[t]*moment for t,x in enumerate(v)]
    assert max(abs(x) for t,x in enumerate(y) if t!=o)==1
    return v


if __name__=='__main__':
    output = Path(__file__).resolve().parents[2] / 'build/line_audit'
    output.mkdir(parents=True, exist_ok=True)
    with (output / 'line_geometry.csv').open('w',newline='') as f:
        w = csv.writer(f,lineterminator='\n')
        w.writerow(['d','omit','gain','pair','min_separation','best_gain'])
        for d in [2,3,4,5,6,7,8,12,16,32,64,128]:
            gains = [gain(d,o) for o in range(d)]
            best = min(x for x,pair in gains)
            for o in [d-1,(d-1)//2]:
                g,pair = gains[o]
                witness(d,o,pair,g)
                w.writerow([d,o,float(g),str(pair),float(1/g),float(best)])
            print(d,'end',gains[-1][0],'median',g,'best',best)
