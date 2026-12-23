// Injection hook used by the validation binary only. All captures happen
// before the fault. No backup is passed from Python to the guarded call.
#ifdef GEN_FAULT
static double *entry_address;
static uint64_t entry_mask;
void set_entry(double *p,int bit) {
    entry_address=p;
    entry_mask=UINT64_C(1)<<bit;
}
static void inject_entry(void) {
    if(entry_address) {
        uint64_t x;
        memcpy(&x,entry_address,8);
        x ^= entry_mask;
        memcpy(entry_address,&x,8);
        entry_address=NULL;
    }
}
#endif
