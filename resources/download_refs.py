#!/usr/bin/env python3
"""下载 RELATED_WORK 参考文献 PDF（重制版）。

阶段 A（并行 8 线程）：可靠直连 URL + arXiv API 按标题检索（arXiv API 不限流）。
阶段 B：剩下没拿到的，记录 DOI/检索页，列"需机构访问"清单。
产物：resources/papers/*.pdf + download_report.csv
"""
import csv
import os
import re
import subprocess
import urllib.parse
from concurrent.futures import ThreadPoolExecutor

PROXY = "http://agent.baidu.com:8891"
OUT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "papers")
os.makedirs(OUT, exist_ok=True)

# (id, name, [直连候选], arXiv 检索标题 或 None)
REFS = [
    ("01", "Oh_EDDI_2002", [], None),
    ("02", "Reis_SWIFT_CGO2005", ["https://liberty.princeton.edu/Publications/cgo05_swift.pdf"], "SWIFT software implemented fault tolerance Reis"),
    ("03", "Chang_SWIFT-R_DSN2006", ["https://liberty.princeton.edu/Publications/dsn06_swiftR.pdf"], None),
    ("04", "Reis_PROFiT_TACO2005", ["https://liberty.princeton.edu/Publications/taco05_ft.pdf"], None),
    ("05", "Didehban_nZDC_TACO2016", [], None),
    ("06", "Bohman_COAST_TNS2019", ["https://space.pitt.edu/sites/default/files/2024-10/Microcontroller-Compiler-Assisted-Software-Fault-Tolerance.pdf"], "Microcontroller compiler-assisted software fault tolerance"),
    ("07", "Elzar_DSN2016", [], "Elzar triple modular redundancy"),
    ("08", "CONDA_SC2024", [], "CONDA instruction duplication fault tolerance compiler"),
    ("09", "Baroffio_ASPIS_TACO2024", [], "Enhanced compiler technology software-based hardware fault tolerance Baroffio"),
    ("10", "Corigliano_REDDI_EDHPC2025", ["https://re.public.polimi.it/bitstream/11311/1298225/1/2025_EDHPC_REDDI.pdf"], None),
    ("10a", "Rahman_PROTEGO_SC2025", [], "Deploying lightweight input-aware selective instruction duplication HPC"),
    ("11", "Huang_Abraham_ABFT_1984", [], None),
    ("12", "Freivalds_1977", [], None),
    ("13", "Blum_Kannan_JACM1995", [], "Designing programs that check their work Blum Kannan"),
    ("14", "McConnell_CertifyingAlgorithms_2011", [], "Certifying algorithms McConnell Mehlhorn Näher Schweitzer"),
    ("15", "Chen_OnlineABFT_PPoPP2013", [], "Online-ABFT online algorithm based fault tolerance iterative methods Chen"),
    ("16", "Wu_FT_DLA_HPDC2016", [], "Towards practical algorithm based fault tolerance dense linear algebra"),
    ("17", "Xue_ApproxABFT_2025", ["https://arxiv.org/pdf/2302.10469"], None),
    ("18", "Young_checkpoint_1974", [], None),
    ("19", "Daly_checkpoint_2006", [], "higher order estimate optimum checkpoint interval restart dumps Daly"),
    ("20", "Jacobs_RFT_FPL2009", ["https://www.nsf-shrec.org/sites/default/files/2024-03/FPL09_F6.pdf"], None),
    ("21", "Reghenzani_CSUR2023", [], "Software fault tolerance real-time systems future research questions Reghenzani"),
    ("22", "Barth_radiation_env_TNS2003", [], None),
    ("23", "Bentoutou_Alsat1_TNS", [], "real time EDAC system applications onboard earth observation small satellites"),
    ("24", "Reinhardt_SoR_ISCA2000", [], None),
    ("25", "Hoffmann_CoRed", [], "CoRed reliable computing base"),
    ("26", "Mukherjee_AVF_MICRO2003", [], "systematic methodology compute architectural vulnerability factors"),
    ("27", "RADECS2022_O3_MEBF", [], "compiler optimization level reliability soft error GPU MEBF"),
    ("28", "Baroffio_ASPDAC2026", [], "Quantifying compiler-induced reliability loss software-implemented hardware fault tolerance"),
    ("29", "Wang_CompilerStoleFT_EDCC2026", [], "The compiler stole my fault tolerance"),
    ("29a", "Baroffio_ICCD2025_laser", [], "Laser radiation testing compiler-based protection multi-bit upsets"),
    ("30", "Leveugle_SFI_DATE2009", [], "Statistical fault injection quantified error and confidence"),
    ("31", "Sangchoolie_OneBit_DSN2017", [], "One bit is not enough empirical study impact single multiple bit-flip errors"),
    ("32", "Hari_SASSIFI_ISPASS2017", [], "SASSIFI architecture-level fault injection GPU resilience"),
    ("33", "Palazzi_IRFI_TDSC", [], "Improving the accuracy of IR-level fault injection"),
    ("34", "OBPMark", [], None),   # 基准集仓库，不是 PDF
    ("35", "RERI_2024", [], None),       # 规范仓库，不是 PDF
    ("36", "Sun_LLM_resilience_SC2025", [], "Demystifying resilience large language model inference end-to-end"),
]


def curl(args, timeout=60):
    return subprocess.run(["curl", "-sL", "-x", PROXY, "--max-time", str(timeout)] + args,
                          capture_output=True)


def download(url, path):
    r = curl(["-o", path, "-w", "%{http_code}", url], timeout=90)
    code = r.stdout.decode().strip()[-3:]
    if code.startswith("2") and os.path.exists(path) and os.path.getsize(path) > 20000:
        with open(path, "rb") as f:
            if f.read(4) == b"%PDF":
                return True
    return False


def arxiv_pdf_url(title):
    q = urllib.parse.quote(f'ti:"{title}"')
    r = curl([f"http://export.arxiv.org/api/query?search_query={q}&max_results=3"], timeout=40)
    text = r.stdout.decode("utf-8", "ignore")
    ids = re.findall(r"http://arxiv\.org/abs/([\d.]+)", text)
    if ids:
        return f"https://arxiv.org/pdf/{ids[0]}"
    # 全文检索兜底
    q2 = urllib.parse.quote(f'all:"{title}"')
    r2 = curl([f"http://export.arxiv.org/api/query?search_query={q2}&max_results=3"], timeout=40)
    ids2 = re.findall(r"http://arxiv\.org/abs/([\d.]+)", r2.stdout.decode("utf-8", "ignore"))
    return f"https://arxiv.org/pdf/{ids2[0]}" if ids2 else None


def do_one(item):
    rid, name, directs, query = item
    path = os.path.join(OUT, f"{rid}_{name}.pdf")
    if os.path.exists(path) and os.path.getsize(path) > 20000:
        return (rid, name, "已存在", "")
    for u in directs:
        if download(u, path):
            return (rid, name, "OK", u)
    if query:
        u = arxiv_pdf_url(query)
        if u and download(u, path):
            return (rid, name, "OK", u)
    if os.path.exists(path) and not open(path, "rb").read(4) == b"%PDF":
        os.remove(path)
    return (rid, name, "FAIL", "")


def main():
    with ThreadPoolExecutor(max_workers=8) as ex:
        rows = list(ex.map(do_one, REFS))
    rows.sort(key=lambda r: r[0])
    with open(os.path.join(OUT, "download_report.csv"), "w", newline="") as f:
        w = csv.writer(f)
        w.writerow(["id", "ref", "status", "url"])
        w.writerows(rows)
    ok = [r for r in rows if r[2] in ("OK", "已存在")]
    print(f"拿到 {len(ok)}/{len(rows)}")
    for r in rows:
        print(("✓" if r[2] in ("OK", "已存在") else "✗"), r[0], r[1])


if __name__ == "__main__":
    main()
