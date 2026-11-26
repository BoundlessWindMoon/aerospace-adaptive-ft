#!/usr/bin/env python3
"""参考文献下载管线 v2：Crossref 查 DOI → Unpaywall 找 OA PDF → 下载。
对未开放获取的，记录 DOI 链接（机构访问用）。产物：papers/*.pdf + download_report.csv（续写）。
"""
import csv
import json
import os
import subprocess
import time
import urllib.parse
from concurrent.futures import ThreadPoolExecutor

PROXY = "http://agent.baidu.com:8891"
UA = "refdown/0.1 (mailto:refs.collector@gmail.com)"
EMAIL = "refs.collector@gmail.com"
OUT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "papers")

# 还在缺的（id, name, crossref 检索串）
TODO = [
    ("01", "Oh_EDDI_2002", "Error detection by duplicated instructions in super-scalar processors"),
    ("02", "Reis_SWIFT_CGO2005", "SWIFT software implemented fault tolerance"),
    ("03", "Chang_SWIFT-R_DSN2006", "Automatic instruction-level software-only recovery"),
    ("05", "Didehban_nZDC_TACO2016", "nZDC duplication with comparison"),
    ("06", "Bohman_COAST_TNS2019", "Microcontroller compiler-assisted software fault tolerance"),
    ("08", "CONDA_SC2024", "CONDA compiler instruction duplication"),
    ("09", "Baroffio_ASPIS_TACO2024", "Enhanced compiler technology for software-based hardware fault tolerance"),
    ("10", "Corigliano_REDDI_EDHPC2025", "Hardening on-board software low-overhead compiler-based approach"),
    ("10a", "Rahman_PROTEGO_SC2025", "Deploying lightweight input-aware selective instruction duplication in HPC applications"),
    ("11", "Huang_Abraham_ABFT_1984", "Algorithm-based fault tolerance for matrix operations"),
    ("12", "Freivalds_1977", "Probabilistic machines can use less running time"),
    ("13", "Blum_Kannan_JACM1995", "Designing programs that check their work"),
    ("14", "McConnell_CertifyingAlgorithms_2011", "Certifying algorithms"),
    ("15", "Chen_OnlineABFT_PPoPP2013", "Online-ABFT an online algorithm based fault tolerance scheme for soft error detection in iterative methods"),
    ("16", "Wu_FT_DLA_HPDC2016", "Towards practical algorithm based fault tolerance in dense linear algebra"),
    ("18", "Young_checkpoint_1974", "A first order approximation to the optimum checkpoint interval"),
    ("19", "Daly_checkpoint_2006", "A higher order estimate of the optimum checkpoint interval for restart dumps"),
    ("21", "Reghenzani_CSUR2023", "Software fault tolerance in real-time systems identifying the future research questions"),
    ("22", "Barth_radiation_env_TNS2003", "Space atmospheric and terrestrial radiation environments"),
    ("23", "Bentoutou_Alsat1_TNS", "A real time EDAC system for applications onboard earth observation small satellites"),
    ("24", "Reinhardt_SoR_ISCA2000", "Transient fault detection via simultaneous multithreading"),
    ("25", "Hoffmann_CoRed", "CoRed reliable computing base"),
    ("26", "Mukherjee_AVF_MICRO2003", "A systematic methodology to compute the architectural vulnerability factors for a high-performance microprocessor"),
    ("27", "RADECS2022_O3_MEBF", "compiler optimization level impact soft error mean errors between failures"),
    ("28", "Baroffio_ASPDAC2026", "Quantifying compiler-induced reliability loss in software-implemented hardware fault tolerance"),
    ("29", "Wang_CompilerStoleFT_EDCC2026", "The compiler stole my fault tolerance"),
    ("29a", "Baroffio_ICCD2025_laser", "Laser and radiation testing of compiler-based protection for multi-bit upsets"),
    ("30", "Leveugle_SFI_DATE2009", "Statistical fault injection quantified error and confidence"),
    ("31", "Sangchoolie_OneBit_DSN2017", "One bit is not enough empirical study of the impact of single and multiple bit-flip errors"),
    ("32", "Hari_SASSIFI_ISPASS2017", "SASSIFI an architecture-level fault injection tool for GPU application resilience evaluation"),
    ("33", "Palazzi_IRFI_TDSC", "Improving the accuracy of IR-level fault injection"),
    ("36", "Sun_LLM_resilience_SC2025", "Demystifying the resilience of large language model inference an end-to-end perspective"),
]

# 特定主机用浏览器 UA 重试的直连（search 时见过真实 PDF 链接）
DIRECT_UA = {
    "06": "https://space.pitt.edu/sites/default/files/2024-10/Microcontroller-Compiler-Assisted-Software-Fault-Tolerance.pdf",
    "10": "https://re.public.polimi.it/bitstream/11311/1298225/1/2025_EDHPC_REDDI.pdf",
}


def curl(args, timeout=60, ua=UA):
    return subprocess.run(["curl", "-sL", "-x", PROXY, "-A", ua, "--max-time", str(timeout)] + args,
                          capture_output=True)


def jget(url):
    for _ in range(3):
        r = curl([url], timeout=40)
        try:
            return json.loads(r.stdout.decode("utf-8", "ignore"))
        except Exception:
            time.sleep(3)
    return {}


def find_doi(query):
    q = urllib.parse.quote(query)
    d = jget(f"https://api.crossref.org/works?query.bibliographic={q}&rows=3&select=DOI,title")
    items = (d.get("message") or {}).get("items") or []
    return (items[0]["DOI"], items[0]["title"][0]) if items else (None, "")


def find_oa_pdf(doi):
    d = jget(f"https://api.unpaywall.org/v2/{urllib.parse.quote(doi)}?email={EMAIL}")
    loc = d.get("best_oa_location") or {}
    pdf = loc.get("url_for_pdf")
    if not pdf:
        for l in d.get("oa_locations") or []:
            pdf = l.get("url_for_pdf")
            if pdf:
                break
    return pdf, d.get("doi_url") or f"https://doi.org/{doi}"


def download(url, path, ua=UA):
    r = curl(["-o", path, "-w", "%{http_code}", url], timeout=120, ua=ua)
    code = r.stdout.decode().strip()[-3:]
    if code.startswith("2") and os.path.exists(path) and os.path.getsize(path) > 20000:
        with open(path, "rb") as f:
            if f.read(4) == b"%PDF":
                return True
    return False


def do_one(item):
    rid, name, query = item
    path = os.path.join(OUT, f"{rid}_{name}.pdf")
    if os.path.exists(path) and os.path.getsize(path) > 20000:
        return (rid, name, "已存在", "")
    # 特定主机直连（浏览器 UA）
    if rid in DIRECT_UA:
        if download(DIRECT_UA[rid], path, ua="Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 Chrome/120 Safari/537.36"):
            return (rid, name, "OK", DIRECT_UA[rid])
    doi, title = find_doi(query)
    if not doi:
        return (rid, name, "无DOI", "")
    pdf, doi_url = find_oa_pdf(doi)
    if pdf and download(pdf, path):
        return (rid, name, "OK", pdf)
    return (rid, name, "closed", doi_url)


def main():
    with ThreadPoolExecutor(max_workers=6) as ex:
        rows = list(ex.map(do_one, TODO))
    rows.sort(key=lambda r: r[0])
    # 与第一遍的 OK 合并写报告
    first = {}
    rp = os.path.join(OUT, "download_report.csv")
    if os.path.exists(rp):
        with open(rp) as f:
            for row in csv.DictReader(f):
                first[row["id"]] = row
    with open(rp, "w", newline="") as f:
        w = csv.writer(f)
        w.writerow(["id", "ref", "status", "url"])
        for rid, name, status, url in rows:
            w.writerow([rid, name, status, url])
        for rid in ("04", "07", "17", "20"):
            if rid in first:
                w.writerow([rid, first[rid]["ref"], first[rid]["status"], first[rid]["url"]])
        for rid, name in (("34", "OBPMark"), ("35", "RERI_2024")):
            w.writerow([rid, name, "仓库/规范（无PDF）", ""])
    ok = [r for r in rows if r[2] in ("OK", "已存在")]
    print(f"本轮拿到 {len(ok)}/{len(rows)}")
    for r in rows:
        print(("✓" if r[2] in ("OK", "已存在") else "✗"), r[0], r[1], r[2])


if __name__ == "__main__":
    main()
