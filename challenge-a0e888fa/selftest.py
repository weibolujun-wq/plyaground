"""Synthetic checks only. Run python -B selftest.py."""
import unittest, tempfile, json
from pathlib import Path
from clean import run, verify, measure, readcsv

base=Path(__file__).parent
config=base/"example.json"
rule=json.loads(config.read_text(encoding="utf8"))["rules"]["C"]

class Check(unittest.TestCase):
    def test_boundaries(self):
        for raw,code in [("0","ok"),("-999","missing"),("ND","not_detected"),
                         ("<0.1","qualified"),("−1","qc_fail"),("NaN","invalid_numeric"),
                         ("1,23","invalid_numeric"),("","blank")]:
            self.assertEqual(measure(raw,"mg/L",rule)[0],code)
        self.assertEqual(measure("1,25","µg/L",dict(rule,decimal=",")),("ok","0.00125"))
        self.assertEqual(measure("1e3","µg/L",rule),("ok","1"))
        self.assertEqual(measure("1","MG/L",rule)[0],"unknown_unit")
        self.assertEqual(measure("0","mg/L",dict(rule,gt="0"))[0],"qc_fail")

    def test_lineage(self):
        with tempfile.TemporaryDirectory() as d:
            out=Path(d)
            run(base/"example.csv",config,out)
            verify(out)
            self.assertEqual([r["value"] for r in readcsv(out/"clean.csv")[1]],["0","1.500"])
            self.assertEqual(json.loads((out/"summary.json").read_text())["actions"],
                             dict(keep=2,duplicate=1,conflict=2,withheld=6,missing_key=1))
            (out/"review.csv").write_bytes(b"record\n")
            with self.assertRaises(ValueError): verify(out)

    def test_empty_and_faults(self):
        with tempfile.TemporaryDirectory() as d:
            p=Path(d)/"test"
            for i,s in enumerate([b"",b"A,1,C,,mg/L\n",b"broken\n",b"\xff\n"]):
                p.write_bytes(b"site,year,metric,value,unit\n"+s)
                out=Path(d)/str(i)
                out.mkdir()
                if i<2:
                    run(p,config,out)
                    self.assertFalse(readcsv(out/"clean.csv")[1])
                else:
                    with self.assertRaises(ValueError): run(p,config,out)

if __name__=="__main__":
    unittest.main()
