"""Reproduce with python -B compare.py /path/to/previous/clean.py"""
import stress,sys,tempfile,importlib.util,time,statistics
from pathlib import Path
spec=importlib.util.spec_from_file_location("previous",sys.argv[1])
old=importlib.util.module_from_spec(spec)
spec.loader.exec_module(old)
new=stress.m
with tempfile.TemporaryDirectory() as td:
    base=Path(td)
    raw=base/'input.csv'
    raw.write_text('site,year,metric,value,unit\n'+''.join(
        f'{i},2024,C,1000,µg/L\n{i},2024,C,1,mg/L\n{i}b,2024,C,ND,mg/L\n'
        for i in range(1000)),encoding='utf8')
    runs={}
    for m in [old,new]:
        stress.m=m
        passed=[]
        for i in range(1,11):
            d=base/(m.VERSION+'-'+str(i))
            d.mkdir()
            try: stress.test(i,d)
            except (ValueError,KeyError,FileNotFoundError,AssertionError) as e:
                print(m.VERSION,i,type(e).__name__)
            else: passed.append(i)
        print(m.VERSION,'passes',passed)
        runs[m]=[]
    for n in range(4):
        for m in ([old,new] if n%2==0 else [new,old]):
            d=base/(m.VERSION+'run'+str(n))
            d.mkdir()
            start=time.perf_counter()
            m.run(raw,stress.root/'example.json',d)
            runs[m].append(time.perf_counter()-start)
            assert len(m.readcsv(d/'clean.csv')[1])==1000
            assert (d/'hashes.json').read_bytes()==(base/(m.VERSION+'run0')/'hashes.json').read_bytes()
    assert (base/(old.VERSION+'run0')/'clean.csv').read_bytes()==(base/(new.VERSION+'run0')/'clean.csv').read_bytes()
    for m in runs: print(m.VERSION,'median seconds',round(statistics.median(runs[m]),3))
    print('Identical clean files across versions and stable manifests within versions')
