// These two adapters bind the existing LLVM pilot ABI to argument slots.
// All algebra, directions, and numerical envelopes come from the emitter.
extern int axes,decision;
#include "atft_runtime.h"
#include <assert.h>
const double *save_entry(const double *y,int m,int n,long ld,double *rows,double *dst) {
    if(axes==4) return atft_abft_pre_region(y,m,n,ld,rows,dst);
    assert(m>0 && n>0 && ld==n && dst && dst!=y);
    return memcpy(dst,y,(size_t)m*n*sizeof(double));
}
const double *snapshot;
int norm_only;
extern void legacy_judge(int,int,int,int,int,double,double,const double*,const double*,
                         const double*,const double*,const double*,const double*);

void judge(int m,int k,int h,int n,int l,double alpha,double beta,const double *a,
           const double *b,const double *c,const double *d,const double *old,const double *y) {
    snapshot=old;
    if(axes==4) {
        axes=d?PLAN3:PLAN2;
        legacy_judge(m,k,h,n,l,alpha,beta,a,b,c,d,old,y);
        return;
    }
    const int dim[]={m,k,h,n,l};
    const double scalar[]={[4]=alpha,[5]=beta};
    if(d) {
        const double *inputs[]={[6]=a,[7]=b,[9]=c,[10]=d};
        const double *outputs[]={[11]=y};
        decision=norm_only?max3(dim,scalar,inputs,outputs,0.01)
                          :generated3(dim,scalar,inputs,outputs,0.01);
    } else {
        const double *inputs[]={[7]=a,[8]=b,[9]=c,[10]=old};
        const double *outputs[]={[10]=y};
        if(!old || old==y) { decision=REVIEW; return; }
        decision=axes==3?dual2(dim,scalar,inputs,outputs,0.01)
                        :generated2(dim,scalar,inputs,outputs,0.01);
    }
}
