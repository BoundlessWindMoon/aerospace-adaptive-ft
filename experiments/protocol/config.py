"""A strict, data-only experiment specification. Compiler decisions are never YAML inputs."""

import copy
import hashlib
import json
import math
import os
import re
from pathlib import Path

import jsonschema
import yaml

ROOT = Path(__file__).resolve().parents[2]
DEFAULT = ROOT / "experiments/configs/thesis.yaml"
STAGES = ["structure", "numeric", "instruction", "matrix", "cnn", "spectral", "orbit"]
SITES = {"2mm": ["T", "Y"], "3mm": ["E", "F", "Y"], "cnn": ["patch", "conv", "logit", "relu"]}
COMMON = ["native", "repeat", "dmr", "abft", "local", "gen", "hybrid"]
DIST = ["uniform", "positive", "alternating"]


class Loader(yaml.SafeLoader):
    def construct_mapping(self, node, deep=False):
        keys = set()
        for item, _ in node.value:
            key = self.construct_object(item, deep=deep)
            if not isinstance(key, str) or key in keys:
                raise ValueError(
                    f"Invalid or duplicate key {key!r} on line {item.start_mark.line+1}"
                )
            keys.add(key)
        return super().construct_mapping(node, deep=deep)


def obj(**fields):
    return dict(type="object", properties=fields, required=list(fields), additionalProperties=False)


def seq(items, n=1, maximum=None):
    spec = dict(type="array", items=items, minItems=n, uniqueItems=True)
    if maximum:
        spec["maxItems"] = maximum
    return spec


def vector(items, n):
    return dict(type="array", items=items, minItems=n, maxItems=n)


def integer(lo=1, hi=2**31 - 1):
    return dict(type="integer", minimum=lo, maximum=hi)


def choose(*args):
    return dict(enum=list(args))


def either(a, b):
    return dict(oneOf=[a, b])


def mapping(value):
    return dict(type="object", minProperties=1, propertyNames=ident, additionalProperties=value)


ident = dict(type="string", pattern="^[a-zA-Z0-9_]+$")
pos = dict(type="number", exclusiveMinimum=0)
tol = dict(**pos, maximum=1)
boolean = dict(type="boolean")
case = obj(
    name=ident,
    tasks=seq(choose(*SITES)),
    width=integer(1, 64),
    distribution=choose(*DIST, "scene"),
    tolerance=tol,
    predicated=boolean,
)
sections = dict(
    runtime=obj(
        cpu=either(choose("auto"), integer(0)),
        workers=integer(1, 64),
        timeout_s=integer(),
        warmup=integer(1, 100),
        rounds=integer(2, 1000),
        batch=integer(),
    ),
    statistics=obj(
        confidence=dict(**pos, exclusiveMaximum=1), sample_target=dict(**pos, exclusiveMaximum=1)
    ),
    workloads=obj(
        contracts=mapping(seq(vector(ident, 2))),
        shapes=seq(vector(integer(1, 64), 3)),
        distributions=seq(choose(*DIST)),
        tolerances=seq(tol),
        cost_sizes=seq(integer(1, 512)),
        bit_positions=either(choose("all"), seq(integer(0, 63))),
    ),
    instruction=obj(
        programs=seq(ident),
        categories=seq(choose("fp64", "fp32", "int_arith", "cast", "load", "addr", "cmp_branch")),
        policies=seq(choose("native", "dmr", "abft", "local", "exact_tmr")),
        trials=integer(),
        thresholds=obj(
            sdc_rel_err=tol,
            masked_rel_err=tol,
            trial_watchdog_ms=integer(1, 999),
            step_budget_factor=integer(),
        ),
    ),
    region=obj(
        events_per_split=integer(10),
        cal=vector(integer(0, 81), 2),
        held=vector(integer(0, 81), 2),
        alpha=dict(type="number"),
        beta=dict(type="number"),
        cases=seq(case),
        workloads=obj(
            **{
                k: obj(
                    sites=seq(choose(*v)),
                    policies=seq(
                        choose(*(COMMON + (["legacy", "projected", "task"] if k == "cnn" else [])))
                    ),
                )
                for k, v in SITES.items()
            }
        ),
    ),
    orbit=obj(
        traces=seq(choose("sampex", "alsat1")),
        caps=seq(pos),
        measured_cap=pos,
        scales=seq(pos),
        calibration=seq(choose("pooled", "worst_site")),
        reserve=boolean,
        menus=seq(choose("fixed", "binary", "original", "numeric", "projection", "joint")),
        quiet_rate=pos,
        peak_rate=pos,
        field_threshold=pos,
        shell_max=pos,
    ),
    spectral=obj(
        weights=dict(type="string", minLength=1),
        samples_per_split=either(choose("all"), integer()),
        sites=seq(choose("pre", "hidden", "score")),
    ),
)
quick = copy.deepcopy(obj(**sections))
quick.pop("required")
for part in quick["properties"].values():
    part.pop("required")
SCHEMA = obj(
    version=choose(1),
    seed=integer(1, 2**30),
    suites=mapping(seq(choose(*STAGES))),
    quick=quick,
    **sections,
)


def require(ok, message):
    if not ok:
        raise ValueError(message)


def digest(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def key(obj):
    return hashlib.sha256(json.dumps(obj, sort_keys=True, allow_nan=False).encode()).hexdigest()


def resolve(path, suite):
    doc = yaml.load(Path(path).read_text(), Loader=Loader)
    json.dumps(doc, allow_nan=False)
    jsonschema.validate(doc, SCHEMA)
    suites = doc.pop("suites")
    require(suite in suites, f"Unknown suite {suite}. Choose from {list(suites)}")
    overrides = doc.pop("quick")
    if suite in ("smoke", "integration"):
        for group, params in overrides.items():
            doc[group].update(params)
    # ABI roles only. The source-to-output relation is inferred from the IR.
    roles = dict(
        gemm="ABC",
        bicg="Asqpr",
        atax="AxyT",
        gemver="Auvprwxyz",
        mvt="xyuvA",
        gesummv="ABTxy",
        jacobi2d="AB",
        trmm="AB",
        syrk="AC",
        syr2k="ABC",
    )
    roles.update({"2mm": "TABCY", "3mm": "EABFCDY"})
    for kernel, contracts in doc["workloads"]["contracts"].items():
        for source, output in contracts:
            require(
                kernel in roles
                and set(source + output) <= set(roles[kernel])
                and len(set(source + output)) == len(source + output),
                f"bad buffer roles for {kernel}",
            )
    stages = [s for s in STAGES if s in suites[suite]]
    require(
        "orbit" not in stages or {"matrix", "cnn"}.intersection(stages),
        "orbit requires a region workload",
    )
    doc.update(suite=suite, stages=stages)
    r = doc["region"]
    require(
        0 <= r["cal"][0] < r["cal"][1] <= r["held"][0] < r["held"][1] <= 81,
        "cal and held must be ordered, nonempty, disjoint half-open intervals",
    )
    require(len({c["name"] for c in r["cases"]}) == len(r["cases"]), "duplicate case name")
    doc["jobs"] = []
    for c in r["cases"]:
        for t in c["tasks"]:
            cnn = t == "cnn"
            require(
                cnn == (c["distribution"] == "scene")
                and (not cnn or c["width"] == 16)
                and (cnn or not c["predicated"]),
                f"Invalid shape or lowering for {c['name']}",
            )
            if ("cnn" if cnn else "matrix") not in stages:
                continue
            w = r["workloads"][t]
            require(set(w["policies"]) >= {"native", "repeat"}, f"{t} needs both controls")
            doc["jobs"].append(
                dict(
                    task=t,
                    id=c["name"] + "_" + t,
                    **w,
                    **{a: b for a, b in c.items() if a != "tasks"},
                )
            )
    for stage in ("cnn", "matrix"):
        if stage in stages:
            require(
                any((job["task"] == "cnn") == (stage == "cnn") for job in doc["jobs"]),
                f"Missing cases for {stage}",
            )
    o = doc["orbit"]
    require(
        o["measured_cap"] in o["caps"] and 1 in o["scales"] and o["quiet_rate"] <= o["peak_rate"],
        "invalid trace rates or measured_cap/scale=1 missing",
    )
    s = doc["instruction"]
    require(
        s["policies"][0] == "native",
        "native must generate the instruction campaign reference first",
    )
    require(
        s["thresholds"]["masked_rel_err"] <= s["thresholds"]["sdc_rel_err"],
        "invalid masking threshold",
    )
    known = set(
        re.findall(
            r'\{\s*"(\w+)",\s*"[^"]+",\s*BK_', (ROOT / "experiments/eval_suite.c").read_text()
        )
    )
    require(not set(s["programs"]) - known, f"unknown benchmark {set(s['programs'])-known}")
    weights = Path(doc["spectral"]["weights"])
    require(
        not weights.is_absolute() and ".." not in weights.parts and weights.suffix == ".npz",
        "weights must be a project-relative npz",
    )
    allowed = sorted(os.sched_getaffinity(0))
    cpu = doc["runtime"]["cpu"]
    if cpu == "auto":
        cpu = allowed[0]
    require(cpu in allowed, f"CPU {cpu} unavailable")
    doc["runtime"]["cpu"] = cpu
    ntests = 2 * sum(len(j["policies"]) * (1 + len(j["sites"])) for j in doc["jobs"])
    stats = doc["statistics"]
    stats["tests"] = ntests
    if ntests:
        tail = (1 - stats["confidence"]) / ntests
        require(0 < tail < 1 and 1 - tail < 1, "unrepresentable confidence")
        stats["zero_failure_min_samples"] = math.ceil(
            math.log(tail) / math.log1p(-stats["sample_target"])
        )
    return doc
