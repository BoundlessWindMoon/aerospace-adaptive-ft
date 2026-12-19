"""Check the stylized scheduling law independently, then audit its use as a time model."""
from csv import DictReader
from functools import lru_cache
from itertools import product
from study import HERE, OUT, save


def solve(c,p,l):
    # Exhaustive finite-horizon scheduler over indistinguishable chains.
    # Buckets count the busy chains that will become ready in 1,...,l-1 cycles.
    @lru_cache(None)
    def opt(n,busy):
        if not n:
            return 0
        free=c-sum(busy)
        return max(j+opt(n-1,(busy+(j,))[1:]) for j in range(min(p,free)+1))
    best=opt(4*l,(0,)*(l-1))
    assert best==4*min(c,p*l)
    return best


def theory():
    tests=[]
    for p,l in product(range(1,4),range(1,6)):
        for c in range(1,25):
            tests.append(dict(ports=p,latency=l,chains=c,cycles=4*l,
                              max_issued=solve(c,p,l),bound=4*min(c,p*l)))
    save('capacity',tests)


def read(name):
    table = OUT / (name + '.csv')
    with (table if table.is_file() else HERE / table.name).open() as f:
        return list(DictReader(f))


def audit():
    summary=read('paired_summary')
    frozen=read('choices')
    heldout=read('confirmed')
    results=[]
    for w in ('256','512'):
        a=[u for u in summary if u['bits']==w]
        fastest=min(float(u['native']) for u in a)
        best=min(float(u['dmr']) for u in a)
        low=min(a,key=lambda u:float(u['dmr'])/float(u['native']))
        err=sum(abs(float(u["ideal_extra"])-float(u["dmr_extra"])) for u in a)
        results.append(dict(bits=w,low_ratio_tile=low['r']+'x'+low['t'],
            low_ratio=float(low['dmr'])/float(low['native']),
            low_relative_to_best=float(low['dmr'])/fastest,best_ratio=best/fastest,
            opportunity_cost=float(low['native'])-fastest,peak_estimate=float(a[0]['peak']),
            prediction_mae=err/len(a)))
    save('opportunity',results)
    # Retrospective sensitivity analysis, with a range of hypothetical peak rates.
    screens=[]
    for row in heldout:
        w,s=row['bits'],row['setting']
        for mode in ('runtime','abft'):
            choice=next(x for x in frozen if x['bits']==w and x['setting']==s and x['mode']==mode)
            a=next(x for x in summary if all(x[k]==choice[k] for k in ('bits','r','t')))
            cost=float(a[mode])
            for margin in (0,0.1,0.2,0.3):
                estimated=2*float(a['peak'])/(1+margin)
                screens.append(dict(bits=w,setting=s,mode=mode,margin=margin,dmr_estimate=estimated,
                                discovery_check=cost,screened=cost<estimated,
                                heldout_dmr_wins=int(row[mode+'_dmr_wins'])))
    save('screen',screens)


if __name__=='__main__':
    if not __debug__: raise RuntimeError('Assertions required')
    theory()
    audit()
