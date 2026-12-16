"""Adversarial checks on actual generated files; Python >=3.10."""
from test_export import unittest,tempfile,Path,save,ROOT,run
from preflight import eps

class Stress(unittest.TestCase):
    def setUp(self):
        tmp=tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.d=Path(tmp.name)
        self.addCleanup(self.close)
    def close(self):
        import matplotlib.pyplot as plt
        plt.close('all')
    def make(self,fmt='TIFF',extra='',**kw):
        p=self.d/'plot.py'
        p.write_text((ROOT/'example.py').read_text(encoding='utf8').replace('    return f',
            '    '+extra+'\n    return f'),encoding='utf8')
        c=dict(format=fmt,file_name='test.'+fmt.lower(),width_mm=101.6,height_mm=76.2,**kw)
        save(self.d/'r.json',c)
        r=run(self.d/'r.json',p,self.d/'out')
        self.assertEqual(r['all_pass'],all(x['pass'] for x in r['checks'].values()))
        return r
    def test_01_real_clip(self):
        r=self.make(extra="f.text(1.2,.6,'OUTSIDE')",allow_layout=False)
        self.assertIn('OUTSIDE',r['checks']['text_outside']['measured'])
        self.assertFalse(r['all_pass'])
    def test_02_glyph(self):
        r=self.make(extra="ax.set_title('Detector \\U0010ffff')")
        self.assertFalse(r['checks']['missing_glyphs']['pass'])
    def test_03_alpha(self):
        r=self.make('EPS',extra='ax.lines[0].set_alpha(.35)')
        self.assertFalse(r['checks']['alpha_preservation']['pass'])
    def test_04_native(self):
        r=self.make(extra='ax.imshow([[0,1],[1,0]],extent=[1,3,2,5])',dpi=300)
        self.assertFalse(r['checks']['source_sampling_ppi']['pass'])
    def test_05_pdf_type3(self):
        r=self.make('PDF',forbid_type3=True)
        self.assertTrue(r['checks']['forbid_type3']['pass'],r['measurements'])
    def test_06_eps_font(self):
        r=self.make('EPS',fonts_embedded=True)
        p=self.d/'out'/r['file_name']
        self.assertTrue(r['all_pass'])
        import re
        data=re.sub(rb'/FontName\s+/\S+',b'/FontName /OtherFont',p.read_bytes())
        p.write_bytes(data)
        try: measurement,_=eps(p)
        except Exception as exc:
            import subprocess
            if not isinstance(exc,subprocess.CalledProcessError): raise
        else: self.assertFalse(measurement['fonts_embedded'])
    def test_07_grayscale(self):
        r=self.make(color_space='grayscale',compression='ZIP',resolution_dpi=200,bits_per_sample=8)
        self.assertTrue(r['all_pass'],r['checks'])
        self.assertEqual(r['measurements']['pixels'],[800,600])
    def test_08_font_fallback(self):
        with self.assertLogs('matplotlib.font_manager',level='WARNING'):
            r=self.make(font_family='MissingFontForTest987')
        self.assertIn('DejaVu Sans',r['checks']['font_family']['measured'])
        self.assertFalse(r['checks']['font_family']['pass'])
    def test_09_mixed(self):
        r=self.make('PDF',extra='ax.imshow([[1,0],[0,1]])',allow_raster=False)
        self.assertGreater(r['measurements']['images'],0)
        self.assertEqual(r['checks']['allow_raster']['measured'],True)
        self.assertFalse(r['all_pass'])
    def test_10_uncertain(self):
        r=self.make(new_unmeasured_limit=31)
        self.assertFalse(r['all_pass'])
        self.assertIsNone(r['checks']['new_unmeasured_limit']['measured'])

class Variants(unittest.TestCase):
    setUp,close,make=Stress.setUp,Stress.close,Stress.make
    def good(self,*args,**kw):
        r=self.make(*args,**kw)
        self.assertTrue(r['all_pass'],{k:v for k,v in r['checks'].items() if not v['pass']})
        return r['measurements']
    def test_01_cmyk(self):
        m=self.good(color_mode='CMYK',compression='packbits')
        self.assertEqual(m['samples_per_pixel'],4)
    def test_02_dpi600(self):
        m=self.good(dpi=600,compression='none')
        self.assertEqual(m['pixels'],[2400,1800])
    def test_03_transparent(self):
        self.good(color_mode='RGBA',transparent=True)
    def test_04_raster_font(self):
        self.good(font_family='DejaVu Sans',min_font_size_pt=9)
    def test_05_pdf_image(self):
        m=self.good('PDF',extra="ax.imshow([[1,0],[0,1]],interpolation='nearest')",allow_raster=True)
        self.assertGreater(min(m['image_ppi']),295)
    def test_06_pdf_symbols(self):
        self.good('PDF',extra="ax.set_title('ΔT − β (μK)')",required_text=['ΔT','β','μK'],color_mode='RGB')
    def test_07_eps_line(self):
        self.good('EPS',extra='ax.lines[0].set_linewidth(.12)',min_line_width_pt=.7,color_mode='RGB')
    def test_08_external_legend(self):
        self.good('PDF',extra="ax.legend(['Control'],loc='upper left',bbox_to_anchor=(1,1),framealpha=1)",required_text=['Control'])
    def test_09_alpha_pdf(self):
        self.good('PDF',extra="ax.fill_between([1,2,3],[2,5,3],alpha=.35)",transparent=True)
    def test_10_opaque_pdf(self):
        self.good('PDF',min_line_width_pt=.7,transparent=False,allow_raster=False,forbid_type3=True)

if __name__=='__main__': unittest.main()
