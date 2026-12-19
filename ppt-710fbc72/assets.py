"""Only accept images linked to an actual indexed citation; keep the aspect ratio."""
from pathlib import Path
from io import BytesIO
from PIL import Image, ImageOps
from sources import crop, sha, need, norm

def image(block,refs,base):
    k=block['ref']
    need(type(k)==int and 0<=k<len(refs),'bad figure reference')
    e=refs[k]
    need(e.get('label') and norm(e['label']) in norm(e['quote']) and norm(e['label']) in norm(block['alt']),'wrong figure caption')
    if 'crop' in block:return crop(base/e['source'],e['page'],block['crop'])
    p=base/block['asset']
    need(p.is_file() and sha(p.read_bytes())==block['sha256'],'changed asset')
    with Image.open(p) as im:
        need(im.format in ('PNG','JPEG','TIFF') and getattr(im,'n_frames',1)==1,'single image needed')
        pic=ImageOps.exif_transpose(im)
        buf=BytesIO()
        pic.convert('RGBA' if 'A' in pic.getbands() or 'transparency' in pic.info else 'RGB').save(buf,format='PNG')
        return buf.getvalue(),pic.size
