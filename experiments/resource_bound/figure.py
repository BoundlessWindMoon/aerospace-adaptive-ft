from theory import read
from generate import BUILD
BUILD.mkdir(parents=True, exist_ok=True)
import matplotlib as mpl
mpl.use('Agg')
import matplotlib.pyplot as plt
mpl.rcParams.update({'font.family':'WenQuanYi Micro Hei','pdf.fonttype':42,'font.size':11,
                     'axes.unicode_minus':False,'text.color':'#172c40','axes.labelcolor':'#172c40'})
a,b=read('paired_summary'),read('confirmed')
fig,(ax,ay)=plt.subplots(1,2,figsize=(12.5,4.1),gridspec_kw={'width_ratios':[1,1.2]})
fig.subplots_adjust(left=.108,right=.966,bottom=.19,top=.77,wspace=.51)
blue,orange='#126390','#c45422'
for p in (ax,ay):
    p.spines[:].set_visible(False)
    p.tick_params(length=0,pad=7,labelcolor='#334355')
    p.grid(axis='x',color='#e1e6e9',lw=.75)
    p.set_axisbelow(True)
title=dict(x=0,y=1.16,ha='left',fontsize=14,weight='bold')
ax.text(s='A   低相对开销也可能对应慢调度',transform=ax.transAxes,**title)
ax.text(0,1.04,'256 位主核，8 种分块中选择',transform=ax.transAxes,color='#536677')
for i,group in enumerate(['min_ratio','best']):
    d=[u for u in a if u['bits']=='256']
    low=min(d,key=lambda x:float(x['dmr'])/float(x['native']))
    for mode,dy,col in [('native',.135,blue),('dmr',-.135,orange)]:
        v=float(low[mode]) if not i else min(float(x[mode]) for x in d)
        y=1-i+dy
        ax.barh(y,v,.225,color=col)
        ax.text(v+5,y,f'{v:.1f}',va='center',fontsize=10)
        ax.text(-5,y,{'native':'原程序','dmr':'复制'}[mode],ha='right',va='center',fontsize=10,color=col)
ax.set_yticks([])
for y,lab in [(1.42,'复制倍率最低的分块'),(.42,'分别选择耗时最短的分块')]:
    ax.text(0,y,lab,va='center')
ax.set(xlim=(0,344),ylim=(-.5,1.62),xticks=[0,100,200,300])
ax.set_xlabel('探索阶段的单次耗时（微秒）',labelpad=10)
ay.text(s='B   主核宽度改变两种保护的排序',transform=ay.transAxes,**title)
ay.text(0,1.04,'固定项目原校验器，点为中位数，线为 24 组范围',transform=ay.transAxes,color='#536677')
ay.axvline(0,lw=1.2,color='#687481')
for i,u in enumerate(b):
    y=2-i//2+(.12 if i%2==0 else -.12)
    v,lo,hi=[float(u['runtime_'+x]) for x in ('median','min','max')]
    col=blue if i%2 else orange
    ay.plot([lo,hi],[y,y],lw=2.6,color=col)
    ay.plot(v,y,'o',ms=7,color=col)
    ay.text(hi+1,y,f"{u['bits']} 位  {v:+.1f}",va='center',color=col,fontsize=10,bbox=dict(facecolor='white',edgecolor='none',pad=0.3))
ay.set(yticks=[0,1,2],yticklabels=['分别选分块','同输出块大小','同累加器数'],xlim=(-18,39),ylim=(-.65,2.6),xticks=[-10,0,10,20,30])
ay.set_xlabel('复制耗时减原校验耗时（微秒）',labelpad=10)
ay.text(-9,-.53,'复制更快',ha='center',fontsize=10)
ay.text(14,-.53,'原校验更快',ha='center',fontsize=10)
for fmt in ['pdf','png']:
    fig.savefig(BUILD/('resource.'+fmt),dpi=160)
