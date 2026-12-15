import json,tempfile,sqlite3,unittest,shutil
from pathlib import Path
from pipeline import execute,load,save,sha
from unittest.mock import patch
import pipeline

class Flow(unittest.TestCase):
    def test_forgery(self):
        out=self.go()
        for k in ("report.md","figure.png","lineage.csv","analysis.json"):
            data=(out/k).read_bytes()
            (out/k).write_bytes(data+b" changed")
            for n in ("summary.json","receipt.json"):
                obj=load(out/n);obj["files"][k]=sha(out/k)
                if n=="receipt.json":obj["files"]["summary.json"]=sha(out/"summary.json")
                save(out/n,obj)
            with self.assertRaises(ValueError):pipeline.recheck(self.p,self.w)
            (out/k).write_bytes(data)
            self.go()

    def test_portable(self):
        out=self.go()
        replay=out/"replay.json"
        self.assertTrue(replay.exists())
        home=self.d/"copy";home.mkdir()
        for k in ("source.csv","replay.json"):shutil.copyfile(out/k,home/k)
        res=execute(home/"replay.json",home/"work")
        for k in ("figure.png","report.md","eligible.csv"):
            self.assertEqual(sha(out/k),sha(res/k))

    def test_regression(self):
        self.c.update(design="linear",group=None,predictors=["x","z"],units={"x":"day","z":"kg","y":"mm"})
        self.c.pop("order")
        self.data.write_text("id,x,z,y\n"+"".join(f"{i},{i},{i%3},{3*i+i%5}\n" for i in range(15)))
        out=self.go();text=(out/"report.md").read_text(encoding="utf8")
        self.assertIn("unadjusted",text)
        self.assertIn("mm/day",text)
        self.assertIn("VIF",text)

    def test_partial(self):
        self.data.write_text("id,arm,y\n1,A,1\n2,A,1\n3,B,2\n4,B,3\n")
        with self.assertRaises(ValueError):self.go()
        state=self.log()
        self.assertEqual(state["status"],"partial")
        self.assertTrue((self.w/state["partial_dir"]/"audit.json").exists())
        self.assertTrue((self.w/state["partial_dir"]/"descriptive.md").exists())
        self.assertNotIn("deliverables",state)
        self.c.update(design="describe")
        self.assertTrue((self.go()/"report.md").exists())

    def test_paired(self):
        self.c.update(design="paired",keys=["id","arm"],design_basis="same subject twice")
        self.data.write_text("id,arm,y\n1,A,0\n2,A,1\n2,B,4\n1,B,1\n3,A,10\n")
        out=self.go()
        self.assertTrue((out/"pairs.csv").exists())
        self.assertIn("B minus A",(out/"report.md").read_text(encoding="utf8"))
        self.assertIn("unpaired",(out/"report.md").read_text(encoding="utf8"))

    def test_swap(self):
        out=self.go(); s=load(out/"analysis.json");f=load(out/"evidence.json")
        layers=f["geometry"]["layers"]
        layers[0]["records"],layers[1]["records"]=layers[1]["records"],layers[0]["records"]
        with self.assertRaises(ValueError): pipeline.crosscheck(self.c,s,f,load(out/"audit.json"))

    def test_stale(self):
        out=self.go();self.c["title"]="Another title"
        second=self.go()
        self.assertEqual([e["reused"] for e in self.log()["log"]],[True,True,False,False])
        self.assertEqual(sha(out/"eligible.csv"),sha(second/"eligible.csv"))
        self.assertEqual(self.log()["checks"]["linked_n"],8)

    def test_tamper(self):
        original=self.go()
        p=next(self.w.glob("analysis/*/stats/eligible.csv"))
        p.write_text("untrusted")
        out=self.go()
        self.assertEqual(load(out/"analysis.json")["n"],8)
        self.assertFalse(self.log()["log"][1]["reused"])
        self.assertTrue(list(p.parents[2].glob("invalid-*")))

    def test_database(self):
        self.c.pop("csv");self.c.update(db="live.db",table="records")
        db=sqlite3.connect(self.d/"live.db");self.addCleanup(db.close)
        db.execute("pragma journal_mode=WAL")
        db.execute("create table records(id text,arm text,y real)")
        db.executemany("insert into records values(?,?,?)",[(str(i),"A" if i<3 else "B",i) for i in range(6)])
        db.commit();first=self.go()
        db.execute("update records set y=9 where id='5'");db.commit()
        second=self.go()
        self.assertNotEqual(first,second)
        self.assertEqual(load(second/"analysis.json")["fields"]["B"]["y"]["mean"],16/3)

    def test_plan(self):
        for bad in [{"plot":{"keys":["arm"]}},{"plot":{"fields":["id"]}},{"keys":["id"],"response":"id"}]:
            old=self.c.copy();self.c.update(bad)
            with self.assertRaises(ValueError): self.go()
            self.assertEqual(self.log()["stage"],"plan");self.c=old

    def setUp(self):
        t=tempfile.TemporaryDirectory();self.addCleanup(t.cleanup)
        self.d=Path(t.name);self.p=self.d/"plan.json";self.w=self.d/"work"
        self.data=self.d/"demo.csv"
        shutil.copyfile(Path(__file__).with_name("demo.csv"),self.data)
        self.c=load(Path(__file__).with_name("demo.json"))
    def go(self):
        save(self.p,self.c);return execute(self.p,self.w)
    def log(self):return load(self.w/"run.json")
    def test_baseline(self):
        out=self.go()
        self.assertEqual(load(out/"summary.json")["eligible"],8)
        self.assertIn("B minus A",(out/"report.md").read_text(encoding="utf8"))
        self.assertEqual(self.go(),out)
        self.assertTrue(all(x["reused"] for x in self.log()["log"]))
if __name__=="__main__":unittest.main()
