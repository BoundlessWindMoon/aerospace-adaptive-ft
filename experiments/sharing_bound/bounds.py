"""Independent schedule search, publication-window search and parity checks."""
from functools import lru_cache
from itertools import combinations,product
from collections import Counter
from study import save


def optimal(r,t,budget):
    # Full search of all interleavings of two copies of each edge. The first
    # occurrence opens two pending intervals. A missing tap can always be
    # delayed to immediately before its first deadline (right endpoint).
    edges=list(product(range(r),range(t)))
    endpoints=[(1<<i)|(1<<(r+j)) for i,j in edges]
    mask=(1<<len(edges))-1
    incident=[sum(1<<k for k,m in enumerate(endpoints) if m>>v&1) for v in range(r+t)]
    @lru_cache(None)
    def search(started,done,a,b):
        if done==mask: return 0
        active=sum(1<<v for v,m in enumerate(incident) if m&started and m&~done)
        best=1000
        for e,(i,j) in enumerate(edges):
            k=1<<e
            if k&done or (active|endpoints[e]).bit_count()>budget: continue
            if k&started:
                x=a&~incident[i] if k&a else a
                y=b&~incident[r+j] if k&b else b
                value=(a!=x)+(b!=y)+search(started,done|k,x,y)
            else:
                value=search(started|k,done,a|k,b|k)
            best=min(best,value)
        return best
    val=search(0,0,0,0)
    count=search.cache_info().currsize
    search.cache_clear()
    return val,count


def predicted(r,t,budget):
    return min([1000]+[a+b*((a+budget-b-1)//(budget-b))
                      for a,b in [(r,t),(t,r)] if budget>b])


def registers():
    rows=[]
    for r in range(1,5):
        for t in range(1,5):
            if r*t>9: continue
            for budget in range(2,r+t+1):
                got,states=optimal(r,t,budget)
                want=predicted(r,t,budget)
                assert got==want,(r,t,budget,got,want)
                rows.append(dict(r=r,t=t,registers=budget,states=states,
                                 minimum=got if got<1000 else 'infeasible',bound=want if want<1000 else 'infeasible'))
    save('register_bound',rows)
    print('budget cases',len(rows),'states',sum(x['states'] for x in rows))


def windows():
    rows=[]
    # Up to four edges have at most four distinct endpoints per side.
    for w in range(1,5):
        pairs=set()
        for group in combinations(product(range(4),range(4)),w):
            single=[sum(n==1 for n in Counter(v).values()) for v in zip(*group)]
            pairs.add(tuple(single))
        for a,b in product(range(1,9),repeat=2):
            want=[0,a+b,2*min(a,b),min(a+b,3*a,3*b),0][w]
            got=min(x*a+y*b for x,y in pairs)
            assert got==want
            rows.append(dict(tiles=w,A=a,B=b,minimum=got,bound=want))
    save('windows',rows)


def gray():
    rows=[]
    for m in range(1,129):
        prefix=[0]
        for j in range(1,m+1):
            prefix.append(prefix[-1]^(j&-j))
        assert len(set(prefix))==m+1 and max(prefix)<(1<<m.bit_length())
        assert 1<<(m.bit_length()-1)<m+1
        rows.append(dict(taps=m,banks=m.bit_length(),prefixes=len(set(prefix))))
    save('gray',rows)


if __name__=='__main__':
    if not __debug__: raise RuntimeError('Assertions required')
    windows()
    gray()
    registers()
