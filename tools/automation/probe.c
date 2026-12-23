// Test build only. A separate copy is linked into each compared module.
#include <stdint.h>
#include <string.h>

static unsigned counts[NUM_SITES + 1];
static int target = -1, matrix = -1, chosen_bit, hits;
static unsigned occurrence, offset, second;

void arm(int site, unsigned index, int bit) {
    memset(counts,0,sizeof counts);
    target=site;
    occurrence=index;
    chosen_bit=bit;
    matrix=-1;
    hits=0;
}
unsigned reached(unsigned site) { return counts[site]; }
int hit_count(void) { return hits; }

double probe_result(double value, unsigned site) {
    unsigned at=counts[site]++;
    if (target==(int)site && at==occurrence) {
        uint64_t bits;
        memcpy(&bits,&value,sizeof bits);
        bits ^= UINT64_C(1) << chosen_bit;
        memcpy(&value,&bits,sizeof bits);
        ++hits;
    }
    return value;
}

// One event may change two entries of the same column before its local check.
void arm_column(int slot, unsigned first, unsigned next) {
    arm(-1,0,0);
    matrix=slot;
    offset=first;
    second=next;
}
void probe_matrix(double *a, int slot) {
    if (matrix==slot) {
        a[offset] += 1;
        a[second] -= 1;
        ++hits;
    }
}
