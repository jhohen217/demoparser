"""Read current shipped landing clips to bound source-context history.

No historical resource-order/profile is admitted for the current client. The
actual current VPK directory selects each named compiled clip, whose metadata
is read through the existing bounded VRF helper without extracted clip files.
"""
import argparse
import json
import math
from pathlib import Path

from .current_capture_2000938 import destination_dockcase_v1 as io
from .weapon_model_resources_v1 import vpk_entries,read_vpk_entry
from .clip_metadata_stream_v1 import export_batch

NAMES=['animation/anims/world/shared/jump_additive_land'+suffix+'.vnmclip_c'
       for suffix in ('','_pistol','_rifle')]


def main(argv=None):
    p=argparse.ArgumentParser(description=__doc__,allow_abbrev=False)
    p.add_argument('--out',type=Path,required=True);a=p.parse_args(argv)
    io.require(a.out.is_absolute()and a.out.is_relative_to(io.SCRATCH)and not a.out.exists(),'Fresh Dockcase landing context profile required')
    io.ordinary_path(a.out.parent,(io.SCRATCH,))
    catalog_ref,catalog=io.document(io.SCRATCH/'body-clip-event-catalog-2000943-v1/catalog.json')
    exporter=Path(catalog['exporter']['path']);exporter_ref=io.pin(exporter)
    io.require(exporter_ref==catalog['exporter'],'Qualified bounded clip metadata helper changed')
    library=Path(catalog['libraries'][0]['path']).parent
    libraries=[io.opened(library/name,roots=(library,))[0]for name in ('ValveResourceFormat.dll','ValveKeyValue.dll')]
    vpk=io.GAME/'csgo/pak01_dir.vpk';vr=io.pin(vpk);entries,start=vpk_entries(vpk.read_bytes())
    inputs=[];requests=[]
    for name in NAMES:
        io.require(name in entries,'Current landing clip absent from current directory')
        raw,proof=read_vpk_entry(vpk,start,entries[name]);requests.append((name,raw));inputs.append(proof)
    rows=export_batch(requests,exporter=exporter,vrf_library=library)
    for row,proof in zip(rows,inputs):
        row['source']=proof
        io.require(row['metadata']['m_bIsAdditive']and row['metadata']['m_flDuration']>0,
                   'Current positive-duration landing additive metadata required')
    duration=max(row['metadata']['m_flDuration']for row in rows)
    interval=1/64;clip_ticks=math.ceil(duration/interval)
    result=dict(schema='source-landing-context-profile.v1',producer=io.pin(__file__),vpk=vr,
        metadata_reader=io.pin(Path(__file__).with_name('clip_metadata_stream_v1.py')),exporter=exporter_ref,libraries=libraries,
        helper_catalog_provenance=catalog_ref,clips=rows,maximum_duration_seconds=duration,
        declared_server_interval=interval,clip_duration_ceiling_ticks=clip_ticks,
        publication_margin_ticks=1,lookback_server_ticks=clip_ticks+1,
        bound_reason='Ceiling of the longest currently shipped landing additive duration,plus one source-publication interval. This is a context coverage bound,not an asserted clip start,frame time,seam limit or inferred physics contact.',
        historical_resource_indices_used=False,pose_outcomes_used=False,seam_thresholds_changed=False,
        native_pose_accuracy_qualified=False,conversion_qualified=False)
    io.require(io.pin(vpk)==vr and io.pin(exporter)==exporter_ref and
        all(io.opened(ref['path'],roots=(library,))[0]==ref for ref in libraries),'Current clip metadata inputs changed')
    with a.out.open('x',encoding='utf8',newline='')as f:json.dump(result,f,indent=2);f.write('\n')
    print(json.dumps(dict(report=io.pin(a.out),maximum_duration_seconds=duration,lookback_server_ticks=clip_ticks+1)))


if __name__=='__main__':main()
