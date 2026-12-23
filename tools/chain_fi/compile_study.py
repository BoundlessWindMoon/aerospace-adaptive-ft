"""Build clean and injected executables from one optimized module per case/action."""
from pathlib import Path
import csv
import shlex
import subprocess
from concurrent.futures import ThreadPoolExecutor

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
EXP = ROOT / "experiments"
CL = EXP / "closed_loop"
TASKS = ["2mm", "3mm", "cnn"]
ACTIONS = ["native", "repeat", "dmr", "local", "gen", "hybrid", "legacy", "projected", "task", "abft"]
FLAGS = ["-O3", "-fPIC", "-march=native", "-ffp-contract=off", "-DFI=0", "-DPROTOCOL=1",
         "-DPILOT=0", *("-I"+str(d) for d in [ROOT/"benchmarks", ROOT/"include", EXP/"coimpact"])]


def call(cwd, *args, output=None):
    p = subprocess.run(args, cwd=cwd, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
    if p.returncode:
        raise RuntimeError(f"{cwd} {args} exit {p.returncode}\n{p.stderr[-1800:]}")
    if output:
        (cwd/output).write_text(p.stdout)
    return p.stdout


def jobs(dest, cfg, proto):
    for c in cfg["cases"]:
        name, task = c.rsplit("_", 1)
        spec, = [s for s in proto["region"]["cases"] if s["name"]==name and task in s["tasks"]]
        src = dest / ("select" if spec["predicated"] else "standard")
        for action in proto["region"]["workloads"][task]["policies"]:
            yield dest/c/action, src, TASKS.index(task), ACTIONS.index(action)


def common(dest, cfg, proto):
    flags = lambda *args: shlex.split(call(dest, "llvm-config-15", *args))
    call(dest, "clang++-15", *flags("--cxxflags"), "-std=c++17", "-O1", HERE/"inject.cpp",
         *flags("--ldflags", "--libs", "core", "irreader", "bitwriter", "--system-libs"), "-o", "inject")
    prefix = (CL/"driver.c").read_text().split("// data, weights and gold")[0]
    for old, new in [("static int task,", "static int task=KIND,"),
                     ("static int execute(", "static inline __attribute__((always_inline)) int execute(")]:
        if prefix.count(old) != 1:
            raise ValueError("Recheck driver ABI")
        prefix = prefix.replace(old, new)
    (dest/"driver.h").write_text(prefix)
    call(dest, "clang-15", "-O3", "-fPIC", "-march=native", "-I"+str(ROOT/"include"),
         "-emit-llvm", "-c", ROOT/"runtime/atft_runtime.c", "-o", "rt.bc")
    for d in sorted({j[1] for j in jobs(dest, cfg, proto)}):
        for path in sorted(d.glob("*_clean.ll")):
            call(d, "clang-15", *FLAGS, "-emit-llvm", "-c", path, "-o", path.with_suffix(".bc"))


def module(job):
    p, src, task, action = job
    dest = p.parents[1]
    p.mkdir(exist_ok=True)
    call(p, "clang-15", *FLAGS, "-I"+str(dest), "-I"+str(src), f"-DKIND={task}", f"-DACTION={action}",
         "-emit-llvm", "-c", HERE/"chain.c", "-o", "chain.bc")
    call(p, "llvm-link-15", "chain.bc", *sorted(src.glob("*_clean.bc")), dest/"rt.bc", "-o", "all.bc")
    call(p, "opt-15", "-passes=internalize,globaldce,verify",
         "-internalize-public-api-list=work,delivery,initialize", "all.bc", "-o", "clean.bc")
    call(p, dest/"inject", "clean.bc", "fi.bc", output="sites.csv")
    # Codegen only. No IR optimization after instrumentation. The same codegen
    # settings apply to the clean module and the module with value hooks.
    for name in ("clean", "fi"):
        call(p, "llc-15", "-O=3", "-mcpu=native", "-relocation-model=pic", "-filetype=obj",
             name+".bc", "-o", name+".o")
    sections = {}
    for line in call(p,"size","-A","clean.o").splitlines():
        if line.lstrip().startswith("."):
            parts = line.split()
            sections[parts[0]] = int(parts[1])
    (p/"sections.csv").write_text("section,bytes\n"+"".join(f"{k},{v}\n" for k,v in sections.items()))


def link(job):
    p, src, _, _ = job
    dest = p.parents[1]
    for name in ("clean", "fi"):
        call(p, "clang-15", name+".o", dest/(name+"_host.o"), "-lm", "-o", name)
    call(p, "clang-15", "clean.o", dest/"space_host.o",
         "-Wl,--wrap=malloc,--wrap=calloc,--wrap=realloc,--wrap=free", "-lm", "-o", "space")


def compile_all(dest, cfg, proto, work="all"):
    if work in ("all", "modules"):
        common(dest, cfg, proto)
        with ThreadPoolExecutor(cfg["workers"]) as pool:
            list(pool.map(module, jobs(dest, cfg, proto)))
    if work in ("all", "link"):
        for name in ("clean", "fi", "space"):
            call(dest, "clang-15", "-O2", "-ffp-contract=off", "-Wall", "-Werror", "-Wextra",
                 "-DPROBE="+str(int(name=="fi")), "-DSPACE="+str(int(name=="space")),
                 "-c", HERE/"host.c", "-o", name+"_host.o")
        with ThreadPoolExecutor(cfg["workers"]) as pool:
            list(pool.map(link, jobs(dest, cfg, proto)))

