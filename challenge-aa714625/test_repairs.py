import unittest
import stress
from preflight import save
from handoff import verify
from export_artwork import normalize
from composite import blend

class Repairs(unittest.TestCase):
    setUp,close,make=stress.Stress.setUp,stress.Stress.close,stress.Stress.make
    def check(self,case=None):
        return verify(self.d/'r.json',self.d/'plot.py',self.d/'out',case)
    def positive(self,fmt,extra='',**opts):
        r=self.make(fmt,extra,**opts)
        self.assertTrue(r['all_pass'],[k for k,v in r['checks'].items() if not v['pass']])
        self.assertEqual(self.check(),r['measurements']['sha256'])
        return r
    def test_01_eps_legend(self):
        self.positive('EPS',"ax.legend(['Signal'])",vector=True,required_text=['Detector A','Signal (mV)'])
    def test_02_eps_grid(self):
        self.positive('EPS',"ax.grid(alpha=.35)",allow_raster=False,transparent=False)
    def test_03_pdf_legend(self):
        self.positive('PDF',"ax.legend(['Signal'])",transparent=False,fonts_embedded=True)
    def test_04_color(self):
        self.assertEqual(blend((1,0,0,.25),(0,.5,1,1)),(.25,.375,.75,1))
        self.positive('EPS',"ax.set_facecolor('#f2f6fa'); ax.grid(color='#27405c',alpha=.35); ax.legend(['Signal'],loc='upper left')",fonts_embedded=True)
    def test_05_background(self):
        r=self.positive('PDF',transparent=True)
        self.assertTrue(r['measurements']['transparent'])
        self.assertFalse(r['source_diagnostics']['flattening']['requested'])
    def test_06_hidden_overlap(self):
        r=self.make('EPS',"ax.axvspan(1.2,2.4,color='black'); ax.axvspan(1.6,2.8,color='red',alpha=.5)")
        self.assertFalse(r['checks']['alpha_preservation']['pass'])
    def test_07_missing_text(self):
        r=self.make('EPS',required_text=['missing label'])
        self.assertFalse(r['checks']['required_text']['pass'])
    def test_08_wrong_bytes(self):
        r=self.positive('TIFF',dpi=160)
        p=self.d/'out'/r['file_name']
        p.write_bytes(p.read_bytes()+b'!')
        with self.assertRaisesRegex(ValueError,'artwork changed'):self.check()
    def test_09_wrong_report(self):
        r=self.positive('PDF')
        r['checks']['width_mm']['measured']=999
        save(self.d/'out'/'preflight.json',r)
        with self.assertRaisesRegex(ValueError,'re-read'):self.check()
    def test_10_contract(self):
        self.positive('TIFF')
        case=self.d/'case.json'
        result=self.d/'out'/'result.json'
        save(case,dict(case_id=1,output_contract=dict(required=['file_name'])))
        for obj in [dict(case_id=True,file_name='test.tiff'),dict(case_id=1)]:
            save(result,obj)
            with self.assertRaises(ValueError):self.check(case)
        save(result,dict(case_id=1,file_name='test.tiff'))
        self.check(case)
    def test_11_conflicts(self):
        for obj in [dict(transparency='false'),dict(required_text='beta'),dict(dpi=300,resolution_dpi=200)]:
            with self.assertRaises(ValueError):normalize(obj)
    def test_12_new_source(self):
        self.positive('PDF')
        (self.d/'plot.py').write_text('# changed')
        with self.assertRaisesRegex(ValueError,'changed input'):self.check()
    def test_13_no_overwrite(self):
        self.positive('TIFF')
        with self.assertRaises(FileExistsError):self.make('PDF')
    def test_14_local_assets(self):
        (self.d/'label.txt').write_text('Calibration')
        self.positive('PDF',"from pathlib import Path; ax.set_title(Path('label.txt').read_text())",required_text=['Calibration'])
    def test_15_units(self):
        p=self.d/'plot.py'
        p.write_bytes((stress.ROOT/'example.py').read_bytes())
        save(self.d/'r.json',dict(file_name='test.tif',width_cm=8.5,height_pt=144,dpi=300))
        r=stress.run(self.d/'r.json',p,self.d/'out')
        self.assertEqual(r['measurements']['pixels'],[1004,600])
        self.check()
        with self.assertRaises(ValueError):normalize(dict(width_cm=8.5,width_in=8.5))
