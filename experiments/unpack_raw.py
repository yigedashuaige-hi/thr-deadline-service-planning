"""Stream raw records or selected case prefixes from the release chunks."""
import argparse,gzip,json,lzma,subprocess,threading,tarfile,shutil
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1]
def main():
 p=argparse.ArgumentParser();p.add_argument('--output',type=Path,required=True);p.add_argument('--prefix',default='');p.add_argument('--e1-base',type=int);a=p.parse_args();a.output.mkdir(parents=True,exist_ok=False)
 prefixes=(a.prefix,)
 if a.e1_base is not None:
  from e1_public.runner import jobs
  prefixes=tuple(f'e1/main/{i:04d}/' for i,j in enumerate(jobs('main')) if j['base']==a.e1_base)
  if not prefixes:raise ValueError('Unknown E1 main base')
 parts=sorted((ROOT/'data/raw').glob('records.tar.zst.part-*'))
 expected=json.loads((ROOT/'data/raw/CONTENTS.json').read_text())['parts'];assert len(parts)==expected
 proc=subprocess.Popen(['zstd','-q','-d','--long=27','-c'],stdin=subprocess.PIPE,stdout=subprocess.PIPE)
 def feed():
  try:
   for part in parts:
    with part.open('rb') as f:shutil.copyfileobj(f,proc.stdin)
  finally:proc.stdin.close()
 thread=threading.Thread(target=feed);thread.start();n=0
 with tarfile.open(fileobj=proc.stdout,mode='r|') as tar:
  for m in tar:
   if not m.isfile() or not m.name.startswith(prefixes):continue
   rel=Path(m.name);assert not rel.is_absolute() and '..' not in rel.parts
   # Re-compress large logical payloads on extraction; JSON remains directly readable.
   out=a.output/rel;out.parent.mkdir(parents=True,exist_ok=True);source=tar.extractfile(m)
   if out.suffix=='.pkl':
    out=out.with_suffix('.pkl.gz')
    with gzip.open(out,'xb',compresslevel=1) as f:shutil.copyfileobj(source,f)
   elif out.suffix=='.jsonl':
    out=out.with_suffix('.jsonl.gz')
    with gzip.open(out,'xb',compresslevel=1) as f:shutil.copyfileobj(source,f)
   else:
    with out.open('xb') as f:shutil.copyfileobj(source,f)
   n+=1
 thread.join();assert proc.wait()==0;print('Extracted',n,'records')
if __name__=='__main__':main()
