"""Exhaustive structural union check and a non-monotone-taint counterexample."""

from study import write


def recover(parents, affected, live, outputs):
    todo = affected & outputs
    visited = 0
    while todo:
        node = todo & -todo
        todo ^= node
        if visited & node or (live & node and not affected & node):
            continue
        visited |= node
        todo |= parents[node.bit_length() - 1]
    return visited


def main():
    # Six ordered nodes, the first two are roots. All possible edges to
    # nodes 2..5, statuses of intermediate nodes 2,3 and output subsets.
    count = extra = 0
    for dag in range(1 << 14):
        parents = [0, 0]
        for i in range(2, 6):
            parents.append(dag & ((1 << i) - 1))
            dag >>= i
        taint = [1, 2]
        for i in range(2, 6):
            for j in (0, 1):
                if parents[i] & taint[j]:
                    taint[j] |= 1 << i
        for intermediates in range(4):
            live = 0b110011 | (intermediates << 2)
            for outputs in (16, 32, 48):
                a, b = taint
                x = recover(parents, a, live, outputs)
                y = recover(parents, b, live, outputs)
                both = recover(parents, a | b, live, outputs)
                count += 1
                extra += both != (x | y)
    assert extra == 0 and count == 196608

    # The sign of x cancels out of O=(Y+P)-X, P=X, when both copies of
    # the damaged x are used. Replaying O with clean X and stale P breaks
    # that correlation. Keep the exact evaluation order and values.
    x, y = 1.0, 4.0
    p = -x
    true_o = (y + x) - x
    raw_o = (y + p) - (-x)
    mixed = (y + p) - x
    assert raw_o == true_o and mixed != true_o
    # Nodes 0=X, 1=Y, 2=P, 3=Z=2*X, 4=O=Y+P-X.
    parents = [0, 0, 1, 1, 7]
    live = 31
    out = 24
    # Observed propagation excludes O for a sign flip of X.
    x_taint = 1 | 4 | 8
    y_taint = 2 | 16
    separate = recover(parents, x_taint, live, out) | recover(parents, y_taint, live, out)
    together = recover(parents, x_taint | y_taint, live, out)
    assert separate == 27 and together == 31
    write(
        "union_checks",
        [
            dict(
                ordered_nodes=6,
                dag_count=1 << 14,
                configurations=count,
                structural_failures=extra,
                masked_example_required_extra=(together ^ separate).bit_count(),
                clean_o=true_o,
                observed_o=raw_o,
                hybrid_o=mixed,
            )
        ],
    )
    print("Structural checks", count, "failures", extra, "masked extra state", together ^ separate)


if __name__ == "__main__":
    main()
