"""Synthetic checks only. Run python -B selftest.py."""
import unittest, tempfile, json
from pathlib import Path
from clean import run, verify, measure, readcsv

base=Path(__file__).parent
config=base/"example.json"
rule=json.loads(config.read_text(encoding="utf8"))["rules"]["C"]

class Check(unittest.TestCase):
    def test_terminal(self):
        import subprocess, os, sys
        with tempfile.TemporaryDirectory() as folder:
            dest=Path(folder)/"run"
            for args in ([base/"example.csv",config,dest],["verify",dest]):
                result=subprocess.run([sys.executable,"-B",base/"clean.py",*args],
                    env=dict(os.environ,PYTHONIOENCODING="gbk"),capture_output=True)
                self.assertEqual(result.returncode,0,result.stderr)

    def test_delivery(self):
        from delivery import validate
        with tempfile.TemporaryDirectory() as d:
            p=Path(d)
            case={"case_id":"demo","output_contract":{"type":"object","required":["table","values"],
                  "properties":{"table":{"type":"string"},"values":{"type":"array","minItems":1,
                  "items":{"type":"object","required":["v"],"properties":{"v":{"type":"number"}}}}}}}
            (p/"table.csv").write_text("value\\n0")
            doc={"case_id":"demo","table":"table.csv","values":[{"v":0}]}
            validate(case,doc,p,["table.csv"])
            for bad in ({"case_id":"other"},{"values":[]},{"values":[{}]},{"values":[{"v":True}]}):
                with self.assertRaises(ValueError): validate(case,dict(doc,**bad),p,["table.csv"])
            for name in ("missing.csv","../outside"):
                with self.assertRaises(ValueError): validate(case,doc,p,[name])

    def test_plain_contract(self):
        from delivery import validate,strict
        with self.assertRaises(ValueError): strict('{"v":1,"v":2}')
        with self.assertRaises(ValueError): strict('{"v":NaN}')
        with self.assertRaises(ValueError):
            validate({"case_id":"x","output_contract":["summary","evidence"]},{"case_id":"x","summary":{}},base,[])

    def test_fresh_hash_wrong_report(self):
        from clean import sha,dump
        out=self.trial("A,2020,C,1000,µg/L,A\nB,2020,C,0,mg/L,B\n")
        p=out/"summary.json"
        original=json.loads(p.read_bytes())
        for field,bad in [("conversions",{}),("valid_zero_retained",3),("records",999)]:
            data=json.loads(json.dumps(original))
            data["metrics"]["C"][field]=bad
            dump(p,data)
            hashes=json.loads((out/"hashes.json").read_bytes())
            hashes[p.name]=sha(p)
            dump(out/"hashes.json",hashes)
            with self.assertRaises(ValueError): verify(out)

    def test_wrong_scale_consistent_files(self):
        from clean import sha,dump
        out=self.trial("A,2020,C,1500,µg/L,A\n")
        hashes=json.loads((out/"hashes.json").read_bytes())
        for name in ("clean.csv","audit.jsonl"):
            p=out/name
            p.write_bytes(p.read_bytes().replace(b"1.500",b"15.00"))
            hashes[name]=sha(p)
        dump(out/"hashes.json",hashes)
        with self.assertRaises(ValueError): verify(out)

    def test_documented_priority(self):
        lines=["x,2022,C,6,mg/L,draft","x,2022,C,7,mg/L,final","x,2022,C,7000,µg/L,final"]
        for seq in (lines,list(reversed(lines))):
            out=self.trial("\n".join(seq),priority={"field":"group","order":["final","draft"],"source":"example §3"})
            self.assertEqual([r["value"] for r in readcsv(out/"clean.csv")[1]],["7"])
            self.assertEqual(json.loads((out/"summary.json").read_bytes())["actions"],
                             {"keep":1,"superseded":1,"duplicate":1})

    def test_unresolved_tie(self):
        for names in (("final","final"),("final","unknown")):
            out=self.trial("a,2022,C,6,mg/L,%s\na,2022,C,7,mg/L,%s\n"%names,
                           priority={"field":"group","order":["final","draft"],"source":"example §3"})
            self.assertEqual(json.loads((out/"summary.json").read_bytes())["actions"],{"conflict":2})
        with self.assertRaises(ValueError):
            self.trial("a,2022,C,6,mg/L,x\n",priority={"field":"group","order":["x"]})

    def test_multiple_faults(self):
        out=self.trial(",2020,C,ND,ppm,A\nB,2020,X,,,A\nC,2020,C,＜0.2,mg/L,A\n")
        audit=[json.loads(x) for x in (out/"audit.jsonl").read_bytes().splitlines()]
        self.assertEqual(set(audit[0]["flags"]),{"missing_key","not_detected","unknown_unit"})
        self.assertEqual(set(audit[1]["flags"]),{"blank","unknown_metric","blank_unit"})
        self.assertEqual(audit[2]["reason"],"qualified")
        self.assertEqual(audit[2]["raw"]["value"],"＜0.2")

    def test_quoted_missing_and_zero(self):
        out=self.trial("A,2020,C,-999,mg/L,A\nB,2020,C,0,mg/L,A\nC,2020,C,ND,mg/L,A\n")
        m=json.loads((out/"summary.json").read_bytes())["metrics"]["C"]
        self.assertEqual(m["flag_counts"],{"missing":1,"not_detected":1})
        self.assertEqual(m["valid_zero_retained"],1)

    def test_precision_and_separator(self):
        self.assertEqual(measure("1.2×10⁻³","mg/L",rule),("ok","0.0012"))
        self.assertEqual(measure("1.02 x 10^+3","mg/L",rule),("ok","1.02E+3"))
        self.assertEqual(measure("1.2±0.2","mg/L",rule)[0],"invalid_numeric")
        self.assertEqual(measure("1,25","mg/L",dict(rule,decimal=","))[1],"1.25")
        self.assertEqual(measure("1.234,50","mg/L",dict(rule,decimal=",",thousands="."))[1],"1234.50")
        self.assertEqual(measure("0.000","mg/L",rule)[1],"0.000")

    def test_scale_significance(self):
        self.assertEqual(measure("1.20e3","mg/L",rule)[1],"1.20E+3")
        self.assertEqual(measure("1e2","mg/L",dict(rule,thousands="e"))[0],"invalid_numeric")

    def trial(self,lines,**overrides):
        tmp=tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        p=Path(tmp.name)
        src=p/"obs.csv"
        src.write_bytes(("site,year,metric,value,unit,group\n"+lines).encode())
        cfg=p/"rules.json"
        cfg.write_bytes(json.dumps(dict(json.loads(config.read_bytes()),**overrides)).encode())
        out=p/"out"
        out.mkdir()
        run(src,cfg,out)
        return out

    def test_nonkey_alias_and_compare(self):
        out=self.trial("01,2020,C,1,mg/L,adult\n01,2020,C,1000,µg/L,A\n",
                       aliases={"group":{"adult":"A"}},compare=["group"])
        self.assertEqual([r["group"] for r in readcsv(out/"clean.csv")[1]],["A"])

    def test_bad_key(self):
        with self.assertRaises(ValueError):
            self.trial("a,2020,C,1,mg/L,A\n",keys=["site","metric","unit"])

    def test_ambiguous_mapping(self):
        with self.assertRaises(ValueError):
            self.trial("a,2020,C,ND,mg/L,A\n",rules={"C":dict(rule,codes={"ND":"ok"})})

    def test_missing_manifest(self):
        out=self.trial("a,2020,C,2,mg/L,A\n")
        (out/"hashes.json").unlink()
        with self.assertRaises(ValueError): verify(out)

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
