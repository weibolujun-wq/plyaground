import unittest,tempfile,json,sqlite3,math,random
from pathlib import Path
import numpy as np
from analyse import run,database,digest
from inference import compare,critical,sf,linear,holm,describe,paired

ROOT=Path(__file__).resolve().parent
class Test(unittest.TestCase):
    def test_bootstrap(self):
        from uncertainty import bootstrap
        g=[np.arange(16.),np.arange(16.)+14]
        r=bootstrap(g,B=1000)
        self.assertEqual(r,bootstrap(g,B=1000))
        self.assertLess(r["contrasts"][0]["hedges_g"]["interval"][1],0)
        self.assertIsNone(bootstrap(g,B=1000,paired=True)["dz"]["interval"])
        self.assertIn("effect_ci",self.trial(bootstrap=1000)[0])

    def test_silent_switch(self):
        with self.assertRaises(ValueError): self.trial(equal_variance="false")
    def trial(self,data=None,db=None,**update):
        temp=tempfile.TemporaryDirectory();self.addCleanup(temp.cleanup)
        p=Path(temp.name);out=p/"out";out.mkdir()
        (p/"demo.csv").write_bytes((data if data is not None else (ROOT/"demo.csv").read_text()).encode())
        c=json.loads((ROOT/"demo.json").read_bytes());c.update(update)
        if db is not None:
            con=sqlite3.connect(p/"input.db")
            con.execute('create table "test table" (subject text,arm text,reading real)')
            con.executemany('insert into "test table" values(?,?,?)',db);con.commit();con.close()
            c.update(db="input.db",table="test table",map={"id":"subject","arm":"arm","y":"reading"})
        (p/"plan.json").write_text(json.dumps(c))
        r=run(p/"plan.json",out)
        self.assertEqual(r["n"],len(r["analysis_records"]))
        for k,d in json.loads((out/"hashes.json").read_bytes()).items(): self.assertEqual(digest(out/k),d)
        return r,json.loads((out/"audit.json").read_bytes())
    def test_demo(self):
        r,a=self.trial()
        self.assertEqual(r["decisions"],{"use":8,"incomplete":1,"duplicate":1})
        t=r["test"]["pairs"][0]
        self.assertAlmostEqual(t["estimate"],2)
        self.assertAlmostEqual(t["se"],math.sqrt(5/6))
        self.assertAlmostEqual(t["df"],6)
        self.assertAlmostEqual(t["p"],23/324)
        self.assertAlmostEqual(t["ci"][1],4.233714695)
        self.assertEqual(a[4]["parent"],4)
    def test_exact_distributions(self):
        for f in [0,.01,.25,1,3,100,10000]:
            self.assertAlmostEqual(sf(f,1,1),1-2*math.atan(math.sqrt(f))/math.pi,11)
            self.assertAlmostEqual(sf(f,2,20),(1+f/10)**-10,11)
        self.assertAlmostEqual(critical(10,.05),2.228138852)
    def test_holm(self):
        self.assertTrue(np.allclose(holm([.04,.001,.03,.03]),[.09,.004,.09,.09]))
    def test_welch(self):
        x=np.arange(5.);y=3*np.arange(9.)
        r=compare([x,y],["x","y"])
        t=r["pairs"][0]
        self.assertAlmostEqual(t["t"]**2,r["omnibus"]["F"])
        self.assertAlmostEqual(t["p"],r["omnibus"]["p"])
        self.assertAlmostEqual(t["se"],math.sqrt(8))
    def test_three_groups(self):
        g=[np.arange(3.)+i for i in (0,1,2)]
        a=compare(g,list("abc"),pooled=True)
        self.assertEqual(len(a["pairs"]),3)
        self.assertAlmostEqual(a["omnibus"]["F"],3)
        self.assertAlmostEqual(a["descriptive_eta2"],.5)
        for p in a["pairs"]: self.assertGreaterEqual(p["p_holm"],p["p"])
    def test_pair_order(self):
        r,a=self.trial("id,arm,y\n1,A,0\n2,A,1\n2,B,4\n1,B,1\n3,A,9\n",
                       design="paired",keys=["id","arm"])
        self.assertEqual(r["pair_records"],[[4,3],[1,2]])
        self.assertEqual(r["test"]["test"]["estimate"],2)
        self.assertEqual(r["test"]["test"]["t"],2)
        self.assertEqual(r["decisions"]["unpaired"],1)
    def test_database(self):
        data="id,arm,y\n01,A,2.0\n02,A,NA\n01,A,2.0\n"
        db=[("02","A",None),("01","A",2),("01","A",2)]
        for entries,match in [(db,True),(db[:-1],False)]:
            r,_=self.trial(data,entries,order=["A"],design="describe")
            self.assertEqual(r["database"]["comparison"]["match"],match)
            self.assertEqual(bool(r["blockers"]),not match)
    def test_degenerate(self):
        for s in ("","1,A,NA\n","1,A,1\n2,A,1\n3,B,0\n4,B,2\n","1,A,1\n1,A,9\n"):
            r,_=self.trial("id,arm,y\n"+s)
            self.assertEqual(r["status"],"partial")
            self.assertNotIn("test",r)
    def test_unknown_unit(self):
        self.assertTrue(self.trial(units={})[0]["blockers"])
    def test_duplicate_identity(self):
        r,_=self.trial(keys=[])
        self.assertEqual(r["n"],9)
        self.assertEqual(r["identical_excess"],1)
    def test_tail_kept(self):
        r,a=self.trial("id,arm,y\n"+"".join(f"{i},A,{v}\n" for i,v in enumerate([0,1,2,3,500])),
                       order=["A"],design="describe")
        self.assertEqual(r["n"],5)
        self.assertIn("IQR:y",a[-1]["flags"])
    def test_ols(self):
        x=np.arange(5.);y=np.array([1.,3,2,5,4])
        r=linear(x[:,None],y,["x"])
        self.assertAlmostEqual(r["terms"][1]["ols"]["estimate"],.8)
        self.assertAlmostEqual(r["r2"],.64)
        self.assertAlmostEqual(r["pearson"]["r"],.8)
        self.assertAlmostEqual(r["F"],r["terms"][1]["ols"]["t"]**2)
        self.assertAlmostEqual(sum(v["leverage"] for v in r["influence"]),2)
        with self.assertRaises(ValueError): linear(np.column_stack([x,x]),y,["x","copy"])
    def test_seeded_regression(self):
        rng=np.random.default_rng(238)
        x=rng.normal(size=(1030,8)); y=x[:,1]*3+rng.normal(size=1030)
        r=linear(x,y,list("abcdefgh"))
        b=np.linalg.lstsq(np.column_stack([np.ones(len(y)),x]),y,rcond=None)[0]
        np.testing.assert_allclose([t["ols"]["estimate"] for t in r["terms"]],b,atol=1e-10)
    def test_bad_header(self):
        with self.assertRaises(ValueError): self.trial("arm,arm,y\nA,B,1\n")
    def test_no_database(self):
        with self.assertRaises(sqlite3.Error): database(ROOT/"absent-file.db")
    def test_bad_pair(self):
        with self.assertRaises(ValueError): self.trial(design="paired")
if __name__=="__main__": unittest.main()
