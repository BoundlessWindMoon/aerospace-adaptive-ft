#include "project.h"

#include <stdlib.h>

#include "entry.h"

int check_2mm_T_Y(const int *dim, const double *scalar, const double *const *a, const double *const *y, double tol) {
  (void)scalar; if (!(tol > 0 && tol <= 1)) return REVIEW;
  double span=2;
  int p0=dim[0]; if(p0<1 || p0>CAPACITY) return REVIEW;
  span=fmax(span,p0);
  int p1=dim[1]; if(p1<1 || p1>CAPACITY) return REVIEW;
  span=fmax(span,p1);
  int p2=dim[2]; if(p2<1 || p2>CAPACITY) return REVIEW;
  span=fmax(span,p2);
  int p3=dim[3]; if(p3<1 || p3>CAPACITY) return REVIEW;
  span=fmax(span,p3);
  double s4=scalar[4]; if(!valid_input(fabs(s4))) return REVIEW;
  double s5=scalar[5]; if(!valid_input(fabs(s5))) return REVIEW;
  double h7=upper(a[7],p0*p2); if(!isfinite(h7)) return REVIEW;
  double h8=upper(a[8],p2*p1); if(!isfinite(h8)) return REVIEW;
  double h9=upper(a[9],p1*p3); if(!isfinite(h9)) return REVIEW;
  double h10=upper(a[10],p0*p3); if(!isfinite(h10)) return REVIEW;
  double buf[2][CAPACITY], ref[CAPACITY], obs[CAPACITY];
  double ynorm2=0;
  double max_risk=0, max_error=0;
  double l10=energy(y[10],p0*p3,&ynorm2);
  if(!isfinite(l10)) return ALARM;
  { double r2=0, e2=0;
    project(obs,y[10],p0,p3,0,NULL);
    {
    memset(ref,0,sizeof(double)*p3);
    project(buf[0],a[10],p0,p3,0,NULL);
    for(int j=0;j<p3;++j) ref[j]+=(s5)*buf[0][j];
    project(buf[0],a[7],p0,p2,0,NULL);
    project(buf[1],a[8],p2,p1,0,buf[0]);
    project(buf[0],a[9],p1,p3,0,buf[1]);
    for(int j=0;j<p3;++j) ref[j]+=(s4)*buf[0][j];
    }
    accumulate(obs,ref,p3,p0,l10,fabs(s5)*h10*p0+fabs(s4)*h7*p0*h8*p2*h9*p1,span,6,&r2,&e2,NULL);
    max_risk=fmax(max_risk,sqrt(r2)); max_error=fmax(max_error,sqrt(e2));
  }
  return classify(max_risk,max_error,ynorm2,tol);
}

extern void bench_pb_2mm(int, int, int, int, double, double, double *, double *, double *, double *, double *);
extern void replay_bench_pb_2mm(int, int, int, int, double, double, double *, double *, double *, double *, double *);
int guard_check_2mm_T_Y(const int *dim, const double *scalar, double **obj, double tol) {
  if (!(tol > 0 && tol <= 1)) return -1;
  int p0=dim[0]; if(p0<1 || p0>CAPACITY) return -1;
  int p1=dim[1]; if(p1<1 || p1>CAPACITY) return -1;
  int p2=dim[2]; if(p2<1 || p2>CAPACITY) return -1;
  int p3=dim[3]; if(p3<1 || p3>CAPACITY) return -1;
  if(!obj[6]) return -1;
  if(!obj[7]) return -1;
  if(!obj[8]) return -1;
  if(!obj[9]) return -1;
  if(!obj[10]) return -1;
  double *copy=malloc(((size_t)p0*p3)*sizeof(double));
  if(!copy) return -1;
  double *saved10=copy;
  memcpy(saved10,obj[10],sizeof(double)*p0*p3);
#ifdef GEN_FAULT
  inject_entry();
#endif
  bench_pb_2mm(p0, p1, p2, p3, scalar[4], scalar[5], obj[6], obj[7], obj[8], obj[9], obj[10]);
  const double *inputs[]={[7]=obj[7], [8]=obj[8], [9]=obj[9], [10]=saved10};
  const double *outputs[]={[10]=obj[10]};
  int code=check_2mm_T_Y(dim,scalar,inputs,outputs,tol);
  if(code!=PASS) {
    memcpy(obj[10],saved10,sizeof(double)*p0*p3);
    replay_bench_pb_2mm(p0, p1, p2, p3, scalar[4], scalar[5], obj[6], obj[7], obj[8], obj[9], obj[10]);
  }
  free(copy);
  return code;
}

int check_3mm_E_Y(const int *dim, const double *scalar, const double *const *a, const double *const *y, double tol) {
  (void)scalar; if (!(tol > 0 && tol <= 1)) return REVIEW;
  double span=2;
  int p0=dim[0]; if(p0<1 || p0>CAPACITY) return REVIEW;
  span=fmax(span,p0);
  int p1=dim[1]; if(p1<1 || p1>CAPACITY) return REVIEW;
  span=fmax(span,p1);
  int p2=dim[2]; if(p2<1 || p2>CAPACITY) return REVIEW;
  span=fmax(span,p2);
  int p3=dim[3]; if(p3<1 || p3>CAPACITY) return REVIEW;
  span=fmax(span,p3);
  int p4=dim[4]; if(p4<1 || p4>CAPACITY) return REVIEW;
  span=fmax(span,p4);
  double h6=upper(a[6],p0*p2); if(!isfinite(h6)) return REVIEW;
  double h7=upper(a[7],p2*p1); if(!isfinite(h7)) return REVIEW;
  double h9=upper(a[9],p1*p4); if(!isfinite(h9)) return REVIEW;
  double h10=upper(a[10],p4*p3); if(!isfinite(h10)) return REVIEW;
  double buf[2][CAPACITY], ref[CAPACITY], obs[CAPACITY];
  double ynorm2=0;
  double max_risk=0, max_error=0;
  double l11=energy(y[11],p0*p3,&ynorm2);
  if(!isfinite(l11)) return ALARM;
  { double r2=0, e2=0;
    project(obs,y[11],p0,p3,0,NULL);
    {
    memset(ref,0,sizeof(double)*p3);
    project(buf[0],a[6],p0,p2,0,NULL);
    project(buf[1],a[7],p2,p1,0,buf[0]);
    project(buf[0],a[9],p1,p4,0,buf[1]);
    project(buf[1],a[10],p4,p3,0,buf[0]);
    for(int j=0;j<p3;++j) ref[j]+=(1.0)*buf[1][j];
    }
    accumulate(obs,ref,p3,p0,l11,h6*p0*h7*p2*h9*p1*h10*p4,span,6,&r2,&e2,NULL);
    max_risk=fmax(max_risk,sqrt(r2)); max_error=fmax(max_error,sqrt(e2));
  }
  return classify(max_risk,max_error,ynorm2,tol);
}

extern void bench_pb_3mm(int, int, int, int, int, double *, double *, double *, double *, double *, double *, double *);
extern void replay_bench_pb_3mm(int, int, int, int, int, double *, double *, double *, double *, double *, double *, double *);
int guard_check_3mm_E_Y(const int *dim, const double *scalar, double **obj, double tol) {
  if (!(tol > 0 && tol <= 1)) return -1;
  int p0=dim[0]; if(p0<1 || p0>CAPACITY) return -1;
  int p1=dim[1]; if(p1<1 || p1>CAPACITY) return -1;
  int p2=dim[2]; if(p2<1 || p2>CAPACITY) return -1;
  int p3=dim[3]; if(p3<1 || p3>CAPACITY) return -1;
  int p4=dim[4]; if(p4<1 || p4>CAPACITY) return -1;
  if(!obj[5]) return -1;
  if(!obj[6]) return -1;
  if(!obj[7]) return -1;
  if(!obj[8]) return -1;
  if(!obj[9]) return -1;
  if(!obj[10]) return -1;
  if(!obj[11]) return -1;
#ifdef GEN_FAULT
  inject_entry();
#endif
  bench_pb_3mm(p0, p1, p2, p3, p4, obj[5], obj[6], obj[7], obj[8], obj[9], obj[10], obj[11]);
  const double *inputs[]={[6]=obj[6], [7]=obj[7], [9]=obj[9], [10]=obj[10]};
  const double *outputs[]={[11]=obj[11]};
  int code=check_3mm_E_Y(dim,scalar,inputs,outputs,tol);
  if(code!=PASS) {
    replay_bench_pb_3mm(p0, p1, p2, p3, p4, obj[5], obj[6], obj[7], obj[8], obj[9], obj[10], obj[11]);
  }
  return code;
}

int check_3mm_F_Y(const int *dim, const double *scalar, const double *const *a, const double *const *y, double tol) {
  (void)scalar; if (!(tol > 0 && tol <= 1)) return REVIEW;
  double span=2;
  int p0=dim[0]; if(p0<1 || p0>CAPACITY) return REVIEW;
  span=fmax(span,p0);
  int p1=dim[1]; if(p1<1 || p1>CAPACITY) return REVIEW;
  span=fmax(span,p1);
  int p2=dim[2]; if(p2<1 || p2>CAPACITY) return REVIEW;
  span=fmax(span,p2);
  int p3=dim[3]; if(p3<1 || p3>CAPACITY) return REVIEW;
  span=fmax(span,p3);
  int p4=dim[4]; if(p4<1 || p4>CAPACITY) return REVIEW;
  span=fmax(span,p4);
  double h6=upper(a[6],p0*p2); if(!isfinite(h6)) return REVIEW;
  double h7=upper(a[7],p2*p1); if(!isfinite(h7)) return REVIEW;
  double h9=upper(a[9],p1*p4); if(!isfinite(h9)) return REVIEW;
  double h10=upper(a[10],p4*p3); if(!isfinite(h10)) return REVIEW;
  double buf[2][CAPACITY], ref[CAPACITY], obs[CAPACITY];
  double ynorm2=0;
  double max_risk=0, max_error=0;
  double l11=energy(y[11],p0*p3,&ynorm2);
  if(!isfinite(l11)) return ALARM;
  { double r2=0, e2=0;
    project(obs,y[11],p0,p3,1,NULL);
    {
    memset(ref,0,sizeof(double)*p0);
    project(buf[0],a[10],p4,p3,1,NULL);
    project(buf[1],a[9],p1,p4,1,buf[0]);
    project(buf[0],a[7],p2,p1,1,buf[1]);
    project(buf[1],a[6],p0,p2,1,buf[0]);
    for(int j=0;j<p0;++j) ref[j]+=(1.0)*buf[1][j];
    }
    accumulate(obs,ref,p0,p3,l11,h10*p3*h9*p4*h7*p1*h6*p2,span,6,&r2,&e2,NULL);
    max_risk=fmax(max_risk,sqrt(r2)); max_error=fmax(max_error,sqrt(e2));
  }
  return classify(max_risk,max_error,ynorm2,tol);
}

extern void bench_pb_3mm(int, int, int, int, int, double *, double *, double *, double *, double *, double *, double *);
extern void replay_bench_pb_3mm(int, int, int, int, int, double *, double *, double *, double *, double *, double *, double *);
int guard_check_3mm_F_Y(const int *dim, const double *scalar, double **obj, double tol) {
  if (!(tol > 0 && tol <= 1)) return -1;
  int p0=dim[0]; if(p0<1 || p0>CAPACITY) return -1;
  int p1=dim[1]; if(p1<1 || p1>CAPACITY) return -1;
  int p2=dim[2]; if(p2<1 || p2>CAPACITY) return -1;
  int p3=dim[3]; if(p3<1 || p3>CAPACITY) return -1;
  int p4=dim[4]; if(p4<1 || p4>CAPACITY) return -1;
  if(!obj[5]) return -1;
  if(!obj[6]) return -1;
  if(!obj[7]) return -1;
  if(!obj[8]) return -1;
  if(!obj[9]) return -1;
  if(!obj[10]) return -1;
  if(!obj[11]) return -1;
#ifdef GEN_FAULT
  inject_entry();
#endif
  bench_pb_3mm(p0, p1, p2, p3, p4, obj[5], obj[6], obj[7], obj[8], obj[9], obj[10], obj[11]);
  const double *inputs[]={[6]=obj[6], [7]=obj[7], [9]=obj[9], [10]=obj[10]};
  const double *outputs[]={[11]=obj[11]};
  int code=check_3mm_F_Y(dim,scalar,inputs,outputs,tol);
  if(code!=PASS) {
    replay_bench_pb_3mm(p0, p1, p2, p3, p4, obj[5], obj[6], obj[7], obj[8], obj[9], obj[10], obj[11]);
  }
  return code;
}

int check_3mm_EF_Y(const int *dim, const double *scalar, const double *const *a, const double *const *y, double tol) {
  (void)scalar; if (!(tol > 0 && tol <= 1)) return REVIEW;
  double span=2;
  int p0=dim[0]; if(p0<1 || p0>CAPACITY) return REVIEW;
  span=fmax(span,p0);
  int p1=dim[1]; if(p1<1 || p1>CAPACITY) return REVIEW;
  span=fmax(span,p1);
  int p2=dim[2]; if(p2<1 || p2>CAPACITY) return REVIEW;
  span=fmax(span,p2);
  int p3=dim[3]; if(p3<1 || p3>CAPACITY) return REVIEW;
  span=fmax(span,p3);
  int p4=dim[4]; if(p4<1 || p4>CAPACITY) return REVIEW;
  span=fmax(span,p4);
  double h6=upper(a[6],p0*p2); if(!isfinite(h6)) return REVIEW;
  double h7=upper(a[7],p2*p1); if(!isfinite(h7)) return REVIEW;
  double h9=upper(a[9],p1*p4); if(!isfinite(h9)) return REVIEW;
  double h10=upper(a[10],p4*p3); if(!isfinite(h10)) return REVIEW;
  double buf[2][CAPACITY], ref[CAPACITY], obs[CAPACITY];
  double ynorm2=0;
  Line lines[2];
  double l11=energy(y[11],p0*p3,&ynorm2);
  if(!isfinite(l11)) return ALARM;
  { double r2=0, e2=0;
    project(obs,y[11],p0,p3,0,NULL);
    {
    memset(ref,0,sizeof(double)*p3);
    project(buf[0],a[6],p0,p2,0,NULL);
    project(buf[1],a[7],p2,p1,0,buf[0]);
    project(buf[0],a[9],p1,p4,0,buf[1]);
    project(buf[1],a[10],p4,p3,0,buf[0]);
    for(int j=0;j<p3;++j) ref[j]+=(1.0)*buf[1][j];
    }
    accumulate(obs,ref,p3,p0,l11,h6*p0*h7*p2*h9*p1*h10*p4,span,6,&r2,&e2,&lines[0]);
  }
  { double r2=0, e2=0;
    project(obs,y[11],p0,p3,1,NULL);
    {
    memset(ref,0,sizeof(double)*p0);
    project(buf[0],a[10],p4,p3,1,NULL);
    project(buf[1],a[9],p1,p4,1,buf[0]);
    project(buf[0],a[7],p2,p1,1,buf[1]);
    project(buf[1],a[6],p0,p2,1,buf[0]);
    for(int j=0;j<p0;++j) ref[j]+=(1.0)*buf[1][j];
    }
    accumulate(obs,ref,p0,p3,l11,h10*p3*h9*p4*h7*p1*h6*p2,span,6,&r2,&e2,&lines[1]);
  }
  return check_both(lines,lines+1,y[11],p0,p3,ynorm2,tol,1);
}

extern void bench_pb_3mm(int, int, int, int, int, double *, double *, double *, double *, double *, double *, double *);
extern void replay_bench_pb_3mm(int, int, int, int, int, double *, double *, double *, double *, double *, double *, double *);
int guard_check_3mm_EF_Y(const int *dim, const double *scalar, double **obj, double tol) {
  if (!(tol > 0 && tol <= 1)) return -1;
  int p0=dim[0]; if(p0<1 || p0>CAPACITY) return -1;
  int p1=dim[1]; if(p1<1 || p1>CAPACITY) return -1;
  int p2=dim[2]; if(p2<1 || p2>CAPACITY) return -1;
  int p3=dim[3]; if(p3<1 || p3>CAPACITY) return -1;
  int p4=dim[4]; if(p4<1 || p4>CAPACITY) return -1;
  if(!obj[5]) return -1;
  if(!obj[6]) return -1;
  if(!obj[7]) return -1;
  if(!obj[8]) return -1;
  if(!obj[9]) return -1;
  if(!obj[10]) return -1;
  if(!obj[11]) return -1;
#ifdef GEN_FAULT
  inject_entry();
#endif
  bench_pb_3mm(p0, p1, p2, p3, p4, obj[5], obj[6], obj[7], obj[8], obj[9], obj[10], obj[11]);
  const double *inputs[]={[6]=obj[6], [7]=obj[7], [9]=obj[9], [10]=obj[10]};
  const double *outputs[]={[11]=obj[11]};
  int code=check_3mm_EF_Y(dim,scalar,inputs,outputs,tol);
  if(code!=PASS) {
    replay_bench_pb_3mm(p0, p1, p2, p3, p4, obj[5], obj[6], obj[7], obj[8], obj[9], obj[10], obj[11]);
  }
  return code;
}

int check_bicg_A_q(const int *dim, const double *scalar, const double *const *a, const double *const *y, double tol) {
  (void)scalar; if (!(tol > 0 && tol <= 1)) return REVIEW;
  double span=2;
  int p0=dim[0]; if(p0<1 || p0>CAPACITY) return REVIEW;
  span=fmax(span,p0);
  int p1=dim[1]; if(p1<1 || p1>CAPACITY) return REVIEW;
  span=fmax(span,p1);
  double h2=upper(a[2],p1*p0); if(!isfinite(h2)) return REVIEW;
  double h5=upper(a[5],p0); if(!isfinite(h5)) return REVIEW;
  double buf[2][CAPACITY], ref[CAPACITY], obs[CAPACITY];
  double ynorm2=0;
  double max_risk=0, max_error=0;
  double l4=energy(y[4],p1,&ynorm2);
  if(!isfinite(l4)) return ALARM;
  { double r2=0, e2=0;
    project(obs,y[4],p1,1,0,NULL);
    {
    memset(ref,0,sizeof(double)*1);
    project(buf[0],a[2],p1,p0,0,NULL);
    project(buf[1],a[5],p0,1,0,buf[0]);
    for(int j=0;j<1;++j) ref[j]+=(1.0)*buf[1][j];
    }
    accumulate(obs,ref,1,p1,l4,h2*p1*h5*p0,span,4,&r2,&e2,NULL);
    max_risk=fmax(max_risk,sqrt(r2)); max_error=fmax(max_error,sqrt(e2));
  }
  return classify(max_risk,max_error,ynorm2,tol);
}

extern void bench_pb_bicg(int, int, double *, double *, double *, double *, double *);
extern void replay_bench_pb_bicg(int, int, double *, double *, double *, double *, double *);
int guard_check_bicg_A_q(const int *dim, const double *scalar, double **obj, double tol) {
  if (!(tol > 0 && tol <= 1)) return -1;
  int p0=dim[0]; if(p0<1 || p0>CAPACITY) return -1;
  int p1=dim[1]; if(p1<1 || p1>CAPACITY) return -1;
  if(!obj[2]) return -1;
  if(!obj[3]) return -1;
  if(!obj[4]) return -1;
  if(!obj[5]) return -1;
  if(!obj[6]) return -1;
  double *copy=malloc(((size_t)p1*p0)*sizeof(double));
  if(!copy) return -1;
  double *saved2=copy;
  memcpy(saved2,obj[2],sizeof(double)*p1*p0);
#ifdef GEN_FAULT
  inject_entry();
#endif
  bench_pb_bicg(p0, p1, obj[2], obj[3], obj[4], obj[5], obj[6]);
  const double *inputs[]={[2]=saved2, [5]=obj[5]};
  const double *outputs[]={[4]=obj[4]};
  int code=check_bicg_A_q(dim,scalar,inputs,outputs,tol);
  if(code!=PASS) {
    replay_bench_pb_bicg(p0, p1, saved2, obj[3], obj[4], obj[5], obj[6]);
  }
  free(copy);
  return code;
}

int check_bicg_A_s(const int *dim, const double *scalar, const double *const *a, const double *const *y, double tol) {
  (void)scalar; if (!(tol > 0 && tol <= 1)) return REVIEW;
  double span=2;
  int p0=dim[0]; if(p0<1 || p0>CAPACITY) return REVIEW;
  span=fmax(span,p0);
  int p1=dim[1]; if(p1<1 || p1>CAPACITY) return REVIEW;
  span=fmax(span,p1);
  double h2=upper(a[2],p1*p0); if(!isfinite(h2)) return REVIEW;
  double h6=upper(a[6],p1); if(!isfinite(h6)) return REVIEW;
  double buf[2][CAPACITY], ref[CAPACITY], obs[CAPACITY];
  double ynorm2=0;
  double max_risk=0, max_error=0;
  double l3=energy(y[3],p0,&ynorm2);
  if(!isfinite(l3)) return ALARM;
  { double r2=0, e2=0;
    project(obs,y[3],p0,1,0,NULL);
    {
    memset(ref,0,sizeof(double)*1);
    project(buf[0],a[2],p1,p0,1,NULL);
    project(buf[1],a[6],p1,1,0,buf[0]);
    for(int j=0;j<1;++j) ref[j]+=(1.0)*buf[1][j];
    }
    accumulate(obs,ref,1,p0,l3,h2*p0*h6*p1,span,4,&r2,&e2,NULL);
    max_risk=fmax(max_risk,sqrt(r2)); max_error=fmax(max_error,sqrt(e2));
  }
  return classify(max_risk,max_error,ynorm2,tol);
}

extern void bench_pb_bicg(int, int, double *, double *, double *, double *, double *);
extern void replay_bench_pb_bicg(int, int, double *, double *, double *, double *, double *);
int guard_check_bicg_A_s(const int *dim, const double *scalar, double **obj, double tol) {
  if (!(tol > 0 && tol <= 1)) return -1;
  int p0=dim[0]; if(p0<1 || p0>CAPACITY) return -1;
  int p1=dim[1]; if(p1<1 || p1>CAPACITY) return -1;
  if(!obj[2]) return -1;
  if(!obj[3]) return -1;
  if(!obj[4]) return -1;
  if(!obj[5]) return -1;
  if(!obj[6]) return -1;
  double *copy=malloc(((size_t)p1*p0)*sizeof(double));
  if(!copy) return -1;
  double *saved2=copy;
  memcpy(saved2,obj[2],sizeof(double)*p1*p0);
#ifdef GEN_FAULT
  inject_entry();
#endif
  bench_pb_bicg(p0, p1, obj[2], obj[3], obj[4], obj[5], obj[6]);
  const double *inputs[]={[2]=saved2, [6]=obj[6]};
  const double *outputs[]={[3]=obj[3]};
  int code=check_bicg_A_s(dim,scalar,inputs,outputs,tol);
  if(code!=PASS) {
    replay_bench_pb_bicg(p0, p1, saved2, obj[3], obj[4], obj[5], obj[6]);
  }
  free(copy);
  return code;
}

int check_bicg_A_qs(const int *dim, const double *scalar, const double *const *a, const double *const *y, double tol) {
  (void)scalar; if (!(tol > 0 && tol <= 1)) return REVIEW;
  double span=2;
  int p0=dim[0]; if(p0<1 || p0>CAPACITY) return REVIEW;
  span=fmax(span,p0);
  int p1=dim[1]; if(p1<1 || p1>CAPACITY) return REVIEW;
  span=fmax(span,p1);
  double h2=upper(a[2],p1*p0); if(!isfinite(h2)) return REVIEW;
  double h5=upper(a[5],p0); if(!isfinite(h5)) return REVIEW;
  double h6=upper(a[6],p1); if(!isfinite(h6)) return REVIEW;
  double buf[2][CAPACITY], ref[CAPACITY], obs[CAPACITY];
  double ynorm2=0;
  double max_risk=0, max_error=0;
  double l4=energy(y[4],p1,&ynorm2);
  if(!isfinite(l4)) return ALARM;
  double l3=energy(y[3],p0,&ynorm2);
  if(!isfinite(l3)) return ALARM;
  { double r2=0, e2=0;
    project(obs,y[4],p1,1,0,NULL);
    {
    memset(ref,0,sizeof(double)*1);
    project(buf[0],a[2],p1,p0,0,NULL);
    project(buf[1],a[5],p0,1,0,buf[0]);
    for(int j=0;j<1;++j) ref[j]+=(1.0)*buf[1][j];
    }
    accumulate(obs,ref,1,p1,l4,h2*p1*h5*p0,span,4,&r2,&e2,NULL);
    project(obs,y[3],p0,1,0,NULL);
    {
    memset(ref,0,sizeof(double)*1);
    project(buf[0],a[2],p1,p0,1,NULL);
    project(buf[1],a[6],p1,1,0,buf[0]);
    for(int j=0;j<1;++j) ref[j]+=(1.0)*buf[1][j];
    }
    accumulate(obs,ref,1,p0,l3,h2*p0*h6*p1,span,4,&r2,&e2,NULL);
    max_risk=fmax(max_risk,sqrt(r2)); max_error=fmax(max_error,sqrt(e2));
  }
  return classify(max_risk,max_error,ynorm2,tol);
}

extern void bench_pb_bicg(int, int, double *, double *, double *, double *, double *);
extern void replay_bench_pb_bicg(int, int, double *, double *, double *, double *, double *);
int guard_check_bicg_A_qs(const int *dim, const double *scalar, double **obj, double tol) {
  if (!(tol > 0 && tol <= 1)) return -1;
  int p0=dim[0]; if(p0<1 || p0>CAPACITY) return -1;
  int p1=dim[1]; if(p1<1 || p1>CAPACITY) return -1;
  if(!obj[2]) return -1;
  if(!obj[3]) return -1;
  if(!obj[4]) return -1;
  if(!obj[5]) return -1;
  if(!obj[6]) return -1;
  double *copy=malloc(((size_t)p1*p0)*sizeof(double));
  if(!copy) return -1;
  double *saved2=copy;
  memcpy(saved2,obj[2],sizeof(double)*p1*p0);
#ifdef GEN_FAULT
  inject_entry();
#endif
  bench_pb_bicg(p0, p1, obj[2], obj[3], obj[4], obj[5], obj[6]);
  const double *inputs[]={[2]=saved2, [5]=obj[5], [6]=obj[6]};
  const double *outputs[]={[4]=obj[4], [3]=obj[3]};
  int code=check_bicg_A_qs(dim,scalar,inputs,outputs,tol);
  if(code!=PASS) {
    replay_bench_pb_bicg(p0, p1, saved2, obj[3], obj[4], obj[5], obj[6]);
  }
  free(copy);
  return code;
}

int check_atax_T_y(const int *dim, const double *scalar, const double *const *a, const double *const *y, double tol) {
  (void)scalar; if (!(tol > 0 && tol <= 1)) return REVIEW;
  double span=2;
  int p0=dim[0]; if(p0<1 || p0>CAPACITY) return REVIEW;
  span=fmax(span,p0);
  int p1=dim[1]; if(p1<1 || p1>CAPACITY) return REVIEW;
  span=fmax(span,p1);
  double h2=upper(a[2],p0*p1); if(!isfinite(h2)) return REVIEW;
  double h3=upper(a[3],p1); if(!isfinite(h3)) return REVIEW;
  double buf[2][CAPACITY], ref[CAPACITY], obs[CAPACITY];
  double ynorm2=0;
  double max_risk=0, max_error=0;
  double l4=energy(y[4],p1,&ynorm2);
  if(!isfinite(l4)) return ALARM;
  { double r2=0, e2=0;
    project(obs,y[4],p1,1,1,NULL);
    {
    memset(ref,0,sizeof(double)*p1);
    project(buf[0],a[3],p1,1,1,NULL);
    project(buf[1],a[2],p0,p1,1,buf[0]);
    project(buf[0],a[2],p0,p1,0,buf[1]);
    for(int j=0;j<p1;++j) ref[j]+=(1.0)*buf[0][j];
    }
    accumulate(obs,ref,p1,1,l4,h3*1*h2*p1*h2*p0,span,4,&r2,&e2,NULL);
    max_risk=fmax(max_risk,sqrt(r2)); max_error=fmax(max_error,sqrt(e2));
  }
  return classify(max_risk,max_error,ynorm2,tol);
}

extern void bench_pb_atax(int, int, double *, double *, double *, double *);
extern void replay_bench_pb_atax(int, int, double *, double *, double *, double *);
int guard_check_atax_T_y(const int *dim, const double *scalar, double **obj, double tol) {
  if (!(tol > 0 && tol <= 1)) return -1;
  int p0=dim[0]; if(p0<1 || p0>CAPACITY) return -1;
  int p1=dim[1]; if(p1<1 || p1>CAPACITY) return -1;
  if(!obj[2]) return -1;
  if(!obj[3]) return -1;
  if(!obj[4]) return -1;
  if(!obj[5]) return -1;
#ifdef GEN_FAULT
  inject_entry();
#endif
  bench_pb_atax(p0, p1, obj[2], obj[3], obj[4], obj[5]);
  const double *inputs[]={[2]=obj[2], [3]=obj[3]};
  const double *outputs[]={[4]=obj[4]};
  int code=check_atax_T_y(dim,scalar,inputs,outputs,tol);
  if(code!=PASS) {
    replay_bench_pb_atax(p0, p1, obj[2], obj[3], obj[4], obj[5]);
  }
  return code;
}

int check_gemver_A_x(const int *dim, const double *scalar, const double *const *a, const double *const *y, double tol) {
  (void)scalar; if (!(tol > 0 && tol <= 1)) return REVIEW;
  double span=2;
  int p0=dim[0]; if(p0<1 || p0>CAPACITY) return REVIEW;
  span=fmax(span,p0);
  double s2=scalar[2]; if(!valid_input(fabs(s2))) return REVIEW;
  double h3=upper(a[3],p0*p0); if(!isfinite(h3)) return REVIEW;
  double h4=upper(a[4],p0); if(!isfinite(h4)) return REVIEW;
  double h5=upper(a[5],p0); if(!isfinite(h5)) return REVIEW;
  double h6=upper(a[6],p0); if(!isfinite(h6)) return REVIEW;
  double h7=upper(a[7],p0); if(!isfinite(h7)) return REVIEW;
  double h9=upper(a[9],p0); if(!isfinite(h9)) return REVIEW;
  double h10=upper(a[10],p0); if(!isfinite(h10)) return REVIEW;
  double h11=upper(a[11],p0); if(!isfinite(h11)) return REVIEW;
  double buf[2][CAPACITY], ref[CAPACITY], obs[CAPACITY];
  double ynorm2=0;
  double max_risk=0, max_error=0;
  double l9=energy(y[9],p0,&ynorm2);
  if(!isfinite(l9)) return ALARM;
  { double r2=0, e2=0;
    project(obs,y[9],p0,1,0,NULL);
    {
    memset(ref,0,sizeof(double)*1);
    project(buf[0],a[9],p0,1,0,NULL);
    for(int j=0;j<1;++j) ref[j]+=(1.0)*buf[0][j];
    double prefix0[CAPACITY];
    memset(prefix0,0,sizeof(double)*p0);
    project(buf[0],a[3],p0,p0,1,NULL);
    for(int j=0;j<p0;++j) prefix0[j]+=(s2)*buf[0][j];
    project(buf[0],a[5],p0,1,0,NULL);
    project(buf[1],a[4],p0,1,1,buf[0]);
    for(int j=0;j<p0;++j) prefix0[j]+=(s2)*buf[1][j];
    project(buf[0],a[7],p0,1,0,NULL);
    project(buf[1],a[6],p0,1,1,buf[0]);
    for(int j=0;j<p0;++j) prefix0[j]+=(s2)*buf[1][j];
    project(buf[0],a[10],p0,1,0,prefix0);
    for(int j=0;j<1;++j) ref[j]+=buf[0][j];
    project(buf[0],a[11],p0,1,0,NULL);
    for(int j=0;j<1;++j) ref[j]+=(1.0)*buf[0][j];
    }
    accumulate(obs,ref,1,p0,l9,h9*p0+fabs(s2)*h3*p0*h10*p0+fabs(s2)*h5*p0*h4*1*h10*p0+fabs(s2)*h7*p0*h6*1*h10*p0+h11*p0,span,11,&r2,&e2,NULL);
    max_risk=fmax(max_risk,sqrt(r2)); max_error=fmax(max_error,sqrt(e2));
  }
  return classify(max_risk,max_error,ynorm2,tol);
}

extern void bench_pb_gemver(int, double, double, double *, double *, double *, double *, double *, double *, double *, double *, double *);
extern void replay_bench_pb_gemver(int, double, double, double *, double *, double *, double *, double *, double *, double *, double *, double *);
int guard_check_gemver_A_x(const int *dim, const double *scalar, double **obj, double tol) {
  if (!(tol > 0 && tol <= 1)) return -1;
  int p0=dim[0]; if(p0<1 || p0>CAPACITY) return -1;
  if(!obj[3]) return -1;
  if(!obj[4]) return -1;
  if(!obj[5]) return -1;
  if(!obj[6]) return -1;
  if(!obj[7]) return -1;
  if(!obj[8]) return -1;
  if(!obj[9]) return -1;
  if(!obj[10]) return -1;
  if(!obj[11]) return -1;
  double *copy=malloc(((size_t)p0*p0+(size_t)p0+(size_t)p0)*sizeof(double));
  if(!copy) return -1;
  double *saved3=copy;
  memcpy(saved3,obj[3],sizeof(double)*p0*p0);
  double *saved8=saved3+p0*p0;
  memcpy(saved8,obj[8],sizeof(double)*p0);
  double *saved9=saved8+p0;
  memcpy(saved9,obj[9],sizeof(double)*p0);
#ifdef GEN_FAULT
  inject_entry();
#endif
  bench_pb_gemver(p0, scalar[1], scalar[2], obj[3], obj[4], obj[5], obj[6], obj[7], obj[8], obj[9], obj[10], obj[11]);
  const double *inputs[]={[3]=saved3, [4]=obj[4], [5]=obj[5], [6]=obj[6], [7]=obj[7], [9]=saved9, [10]=obj[10], [11]=obj[11]};
  const double *outputs[]={[9]=obj[9]};
  int code=check_gemver_A_x(dim,scalar,inputs,outputs,tol);
  if(code!=PASS) {
    memcpy(obj[3],saved3,sizeof(double)*p0*p0);
    memcpy(obj[8],saved8,sizeof(double)*p0);
    memcpy(obj[9],saved9,sizeof(double)*p0);
    replay_bench_pb_gemver(p0, scalar[1], scalar[2], obj[3], obj[4], obj[5], obj[6], obj[7], obj[8], obj[9], obj[10], obj[11]);
  }
  free(copy);
  return code;
}

int check_gemver_A_w(const int *dim, const double *scalar, const double *const *a, const double *const *y, double tol) {
  (void)scalar; if (!(tol > 0 && tol <= 1)) return REVIEW;
  double span=2;
  int p0=dim[0]; if(p0<1 || p0>CAPACITY) return REVIEW;
  span=fmax(span,p0);
  double s1=scalar[1]; if(!valid_input(fabs(s1))) return REVIEW;
  double s2=scalar[2]; if(!valid_input(fabs(s2))) return REVIEW;
  double h3=upper(a[3],p0*p0); if(!isfinite(h3)) return REVIEW;
  double h4=upper(a[4],p0); if(!isfinite(h4)) return REVIEW;
  double h5=upper(a[5],p0); if(!isfinite(h5)) return REVIEW;
  double h6=upper(a[6],p0); if(!isfinite(h6)) return REVIEW;
  double h7=upper(a[7],p0); if(!isfinite(h7)) return REVIEW;
  double h8=upper(a[8],p0); if(!isfinite(h8)) return REVIEW;
  double h9=upper(a[9],p0); if(!isfinite(h9)) return REVIEW;
  double h10=upper(a[10],p0); if(!isfinite(h10)) return REVIEW;
  double h11=upper(a[11],p0); if(!isfinite(h11)) return REVIEW;
  double buf[2][CAPACITY], ref[CAPACITY], obs[CAPACITY];
  double ynorm2=0;
  double max_risk=0, max_error=0;
  double l8=energy(y[8],p0,&ynorm2);
  if(!isfinite(l8)) return ALARM;
  { double r2=0, e2=0;
    project(obs,y[8],p0,1,1,NULL);
    {
    memset(ref,0,sizeof(double)*p0);
    project(buf[0],a[8],p0,1,1,NULL);
    for(int j=0;j<p0;++j) ref[j]+=(1.0)*buf[0][j];
    double prefix0[CAPACITY];
    memset(prefix0,0,sizeof(double)*p0);
    project(buf[0],a[9],p0,1,1,NULL);
    for(int j=0;j<p0;++j) prefix0[j]+=(s1)*buf[0][j];
    project(buf[0],a[10],p0,1,1,NULL);
    project(buf[1],a[3],p0,p0,0,buf[0]);
    for(int j=0;j<p0;++j) prefix0[j]+=(s1*s2)*buf[1][j];
    project(buf[0],a[10],p0,1,1,NULL);
    project(buf[1],a[4],p0,1,0,buf[0]);
    project(buf[0],a[5],p0,1,1,buf[1]);
    for(int j=0;j<p0;++j) prefix0[j]+=(s1*s2)*buf[0][j];
    project(buf[0],a[10],p0,1,1,NULL);
    project(buf[1],a[6],p0,1,0,buf[0]);
    project(buf[0],a[7],p0,1,1,buf[1]);
    for(int j=0;j<p0;++j) prefix0[j]+=(s1*s2)*buf[0][j];
    project(buf[0],a[11],p0,1,1,NULL);
    for(int j=0;j<p0;++j) prefix0[j]+=(s1)*buf[0][j];
    project(buf[0],a[3],p0,p0,1,prefix0);
    for(int j=0;j<p0;++j) ref[j]+=buf[0][j];
    double prefix1[CAPACITY];
    memset(prefix1,0,sizeof(double)*1);
    project(buf[0],a[5],p0,1,0,prefix0);
    for(int j=0;j<1;++j) prefix1[j]+=buf[0][j];
    project(buf[0],a[4],p0,1,1,prefix1);
    for(int j=0;j<p0;++j) ref[j]+=buf[0][j];
    double prefix2[CAPACITY];
    memset(prefix2,0,sizeof(double)*1);
    project(buf[0],a[7],p0,1,0,prefix0);
    for(int j=0;j<1;++j) prefix2[j]+=buf[0][j];
    project(buf[0],a[6],p0,1,1,prefix2);
    for(int j=0;j<p0;++j) ref[j]+=buf[0][j];
    }
    accumulate(obs,ref,p0,1,l8,h8*1+fabs(s1)*h9*1*h3*p0+fabs(s1)*fabs(s2)*h10*1*h3*p0*h3*p0+fabs(s1)*fabs(s2)*h10*1*h4*p0*h5*1*h3*p0+fabs(s1)*fabs(s2)*h10*1*h6*p0*h7*1*h3*p0+fabs(s1)*h11*1*h3*p0+fabs(s1)*h9*1*h5*p0*h4*1+fabs(s1)*fabs(s2)*h10*1*h3*p0*h5*p0*h4*1+fabs(s1)*fabs(s2)*h10*1*h4*p0*h5*1*h5*p0*h4*1+fabs(s1)*fabs(s2)*h10*1*h6*p0*h7*1*h5*p0*h4*1+fabs(s1)*h11*1*h5*p0*h4*1+fabs(s1)*h9*1*h7*p0*h6*1+fabs(s1)*fabs(s2)*h10*1*h3*p0*h7*p0*h6*1+fabs(s1)*fabs(s2)*h10*1*h4*p0*h5*1*h7*p0*h6*1+fabs(s1)*fabs(s2)*h10*1*h6*p0*h7*1*h7*p0*h6*1+fabs(s1)*h11*1*h7*p0*h6*1,span,11,&r2,&e2,NULL);
    max_risk=fmax(max_risk,sqrt(r2)); max_error=fmax(max_error,sqrt(e2));
  }
  return classify(max_risk,max_error,ynorm2,tol);
}

extern void bench_pb_gemver(int, double, double, double *, double *, double *, double *, double *, double *, double *, double *, double *);
extern void replay_bench_pb_gemver(int, double, double, double *, double *, double *, double *, double *, double *, double *, double *, double *);
int guard_check_gemver_A_w(const int *dim, const double *scalar, double **obj, double tol) {
  if (!(tol > 0 && tol <= 1)) return -1;
  int p0=dim[0]; if(p0<1 || p0>CAPACITY) return -1;
  if(!obj[3]) return -1;
  if(!obj[4]) return -1;
  if(!obj[5]) return -1;
  if(!obj[6]) return -1;
  if(!obj[7]) return -1;
  if(!obj[8]) return -1;
  if(!obj[9]) return -1;
  if(!obj[10]) return -1;
  if(!obj[11]) return -1;
  double *copy=malloc(((size_t)p0*p0+(size_t)p0+(size_t)p0)*sizeof(double));
  if(!copy) return -1;
  double *saved3=copy;
  memcpy(saved3,obj[3],sizeof(double)*p0*p0);
  double *saved8=saved3+p0*p0;
  memcpy(saved8,obj[8],sizeof(double)*p0);
  double *saved9=saved8+p0;
  memcpy(saved9,obj[9],sizeof(double)*p0);
#ifdef GEN_FAULT
  inject_entry();
#endif
  bench_pb_gemver(p0, scalar[1], scalar[2], obj[3], obj[4], obj[5], obj[6], obj[7], obj[8], obj[9], obj[10], obj[11]);
  const double *inputs[]={[3]=saved3, [4]=obj[4], [5]=obj[5], [6]=obj[6], [7]=obj[7], [8]=saved8, [9]=saved9, [10]=obj[10], [11]=obj[11]};
  const double *outputs[]={[8]=obj[8]};
  int code=check_gemver_A_w(dim,scalar,inputs,outputs,tol);
  if(code!=PASS) {
    memcpy(obj[3],saved3,sizeof(double)*p0*p0);
    memcpy(obj[8],saved8,sizeof(double)*p0);
    memcpy(obj[9],saved9,sizeof(double)*p0);
    replay_bench_pb_gemver(p0, scalar[1], scalar[2], obj[3], obj[4], obj[5], obj[6], obj[7], obj[8], obj[9], obj[10], obj[11]);
  }
  free(copy);
  return code;
}

int check_gemver_x_w(const int *dim, const double *scalar, const double *const *a, const double *const *y, double tol) {
  (void)scalar; if (!(tol > 0 && tol <= 1)) return REVIEW;
  double span=2;
  int p0=dim[0]; if(p0<1 || p0>CAPACITY) return REVIEW;
  span=fmax(span,p0);
  double s1=scalar[1]; if(!valid_input(fabs(s1))) return REVIEW;
  double s2=scalar[2]; if(!valid_input(fabs(s2))) return REVIEW;
  double h3=upper(a[3],p0*p0); if(!isfinite(h3)) return REVIEW;
  double h4=upper(a[4],p0); if(!isfinite(h4)) return REVIEW;
  double h5=upper(a[5],p0); if(!isfinite(h5)) return REVIEW;
  double h6=upper(a[6],p0); if(!isfinite(h6)) return REVIEW;
  double h7=upper(a[7],p0); if(!isfinite(h7)) return REVIEW;
  double h8=upper(a[8],p0); if(!isfinite(h8)) return REVIEW;
  double h9=upper(a[9],p0); if(!isfinite(h9)) return REVIEW;
  double h10=upper(a[10],p0); if(!isfinite(h10)) return REVIEW;
  double h11=upper(a[11],p0); if(!isfinite(h11)) return REVIEW;
  double buf[2][CAPACITY], ref[CAPACITY], obs[CAPACITY];
  double ynorm2=0;
  double max_risk=0, max_error=0;
  double l8=energy(y[8],p0,&ynorm2);
  if(!isfinite(l8)) return ALARM;
  { double r2=0, e2=0;
    project(obs,y[8],p0,1,1,NULL);
    {
    memset(ref,0,sizeof(double)*p0);
    project(buf[0],a[8],p0,1,1,NULL);
    for(int j=0;j<p0;++j) ref[j]+=(1.0)*buf[0][j];
    double prefix0[CAPACITY];
    memset(prefix0,0,sizeof(double)*p0);
    project(buf[0],a[9],p0,1,1,NULL);
    for(int j=0;j<p0;++j) prefix0[j]+=(s1)*buf[0][j];
    project(buf[0],a[10],p0,1,1,NULL);
    project(buf[1],a[3],p0,p0,0,buf[0]);
    for(int j=0;j<p0;++j) prefix0[j]+=(s1*s2)*buf[1][j];
    project(buf[0],a[10],p0,1,1,NULL);
    project(buf[1],a[4],p0,1,0,buf[0]);
    project(buf[0],a[5],p0,1,1,buf[1]);
    for(int j=0;j<p0;++j) prefix0[j]+=(s1*s2)*buf[0][j];
    project(buf[0],a[10],p0,1,1,NULL);
    project(buf[1],a[6],p0,1,0,buf[0]);
    project(buf[0],a[7],p0,1,1,buf[1]);
    for(int j=0;j<p0;++j) prefix0[j]+=(s1*s2)*buf[0][j];
    project(buf[0],a[11],p0,1,1,NULL);
    for(int j=0;j<p0;++j) prefix0[j]+=(s1)*buf[0][j];
    project(buf[0],a[3],p0,p0,1,prefix0);
    for(int j=0;j<p0;++j) ref[j]+=buf[0][j];
    double prefix1[CAPACITY];
    memset(prefix1,0,sizeof(double)*1);
    project(buf[0],a[5],p0,1,0,prefix0);
    for(int j=0;j<1;++j) prefix1[j]+=buf[0][j];
    project(buf[0],a[4],p0,1,1,prefix1);
    for(int j=0;j<p0;++j) ref[j]+=buf[0][j];
    double prefix2[CAPACITY];
    memset(prefix2,0,sizeof(double)*1);
    project(buf[0],a[7],p0,1,0,prefix0);
    for(int j=0;j<1;++j) prefix2[j]+=buf[0][j];
    project(buf[0],a[6],p0,1,1,prefix2);
    for(int j=0;j<p0;++j) ref[j]+=buf[0][j];
    }
    accumulate(obs,ref,p0,1,l8,h8*1+fabs(s1)*h9*1*h3*p0+fabs(s1)*fabs(s2)*h10*1*h3*p0*h3*p0+fabs(s1)*fabs(s2)*h10*1*h4*p0*h5*1*h3*p0+fabs(s1)*fabs(s2)*h10*1*h6*p0*h7*1*h3*p0+fabs(s1)*h11*1*h3*p0+fabs(s1)*h9*1*h5*p0*h4*1+fabs(s1)*fabs(s2)*h10*1*h3*p0*h5*p0*h4*1+fabs(s1)*fabs(s2)*h10*1*h4*p0*h5*1*h5*p0*h4*1+fabs(s1)*fabs(s2)*h10*1*h6*p0*h7*1*h5*p0*h4*1+fabs(s1)*h11*1*h5*p0*h4*1+fabs(s1)*h9*1*h7*p0*h6*1+fabs(s1)*fabs(s2)*h10*1*h3*p0*h7*p0*h6*1+fabs(s1)*fabs(s2)*h10*1*h4*p0*h5*1*h7*p0*h6*1+fabs(s1)*fabs(s2)*h10*1*h6*p0*h7*1*h7*p0*h6*1+fabs(s1)*h11*1*h7*p0*h6*1,span,11,&r2,&e2,NULL);
    max_risk=fmax(max_risk,sqrt(r2)); max_error=fmax(max_error,sqrt(e2));
  }
  return classify(max_risk,max_error,ynorm2,tol);
}

extern void bench_pb_gemver(int, double, double, double *, double *, double *, double *, double *, double *, double *, double *, double *);
extern void replay_bench_pb_gemver(int, double, double, double *, double *, double *, double *, double *, double *, double *, double *, double *);
int guard_check_gemver_x_w(const int *dim, const double *scalar, double **obj, double tol) {
  if (!(tol > 0 && tol <= 1)) return -1;
  int p0=dim[0]; if(p0<1 || p0>CAPACITY) return -1;
  if(!obj[3]) return -1;
  if(!obj[4]) return -1;
  if(!obj[5]) return -1;
  if(!obj[6]) return -1;
  if(!obj[7]) return -1;
  if(!obj[8]) return -1;
  if(!obj[9]) return -1;
  if(!obj[10]) return -1;
  if(!obj[11]) return -1;
  double *copy=malloc(((size_t)p0*p0+(size_t)p0+(size_t)p0)*sizeof(double));
  if(!copy) return -1;
  double *saved3=copy;
  memcpy(saved3,obj[3],sizeof(double)*p0*p0);
  double *saved8=saved3+p0*p0;
  memcpy(saved8,obj[8],sizeof(double)*p0);
  double *saved9=saved8+p0;
  memcpy(saved9,obj[9],sizeof(double)*p0);
#ifdef GEN_FAULT
  inject_entry();
#endif
  bench_pb_gemver(p0, scalar[1], scalar[2], obj[3], obj[4], obj[5], obj[6], obj[7], obj[8], obj[9], obj[10], obj[11]);
  const double *inputs[]={[3]=saved3, [4]=obj[4], [5]=obj[5], [6]=obj[6], [7]=obj[7], [8]=saved8, [9]=saved9, [10]=obj[10], [11]=obj[11]};
  const double *outputs[]={[8]=obj[8]};
  int code=check_gemver_x_w(dim,scalar,inputs,outputs,tol);
  if(code!=PASS) {
    memcpy(obj[3],saved3,sizeof(double)*p0*p0);
    memcpy(obj[8],saved8,sizeof(double)*p0);
    memcpy(obj[9],saved9,sizeof(double)*p0);
    replay_bench_pb_gemver(p0, scalar[1], scalar[2], obj[3], obj[4], obj[5], obj[6], obj[7], obj[8], obj[9], obj[10], obj[11]);
  }
  free(copy);
  return code;
}

int check_gemm_A_C(const int *dim, const double *scalar, const double *const *a, const double *const *y, double tol) {
  (void)scalar; if (!(tol > 0 && tol <= 1)) return REVIEW;
  double span=2;
  int p0=dim[0]; if(p0<1 || p0>CAPACITY) return REVIEW;
  span=fmax(span,p0);
  int p1=dim[1]; if(p1<1 || p1>CAPACITY) return REVIEW;
  span=fmax(span,p1);
  int p2=dim[2]; if(p2<1 || p2>CAPACITY) return REVIEW;
  span=fmax(span,p2);
  double s3=scalar[3]; if(!valid_input(fabs(s3))) return REVIEW;
  double s4=scalar[4]; if(!valid_input(fabs(s4))) return REVIEW;
  double h5=upper(a[5],p0*p2); if(!isfinite(h5)) return REVIEW;
  double h6=upper(a[6],p2*p1); if(!isfinite(h6)) return REVIEW;
  double h7=upper(a[7],p0*p1); if(!isfinite(h7)) return REVIEW;
  double buf[2][CAPACITY], ref[CAPACITY], obs[CAPACITY];
  double ynorm2=0;
  double max_risk=0, max_error=0;
  double l7=energy(y[7],p0*p1,&ynorm2);
  if(!isfinite(l7)) return ALARM;
  { double r2=0, e2=0;
    project(obs,y[7],p0,p1,0,NULL);
    {
    memset(ref,0,sizeof(double)*p1);
    project(buf[0],a[7],p0,p1,0,NULL);
    for(int j=0;j<p1;++j) ref[j]+=(s4)*buf[0][j];
    project(buf[0],a[5],p0,p2,0,NULL);
    project(buf[1],a[6],p2,p1,0,buf[0]);
    for(int j=0;j<p1;++j) ref[j]+=(s3)*buf[1][j];
    }
    accumulate(obs,ref,p1,p0,l7,fabs(s4)*h7*p0+fabs(s3)*h5*p0*h6*p2,span,4,&r2,&e2,NULL);
    max_risk=fmax(max_risk,sqrt(r2)); max_error=fmax(max_error,sqrt(e2));
  }
  return classify(max_risk,max_error,ynorm2,tol);
}

extern void bench_pb_gemm(int, int, int, double, double, double *, double *, double *);
extern void replay_bench_pb_gemm(int, int, int, double, double, double *, double *, double *);
int guard_check_gemm_A_C(const int *dim, const double *scalar, double **obj, double tol) {
  if (!(tol > 0 && tol <= 1)) return -1;
  int p0=dim[0]; if(p0<1 || p0>CAPACITY) return -1;
  int p1=dim[1]; if(p1<1 || p1>CAPACITY) return -1;
  int p2=dim[2]; if(p2<1 || p2>CAPACITY) return -1;
  if(!obj[5]) return -1;
  if(!obj[6]) return -1;
  if(!obj[7]) return -1;
  double *copy=malloc(((size_t)p0*p2+(size_t)p0*p1)*sizeof(double));
  if(!copy) return -1;
  double *saved5=copy;
  memcpy(saved5,obj[5],sizeof(double)*p0*p2);
  double *saved7=saved5+p0*p2;
  memcpy(saved7,obj[7],sizeof(double)*p0*p1);
#ifdef GEN_FAULT
  inject_entry();
#endif
  bench_pb_gemm(p0, p1, p2, scalar[3], scalar[4], obj[5], obj[6], obj[7]);
  const double *inputs[]={[5]=saved5, [6]=obj[6], [7]=saved7};
  const double *outputs[]={[7]=obj[7]};
  int code=check_gemm_A_C(dim,scalar,inputs,outputs,tol);
  if(code!=PASS) {
    memcpy(obj[7],saved7,sizeof(double)*p0*p1);
    replay_bench_pb_gemm(p0, p1, p2, scalar[3], scalar[4], saved5, obj[6], obj[7]);
  }
  free(copy);
  return code;
}

int check_gemm_B_C(const int *dim, const double *scalar, const double *const *a, const double *const *y, double tol) {
  (void)scalar; if (!(tol > 0 && tol <= 1)) return REVIEW;
  double span=2;
  int p0=dim[0]; if(p0<1 || p0>CAPACITY) return REVIEW;
  span=fmax(span,p0);
  int p1=dim[1]; if(p1<1 || p1>CAPACITY) return REVIEW;
  span=fmax(span,p1);
  int p2=dim[2]; if(p2<1 || p2>CAPACITY) return REVIEW;
  span=fmax(span,p2);
  double s3=scalar[3]; if(!valid_input(fabs(s3))) return REVIEW;
  double s4=scalar[4]; if(!valid_input(fabs(s4))) return REVIEW;
  double h5=upper(a[5],p0*p2); if(!isfinite(h5)) return REVIEW;
  double h6=upper(a[6],p2*p1); if(!isfinite(h6)) return REVIEW;
  double h7=upper(a[7],p0*p1); if(!isfinite(h7)) return REVIEW;
  double buf[2][CAPACITY], ref[CAPACITY], obs[CAPACITY];
  double ynorm2=0;
  double max_risk=0, max_error=0;
  double l7=energy(y[7],p0*p1,&ynorm2);
  if(!isfinite(l7)) return ALARM;
  { double r2=0, e2=0;
    project(obs,y[7],p0,p1,1,NULL);
    {
    memset(ref,0,sizeof(double)*p0);
    project(buf[0],a[7],p0,p1,1,NULL);
    for(int j=0;j<p0;++j) ref[j]+=(s4)*buf[0][j];
    project(buf[0],a[6],p2,p1,1,NULL);
    project(buf[1],a[5],p0,p2,1,buf[0]);
    for(int j=0;j<p0;++j) ref[j]+=(s3)*buf[1][j];
    }
    accumulate(obs,ref,p0,p1,l7,fabs(s4)*h7*p1+fabs(s3)*h6*p1*h5*p2,span,4,&r2,&e2,NULL);
    max_risk=fmax(max_risk,sqrt(r2)); max_error=fmax(max_error,sqrt(e2));
  }
  return classify(max_risk,max_error,ynorm2,tol);
}

extern void bench_pb_gemm(int, int, int, double, double, double *, double *, double *);
extern void replay_bench_pb_gemm(int, int, int, double, double, double *, double *, double *);
int guard_check_gemm_B_C(const int *dim, const double *scalar, double **obj, double tol) {
  if (!(tol > 0 && tol <= 1)) return -1;
  int p0=dim[0]; if(p0<1 || p0>CAPACITY) return -1;
  int p1=dim[1]; if(p1<1 || p1>CAPACITY) return -1;
  int p2=dim[2]; if(p2<1 || p2>CAPACITY) return -1;
  if(!obj[5]) return -1;
  if(!obj[6]) return -1;
  if(!obj[7]) return -1;
  double *copy=malloc(((size_t)p2*p1+(size_t)p0*p1)*sizeof(double));
  if(!copy) return -1;
  double *saved6=copy;
  memcpy(saved6,obj[6],sizeof(double)*p2*p1);
  double *saved7=saved6+p2*p1;
  memcpy(saved7,obj[7],sizeof(double)*p0*p1);
#ifdef GEN_FAULT
  inject_entry();
#endif
  bench_pb_gemm(p0, p1, p2, scalar[3], scalar[4], obj[5], obj[6], obj[7]);
  const double *inputs[]={[5]=obj[5], [6]=saved6, [7]=saved7};
  const double *outputs[]={[7]=obj[7]};
  int code=check_gemm_B_C(dim,scalar,inputs,outputs,tol);
  if(code!=PASS) {
    memcpy(obj[7],saved7,sizeof(double)*p0*p1);
    replay_bench_pb_gemm(p0, p1, p2, scalar[3], scalar[4], obj[5], saved6, obj[7]);
  }
  free(copy);
  return code;
}

int check_mvt_A_xy(const int *dim, const double *scalar, const double *const *a, const double *const *y, double tol) {
  (void)scalar; if (!(tol > 0 && tol <= 1)) return REVIEW;
  double span=2;
  int p0=dim[0]; if(p0<1 || p0>CAPACITY) return REVIEW;
  span=fmax(span,p0);
  double h1=upper(a[1],p0); if(!isfinite(h1)) return REVIEW;
  double h2=upper(a[2],p0); if(!isfinite(h2)) return REVIEW;
  double h3=upper(a[3],p0); if(!isfinite(h3)) return REVIEW;
  double h4=upper(a[4],p0); if(!isfinite(h4)) return REVIEW;
  double h5=upper(a[5],p0*p0); if(!isfinite(h5)) return REVIEW;
  double buf[2][CAPACITY], ref[CAPACITY], obs[CAPACITY];
  double ynorm2=0;
  double max_risk=0, max_error=0;
  double l1=energy(y[1],p0,&ynorm2);
  if(!isfinite(l1)) return ALARM;
  double l2=energy(y[2],p0,&ynorm2);
  if(!isfinite(l2)) return ALARM;
  { double r2=0, e2=0;
    project(obs,y[1],p0,1,0,NULL);
    {
    memset(ref,0,sizeof(double)*1);
    project(buf[0],a[1],p0,1,0,NULL);
    for(int j=0;j<1;++j) ref[j]+=(1.0)*buf[0][j];
    project(buf[0],a[5],p0,p0,0,NULL);
    project(buf[1],a[3],p0,1,0,buf[0]);
    for(int j=0;j<1;++j) ref[j]+=(1.0)*buf[1][j];
    }
    accumulate(obs,ref,1,p0,l1,h1*p0+h5*p0*h3*p0,span,4,&r2,&e2,NULL);
    project(obs,y[2],p0,1,0,NULL);
    {
    memset(ref,0,sizeof(double)*1);
    project(buf[0],a[2],p0,1,0,NULL);
    for(int j=0;j<1;++j) ref[j]+=(1.0)*buf[0][j];
    project(buf[0],a[5],p0,p0,1,NULL);
    project(buf[1],a[4],p0,1,0,buf[0]);
    for(int j=0;j<1;++j) ref[j]+=(1.0)*buf[1][j];
    }
    accumulate(obs,ref,1,p0,l2,h2*p0+h5*p0*h4*p0,span,4,&r2,&e2,NULL);
    max_risk=fmax(max_risk,sqrt(r2)); max_error=fmax(max_error,sqrt(e2));
  }
  return classify(max_risk,max_error,ynorm2,tol);
}

extern void bench_pb_mvt(int, double *, double *, double *, double *, double *);
extern void replay_bench_pb_mvt(int, double *, double *, double *, double *, double *);
int guard_check_mvt_A_xy(const int *dim, const double *scalar, double **obj, double tol) {
  if (!(tol > 0 && tol <= 1)) return -1;
  int p0=dim[0]; if(p0<1 || p0>CAPACITY) return -1;
  if(!obj[1]) return -1;
  if(!obj[2]) return -1;
  if(!obj[3]) return -1;
  if(!obj[4]) return -1;
  if(!obj[5]) return -1;
  double *copy=malloc(((size_t)p0+(size_t)p0+(size_t)p0*p0)*sizeof(double));
  if(!copy) return -1;
  double *saved1=copy;
  memcpy(saved1,obj[1],sizeof(double)*p0);
  double *saved2=saved1+p0;
  memcpy(saved2,obj[2],sizeof(double)*p0);
  double *saved5=saved2+p0;
  memcpy(saved5,obj[5],sizeof(double)*p0*p0);
#ifdef GEN_FAULT
  inject_entry();
#endif
  bench_pb_mvt(p0, obj[1], obj[2], obj[3], obj[4], obj[5]);
  const double *inputs[]={[1]=saved1, [2]=saved2, [3]=obj[3], [4]=obj[4], [5]=saved5};
  const double *outputs[]={[1]=obj[1], [2]=obj[2]};
  int code=check_mvt_A_xy(dim,scalar,inputs,outputs,tol);
  if(code!=PASS) {
    memcpy(obj[1],saved1,sizeof(double)*p0);
    memcpy(obj[2],saved2,sizeof(double)*p0);
    replay_bench_pb_mvt(p0, obj[1], obj[2], obj[3], obj[4], saved5);
  }
  free(copy);
  return code;
}

int check_gesummv_T_y(const int *dim, const double *scalar, const double *const *a, const double *const *y, double tol) {
  (void)scalar; if (!(tol > 0 && tol <= 1)) return REVIEW;
  double span=2;
  int p0=dim[0]; if(p0<1 || p0>CAPACITY) return REVIEW;
  span=fmax(span,p0);
  double s1=scalar[1]; if(!valid_input(fabs(s1))) return REVIEW;
  double s2=scalar[2]; if(!valid_input(fabs(s2))) return REVIEW;
  double h3=upper(a[3],p0*p0); if(!isfinite(h3)) return REVIEW;
  double h4=upper(a[4],p0*p0); if(!isfinite(h4)) return REVIEW;
  double h6=upper(a[6],p0); if(!isfinite(h6)) return REVIEW;
  double buf[2][CAPACITY], ref[CAPACITY], obs[CAPACITY];
  double ynorm2=0;
  double max_risk=0, max_error=0;
  double l7=energy(y[7],p0,&ynorm2);
  if(!isfinite(l7)) return ALARM;
  { double r2=0, e2=0;
    project(obs,y[7],p0,1,0,NULL);
    {
    memset(ref,0,sizeof(double)*1);
    double prefix0[CAPACITY];
    memset(prefix0,0,sizeof(double)*p0);
    project(buf[0],a[3],p0,p0,0,NULL);
    for(int j=0;j<p0;++j) prefix0[j]+=(s1)*buf[0][j];
    project(buf[0],a[4],p0,p0,0,NULL);
    for(int j=0;j<p0;++j) prefix0[j]+=(s2)*buf[0][j];
    project(buf[0],a[6],p0,1,0,prefix0);
    for(int j=0;j<1;++j) ref[j]+=buf[0][j];
    }
    accumulate(obs,ref,1,p0,l7,fabs(s1)*h3*p0*h6*p0+fabs(s2)*h4*p0*h6*p0,span,7,&r2,&e2,NULL);
    max_risk=fmax(max_risk,sqrt(r2)); max_error=fmax(max_error,sqrt(e2));
  }
  return classify(max_risk,max_error,ynorm2,tol);
}

extern void bench_pb_gesummv(int, double, double, double *, double *, double *, double *, double *);
extern void replay_bench_pb_gesummv(int, double, double, double *, double *, double *, double *, double *);
int guard_check_gesummv_T_y(const int *dim, const double *scalar, double **obj, double tol) {
  if (!(tol > 0 && tol <= 1)) return -1;
  int p0=dim[0]; if(p0<1 || p0>CAPACITY) return -1;
  if(!obj[3]) return -1;
  if(!obj[4]) return -1;
  if(!obj[5]) return -1;
  if(!obj[6]) return -1;
  if(!obj[7]) return -1;
#ifdef GEN_FAULT
  inject_entry();
#endif
  bench_pb_gesummv(p0, scalar[1], scalar[2], obj[3], obj[4], obj[5], obj[6], obj[7]);
  const double *inputs[]={[3]=obj[3], [4]=obj[4], [6]=obj[6]};
  const double *outputs[]={[7]=obj[7]};
  int code=check_gesummv_T_y(dim,scalar,inputs,outputs,tol);
  if(code!=PASS) {
    replay_bench_pb_gesummv(p0, scalar[1], scalar[2], obj[3], obj[4], obj[5], obj[6], obj[7]);
  }
  return code;
}

int check_gesummv_x_y(const int *dim, const double *scalar, const double *const *a, const double *const *y, double tol) {
  (void)scalar; if (!(tol > 0 && tol <= 1)) return REVIEW;
  double span=2;
  int p0=dim[0]; if(p0<1 || p0>CAPACITY) return REVIEW;
  span=fmax(span,p0);
  double s1=scalar[1]; if(!valid_input(fabs(s1))) return REVIEW;
  double s2=scalar[2]; if(!valid_input(fabs(s2))) return REVIEW;
  double h3=upper(a[3],p0*p0); if(!isfinite(h3)) return REVIEW;
  double h4=upper(a[4],p0*p0); if(!isfinite(h4)) return REVIEW;
  double h6=upper(a[6],p0); if(!isfinite(h6)) return REVIEW;
  double buf[2][CAPACITY], ref[CAPACITY], obs[CAPACITY];
  double ynorm2=0;
  double max_risk=0, max_error=0;
  double l7=energy(y[7],p0,&ynorm2);
  if(!isfinite(l7)) return ALARM;
  { double r2=0, e2=0;
    project(obs,y[7],p0,1,1,NULL);
    {
    memset(ref,0,sizeof(double)*p0);
    project(buf[0],a[6],p0,1,1,NULL);
    project(buf[1],a[3],p0,p0,1,buf[0]);
    for(int j=0;j<p0;++j) ref[j]+=(s1)*buf[1][j];
    project(buf[0],a[6],p0,1,1,NULL);
    project(buf[1],a[4],p0,p0,1,buf[0]);
    for(int j=0;j<p0;++j) ref[j]+=(s2)*buf[1][j];
    }
    accumulate(obs,ref,p0,1,l7,fabs(s1)*h6*1*h3*p0+fabs(s2)*h6*1*h4*p0,span,7,&r2,&e2,NULL);
    max_risk=fmax(max_risk,sqrt(r2)); max_error=fmax(max_error,sqrt(e2));
  }
  return classify(max_risk,max_error,ynorm2,tol);
}

extern void bench_pb_gesummv(int, double, double, double *, double *, double *, double *, double *);
extern void replay_bench_pb_gesummv(int, double, double, double *, double *, double *, double *, double *);
int guard_check_gesummv_x_y(const int *dim, const double *scalar, double **obj, double tol) {
  if (!(tol > 0 && tol <= 1)) return -1;
  int p0=dim[0]; if(p0<1 || p0>CAPACITY) return -1;
  if(!obj[3]) return -1;
  if(!obj[4]) return -1;
  if(!obj[5]) return -1;
  if(!obj[6]) return -1;
  if(!obj[7]) return -1;
  double *copy=malloc(((size_t)p0)*sizeof(double));
  if(!copy) return -1;
  double *saved6=copy;
  memcpy(saved6,obj[6],sizeof(double)*p0);
#ifdef GEN_FAULT
  inject_entry();
#endif
  bench_pb_gesummv(p0, scalar[1], scalar[2], obj[3], obj[4], obj[5], obj[6], obj[7]);
  const double *inputs[]={[3]=obj[3], [4]=obj[4], [6]=saved6};
  const double *outputs[]={[7]=obj[7]};
  int code=check_gesummv_x_y(dim,scalar,inputs,outputs,tol);
  if(code!=PASS) {
    replay_bench_pb_gesummv(p0, scalar[1], scalar[2], obj[3], obj[4], obj[5], saved6, obj[7]);
  }
  free(copy);
  return code;
}
