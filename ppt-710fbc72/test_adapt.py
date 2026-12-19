"""Reproducible positive and adversarial checks on generated OOXML and real PDFs."""
import unittest, tempfile, json, copy, shutil
from pathlib import Path
from adapt import make, inventory, compile_plan
from package_io import Deck,xml,text,slots
from sources import read,save,sha,pages,verify
from demo import prepare,chart
from lineage import audit_template
from review import audit
from finish import contract
from pptx import Presentation

class Adapt(unittest.TestCase):
    def setUp(self):
        tmp=tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root=Path(tmp.name)/'data'
        self.c=prepare(self.root)
        self.src=self.root/'job.json'
        self.out=self.root/'talk'
        self.result=self.c['slides'][2]

    def go(self):
        save(self.src,self.c)
        return make(self.src,self.out)

    def fails(self,msg):
        with self.assertRaisesRegex(ValueError,msg):self.go()

    def test_01_remapped_ids_and_lineage(self):
        self.go()
        r=read(self.out/'lineage.json')
        self.assertEqual([e['page'] for e in r['pages']],[1,2,3,4])
        self.assertEqual([[q['idx'] for q in e['slots']] for e in r['pages']],[['30','31'],['30','31'],['30','31','32'],['30','31']])
        self.assertTrue(any(s.has_table for s in Presentation(self.out/'talk.pptx').slides[2].shapes))
        self.assertTrue(all(s.has_notes_slide for s in Presentation(self.out/'talk.pptx').slides))
    def test_21_table_can_be_edited(self):
        self.go()
        p=Presentation(self.out/'talk.pptx')
        t=next(s.table for s in p.slides[2].shapes if s.has_table)
        self.assertEqual(t.cell(1,1).text,'12 min')
        t.cell(0,0).text='Sleeve type'
        p.save(self.root/'edit.pptx')
        t=next(s.table for s in Presentation(self.root/'edit.pptx').slides[2].shapes if s.has_table)
        self.assertEqual(t.cell(0,0).text,'Sleeve type')
    def test_22_chart_data(self):
        chart(self.result)
        self.go()
        t=next(s.chart for s in Presentation(self.out/'talk.pptx').slides[2].shapes if s.has_chart)
        self.assertEqual(list(t.series[0].values),[12,9])
    def test_02_bad_forced_layout(self):
        self.result['layout']='slideLayout7.xml'
        self.fails('no safe layout')
    def test_03_bad_value(self):
        self.result['blocks']['2']['table'][1][1]='9 min'
        self.fails('row value')
    def test_04_bad_figure_id(self):
        self.result['blocks']['1'][1]='Table 2 reports the medians.'
        self.fails('uncited')
    def test_05_wrong_page(self):
        self.result['evidence'][0]['page']=1
        self.fails('quote absent')
    def test_06_no_silent_shrink(self):
        self.result['blocks']['1']=['图表证据 '*400]
        self.fails('no safe layout')
    def test_07_time(self):
        self.c['seconds']=100
        self.fails('time budget')
    def test_08_source_coverage(self):
        self.result['from_pages']=[2]
        self.fails('omitted slides')
    def test_09_missing_data(self):
        self.result['blocks']['2']=dict(asset='missing.png',sha256='abc',ref=0,alt='Table 1')
        self.fails('changed asset')
    def test_10_wrong_chart_pair(self):
        chart(self.result)
        self.result['blocks']['2']['chart']['rows'][0]['value']='9'
        self.fails('chart row')
    def test_11_reserved_area(self):
        self.c['rules']={'reserved_pt':[[0,0,960,540]]}
        self.fails('no safe layout')
    def test_12_old_input_drift(self):
        self.go()
        (self.root/'original.pptx').write_bytes(b'changed')
        with self.assertRaisesRegex(ValueError,'source deck drift'):
            audit_template(self.root/'talk.resolved.json',self.out)
    def test_13_reuse_from_actual_slide(self):
        self.result['blocks'].pop('1')
        self.result['reuse']={'1':[3,'1']}
        self.go()
        self.assertIn('Table 1',read(self.out/'evidence.json')[2]['visible'])
    def test_14_report_tamper(self):
        self.go()
        save(self.out/'evidence.json',[])
        with self.assertRaisesRegex(ValueError,'evidence changed'):audit(self.out)
    def test_15_sample_cleanup(self):
        self.c.update(base='original.pptx',replace_samples=True)
        self.c.pop('starting_deck')
        for s in self.c['slides']:s.pop('from_pages')
        self.go()
        d=Deck(self.out/'talk.pptx')
        self.assertEqual(len(d.order),4)
        self.assertFalse(set(d.order)&set(Deck(self.root/'original.pptx').order))
    def test_16_contract(self):
        spec=dict(case_id=1,output_contract=['artifact'])
        for r in [dict(case_id=1),dict(case_id=True,artifact='x')]:
            with self.assertRaises(ValueError):contract(spec,r)
    def test_17_real_pdf_index_crop(self):
        from reportlab.pdfgen.canvas import Canvas
        p=self.root/'article.pdf'
        pdf=Canvas(str(p),pagesize=(600,300))
        pdf.drawString(30,270,'Table 1. Median cooling time in matched bench runs')
        pdf.drawString(30,240,'Plain sleeve 12 min Finned sleeve 9 min')
        pdf.drawString(30,210,'The median was lower with the finned sleeve.')
        pdf.save()
        self.result['evidence'][0].update(source='article.pdf',page=1)
        self.result['blocks']['2']=dict(crop=[.02,.01,.8,.4],ref=0,alt='Table 1. Source excerpt')
        self.go()
        self.assertEqual(read(self.out/'evidence.json')[2]['exhibits'][0]['kind'],'crop')
    def test_18_prevent_last_slide_loss(self):
        self.c['slides'].pop()
        self.fails('exact slide')
    def test_19_nondefault_font_floor(self):
        self.result['sizes']={'0':9}
        self.fails('no safe layout')
    def test_20_order(self):
        self.c['rules']={'preserve_order':True}
        self.c['slides'].reverse()
        self.fails('source order')
if __name__=='__main__':unittest.main()
