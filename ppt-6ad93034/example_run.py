"""Local smoke test only. Never use as a substitute for the provided deck."""
from importlib.metadata import distribution
from pathlib import Path
from shutil import copyfile
import sys
from paper import build,Deck
from review import audit
from sources import read
base=Path(sys.argv[2]) if len(sys.argv)>2 else Path(distribution('python-pptx').locate_file('pptx/templates/default.pptx'))
out=Path(sys.argv[1])
out.mkdir(exist_ok=False,parents=True)
for name in ('example.json','example.txt'):
    copyfile(Path(__file__).with_name(name),out/name)
copyfile(base,out/'base.pptx')
print(build(out/'example.json',out/'demo'))
report,ev=audit(out/'demo')
assert len(ev)==4 and report['seconds']==150
print('Synthetic example only. Render the output before assessing fit.')
