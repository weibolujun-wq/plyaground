import unittest,tempfile,json,sqlite3,math,random
from pathlib import Path
import numpy as np
from analyse import run,database,digest
from inference import compare,critical,sf,linear,holm,describe,paired

ROOT=Path(__file__).resolve().parent
class Test(unittest.TestCase):
    def test_semantic_verify(self):
        from audit_check import verify
        with tempfile.TemporaryDirectory() as t:
            out=Path(t)/"run";out.mkdir()
            run(ROOT/"demo.json",out)
            verify(out,ROOT/"demo.csv")
            p=out/"analysis.json"; original=p.read_bytes()
            for key in ("estimate","df","p","p_holm","ci"):
                r=json.loads(original)
                r["test"]["pairs"][0][key]=[9,10] if key=="ci" else .99
                p.write_text(json.dumps(r))
                manifest=json.loads((out/"hashes.json").read_bytes())
                manifest[p.name]=digest(p)
                (out/"hashes.json").write_text(json.dumps(manifest))
                with self.assertRaises(ValueError): verify(out,ROOT/"demo.csv")

    def test_regression_diagnostics(self):
        x=np.arange(12.)-5.5
        X=np.column_stack([x,x*x])
        y=2*x+np.sin(x)
        a=linear(X,y,["age","age2"])
        self.assertAlmostEqual(a["vif"][0],1)
        self.assertAlmostEqual(a["scaled_condition"],1)
        b=linear(X*[1,1e5],y,["age","age2"])
        self.assertAlmostEqual(a["scaled_condition"],b["scaled_condition"])
        z=np.column_stack([x,x+.01*np.cos(x)])
        r=linear(z,y,["a","b"])
        self.assertGreater(r["vif"][1],10000)
        self.assertEqual(len(r["influence"]),len(y))
        shifted=y.copy(); shifted[-1]+=200
        extreme=linear(X,shifted,["age","age2"])
        self.assertTrue(extreme["influence"][-1]["review"])
        self.assertGreater(extreme["influence"][-1]["cook"],4/len(y))
        for t in r["influence"]: self.assertIn("studentized_internal",t)

    def test_permutation(self):
        from inference import randomization
        x=np.array([1.,2,3]); y=np.array([4.,5,6])
        self.assertAlmostEqual(randomization(x,y)["p"],2/20)
        self.assertAlmostEqual(randomization(x,y,paired_design=True)["p"],.25)
        self.assertEqual(randomization(x,x)["p"],1)
        large=np.arange(80.)
        self.assertEqual(randomization(large,large+3,B=1000),randomization(large,large+3,B=1000))
        with self.assertRaises(ValueError): self.trial(permutation=1000)
        r,_=self.trial(permutation=1000,exchangeability="synthetic randomized")
        self.assertEqual(r["sensitivity"]["draws"],70)

    def test_precision(self):
        with self.assertRaises(ValueError): paired(np.full(12,.1),np.zeros(12))
        for x in [np.full(12,0.1), np.full(17,0.3)]:
            self.assertIsNone(describe(x)["mean_ci"])
            with self.assertRaises(ValueError): compare([x,np.arange(4.)],["a","b"])

    def test_pairflow(self):
        r,a=self.trial("id,arm,y\n1,A,2\n2,A,3\n1,B,1\n2,B,6\n3,A,NA\n3,B,4\n4,A,5\n",
                       design="paired",keys=["id","arm"])
        self.assertEqual(r["pair_flow"],dict(distinct_ids=4,complete=2,excluded=2))
        self.assertEqual(r["flow_by_group"]["A"]["incomplete"],1)
        self.assertEqual(r["flow_by_group"]["B"]["unpaired"],1)
        self.assertEqual(r["test"]["n_pairs"],2)

    def test_db_integrity(self):
        data="id,arm,y\n01,A,1\n02,B,2\n"
        r,_=self.trial(data,[("01","A",1),("02","B",2)],design="describe")
        self.assertEqual(r["database"]["comparison"]["matched_n"],2)
        from analyse import reconcile
        with self.assertRaises(ValueError):
            reconcile([{"x":"1","y":"1"}],[{"v":1}],{"x":"v","y":"v"},["x","y"],{})
        with self.assertRaises(ValueError): reconcile([],[],{},[],{})

    def test_roles(self):
        for bad in [dict(keys=["y"]),dict(keys=["id","id"]),dict(group="y"),
                    dict(bounds={"y":[9,1]}),dict(missing={"y":"NA"}),
                    dict(aliases={"typo":{"A":"B"}}),dict(response="y",predictors=["id"])]:
            with self.subTest(bad=bad),self.assertRaises(ValueError): self.trial(**bad)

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
        from audit_check import verify
        verify(out,p/"demo.csv")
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
        trial,_=self.trial("id,arm,y,x\n1,A,1,0\n2,A,3,1\n3,A,2,2\n4,A,5,3\n5,A,4,4\n",
                           group=None,order=["all"],design="linear",predictors=["x"],units={"x":"1","y":"mm"})
        self.assertAlmostEqual(trial["test"]["r2"],.64)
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
class Revision(unittest.TestCase):
    def setUp(self):
        tmp=tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.base=Path(tmp.name)
        self.c=json.loads((ROOT/"demo.json").read_bytes())
        self.csv=self.base/"demo.csv"
        self.csv.write_bytes((ROOT/"demo.csv").read_bytes())
        self.spec={"case_id":self.c["case_id"],"output_contract":{"type":"object","required":["case_id","delta","p"],
            "properties":{"case_id":{},"delta":{"type":"number"},"p":{"type":"number","minimum":0,"maximum":1}},
            "additionalProperties":False}}
        self.mapping={"case_id":{"$from":["case_id"]},"delta":{"$from":["analysis","test","pairs",0,"estimate"]},
                      "p":{"$from":["analysis","test","pairs",0,"p_holm"]}}
        self.out=self.base/"run"
    def call(self):
        from workflow import workflow
        files=[self.base/k for k in ("plan.json","case.json","mapping.json")]
        for p,v in zip(files,[self.c,self.spec,self.mapping]): p.write_text(json.dumps(v),encoding="utf8")
        return workflow(files[0],self.out,*files[1:])
    def test_01_zero_id(self):
        self.spec["case_id"]=self.c["case_id"]=0
        self.assertTrue(self.call()["result_written"])
        result=json.loads((self.out/"result.json").read_bytes())
        self.assertEqual(result["case_id"],0)
        self.assertAlmostEqual(result["delta"],2.)
        self.assertAlmostEqual(result["p"],.0709876543,places=5)
    def test_02_missing_order(self):
        del self.c["order"]
        self.assertEqual(self.call()["status"],"partial")
        self.assertFalse((self.out/"result.json").exists())
    def test_03_id_type(self):
        self.spec["case_id"]="0";self.c["case_id"]=0
        with self.assertRaises(ValueError): self.call()
    def test_04_bad_pointer(self):
        self.mapping["delta"]["$from"][-2]=12
        self.assertIn("mapping_error",self.call())
        self.assertTrue((self.out/"analysis.json").exists())
        self.assertFalse((self.out/"result.json").exists())
    def test_05_out_of_bounds(self):
        self.mapping["p"]=1.01
        self.assertIn("bounds",self.call()["mapping_error"])
    def test_06_extra(self):
        self.mapping["wrong"]=True
        self.assertIn("unexpected",self.call()["mapping_error"])
    def test_07_direction(self):
        self.c["order"].reverse()
        self.call()
        self.assertAlmostEqual(json.loads((self.out/"result.json").read_bytes())["delta"],-2.)
        with self.assertRaises(FileExistsError): self.call()
    def test_08_tamper(self):
        from audit_check import verify
        self.call()
        p=self.out/"analysis.json"
        original=p.read_bytes()
        for field in ["hedges_g","cohen_d","F","df2","descriptive_eta2","simultaneous_bonferroni_ci"]:
            t=json.loads(original)
            test=t["test"]
            obj=test if field in test else test["omnibus"] if field in test["omnibus"] else test["pairs"][0]
            obj[field]=[88,99] if field.endswith("ci") else 998
            p.write_text(json.dumps(t))
            h=self.out/"hashes.json"
            manifest=json.loads(h.read_bytes());manifest[p.name]=digest(p)
            h.write_text(json.dumps(manifest))
            with self.assertRaises(ValueError): verify(self.out,self.csv)
    def test_09_id_damage(self):
        from audit_check import verify
        self.call()
        p=self.out/"eligible.csv"
        p.write_text(p.read_text().replace("01,A","1,A"))
        h=self.out/"hashes.json"
        m=json.loads(h.read_bytes());m[p.name]=digest(p);h.write_text(json.dumps(m))
        with self.assertRaises(ValueError): verify(self.out,self.csv)
    def test_10_no_silent_pooling(self):
        self.c.update(design="linear",keys=[],predictors=["id"],units={"id":"1","y":"mm"})
        self.assertEqual(self.call()["status"],"partial")
        s=json.loads((self.out/"analysis.json").read_bytes())
        self.assertIn("encode factors",s["blockers"][0])

if __name__=="__main__": unittest.main()
