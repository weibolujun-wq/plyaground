"""Local counterexamples. No hidden task files are used."""
import unittest
from PIL import Image
import stress
from preflight import read, inspect_file, save, transparent_in_page
from handoff import verify
from contract import verify_result


class Integrity(unittest.TestCase):
    setUp,close,make = stress.Stress.setUp,stress.Stress.close,stress.Stress.make

    def test_hidden_curve(self):
        r = self.make('EPS','ax.lines[0].set_visible(False)',vector=True)
        self.assertEqual(r['checks']['visible_data']['measured'],[0])
        self.assertFalse(r['all_pass'])

    def test_allow_hidden_helper(self):
        r = self.make('PDF','ax.plot([1,2],[3,4],visible=False)')
        self.assertTrue(r['all_pass'])

    def test_labels(self):
        r = self.make('TIFF',"ax.text(.4,.45,'Curve A',transform=ax.transAxes); ax.text(.4,.45,'Curve B',transform=ax.transAxes)")
        self.assertFalse(r['checks']['text_overlap']['pass'])
        self.assertFalse(r['all_pass'])

    def test_separate_labels(self):
        r = self.make('TIFF',"ax.text(.4,.45,'Curve A',transform=ax.transAxes); ax.text(.4,.75,'Curve B',transform=ax.transAxes)")
        self.assertTrue(r['all_pass'])

    def substitute(self,fmt,change,key):
        original = self.make(fmt)
        self.assertTrue(original['all_pass'])
        old = self.d
        self.d = old/'modified'
        self.d.mkdir()
        altered = self.make(fmt,change)
        p = self.d/'out'/altered['file_name']
        fresh = inspect_file(p,read(old/'r.json'),original['source_diagnostics'])
        self.assertFalse(fresh['checks'][key]['pass'])
        self.assertFalse(fresh['all_pass'])

    def test_eps_lost_after_render(self):
        self.substitute('EPS','ax.lines[0].remove()', 'render_match')

    def test_pdf_lost_after_render(self):
        self.substitute('PDF','ax.lines[0].remove()', 'render_match')

    def test_tiff_added_label(self):
        self.substitute('TIFF',"ax.text(.4,.45,'unexpected',transform=ax.transAxes)",'decoded_pixels')

    def test_list_and_file(self):
        self.make('TIFF')
        case = self.d/'case.json'
        path = self.d/'out'/'result.json'
        fields = ['case_id','artifact','status']
        def check(obj):
            save(path,obj)
            verify(self.d/'r.json',self.d/'plot.py',self.d/'out',case)
        for contract in [fields,{'required':fields},{'required_fields':fields}]:
            save(case,dict(case_id='one',output_contract=contract))
            with self.assertRaisesRegex(ValueError,'missing result field'):
                check({'case_id':'one'})
            for name in ['nonexistent.pdf','preflight.json','../test.tiff','/test.tiff',None,'']:
                with self.assertRaises(ValueError):
                    check(dict(case_id='one',artifact=name,status='ok'))
            check(dict(case_id='one',artifact='test.tiff',status='ok',report_path='preflight.json'))

    def test_nested(self):
        spec = dict(case_id=7,output_contract=['artifact'])
        for ref in [{'path':'wrong.pdf'},{'path':'../x.pdf'},{}]:
            with self.assertRaises(ValueError):
                verify_result(spec,dict(case_id=7,artifact=ref),'x.pdf')
        verify_result(spec,dict(case_id=7,artifact={'path':'x.pdf'}),'x.pdf')

    def test_file_map(self):
        spec = dict(case_id=2, output_contract=['files'])
        verify_result(spec,dict(case_id=2,files={'plot':'x.pdf','report':'preflight.json'}),'x.pdf')
        with self.assertRaises(ValueError):
            verify_result(spec,dict(case_id=2,files={'plot':'ghost.pdf'}),'x.pdf')
        verify_result(dict(case_id=2),dict(case_id=2,report_path={'file_name':'preflight.json'}),'x.pdf')

    def test_typed_schema(self):
        spec=dict(case_id=2,output_contract={'type':'object','properties':{'n':{'type':'integer'}},'required':['n']})
        with self.assertRaises(ValueError):
            verify_result(spec,dict(case_id=2,n='1'),'x.pdf')
        verify_result(spec,dict(case_id=2,n=1),'x.pdf')

    def test_fringe(self):
        channel = Image.new('L',(11,21),255)
        channel.putpixel((10,20),128)
        self.assertFalse(transparent_in_page(channel,10.3,20.7))
        self.assertTrue(transparent_in_page(channel,11,21))
        channel.putpixel((4,5),0)
        self.assertTrue(transparent_in_page(channel,10.3,20.7))

