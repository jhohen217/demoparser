"""Re-read compiled graph/clip payloads used by the existing body builder.

Checks actual VPK payload CRC/SHA, not just directory or archive identity.
Prior parsed metadata can transfer only for exact compiled content. The one
already-audited 2000945 root change is explicit. No payloads are extracted.
"""
import hashlib
import json
from pathlib import Path

from ..current_capture_2000938 import destination_dockcase_v1 as io
from ..weapon_model_resources_v1 import vpk_entries,read_vpk_entry


def main():
    output=io.SCRATCH/'body-animation-assets-2000947-v1.json'
    io.require(not output.exists(),'Fresh current asset qualification output required')
    previous_ref,previous=io.document(io.SCRATCH/'body-animation-assets-2000945-transition-v1.json')
    bank_ref,bank=io.document(previous['old_body_graph_bank']['path'])
    cat_ref,catalog=io.document(previous['old_clip_catalog']['path'])
    io.require(bank_ref==previous['old_body_graph_bank']and cat_ref==previous['old_clip_catalog'],
               'Exact previous graph and clip facts required')
    root_ref,root=io.document(io.SCRATCH/'worldmodel-graph-transition-2000945-v1.json')
    io.require(root['resource_list_unchanged']and root['changes']==[
        dict(path='/m_nodes/67/m_nCrouchWeightNodeIdx',before=64,after=17)],'Reviewed previous root delta required')
    current_bank_ref,current_bank=io.document(root['current_bank']['manifest']['path'])
    io.require(current_bank_ref==root['current_bank']['manifest'],'Current root metadata provenance changed')
    vpk=io.pin(io.GAME/'csgo/pak01_dir.vpk');client=io.pin(io.GAME/'csgo/bin/win64/client.dll')
    io.require(client['sha256']=='9E0FD6AA19A8CB491C45AE5E9CE3D13716892A42C578E0C4911CF9C3FFAA67EE',
               'Reviewed current client required')
    refs=[previous_ref,bank_ref,cat_ref,root_ref,current_bank_ref];expected={}
    for name,value in bank['assets'].items():expected[name]=value['source']
    for ref in catalog['batches']:
        actual,batch=io.document(ref['path']);io.require(actual==ref,'Clip metadata batch changed');refs.append(actual)
        for clip in batch['clips']:
            name=clip['name'];source=clip['source']
            io.require(name not in expected or expected[name]['sha256']==source['sha256'],'Inconsistent old asset identity')
            expected[name]=source
    changes=previous['changed']
    io.require(len(changes)==1 and changes[0]['name']=='animation/graphs/worldmodel/worldmodel.vnmgraph_c'
        and expected[changes[0]['name']]==changes[0]['before'],'Only the audited root substitution is admitted')
    expected[changes[0]['name']]=changes[0]['after']
    io.require(current_bank['assets'][changes[0]['name']]['source']==changes[0]['after'],
               'Audited current root identity differs')
    entries,start=vpk_entries(Path(vpk['path']).read_bytes());digest=hashlib.sha256();total=0
    for name,source in sorted(expected.items()):
        io.require(name in entries,'Current compiled animation is absent: '+name)
        payload,actual=read_vpk_entry(Path(vpk['path']),start,entries[name])
        io.require(actual['sha256']==source['sha256']and actual['crc32']==source['crc32']
            and len(payload)==source['archive_bytes']+source['preload_bytes'],'Compiled animation changed: '+name)
        total+=len(payload);digest.update((name+'\0'+actual['sha256']+'\n').encode())
    io.require(len(expected)==previous['checked_assets']==1048,'Complete previous body/clip set required')
    io.require(all(io.pin(ref['path'])==ref for ref in [*refs,vpk,client]),'Body asset qualification inputs changed')
    report=dict(schema='body-animation-asset-current-equivalence.2000947.v1',producer=io.pin(__file__),
        client=client,current_vpk=vpk,prior_asset_transition=previous_ref,prior_root_transition=root_ref,
        old_graph_bank=bank_ref,old_clip_catalog=cat_ref,clip_batches=catalog['batches'],current_root_bank=current_bank_ref,
        checked_assets=len(expected),exact_payloads=len(expected),compiled_bytes_read=total,
        sorted_name_and_payload_sha256=digest.hexdigest().upper(),
        current_matches_audited_2000945_root=True,parsed_metadata_transfer_by_exact_compiled_identity=True,
        source_payloads_extracted=False,conversion_qualified=False,
        scope='Exact compiled input identity only. Classifier, resource index order, component clocks, source pose accuracy and rendering are separate gates.')
    with output.open('x',encoding='utf8',newline='')as stream:json.dump(report,stream,indent=2);stream.write('\n')
    print(json.dumps(dict(report=io.pin(output),checked_assets=len(expected),compiled_bytes_read=total)))


if __name__=='__main__':main()
