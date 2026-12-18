"""python -B test_paper.py /path/to/compatible/empty.pptx"""
from pathlib import Path
import sys,unittest,tempfile,shutil,copy
from paper import build
from package_io import Deck,xml,allx,text
from sources import read,save,verify,sha
from review import audit,check_case

HERE=Path(__file__).parent
class Tests(unittest.TestCase):
    def setUp(self):
        tmp=tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.base=Path(tmp.name)
        self.c=read(HERE/'example.json')
        shutil.copyfile(HERE/'example.txt',self.base/'example.txt')
        shutil.copyfile(BASE,self.base/'base.pptx')
        self.s=self.c['slides'][2]
    def run_plan(self,name='trial'):
        p=self.base/'plan.json';save(p,self.c)
        build(p,self.base/name)
        audit(self.base/name)
        return self.base/name
    def reject(self,why):
        with self.assertRaisesRegex(ValueError,why):self.run_plan()
    def test_01_rebuild(self):
        a=self.run_plan();b=self.run_plan('second')
        self.assertEqual((a/'talk.pptx').read_bytes(),(b/'talk.pptx').read_bytes())
        self.assertEqual(read(a/'audit.json')['seconds'],150)
    def test_02_pages(self):
        self.c['max_slides']=3;self.reject('slide budget')
    def test_03_duration(self):
        self.c['seconds']=149;self.reject('time budget')
    def test_04_wrong_page(self):
        self.s['evidence'][0]['page']=1;self.reject('quote absent')
    def test_05_wrong_units(self):
        self.c['slides'][1]['slots']['1'][0]='The probe read 60 °F.'
        self.reject('units')
    def test_06_swapped_values(self):
        rows=self.s['slots']['2']['table']
        rows[1][1],rows[2][1]=rows[2][1],rows[1][1]
        self.reject('row value mismatch')
    def test_07_schematic(self):
        self.s['evidence'][0]['kind']='schematic';self.reject('primary result')
    def test_08_repeated_notes(self):
        self.s['cue']=self.s['claim'];self.reject('repeats')
    def test_09_protected_footer(self):
        self.s['slots']['11']='overwrite';self.reject('protected slot')
    def test_10_missing_slot(self):
        self.s['slots']['88']='extra';self.reject('missing')
    def test_11_edit(self):
        out=self.run_plan()
        self.c.update(mode='edit',base='trial/talk.pptx')
        for s in self.c['slides']:s['replace_notes']=True
        self.s['claim']=self.s['slots']['0']='Median cooling time fell with the finned sleeve'
        out=self.run_plan('edit')
        d=Deck(out/'talk.pptx');root=xml(d.d[d.order[2]])
        self.assertEqual(len(allx(root,'.//a:tbl')),1)
        self.assertNotIn('shorter median time',text(root))
        self.assertEqual(len(d.related(d.order[2],'notesSlide')),1)
    def test_12_corrupt_evidence(self):
        out=self.run_plan()
        ev=read(out/'evidence.json')
        ev[1]['sources'][0]['quote']='invented'
        save(out/'evidence.json',ev)
        with self.assertRaises(ValueError):audit(out)
    def test_13_identifier_type(self):
        save(self.base/'case.json',dict(case_id=0,output_contract=['case_id','claim']))
        save(self.base/'result.json',dict(case_id='0',claim='x'))
        with self.assertRaises(ValueError):check_case(self.base/'case.json',self.base)
    def test_14_hard_page_count(self):
        self.c['exact_slides']=5;self.reject('exact slide count')
    def test_15_small_font(self):
        self.s['points']['0']=9;self.reject('font size')
    def test_16_replace_samples(self):
        self.run_plan()
        self.c.update(base='trial/talk.pptx',replace_samples=True)
        self.c['slides']=self.c['slides'][:2]
        d=Deck(self.run_plan('replaced')/'talk.pptx')
        self.assertEqual(len(d.order),2)
        self.assertFalse(any(k.startswith('ppt/slides/slide') and b'Finned' in v for k,v in d.d.items()))
    def test_17_wrong_table(self):
        self.s['slots']['1'][1]='Table 9 reports the medians.'
        self.reject('uncited')
    def test_18_pdf(self):
        try:from reportlab.pdfgen import canvas
        except ImportError:self.skipTest('optional reportlab')
        p=self.base/'bench.pdf'
        pdf=canvas.Canvas(str(p),pagesize=(480,300))
        pdf.drawString(48,252,'Table 1. Median cooling time in matched bench runs')
        pdf.drawString(48,202,'Plain sleeve 12 min')
        pdf.drawString(48,162,'Finned sleeve 9 min')
        pdf.drawString(48,108,'The median was lower with the finned sleeve.')
        pdf.save()
        self.s['evidence'][0].update(source='bench.pdf',page=1)
        self.s['slots']['2']=dict(crop=[.05,.05,.96,.74],ref=0,alt='Table 1. Cooling time')
        out=self.run_plan()
        d=Deck(out/'talk.pptx')
        self.assertEqual(len(d.related(d.order[2],'image')),1)
        self.s['slots']['2']['crop'][0]=-1
        with self.assertRaisesRegex(ValueError,'bad crop'):self.run_plan('bad')
if __name__=='__main__':
    BASE=Path(sys.argv.pop(1))
    unittest.main()
