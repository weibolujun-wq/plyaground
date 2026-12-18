"""Run python -B -m unittest -v test_edit. No network or hidden data."""
import tempfile,unittest,zipfile,io
from pathlib import Path
from demo import trial,patch
from sources import read,save,sha
from package_io import Deck,xml,dump,allx,find
from chartdata import check_chart,bind
from paper import build
from scope import revise
from review import audit
from deliver import inspect_run

class Editing(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp=tempfile.TemporaryDirectory()
        cls.root=Path(cls.tmp.name)/'example'
        patch(cls.root,trial(cls.root))
    @classmethod
    def tearDownClass(cls):cls.tmp.cleanup()
    def setUp(self):
        self.plan=read(self.root/'edit.json')
        self.page=self.plan['slides'][2]
        self.orig=Deck(self.root/'v1/talk.pptx')
        self.chart=read(self.root/'v1/evidence.json')[2]['exhibits'][0]
        self.dest=self.root/self._testMethodName
    def runpatch(self):
        p=self.root/'try.json';save(p,self.plan)
        return revise(p,self.dest)
    def test_01_only_requested_xml(self):
        self.assertEqual(self.runpatch(),[self.orig.order[2]])
        self.assertEqual(audit(self.dest)[0]['pages'],4)
    def test_02_stale(self):
        self.plan['base_sha256']='0'*64
        with self.assertRaisesRegex(ValueError,'stale'):self.runpatch()
    def test_03_wrong_page(self):
        self.plan['scope']=[2]
        with self.assertRaisesRegex(ValueError,'scope|target'):self.runpatch()
    def test_04_wrong_anchor(self):
        self.page['edits'][0]['old']='Imaginary result'
        with self.assertRaisesRegex(ValueError,'anchor'):self.runpatch()
    def test_05_unverified_number(self):
        self.page['claim']=self.page['edits'][0]['new']='The sleeve cooled in 7 min'
        with self.assertRaisesRegex(ValueError,'unmatched'):self.runpatch()
    def test_06_chart_data_swap(self):
        data=self.chart['data']
        data['rows'][0]['value']='9'
        with self.assertRaisesRegex(ValueError,'chart row'):
            bind(dict(chart=data,alt=self.chart['alt']),self.page['evidence'])
    def test_07_chart_cache(self):
        p=self.chart['part'];src=xml(self.orig.d[p])
        find(src,'.//c:val//c:pt/c:v').text='21'
        self.orig.d[p]=dump(src)
        with self.assertRaisesRegex(ValueError,'cache'):check_chart(self.orig,self.orig.order[2],self.chart)
    def test_08_workbook(self):
        p=self.chart['book'];buf=io.BytesIO()
        with zipfile.ZipFile(io.BytesIO(self.orig.d[p])) as z,zipfile.ZipFile(buf,'w') as target:
            for name in z.namelist():
                data=z.read(name)
                if name=='xl/worksheets/sheet1.xml':data=data.replace(b'<v>12</v>',b'<v>14</v>')
                target.writestr(name,data)
        self.orig.d[p]=buf.getvalue()
        with self.assertRaisesRegex(ValueError,'workbook'):check_chart(self.orig,self.orig.order[2],self.chart)
    def test_09_chart_formula(self):
        p=self.chart['part'];src=xml(self.orig.d[p])
        find(src,'.//c:val//c:f').text='Sheet1!$B$3:$B$4'
        self.orig.d[p]=dump(src)
        with self.assertRaisesRegex(ValueError,'formula'):check_chart(self.orig,self.orig.order[2],self.chart)
    def test_10_change_notes_only_with_permission(self):
        self.page['replace_notes']=True
        self.page['cue']='First identify the categories, then compare their medians.'
        self.assertEqual(set(self.runpatch()),{self.orig.order[2],self.orig.related(self.orig.order[2],'notesSlide')[0]})
        audit(self.dest)
    def migrate(self,bad=False):
        c=read(self.root/'chart.json')
        c.update(starting_deck='v1/talk.pptx',omitted={})
        for i,page in enumerate(c['slides'],1):page.update(from_pages=[i],rationale='Preserve original role on target master.')
        if bad:c['slides'][2]['from_pages']=[]
        p=self.root/'migrate.json';save(p,c)
        build(p,self.dest)
    def test_11_migrate(self):
        self.migrate()
        self.assertEqual(audit(self.dest)[1][2]['from_pages'],[3])
    def test_12_silent_loss(self):
        with self.assertRaisesRegex(ValueError,'omitted'):self.migrate(True)
    def test_13_chart_kinds(self):
        for kind in ['bar','line']:
            c=read(self.root/'chart.json')
            c['slides'][2]['slots']['2']['chart']['kind']=kind
            p=self.root/'plot.json';save(p,c);build(p,self.dest/kind)
            audit(self.dest/kind)
    def test_14_duplicate_scope(self):
        self.plan['scope']=[3,3]
        with self.assertRaisesRegex(ValueError,'target pages'):self.runpatch()
    def test_15_rebuild(self):
        build(self.root/'chart.json',self.dest)
        self.assertEqual((self.root/'v1/talk.pptx').read_bytes(),(self.dest/'talk.pptx').read_bytes())
    def test_16_repeat_patch(self):
        self.runpatch()
        self.assertEqual((self.root/'v2/talk.pptx').read_bytes(),(self.dest/'talk.pptx').read_bytes())
if __name__=='__main__':unittest.main()
