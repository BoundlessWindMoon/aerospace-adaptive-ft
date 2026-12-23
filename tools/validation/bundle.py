"""Export only the inputs needed for independent review of the two new studies."""

import argparse
import json
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
from zipfile import ZipFile, ZipInfo, ZIP_DEFLATED

from design import ROOT, check, locked
from compare import compare


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args()
    csv = "results/validation_comparison.csv"
    check(
        compare(ROOT / "results/validation", ROOT / "results/validation-repeat")
        == (ROOT / csv).read_text(),
        "stale comparison",
    )
    files = set(locked()["files"])
    files.update(
        (
            csv,
            "tools/validation/review.py",
            "tools/validation/compare.py",
            "tools/validation/README.md",
            "tests/test_validation.py",
            "requirements-review.txt",
        )
    )
    for directory in ("results/validation", "results/validation-repeat"):
        path = ROOT / directory / "manifest.json"
        files.add(str(path.relative_to(ROOT)))
        meta = json.loads(path.read_text())
        files.update(meta["sources"])
        files.update(directory + "/" + name for name in meta["results"])
    args.out.parent.mkdir(exist_ok=True, parents=True)
    with TemporaryDirectory() as temp:
        package = Path(temp) / "validation.zip"
        with ZipFile(package, "x") as z:
            for name in sorted(files):
                check(
                    not Path(name).is_absolute() and ".." not in Path(name).parts,
                    "unsafe entry",
                )
                z.writestr(
                    ZipInfo(name),
                    (ROOT / name).read_bytes(),
                    compress_type=ZIP_DEFLATED,
                )
            z.writestr(
                ZipInfo("README.md"),
                """# 交付校验与自动接入实验核验包

解压后在此目录使用 Python 3.10 运行以下命令。脚本只读取保存的记录。
完整重建需要源仓库与外部依赖。参阅[实验说明](tools/validation/README.md)。

~~~bash
python3 -m pip install -r requirements-review.txt
python3 -B tools/validation/run.py verify
python3 -B tools/validation/compare.py --check
python3 -B -m unittest discover -s tests
~~~
""".encode(),
            )
        review = Path(temp) / "review"
        with ZipFile(package) as z:
            z.extractall(review)
        for command in (
            ["tools/validation/compare.py", "--check"],
            ["-m", "unittest", "discover", "-s", "tests"],
        ):
            subprocess.run(
                (
                    [sys.executable, "-IB", *command]
                    if command[0] == "-m"
                    else [sys.executable, "-EB", *command]
                ),
                cwd=review,
                check=True,
            )
        with args.out.open("xb") as f:
            f.write(package.read_bytes())
    print("Verified extracted archive", args.out)


if __name__ == "__main__":
    main()
