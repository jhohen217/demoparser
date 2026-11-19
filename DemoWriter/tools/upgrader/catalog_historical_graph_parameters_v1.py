"""Recover named legacy graph parameters from a retained historical VPK.

Typed parameter handles are not SourceTV array slots. The retained provider is
July2025,not the December2024 source build; this catalog does not bridge either
boundary or reconstruct the graph state machine.
"""
import argparse
import collections
import hashlib
import json
from pathlib import Path
import subprocess
import zlib
from .current_capture_2000938 import destination_dockcase_v1 as io
from . import numeric_evidence_destination_2000947_v1 as large
from .dockcase_output_path_v1 import fresh_directory
from .weapon_model_resources_v1 import vpk_entries


def validate_manager(manager):
    io.require(manager['_class']=='CAnimParameterManagerUpdater','Complete legacy parameter manager required')
    parameters=manager['m_parameters'];handles=manager['m_indexToHandle']
    names=manager['m_nameToIndexMap'];ids=manager['m_idToIndexMap']
    io.require(len(parameters)==len(handles)==len(names)==len(ids),'All parameter cross-maps required')
    idmap={v['key']['m_id']:v['value']for v in ids}
    io.require(len(idmap)==len(ids)and len({(h['m_type'],h['m_index'])for h in handles})==len(handles),'Unique IDs/typed handles required')
    for index,param in enumerate(parameters):
        io.require(names[param['m_name']]==index and idmap[param['m_id']['m_id']]==index,'Parameter name/ID/index maps disagree')
    return [dict(parameter_index=i,typed_handle=handles[i],**param)for i,param in enumerate(parameters)]


def main(argv=None):
    p=argparse.ArgumentParser(description=__doc__,allow_abbrev=False)
    for name in('vpk','exporter','vrf-library','out'):p.add_argument('--'+name,type=Path,required=True)
    a=p.parse_args(argv);fresh_directory(a.out)
    io.ordinary_path(a.vpk,(io.SCRATCH,));vrf=a.vrf_library
    index=io.pin(a.vpk);exporter=io.pin(a.exporter)
    libraries=[io.opened(vrf/name,roots=(vrf,))[0]for name in('ValveResourceFormat.dll','ValveKeyValue.dll')]
    entries,start=vpk_entries(a.vpk.read_bytes());a.out.mkdir();rows=[];archives={}
    for team in('ct','t'):
        name=f'characters/models/shared/animgraphs/player_{team}.vanmgrph_c';entry=entries[name]
        io.require(entry['archive']!=0x7fff and entry['length']+len(entry['preload'])<1024**2,'One bounded external graph required')
        archive=a.vpk.with_name(f"pak01_{entry['archive']:03d}.vpk")
        archive_ref=archives.setdefault(str(archive),large.pin(archive))
        with archive.open('rb')as stream:
            stream.seek(entry['offset']);raw=entry['preload']+stream.read(entry['length'])
        io.require(len(raw)==entry['length']+len(entry['preload'])and zlib.crc32(raw)&0xffffffff==entry['crc'],'Historical graph CRC differs')
        compiled=a.out/f'player_{team}.vanmgrph_c';compiled.write_bytes(raw)
        done=subprocess.run(['dotnet',str(a.exporter),str(vrf),str(compiled)],capture_output=True,timeout=60)
        io.require(done.returncode==0 and not done.stderr and len(done.stdout)<=1024**2,'Complete bounded legacy parameter export required')
        manager=json.loads(done.stdout,object_pairs_hook=io.unique_pairs);parameters=validate_manager(manager)
        metadata=a.out/f'player_{team}-parameters.json';metadata.write_bytes(done.stdout)
        selected=[v for v in parameters if any(k in v['m_name'].lower()for k in('move','speed','strafe','accel','run','jump','ladder'))]
        rows.append(dict(team=team,logical_path=name,archive=archive_ref,entry={k:v for k,v in entry.items()if k!='preload'},
            compiled=io.pin(compiled),metadata=io.pin(metadata),parameters=len(parameters),parameter_type_counts=dict(collections.Counter(h['m_type']for h in manager['m_indexToHandle'])),
            named_motion_parameters=selected,all_parameter_cross_maps_exact=True))
    for ref in archives.values():io.require(large.pin(ref['path'])==ref,'Historical archive changed')
    io.require(io.pin(a.vpk)==index and io.pin(a.exporter)==exporter,'Index/exporter changed')
    for ref in libraries:io.require(io.opened(ref['path'],roots=(vrf,))[0]==ref,'VRF changed')
    steam=a.vpk.parent/'steam.inf';steam_ref=io.pin(steam)
    result=dict(schema='historical-player-graph-parameter-catalog.v1',producer=io.pin(__file__),index=index,provider_steam_inf=steam_ref,
        provider_version_text=steam.read_text(encoding='utf8'),exporter=exporter,vrf_libraries=libraries,graphs=rows,
        exporter_sources=[io.pin(Path(__file__).parent/'legacy_graph_parameters_vrf_v1'/name)for name in('Program.cs','LegacyGraphParameters.csproj')],
        scope='Complete CT/T parameter definitions and name/ID/typed-handle cross-maps only; not graph execution or SourceTV serialization layout.',
        important_boundary='m_indexToHandle supplies a typed parameter handle,not a proven m_PredFloatVariables wire index. NeverNetwork parameters remain explicitly excluded from claimed observed inputs.',
        original_build_asset_identity_qualified=False,network_slot_mapping_qualified=False,movement_intent_recovered=False,conversion_qualified=False,
        retention='Two small compiled graph inputs and complete parameter-manager metadata reproduce this catalog. Full multi-MB decoded graph/node dumps are unnecessary.')
    out=a.out/'catalog.json'
    with out.open('x',encoding='utf8')as stream:json.dump(result,stream,indent=2)
    print(json.dumps(dict(report=io.pin(out),graphs=[dict(team=r['team'],parameters=r['parameters'],motion=len(r['named_motion_parameters']))for r in rows],retained_bytes=sum(f.stat().st_size for f in a.out.iterdir()))))


if __name__=='__main__':main()
