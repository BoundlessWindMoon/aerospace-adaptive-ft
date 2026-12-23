"""Compare the archives without counting the replicated faults twice."""
import argparse
from io import StringIO
import json
from zipfile import ZipFile
import csv
import yaml

from compile_study import ROOT
from measure import read, write
from analysis import require


def compare(out):
    a,b=(ROOT/"results"/n for n in ("thesis-chain","thesis-chain-replica"))
    settings=[yaml.safe_load((p/"study.yaml").read_text()) for p in (a,b)]
    cpus=[s["timing"].pop("cpu") for s in settings]
    require(cpus==[0,52] and settings[0]==settings[1],"study settings differ")
    require((a/"protocol.yaml").read_bytes()==(b/"protocol.yaml").read_bytes(),"protocol differs")
    x,y=[json.loads((p/"provenance.json").read_text()) for p in (a,b)]
    require(x["code"]==y["code"] and x["scene_sha256"]==y["scene_sha256"],"source differs")
    for k,v in x["binaries_and_inputs"].items():
        if k.endswith("input.bin"):
            require(y["binaries_and_inputs"][k]==v,k)
    rows=[]
    def costs(folder):
        return {(r["case"],r["policy"],r["force"]):r for r in read(folder/"cost.csv")}
    lhs,rhs=costs(a),costs(b)
    require(lhs.keys()==rhs.keys(),"timing cases differ")
    with ZipFile(a/"raw.zip") as z1,ZipFile(b/"raw.zip") as z2:
        require(set(z1.namelist())==set(z2.namelist()),"raw file sets differ")
        for name in z1.namelist():
            if not name.endswith(("outcomes.csv","times.csv","space.csv")):
                require(z1.read(name)==z2.read(name),f"check {name}")
        for key,s in lhs.items():
            c,p,force=key
            t=rhs[key]
            if force!="0": continue
            events=f"{c}/{p}/outcomes.csv"
            first,second=[z.read(events) for z in (z1,z2)]
            drift,changed=0,0
            if first!=second:
                for r,u in zip(*(csv.DictReader(StringIO(blob.decode())) for blob in (first,second)),strict=True):
                    drift+=r!=u
                    changed+=any(r[k]!=u[k] for k in ("bad","raw_bad","alarm","retry","third"))
            def us(d,f):
                row=d.get((c,p,f))
                return round(float(row["median_ns"])/1000,4) if row else ""
            rows.append(dict(case=c,policy=p,trial_diffs=drift,outcome_diffs=changed,
                             normal_us_0=us(lhs,"0"),normal_us_52=us(rhs,"0"),
                             forced_us_0=us(lhs,"1"),forced_us_52=us(rhs,"1"),
                             text_delta=int(t["text"])-int(s["text"]),
                             workspace_delta=int(t["extra_vs_native"])-int(s["extra_vs_native"])))
    write(out,rows)
    print("Same inputs, profiles, sites and draws.",sum(r["trial_diffs"] for r in rows),
          "raw log differences,",sum(r["outcome_diffs"] for r in rows),"delivery/decision differences")


if __name__=="__main__":
    import tempfile
    from pathlib import Path
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--check",action="store_true")
    args=parser.parse_args()
    out=ROOT/"results/thesis_chain_comparison.csv"
    if args.check:
        with tempfile.TemporaryDirectory() as tmp:
            dest=Path(tmp)/out.name
            compare(dest)
            require(dest.read_bytes()==out.read_bytes(),"Recreate comparison")
    else:
        compare(out)

