// Linked into paired test builds only. The caller checks offsets and sizes.
static int target=-1, first, second, hits;
static double dx, dy;
void arm_column(int slot, int a, int b, double x, double y) {
    target=slot; first=a; second=b; dx=x; dy=y; hits=0;
}
int hit_count(void) { return hits; }
double probe_result(double x, int ignored) { (void)ignored; return x; }
void probe_matrix(double *data, int slot) {
    if (slot==target) {
        data[first]+=dx;
        data[second]+=dy;
        ++hits;
    }
}
