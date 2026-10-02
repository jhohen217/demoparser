"""Offline direct-PE access candidates; no native calls or live memory."""
import argparse,bisect,hashlib,json
from pathlib import Path
import capstone,pefile
ROOT=Path(__file__).resolve().parents[2]
IMAGE=ROOT/'reports/build-transition-14188-20261001/inputs/client_9ddf30d68b8ef666.dll'
SHA='9DDF30D68B8EF66607783D418C4F74A6004CF2104572E6C630625E52C1C1202D'
def main():
    p=argparse.ArgumentParser();p.add_argument('--out',type=Path,required=True);a=p.parse_args();a.out.mkdir()
    raw=IMAGE.read_bytes();assert hashlib.sha256(raw).hexdigest().upper()==SHA
    pe=pefile.PE(data=raw);base=pe.OPTIONAL_HEADER.ImageBase
    functions=sorted((x.struct.BeginAddress,x.struct.EndAddress) for x in pe.DIRECTORY_ENTRY_EXCEPTION)
    starts=[x[0] for x in functions];candidate_functions=set();hits=0
    for section in pe.sections:
        if not section.Characteristics&0x20000000:continue
        data=section.get_data();at=0
        while True:
            at=data.find(bytes.fromhex('74030000'),at)
            if at<0:break
            hits+=1;rva=section.VirtualAddress+at;at+=1;idx=bisect.bisect_right(starts,rva)-1
            if idx>=0 and functions[idx][0]<=rva<functions[idx][1]:candidate_functions.add(functions[idx])
    cs=capstone.Cs(capstone.CS_ARCH_X86,capstone.CS_MODE_64);cs.detail=True;accesses=[]
    assert len(candidate_functions)<1000
    for begin,end in sorted(candidate_functions):
        if end-begin>100000:continue
        rows=list(cs.disasm(pe.get_data(begin,end-begin),base+begin))
        for i,ins in enumerate(rows):
            if not any(o.type==capstone.x86.X86_OP_MEM and o.mem.disp==0x374 for o in ins.operands):continue
            window=rows[max(0,i-3):i+5]
            accesses.append({'function_rva':hex(begin),'function_end_rva':hex(end),'rva':hex(ins.address-base),'mnemonic':ins.mnemonic,'operands':ins.op_str,'bytes':ins.bytes.hex(),
                'context':[{'rva':hex(x.address-base),'mnemonic':x.mnemonic,'operands':x.op_str,'bytes':x.bytes.hex()} for x in window]})
    report={'schema':'eflags-current-direct-PE-access-candidates.v1','image':{'path':str(IMAGE),'sha256':SHA},'field_offset':'0x374','displacement_raw_hits':hits,'candidate_runtime_function_count':len(candidate_functions),'accesses':accesses,
        'limits':'Syntactic displacement candidates only: object type and dirty/cache semantics require function dataflow. No stable projection change admitted.','native_execution':False}
    with (a.out/'report.json').open('x',encoding='utf-8') as f:json.dump(report,f,indent=2);f.write('\n')
    print(json.dumps({'access_count':len(accesses),'report':str(a.out/'report.json')}))
if __name__=='__main__':main()
