"""Replay sealed text edits against separately pinned parents; check by default."""
import argparse,hashlib,json
from pathlib import Path
def digest(b):return hashlib.sha256(b).hexdigest().upper()
def reconstruct(row):
    base=Path(row['parent']).read_bytes()
    if digest(base)!=row['parent_sha256']:raise ValueError('Parent changed')
    lines=base.decode('utf-8').splitlines(keepends=True);out=[];position=0
    for edit in row['edits']:
        start,end=edit['start'],edit['end']
        if not position<=start<=end<=len(lines):raise ValueError('Overlapping/out-of-range edit')
        out.extend(lines[position:start]);out.extend(edit['replacement']);position=end
    out.extend(lines[position:]);result=''.join(out).encode('utf-8')
    if digest(result)!=row['successor_sha256']:raise ValueError('Reconstructed bytes differ')
    return result
def main():
    p=argparse.ArgumentParser();p.add_argument('--spec',type=Path,required=True);p.add_argument('--out-directory',type=Path);a=p.parse_args()
    rows=json.loads(a.spec.read_text())['files'];results=[(r,reconstruct(r)) for r in rows]
    if a.out_directory:
        a.out_directory.mkdir()
        for r,b in results:
            with (a.out_directory/Path(r['successor']).name).open('xb') as f:f.write(b)
    else:
        for r,b in results:
            if Path(r['successor']).read_bytes()!=b:raise ValueError('Canonical successor differs')
    print(json.dumps({'byte_reproduction_passed':True,'files':len(results),'native_execution':False}))
if __name__=='__main__':main()
