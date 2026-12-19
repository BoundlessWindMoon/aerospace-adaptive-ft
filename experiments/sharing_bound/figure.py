"""Figures use the stored register bound and timing tables only."""
import csv
from kernels import HERE, BUILD
import matplotlib as mpl
mpl.use('Agg')
import matplotlib.pyplot as plt
mpl.rcParams.update({'font.family':'WenQuanYi Micro Hei','pdf.fonttype':42,
                     'font.size':11,'axes.unicode_minus':False,'text.color':'#152f45'})
BUILD.mkdir(parents=True, exist_ok=True)
def subset(name):
    table = BUILD / (name + '.csv')
    with (table if table.is_file() else HERE / table.name).open() as f:
        return [u for u in csv.DictReader(f) if (u['r'],u['t'],u.get('lanes','8'))==('4','2','8')]

fig,axes=plt.subplots(1,3,figsize=(13.4,3.9),gridspec_kw={'width_ratios':[1.35,1,1.15]})
fig.subplots_adjust(left=.03,right=.974,top=.79,bottom=.19,wspace=.39)
blue,teal,rust='#2863a3','#087669','#bc4c20'
p,q,z=axes
for ax,title in zip(axes,['A   取样位置决定能否检出','B   最少需要取样几次','C   干净执行时间（微秒）']):
    ax.text(0,1.14,title,transform=ax.transAxes,ha='left',fontsize=13,weight='bold')
    ax.spines[:].set_visible(False)
    ax.tick_params(length=0,pad=5,labelcolor='#33475b')
    ax.set_axisbelow(True)
p.axis('off')
p.set_xlim(-.5,5.5)
p.set_ylim(-.8,3.5)
for y,nodes,desc in [(2.6,['主 1','副 1','主 2','副 2','取样'],'末尾取样会漏掉已经恢复的错误'),
                       (.5,['主 1','主 2','取样','副 1','副 2'],'分开主副使用，中间取样能观察共同错误')]:
    p.text(-.4,y+.66,desc,fontsize=10)
    p.plot([0,4.85],[y,y],color='#abbac6',lw=1)
    stop=1.2 if y>2 else 4.95
    p.fill_between([-.38,stop],y-.34,y+.34,color='#ffe3d9')
    for i,name in enumerate(nodes):
        p.text(1.15*i,y,name,va='center',ha='center',color='white',
               bbox=dict(boxstyle='round,pad=.32',fc=teal if i==2 and y<2 else blue if i<4 or y<2 else '#718395',ec='none'))
    p.text(-.35,y-.65,'故障持续区间',color=rust,fontsize=9)
q.grid(axis='y',color='#dde5ea')
data=[(int(a['registers']),int(a['minimum'])) for a in subset('register_bound') if a['minimum']!='infeasible']
q.plot(*zip(*data),color=teal,lw=2.5,marker='o')
for x,y in data: q.text(x,y+.45,str(y),color=teal,ha='center',weight='bold')
q.set(xlim=(2.6,6.4),xticks=range(3,7),ylim=(4.5,13.5),yticks=[6,8,10,12],xlabel='可用输入寄存器数')
q.text(0,1.01,'每块 4 行 × 2 个向量列',transform=q.transAxes,fontsize=10)
v={a['mode']:float(a['time']) for a in subset('interval_time')}
z.grid(axis='x',color='#dde5ea')
for i,key in enumerate(['private','h4','h2','h1']):
    z.barh(3-i,v[key],color=blue if not i else teal,height=.54)
    z.text(v[key]+1,3-i,f'{v[key]:.1f}',va='center',fontsize=10)
z.set(xlim=(0,105),xticks=[0,25,50,75,100],yticks=range(4),yticklabels=['取样 12 次','取样 8 次','取样 6 次','独立加载'],xlabel='512 位主核，完整矩阵乘法')
for ext in ('png','pdf'): fig.savefig(BUILD/('sharing.'+ext),dpi=140)
