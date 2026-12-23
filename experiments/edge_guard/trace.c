#include <stdint.h>
#include <string.h>

typedef void (*capture)(int, double *, double);
static capture cb;
static int selected,current;
static uint64_t mask;
static const int *labels;
static int seal;

// Index zero holds the contribution of words live at entry. The rest of
// the signature is acquired on this invocation at selected store events,
// before the optional post-store fault. No golden word is used.
void start_trace(capture handler, int index, int bit, const int *codes) {
    cb=handler;
    selected=index;
    mask=UINT64_C(1)<<bit;
    current=0;
    labels=codes;
    seal=codes?codes[0]:0;
}
int read_seal(void) { return seal; }
void memory_event(int code,double *p,double v) {
    if (cb) cb(code,p,v);
    if (code!=4) return;
    ++current;
    if (labels && labels[current]) {
        uint64_t word;
        memcpy(&word,p,8);
        if (__builtin_parityll(word)) seal^=labels[current];
    }
    if (current==selected) {
        uint64_t word;
        memcpy(&word,p,8);
        word^=mask;
        memcpy(p,&word,8);
    }
}
