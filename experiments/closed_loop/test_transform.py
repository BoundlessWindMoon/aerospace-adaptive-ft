"""Check applicability and safe rejection of the opt-in store transformation."""

from build import BUILD, run

DIAMOND = """
define void @f(ptr %dst, ptr %other) {
entry:
  %x = load double, ptr %dst, align 8
  %cmp = fcmp olt double %x, 0.0
  br i1 %cmp, label %write, label %exit
write:
  store double 0.0, ptr %dst, align 8
  br label %exit
exit:
  ret void
}
"""


def check(ir, expected, index="0"):
    (BUILD / "test.ll").write_text(ir)
    assert int(run("./predicate", "test.ll", "f", index, "test.out.ll")) == expected
    result = (BUILD / "test.out.ll").read_text()
    assert ("select i1" in result) == bool(expected)
    run("opt-15", "-passes=verify", "test.out.ll", "-disable-output")


if __name__ == "__main__":
    check(DIAMOND, 1)
    check(DIAMOND, 0, "1")
    check(DIAMOND.replace("store double", "store volatile double"), 0)
    check(DIAMOND.replace("load double", "load volatile double"), 0)
    check(DIAMOND.replace("0.0, ptr %dst", "0.0, ptr %other"), 0)
    check(DIAMOND.replace("  %cmp =", "  store double 1.0, ptr %dst\n  %cmp ="), 0)
    check(DIAMOND.replace("write:\n", "write:\n  store double 1.0, ptr %other\n"), 0)
    check(DIAMOND.replace(", align 8", ", align 4", 1), 0)
    print("conditional store: one eligible case and seven rejection cases passed")
