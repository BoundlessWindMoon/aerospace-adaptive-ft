"""Regression cases for a compiled guard and the archived audit. No retraining."""
import csv
import unittest

import numpy as np

from engine import Engine, POLICIES, SITES, buf
from train import BUILD, REF, D, H, K, infer, samples
from run import validate, risks, schedule


def model():
    return dict(a=np.zeros((H,D), np.int8), b=np.zeros(H, np.int32),
                w=np.zeros((K,H),np.int8), v=np.zeros(K,np.int32), mult=np.int32(1 << 24))


class TestDecision(unittest.TestCase):
    def test_ties_and_saturation(self):
        # In the first row class 0 keeps an exact tie. In the second row
        # class 1 can lose to class 0 on a tie, with precisely the same gap.
        for best in (0, 1):
            m = model()
            m["b"][1:3] = (2**27, -2**27)
            m["w"][1-best,0] = 1
            m["v"][best] = 255
            engine = Engine(m)
            self.addCleanup(engine.close)
            x = np.zeros(D, np.int8)
            label, _, act, _, mask, quick = engine.observe(x)
            self.assertEqual(label, best)
            self.assertEqual(tuple(act[:3]), (0, 255, 0))
            self.assertEqual(mask.sum(), best)
            self.assertEqual(quick, 1-best)

    def test_loose_envelope(self):
        # h[0] is already at its best for the runner-up.
        m = model()
        m["w"][1,0], m["v"][0], m["b"][0] = 1, 256, 300
        e = Engine(m)
        self.addCleanup(e.close)
        _, _, _, _, mark, quick = e.observe(np.zeros(D,np.int8))
        self.assertEqual((quick,mark.sum()), (0,0))

    def test_random_reference_and_boundary_injection(self):
        rng = np.random.default_rng(7)
        m = model()
        m["a"][:] = rng.integers(-128,128,m["a"].shape)
        m["w"][:] = rng.integers(-128,128,m["w"].shape)
        m["mult"] = np.int32(42317)
        x = rng.integers(-127,128,(16,D),dtype=np.int8)
        e = Engine(m)
        self.addCleanup(e.close)
        validate(e,m,x,infer(m,x)[-1].argmax(1))
        for site, count in enumerate(SITES.values()):
            t = np.zeros((len(POLICIES),8),np.int64)
            e.lib.dg_audit(e.ptr,buf(x),1,site,buf(t))
            self.assertTrue((t[:,0] == count).all())
            self.assertTrue((t[1:5,1] == 0).all())

    def test_frozen_results(self):
        with (REF/"faults.csv").open() as f:
            rows = list(csv.DictReader(f))
        data = samples()
        for r in rows:
            self.assertEqual(int(r["events"]),len(data[r["split"]][0])*SITES[r["site"]])
            if r["policy"] in ("adaptive","layer","select","repeat"):
                self.assertEqual(int(r["wrong"]),0)
        for part in ("cal","held"):
            self.assertGreater(risks(rows,part,"worst")["head"],0)
        _, summaries = schedule(rows,dict(zip(POLICIES,[1,2,1.2,1.4,1.1,1.05])))
        for item in summaries:
            if item["mixture"] == "guaranteed":
                self.assertEqual(item["held_over"],0)
                self.assertEqual(item["head"],0)


if __name__ == "__main__":
    unittest.main()
