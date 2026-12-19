"""Recover primary fan-out and replica sharing in the fixed 4x16 microkernel.
Reject unrecognized operands and schedules. Not a general x86 analysis.
"""
from collections import defaultdict
import csv,re,subprocess
from statistics import median
from audit import BUILD,HERE,save,POL,CLASSES,build


def derive(binary,name):
    text=subprocess.check_output(['objdump','-d','-Mintel','--no-show-raw-insn',
                                   '--disassemble='+name,binary],text=True)
    regs={}; sources={}; stores={}; compares={}
    for line in text.splitlines():
        op=line.split('\t')[-1].strip()
        match=re.fullmatch(r'(vbroadcastsd|vmovapd) +(zmm\d+),\w+ PTR \[(rsi|rdx)(?:\+(0x\w+))?\]',op)
        if match:
            ins,reg,base,dis=match.groups()
            address=int(dis or '0',16)
            assert (base,ins) in [('rsi','vbroadcastsd'),('rdx','vmovapd')]
            regs[reg]=(base,address,line.split(':')[0].strip())
        elif op.startswith('vfmadd231pd'):
            dest,a,b=op.split()[1].split(',')
            assert dest not in sources
            sources[dest]=(regs[a],regs[b])
        elif op.startswith('vcmpneqpd'):
            _,dest,rep=op.split()[1].split(',')
            compares[dest]=rep
        elif op.startswith('vmovapd'):
            match=re.fullmatch(r'vmovapd +ZMMWORD PTR \[rdi(?:\+(0x\w+))?\],(zmm\d+)',op)
            off,reg=match.groups()
            stores[reg]=divmod(int(off or '0',16)//8,96)
        elif op.startswith('v') and not op.startswith(('vxorpd','vzeroupper')):
            raise ValueError(op)
    assert set(stores.values())=={(i,j) for i in range(4) for j in (0,8)}
    assert len(sources)==len(stores)+len(compares) and len(compares) in (0,8)
    fan={k:defaultdict(list) for k in CLASSES}
    sharing={k:False for k in CLASSES}
    for reg,(i,j) in stores.items():
        a,b=sources[reg]
        assert a[:2]==('rsi',1024*i) and b[:2]==('rdx',8*j)
        if compares:
            aa,bb=sources[compares[reg]]
            assert a[:2]==aa[:2] and b[:2]==bb[:2] and compares[reg]!=reg
            sharing['A_broadcast'] |= a==aa
            sharing['A_lane'] |= a==aa
            sharing['B_lane'] |= b==bb
        for lane in range(8):
            coord=(i,j+lane)
            fan['C'][reg,lane].append(coord)
            fan['A_lane'][a,lane].append(coord)
            fan['A_broadcast'][a].append(coord)
            fan['B_lane'][b,lane].append(coord)
    return fan,sharing


def collision(fan,kind,group):
    for coords in fan[kind].values():
        seen={}
        for x in coords:
            v=group(*x)
            if v in seen: return (seen[v],x)
            seen[v]=x
    return None


def predict():
    binary=BUILD/'contract.so'
    if not binary.exists(): build()
    fan,_=derive(binary,'tile_4_2_8_unsafe_0_single')
    shared=derive(binary,'tile_4_2_8_unsafe_0')[1]
    private=derive(binary,'tile_4_2_8_private_0')[1]
    checks={'global1':lambda i,j:0,'row':lambda i,j:i,'group4':lambda i,j:i^(j//8),
            'group16':lambda i,j:i^j,'column':lambda i,j:j}
    reload_fan,_=derive(binary,'tile_4_2_8_unsafe_0_single_reload')
    for k,deg in zip(CLASSES,(1,4,1,8)):
        assert max(map(len,reload_fan[k].values()))==deg
        assert bool(collision(reload_fan,k,checks['row']))==(k=='A_broadcast')
    rows=[]
    for kind in CLASSES:
        degree=max(map(len,fan[kind].values()))
        assert sum(map(len,fan[kind].values()))==64
        for mode in POL:
            if mode in ('private','shared'):
                bad=(shared if mode=='shared' else private)[kind]
                why='common_load' if bad else ''
            elif mode=='native': bad,why=True,'no_check'
            else:
                names=['row','column'] if mode=='cross' else [mode]
                clashes=[collision(fan,kind,checks[m]) for m in names]
                # For this row/column support family, at least one axis is injective.
                bad=all(clashes)
                why=str(clashes[0]) if bad else ''
            rows.append(dict(kind=kind,policy=mode,max_fanout=degree,
                             eligible=int(not bad),first_conflict=why))
    save('static',rows)
    return rows


def compare(rows):
    # Never mix frozen and remeasured tables in a paired comparison.
    source = BUILD if all((BUILD / f).is_file() for f in ('coverage.csv','timing.csv','rounds.csv')) else HERE
    with (source/'coverage.csv').open() as f: observed=list(csv.DictReader(f))
    with (source/'timing.csv').open() as f: times={x['policy']:float(x['us']) for x in csv.DictReader(f)}
    for row in rows:
        misses=sum(int(x['silent']) for x in observed if x['kind']==row['kind'] and x['policy']==row['policy'])
        assert row['eligible']==(misses==0),row
    out=[]
    for budget in (1,3,4):
        scope=CLASSES[:budget]
        valid=[p for p in POL if all(x['eligible'] for x in rows if x['policy']==p and x['kind'] in scope)]
        pick=min(valid,key=times.get)
        out.append(dict(required=' '.join(scope),min_groups=max(x['max_fanout'] for x in rows if x['kind'] in scope),
                        eligible=' '.join(valid),fastest=pick,us=times[pick]))
    save('selection',out)
    with (source/'rounds.csv').open() as f: rounds=list(csv.DictReader(f))
    pairs=[]
    for a,b in [('global1','row'),('global1','group16'),('group4','group16'),
                ('group4','reload_row'),('group16','private'),('group16','cross'),('native','group16')]:
        gains=[1-float(d[a])/float(d[b]) for d in rounds]
        pairs.append(dict(a=a,b=b,rounds=len(gains),faster=sum(g>0 for g in gains),
                          median_saving_pct=round(100*median(gains),3)))
    save('paired',pairs)
    print(out)


if __name__=='__main__':
    build()
    compare(predict())
