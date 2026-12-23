#include "project.h"
int score2(const int *dim, const double *scalar, const double *const *a, const double *const *y, double tol) {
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
int score3(const int *dim, const double *scalar, const double *const *a, const double *const *y, double tol) {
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
int score_c(const int *dim, const double *scalar, const double *const *a, const double *const *y, double tol, double *radius) {
  *radius=INFINITY;
  (void)scalar; if (!(tol > 0 && tol <= 1)) return REVIEW;
  double span=2;
  int p0=dim[0]; if(p0<1 || p0>CAPACITY) return REVIEW;
  span=fmax(span,p0);
  int p1=dim[1]; if(p1<1 || p1>CAPACITY) return REVIEW;
  span=fmax(span,p1);
  int p2=dim[2]; if(p2<1 || p2>CAPACITY) return REVIEW;
  span=fmax(span,p2);
  double h3=upper(a[3],p0*p2); if(!isfinite(h3)) return REVIEW;
  double h4=upper(a[4],p2*p1); if(!isfinite(h4)) return REVIEW;
  double buf[2][CAPACITY], ref[CAPACITY], obs[CAPACITY];
  double ynorm2=0;
  double max_risk=0, max_error=0;
  double l5=energy(y[5],p0*p1,&ynorm2);
  if(!isfinite(l5)) return ALARM;
  { double r2=0, e2=0;
    project(obs,y[5],p0,p1,1,NULL);
    {
    memset(ref,0,sizeof(double)*p0);
    project(buf[0],a[4],p2,p1,1,NULL);
    project(buf[1],a[3],p0,p2,1,buf[0]);
    for(int j=0;j<p0;++j) ref[j]+=(1.0)*buf[1][j];
    }
    accumulate(obs,ref,p0,p1,l5,h4*p1*h3*p2,span,2,&r2,&e2,NULL);
    max_risk=fmax(max_risk,sqrt(r2)); max_error=fmax(max_error,sqrt(e2));
  }
  if(isfinite(ynorm2)) *radius=(max_risk+max_error)*(1+0x1p-29)+0x1p-350;
  return classify(max_risk,max_error,ynorm2,tol);
}
typedef struct {
    double peak, columns[CLS_FLAT];
    int projected;
} class_bound_t;

static void prepare_class_bound(class_bound_t *bound, const double *fw, int project) {
    bound->projected = project;
    bound->peak = INFINITY;  // Failed preparation must force a recheck.
    if (!g_atft_abft_enabled) return;
    double peak = 0;
    for (int i = 0; i < CLS_FLAT * CLS_NCLS; ++i) {
        double w = fabs(fw[i]);
        if (!isfinite(w)) return;
        if (w > peak) peak = w;
    }
    if (project) {
        atft_abft_pre_colsum(fw, CLS_NCLS, CLS_FLAT, CLS_FLAT, bound->columns);
        for (int i = 0; i < CLS_FLAT; ++i)
            if (!isfinite(bound->columns[i])) return;
    }
    bound->peak = peak;
}
typedef struct {
        const double *cls_fw, *cls_pool, *cls_logits;
        const class_bound_t *cls_bound;
    } suite_workspace_t;
static int class_stable(const suite_workspace_t *ws, double radius) {
    if (!isfinite(radius) || radius < 0) return 0;
    const class_bound_t *bound = ws->cls_bound;
    double peak = 0, mass = 0, ref = 0;
    if (bound) {
        peak = bound->peak;
        if (!isfinite(peak)) return 0;
    } else {
        for (int i = 0; i < CLS_FLAT * CLS_NCLS; ++i) {
            double w = fabs(ws->cls_fw[i]);
            if (!isfinite(w)) return 0;
            if (w > peak) peak = w;
        }
    }
    int project = bound && bound->projected;
    for (int i = 0; i < CLS_FLAT; ++i) {
        mass += fabs(ws->cls_pool[i]);
        if (project) ref += bound->columns[i] * ws->cls_pool[i];
    }
    double first = -INFINITY, second = -INFINITY;
    double sum = 0, absolute = 0;
    for (int i = 0; i < CLS_NCLS; ++i) {
        double y = ws->cls_logits[i];
        if (!isfinite(y)) return 0;
        if (project) { sum += y; absolute += fabs(y); }
        if (y > first) { second = first; first = y; }
        else if (y > second) second = y;
    }
    // 2*FLAT*epsilon exceeds gamma_(2*FLAT) with u=epsilon/2.
    // Additional slack for the computed mass, gap and bound. Reject
    // possible overflow even on the unobserved, fault-free path.
    double gamma = (2 * CLS_FLAT + 8) * DBL_EPSILON;
    if (!(peak * (mass + radius) < DBL_MAX / 2)) return 0;
    double err = peak * (radius + gamma * (2 * mass + radius)) + 8 * CLS_FLAT * DBL_MIN;
    double gap = first - second;
    if (!(gap > 2 * err * (1 + gamma))) return 0;
    if (!project) return 1;
    // A single stored score change moves any gap by at most |delta|.
    // Overbound roundoff in sum(y), column sums, FC dots, projected dot
    // and subtraction. Non-finite evidence always takes the old retry path.
    double scale = CLS_NCLS * peak * mass + absolute;
    double slack = 8 * gamma * scale + 8.0 * CLS_FLAT * CLS_NCLS * DBL_MIN * (1 + mass);
    double limit = (fabs(sum - ref) + slack) * (1 + gamma);
    return isfinite(gap) && isfinite(limit) && gap > limit;
}
