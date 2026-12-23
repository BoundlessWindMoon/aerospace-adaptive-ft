/* The scanners prove that memory extents depend only on integer dimensions.
 * Cache those facts only, per thread and compiled entry. Never cache pointers,
 * overlap decisions, input values, or the result of an allocation. */
enum { SHAPES = 4 };
static _Thread_local struct {
    int valid, dims[NARG];
    struct footprint data;
} shapes[SHAPES];
static _Thread_local unsigned active, next_shape;

static int lookup_shape(const int *dims) {
    for (unsigned i = 0; i < SHAPES; ++i) {
        unsigned k = (active + i) % SHAPES;
        if (shapes[k].valid && !memcmp(shapes[k].dims, dims, sizeof shapes[k].dims)) {
            active = k;
            return 1;
        }
    }
    /* FIFO replacement. A failed scan must never publish a partial extent. */
    active = next_shape;
    next_shape = (next_shape + 1) % SHAPES;
    shapes[active].valid = 0;
    memset(&shapes[active].data, 0, sizeof shapes[active].data);
    memcpy(shapes[active].dims, dims, sizeof shapes[active].dims);
    return 0;
}

