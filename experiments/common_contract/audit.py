"""One GEMM, matched primary faults, and release-time detection for every policy."""
from pathlib import Path
import csv,ctypes as ct,os,subprocess,sys,random
from statistics import median
from itertools import combinations
HERE=Path(__file__).resolve().parent
sys.path.insert(0,str(HERE.parent/'sharing_bound'))
from kernels import emit,M,N,K
BUILD=HERE.parents[1]/'build/common_contract'
POL={'native':('single',0),'global1':('single',5),'row':('single',1),'group4':('single',2),
     'group16':('single',3),'cross':('single',4),'shared':('unsafe',0),'private':('private',0)}
TIMED={**POL,'reload_row':('reload',1)}
CLASSES=('C','B_lane','A_lane','A_broadcast')


def save(file,rows):
    BUILD.mkdir(parents=True, exist_ok=True)
    with (BUILD/(file+'.csv')).open('w',newline='') as f:
        out=csv.DictWriter(f,fieldnames=list(rows[0]),lineterminator='\n')
        out.writeheader()
        out.writerows(rows)


def build():
    BUILD.mkdir(exist_ok=True,parents=True)
    asm=['.intel_syntax noprefix','.text']
    symbols={}
    events={}
    for path in ['single','unsafe','private','reload']:
        for inj in (0,1):
            single=path in ('single','reload')
            name,code,ev=emit((4,2,8),'unsafe' if single else path,inj,single=single,reload_a=path=='reload')
            symbols[path,inj]=name
            asm+=code
            if inj:
                # Select first use of each primary operand (before either FMA).
                events[path]={}
                for idx,(kind,block,copy,reg) in enumerate(ev):
                    if copy==0: events[path].setdefault((kind,block),idx)
                assert len(events[path])==14
                if path=='reload':
                    for block in range(4):
                        ids=[idx for idx,(kind,u,copy,_) in enumerate(ev) if kind=='A' and u==block]
                        assert len(ids)==2
                        events[path]['A2',block]=ids[1]
    asm.append('.section .note.GNU-stack,"",@progbits')
    (BUILD/'tile.S').write_text('\n'.join(asm)+'\n')
    (BUILD/'dims.h').write_text(f'#define M {M}\n#define K {K}\n#define N {N}\n')
    subprocess.run(['clang-15','-O3','-std=c11','-march=native','-ffp-contract=off',
                    '-Wall','-Werror','-shared','-fPIC','-I.',HERE/'contract.c','tile.S',
                    '-o','contract.so'],cwd=BUILD,check=True)
    lib=ct.CDLL(str(BUILD/'contract.so'))
    for name,n,restype in [('test_case',4,ct.c_int),('elapsed',2,ct.c_double)]:
        fn=getattr(lib,name)
        fn.argtypes=[ct.c_void_p]+[ct.c_int]*n
        fn.restype=restype
    dis=subprocess.check_output(['objdump','-d','-M','intel',BUILD/'contract.so'],text=True)
    shapes=[]
    for path,expected in [('single',(8,4,2,0)),('reload',(8,8,2,0)),('unsafe',(16,4,2,8)),('private',(16,8,4,8))]:
        for inj in (0,1):
            func=dis.split('<'+symbols[path,inj]+'>:')[1].split('\n\n')[0]
            counts=tuple(func.count(l) for l in ('vfmadd231pd','vbroadcastsd','[rdx','vcmp'))
            assert counts==expected,(path,counts)
            shapes.append(dict(path=path,injection=inj,fmas=counts[0],a_loads=counts[1],
                               b_loads=counts[2],comparisons=counts[3]))
    save('assembly',shapes)
    return lib,{k:getattr(lib,v) for k,v in symbols.items()},events


def audit(lib,fn,events):
    out=[]; controls=[]
    def trial(seed,kind,block,step,lane,p=-1,q=-1):
        d=dict(input=seed,kind=kind,block=block,k=step,lane=lane,p=p,q=q)
        for mode,(path,check) in POL.items():
            idx=-1 if kind=='clean' else events[path][kind[0],block]
            result=lib.test_case(fn[path,1],check,idx,K-step,lane)
            if mode=='native':
                assert result>=0
                d['wrong_outputs']=result
            assert result in (-1,d['wrong_outputs'])
            d[mode]='alarm' if result<0 else 'silent' if result else 'ok'
            if mode!='private': assert (result!=0)==(d['wrong_outputs']>0)
            if kind=='clean': assert result==0
        out.append(d)
        # This ablation changes the physical event domain. Evaluate both
        # loads, with their own unprotected oracle, outside the paired table.
        for j in range(2 if kind.startswith('A') else 1):
            idx=-1 if kind=='clean' else events['reload'][('A2' if j else kind[0]),block]
            wrong,alarm=[lib.test_case(fn['reload',1],m,idx,K-step,lane) for m in (0,1)]
            assert wrong>=0 and alarm in (-1,wrong)
            if kind!='A_broadcast': assert alarm==(-1 if wrong else 0)
            if kind=='A_lane': assert wrong<=1
            controls.append(dict(kind=kind,source='opposed' if seed=='opposed' else 'ordinary',
                                 load=j,wrong=wrong,miss=alarm>0))
    for seed in [0,193,17,107,3741,27]:
        lib.init(seed)
        trial(seed,'clean',0,0,0)
        for u in range(8):
            for lane in range(8): trial(seed,'C',u,K,lane)
        for k in [0,K//2,K-1]:
            for i in range(4):
                for lane in range(8): trial(seed,'A_lane',i,k,lane)
                trial(seed,'A_broadcast',i,k,-1)
            for j in range(2):
                for lane in range(8): trial(seed,'B_lane',j,k,lane)
    # Every conflicting pair has a concrete cancellation witness.
    for kind,L in [('A_broadcast',16),('A_lane',16),('B_lane',4)]:
        for p,q in combinations(range(L),2):
            if kind=='A_lane' and p%8!=q%8: continue
            lib.opposed(kind[0]=='A',p,q)
            trial('opposed',kind,0,0,(-1 if kind=='A_broadcast' else p%8 if kind=='A_lane' else 0),p,q)
            d=out[-1]
            assert d['wrong_outputs']==2
            assert d['row']==('alarm' if kind[0]=='B' else 'silent')
            assert d['group4']==('silent' if kind[0]=='A' and p//8==q//8 else 'alarm')
    save('events',out)
    control=[]
    for key in sorted({(d['kind'],d['source'],d['load']) for d in controls}):
        group=[d for d in controls if (d['kind'],d['source'],d['load'])==key]
        control.append(dict(kind=key[0],source=key[1],load=key[2],tests=len(group),
                            harmful=sum(d['wrong']>0 for d in group),
                            max_wrong=max(d['wrong'] for d in group),silent=sum(d['miss'] for d in group)))
    save('reload',control)
    table=[]
    for source in ('ordinary','opposed'):
        for kind in CLASSES:
            rows=[d for d in out if (d['input']=='opposed')==(source=='opposed') and d['kind']==kind]
            if not rows: continue
            for mode in POL:
                harmful=sum(d['wrong_outputs']>0 for d in rows)
                silent=sum(d[mode]=='silent' for d in rows)
                alarms=sum(d[mode]=='alarm' for d in rows)
                if mode in ('cross','group16','private') or (mode=='group4' and kind!='A_broadcast'):
                    assert silent==0
                if mode=='shared': assert silent==(0 if kind=='C' else harmful)
                table.append(dict(source=source,kind=kind,policy=mode,tests=len(rows),
                                  harmful=harmful,silent=silent,alarms=alarms))
    save('coverage',table)


def timing(lib,fn):
    rng=random.Random(25467)
    rows=[]
    for seed in [193,17,107,3741,27]:
        lib.init(seed)
        for rep in range(-4,25):
            row=dict(seed=seed,rep=rep)
            for name in rng.sample(list(TIMED),len(TIMED)):
                path,check=TIMED[name]
                row[name]=lib.elapsed(fn[path,0],check,12)
                assert row[name]>0
            if rep>=0: rows.append({k:row[k] for k in ['seed','rep',*TIMED]})
    save('rounds',rows)
    out=[]
    for name in TIMED:
        us=median(row[name] for row in rows)
        delta=median(row[name]-row['native'] for row in rows)
        ratio=median(row[name]/row['native'] for row in rows)
        matches=sum(row[name]<row['private'] for row in rows)
        out.append(dict(policy=name,us=round(us,4),paired_extra_us=round(delta,4),
                        paired_ratio=round(ratio,4),beats_private=matches,rounds=len(rows)))
    save('timing',out)
    for row in out: print(row)


if __name__=='__main__':
    cpu=min(os.sched_getaffinity(0))
    os.sched_setaffinity(0,{cpu})
    print('CPU',cpu)
    lib,fn,events=build()
    audit(lib,fn,events)
    timing(lib,fn)
