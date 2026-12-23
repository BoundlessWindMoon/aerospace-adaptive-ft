// One identity per physical data bit. High fields label a logical cell.
// Low fields identify the bit in the cell and flag odd weight. The seal is
// assumed reliable. No other code here assumes the data is finite.
static inline uint64_t bit_number(uint64_t w) {
    uint64_t idx=0;
    idx |= (uint64_t)__builtin_parityll(w & UINT64_C(0xaaaaaaaaaaaaaaaa));
    idx |= (uint64_t)__builtin_parityll(w & UINT64_C(0xcccccccccccccccc))<<1;
    idx |= (uint64_t)__builtin_parityll(w & UINT64_C(0xf0f0f0f0f0f0f0f0))<<2;
    idx |= (uint64_t)__builtin_parityll(w & UINT64_C(0xff00ff00ff00ff00))<<3;
    idx |= (uint64_t)__builtin_parityll(w & UINT64_C(0xffff0000ffff0000))<<4;
    idx |= (uint64_t)__builtin_parityll(w & UINT64_C(0xffffffff00000000))<<5;
    return idx | ((uint64_t)__builtin_parityll(w)<<6);
}

static uint64_t flat_location(const saved_t *s) {
    uint64_t words=0,index=0;
    for (int i=0;i<s->rows;i++) {
        const double *p=s->t+i*s->ld;
        uint64_t start=(uint64_t)i*s->cols;
        for (int j=0;j<s->cols;j++) {
            uint64_t w=bits(p[j]);
            words^=w;
            index^=__builtin_parityll(w)?start+j:0;
        }
    }
    return (index<<7) | bit_number(words);
}

static int decode_location(const saved_t *s, uint64_t d, hit_t *h) {
    if (d==0) return 0;
    if (!(d&64) || (d>>7)>=(uint64_t)s->rows*s->cols) return -1;
    h->i=(d>>7)/s->cols;
    h->j=(d>>7)%s->cols;
    h->mask=UINT64_C(1)<<(d&63);
    return 1;
}
