import unittest,tempfile,json,sqlite3
from pathlib import Path
from source import read,save
BASE=Path(__file__).parent

class Test(unittest.TestCase):
    def test_rendered(self):
        from render import render
        from verify import verify
        import xml.etree.ElementTree as ET
        from source import sha
        for opts in ({},dict(kind="scatter",fields=["day","reading"]),
                     dict(kind="heatmap",fields=["day","reading"],group=None,labels={"day":"Day","reading":"Y"})):
            p=self.plan(**opts);out=p.parent/"run";render(p,out);verify(p,out)
            file=out/"figure.svg";root=ET.parse(file)
            for el in root.iter():
                if "cx" in el.attrib or el.get("id")=="cell-0-0":
                    el.set("cx" if "cx" in el.attrib else "x","123.5");break
            root.write(file,encoding="utf-8")
            manifest=json.loads((out/"hashes.json").read_bytes());manifest[file.name]=sha(file)
            save(out/"hashes.json",manifest)
            with self.assertRaises(ValueError): verify(p,out)

    def test_labels(self):
        from render import render
        for change in (dict(title="W"*100),dict(title="Missing glyph "+chr(0x10ffff)),
                       dict(aliases={"arm":{"Control":"Control"*10}})):
            p=self.plan(**change);dest=p.parent/"run"
            with self.assertRaises(ValueError): render(p,dest)
            self.assertFalse(dest.exists())
        p=self.plan();render(p,p.parent/"ok")

    def test_printsize(self):
        from style import spec
        for kw in (dict(dpi=96),dict(width_mm=30),dict(font_pt=5),dict(height_mm=800)):
            with self.assertRaises(ValueError): spec(kw)
        self.assertEqual(spec({"dpi":300,"width_mm":85})[2],300)

    def test_logdomain(self):
        from marks import build
        for kind,fields,axis in [("scatter",["reading","day"],"xscale"),("interval",["reading"],"yscale")]:
            c,m,a,u=read(self.plan(kind=kind,fields=fields,**{axis:"log"}))
            with self.assertRaises(ValueError): build(c,m,u)
        c,m,a,u=read(self.plan("id,arm,reading\n1,A,0.1\n2,A,9\n",yscale="log"))
        with self.assertRaises(ValueError): build(c,m,u)

    def test_greyscale(self):
        from style import style
        m={"order":list("ABCDEF")}
        self.assertEqual(len({s["marker"] for s in style({},m)}),6)
        with self.assertRaises(ValueError): style({},{"order":list("ABCDEFG")})

    def test_correlation(self):
        from marks import build
        def heat(data):
            c,m,_,u=read(self.plan(data,kind="heatmap",group=None,fields=["day","reading"]))
            return build(c,m,u)
        r=heat("id,day,reading\n01,1,1\n02,2,1\n03,3,1\n")
        self.assertIsNone(r["matrix"][0][1])
        self.assertIsNone(r["matrix"][1][1])
        self.assertEqual(r["range"],[-1,1])
        with self.assertRaises(ValueError): heat("id,day,reading\n01,1,2\n02,2,3\n")

    def test_errors(self):
        from marks import build
        def mark(p):
            c,m,_,u=read(p);return build(c,m,u)["layers"][0]
        with self.assertRaises(ValueError): mark(self.plan(error="95%CI"))
        self.assertIsNone(mark(self.plan("id,arm,reading\n1,A,2\n"))["low"])
        self.assertAlmostEqual(mark(self.plan(error="SE"))["high"],2+2**-.5)
        self.assertAlmostEqual(mark(self.plan(error="SD"))["high"],2+2.5**.5)

    def test_database(self):
        p=self.plan("id,arm,reading\n01,A,1\n01,A,1\n02,A,NA\n",
             mirror="m.db",mirror_table="t",mapping={"id":"x","reading":"v","arm":"g"})
        with sqlite3.connect(p.parent/"m.db") as db:
            db.execute("create table t(x text,g text,v real)")
            db.executemany("insert into t values(?,?,?)",[("02","A",None),("01","A",1)])
            db.commit()
            with self.assertRaisesRegex(ValueError,"mismatch"): read(p)
            db.execute("insert into t values('01','A',1)");db.commit()
            self.assertEqual(read(p)[1]["matched"],3)
        db.close()

    def test_collision(self):
        with self.assertRaisesRegex(ValueError,"conflict"):
            read(self.plan("id,arm,reading\n01,A,12\n01,A,15\n"))
        self.assertEqual(read(self.plan(keys=[]))[1]["n"],11)

    def test_dictionary(self):
        for bad in (dict(units={}),dict(missing={"reading":"NA"}),dict(keys=["reading"]),
                    dict(bounds={"reading":[10,1]}),dict(aliases={"typo":{}})):
            with self.subTest(bad=bad),self.assertRaises(ValueError): read(self.plan(**bad))

    def plan(self,raw=None,**kw):
        t=tempfile.TemporaryDirectory();self.addCleanup(t.cleanup)
        root=Path(t.name)
        (root/"demo.csv").write_bytes(raw.encode() if raw else (BASE/"demo.csv").read_bytes())
        c=json.loads((BASE/"demo.json").read_bytes());c.update(kw)
        p=root/"plan.json";save(p,c);return p
    def test_demo(self):
        c,m,a,u=read(self.plan())
        self.assertEqual(m["actions"],{"plot":10,"duplicate":1,"incomplete":1})
        self.assertEqual(u[0]["values"]["reading"],0)

if __name__=="__main__": unittest.main()
