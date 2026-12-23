#!/usr/bin/env python3
"""Assemble a local archive of the frozen inputs, experiment sources and both reports."""
import argparse
from hashlib import sha256
from pathlib import Path
from zipfile import ZipFile, ZipInfo, ZIP_DEFLATED

from thesis_evidence import ROOT, DEFAULT, load, require, cli, digest
from compare_thesis import compare

REPLICA = ROOT / "results/thesis-rq4-replica"
EXTRA = [
    "requirements-review.txt",
    "requirements-thesis.txt",
    "tests/test_protocol.py",
    "experiments/protocol/README.md",
    "experiments/coimpact/README.md",
    "experiments/coimpact/GENERATED.md",
    "experiments/coimpact/STATIC.md",
    "docs/THESIS_EXPERIMENTS.md",
    "docs/thesis_comparison.png",
    "results/thesis_comparison.csv",
    "tools/prepare_thesis.py",
    "tools/thesis_evidence.py",
    "tools/compare_thesis.py",
    "tools/plot_thesis.py",
    "tools/package_thesis.py",
]
INTRO = """# 自适应容错论文实验复现包

[结果和范围](docs/THESIS_EXPERIMENTS.md) · [配置与重建](experiments/protocol/README.md) · [主表](results/thesis/report.md)

在 Linux 上使用 Python 3.10。解压后在本目录运行。仅核验不需要编译器、外部源码或场景文件。

~~~bash
sha256sum -c SHA256SUMS
python3 -m pip install -r requirements-review.txt
python3 -B -m unittest discover -s tests
python3 -B experiments/test_atft_core.py
python3 -B tools/thesis_evidence.py verify --strict-source
python3 -B tools/thesis_evidence.py verify --out results/thesis-rq4-replica --strict-source
python3 -B tools/compare_thesis.py --check results/thesis_comparison.csv
~~~

此包保留原始源码以核对摘要。旧 HTML 报告工具含原机绝对路径，统一实验不调用它。公开分发前还需核对项目许可证与数据授权。历史文档的扩展链接指向原仓库，早期实验的结果目录未打包。
"""


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", type=Path, default=ROOT / "build/thesis-reproduction.zip")
    dst = parser.parse_args().out
    prov = load(DEFAULT, "provenance.json")
    files = {
        **prov["sources"],
        **{k: v for k, v in prov["inputs"].items() if k.startswith("results/")},
    }
    require(cli.sources(ROOT) == prov["sources"], "frozen sources differ")
    require(
        compare(DEFAULT, REPLICA) == (ROOT / "results/thesis_comparison.csv").read_text(),
        "inconsistent cross-run comparison",
    )
    names = set(EXTRA) | set(files)
    for run in (DEFAULT, REPLICA):
        require(prov["sources"] == load(run, "provenance.json")["sources"], "source drift")
        for name, value in cli.collect_files(run).items():
            require(load(run, "manifest.json")["files"][name] == value, f"changed file {name}")
        names.update(str(p.relative_to(ROOT)) for p in run.rglob("*") if p.is_file())
    for name, value in files.items():
        require(digest(ROOT / name) == value, f"changed input {name}")
    dst.parent.mkdir(parents=True, exist_ok=True)
    with ZipFile(dst, "x") as archive:
        sums = []

        def add(name, data):
            info = ZipInfo("thesis/" + name)
            info.external_attr = 0o100644 << 16
            archive.writestr(info, data, compress_type=ZIP_DEFLATED)
            sums.append(f"{sha256(data).hexdigest()}  {name}\n")

        add("README.md", INTRO.encode())
        for name in sorted(names):
            add(name, (ROOT / name).read_bytes())
        add("SHA256SUMS", "".join(sums).encode())
    print(digest(dst), dst)


if __name__ == "__main__":
    main()
