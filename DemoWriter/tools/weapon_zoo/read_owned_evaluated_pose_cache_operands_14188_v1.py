"""Additive, fail-closed cache-pointer diagnostics around the frozen reader.

This wrapper preserves the frozen reader's identity, two-pass, validity and
cache-stability requirements. It records each initial and fresh cache operand
before comparing them so a rejected pass identifies which address/count/mask
changed. It does not retry, waive a mask, or produce acceptance.
"""
from __future__ import annotations
import argparse, json, sys
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[2]))
from tools.weapon_zoo import read_owned_evaluated_pose_cache_14188_v1 as frozen

FROZEN_SHA='D0D615B05576F1BCEAF9D94AFDBBE1C0DD2E19CBCF1974C157253B86A724B73A'

def require(ok,message):
    if not ok: raise ValueError(message)

def cache_pass_with_operands(reader,scene,count,indices):
    read=frozen.base.v4.v2.read_exact; ptr=frozen.base.v4.v2.pointer
    evidence={'schema':'evaluated-cache-pointer-operands.14188.v1','scene':hex(scene),
              'requested_count':count,'required_indices':list(indices),
              'initial':{},'fresh':{},'checks':{},'acceptance':False}
    try:
        initial=evidence['initial']
        count_raw=read(reader,scene+0x1d4,2,'cache count'); initial['count_raw_hex']=count_raw.hex()
        actual=int.from_bytes(count_raw,'little'); initial['count']=actual
        require(actual==count,'Exact cache count differs from shipped order')
        initial['buffer_pointer']=ptr(reader,scene+0x1c0,'evaluated bone buffer')
        initial['buffer_pointer_hex']=hex(initial['buffer_pointer'])
        initial['valid_mask_pointer']=ptr(reader,scene+0x1c8,'evaluated valid mask')
        initial['valid_mask_pointer_hex']=hex(initial['valid_mask_pointer'])
        size=((count+31)//32)*4
        mask_raw=read(reader,initial['valid_mask_pointer'],size,'evaluated valid mask')
        initial['valid_mask_raw_hex']=mask_raw.hex(); valid=int.from_bytes(mask_raw,'little')
        raw={str(i):read(reader,initial['buffer_pointer']+32*i,32,'evaluated bone '+str(i)).hex() for i in indices}
        evidence.update({'count':actual,'buffer':initial['buffer_pointer_hex'],
                         'valid_mask_pointer':initial['valid_mask_pointer_hex'],
                         'valid_mask_raw_hex':mask_raw.hex(),'raw_entries':raw,
                         'all_bones_valid':all((valid>>i)&1 for i in range(count)),
                         'unused_invalid_indices':[i for i in range(count) if i not in indices and not (valid>>i)&1]})
        require(all((valid>>i)&1 for i in indices),'Required evaluated bone validity bit absent')
        evidence['transforms']={i:frozen.matrix_from_raw(bytes.fromhex(h)) for i,h in raw.items()}

        fresh=evidence['fresh']
        fresh_count_raw=read(reader,scene+0x1d4,2,'fresh count'); fresh['count_raw_hex']=fresh_count_raw.hex()
        fresh['count']=int.from_bytes(fresh_count_raw,'little')
        fresh_buffer=ptr(reader,scene+0x1c0,'fresh cache buffer')
        fresh['buffer_pointer']=fresh_buffer; fresh['buffer_pointer_hex']=hex(fresh_buffer)
        fresh_mask=ptr(reader,scene+0x1c8,'fresh valid mask')
        fresh['valid_mask_pointer']=fresh_mask; fresh['valid_mask_pointer_hex']=hex(fresh_mask)
        fresh_bits=read(reader,fresh_mask,size,'fresh valid bits')
        fresh['valid_mask_raw_hex']=fresh_bits.hex()
        evidence['checks']={
            'count_equal':fresh['count']==initial['count']==count,
            'buffer_pointer_equal':fresh_buffer==initial['buffer_pointer'],
            'valid_mask_pointer_equal':fresh_mask==initial['valid_mask_pointer'],
            'valid_mask_bytes_equal':fresh_bits==mask_raw,
        }
        require(all(evidence['checks'].values()),'Cache pointer/count/mask changed')
        return evidence
    except Exception as error:
        error.evaluated_cache_evidence=evidence
        raise

def capture(args):
    require(frozen.sha(frozen.__file__)==FROZEN_SHA,'Frozen evaluated-cache reader changed')
    original=frozen.cache_pass
    frozen.cache_pass=cache_pass_with_operands
    try:
        result=frozen.capture(args)
        result['cache_operand_diagnostic']={'path':str(Path(__file__).resolve()),
                                            'sha256':frozen.sha(__file__),
                                            'frozen_reader_path':str(Path(frozen.__file__).resolve()),
                                            'frozen_reader_sha256':FROZEN_SHA,
                                            'acceptance':False}
        return result
    finally:
        frozen.cache_pass=original

def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--pid',type=int,required=True)
    p.add_argument('--expected-process-start-utc-ticks',type=int,required=True)
    p.add_argument('--owner-token',required=True)
    p.add_argument('--contract',type=Path,required=True)
    p.add_argument('--contract-sha256',required=True)
    p.add_argument('--output',type=Path,required=True)
    args=p.parse_args(); frozen.helper.raw.safe.safe_output(args.output)
    try:
        result=capture(args)
    except Exception as error:
        evidence={'schema':'evaluated-cache-operands-failure.14188.v1',
                  'original_output':str(args.output),'acceptance':False,'measurement_unadmitted':True,
                  'error':{'type':type(error).__name__,'message':str(error)},
                  'frozen_reader_sha256':FROZEN_SHA,'diagnostic_wrapper':str(Path(__file__).resolve()),
                  'diagnostic_wrapper_sha256':frozen.sha(__file__)}
        for key in ('engine_pause_two_pass_evidence','evaluated_pose_cache_evidence','evaluated_cache_evidence'):
            if hasattr(error,key): evidence[key]=getattr(error,key)
        try:
            sidecar=frozen.helper.raw.safe.safe_output(args.output)
            frozen.helper.raw.safe.save_failure(sidecar,frozen.helper.copy(evidence))
        except Exception as retention: print('Cache operand evidence retention failed: '+str(retention),file=sys.stderr)
        raise
    with args.output.open('x',encoding='utf-8') as stream:
        json.dump(result,stream,indent=2,allow_nan=False);stream.write('\n')
    print(json.dumps({'output':str(args.output),'sha256':frozen.sha(args.output),'acceptance':False}))

if __name__=='__main__': main()
