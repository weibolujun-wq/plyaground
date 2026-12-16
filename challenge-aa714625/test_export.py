"""Run python -B test_export.py -v in an environment with the listed dependencies."""
from pathlib import Path
import unittest,tempfile,io
from PIL import Image
from export_artwork import run,inputs
from preflight import read,save,inspect_file,tiff

ROOT=Path(__file__).resolve().parent

class Checks(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp=tempfile.TemporaryDirectory()
        cls.addClassCleanup(cls.tmp.cleanup)
        cls.d=Path(cls.tmp.name)
        cls.c=read(ROOT/'example.json')
        cls.report=run(ROOT/'example.json',ROOT/'example.py',cls.d/'base')
        cls.p=cls.d/'base'/cls.c['file_name']

    def test_01_path_escape(self):
        with self.assertRaises(ValueError): inputs(dict(self.c,file_name='../lost.tif'))

    def test_02_false_extension(self):
        with self.assertRaises(ValueError): inputs(dict(self.c,file_name='false.pdf'))

    def test_03_actual_size(self):
        m,_=tiff(self.p)
        self.assertEqual(m['pixels'],[1200,900])
        self.assertTrue(self.report['all_pass'],self.report['checks'])
        self.assertFalse(inspect_file(self.p,dict(self.c,width_mm=110))['checks']['width_mm']['pass'])

    def test_04_changed_dpi(self):
        _,im=tiff(self.p)
        p=self.d/'changed.tif'
        buf=io.BytesIO()
        im.save(buf,format='TIFF',dpi=(150,300))
        p.write_bytes(buf.getvalue())
        self.assertFalse(inspect_file(p,self.c)['checks']['dpi']['pass'])

    def test_05_compression(self):
        self.assertEqual(tiff(self.p)[0]['compression'],'LZW')
        self.assertFalse(inspect_file(self.p,dict(self.c,compression='none'))['checks']['compression']['pass'])

    def test_06_color(self):
        self.assertFalse(inspect_file(self.p,dict(self.c,color_mode='CMYK'))['checks']['color_mode']['pass'])

    def test_07_limit(self):
        self.assertFalse(inspect_file(self.p,dict(self.c,max_file_size_bytes=1))['checks']['max_file_size_bytes']['pass'])

    def test_08_blank_corrupt(self):
        p=self.d/'blank.tif'
        buf=io.BytesIO()
        Image.new('RGB',(80,80),'white').save(buf,format='TIFF',dpi=(300,300))
        p.write_bytes(buf.getvalue())
        self.assertFalse(inspect_file(p,self.c)['checks']['nonblank']['pass'])
        p.write_bytes(b'not an image')
        with self.assertRaises(Exception): inspect_file(p,self.c)

    def vector(self,fmt):
        c=dict(format=fmt,file_name='demo.'+fmt.lower(),vector=True,fonts_embedded=True,width_mm=101.6,height_mm=76.2)
        if fmt=='PDF': c['required_text']=['Detector A']
        req=self.d/(fmt+'.json')
        save(req,c)
        r=run(req,ROOT/'example.py',self.d/fmt)
        self.assertTrue(r['all_pass'],r['checks'])
        self.assertEqual(read(self.d/fmt/'preflight.json')['measurements']['sha256'],r['measurements']['sha256'])

    def test_09_pdf_text_vector(self): self.vector('PDF')
    def test_10_eps_render(self): self.vector('EPS')

if __name__=='__main__': unittest.main()
