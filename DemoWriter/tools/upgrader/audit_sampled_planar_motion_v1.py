"""Separate exact scene XYZ sampling, applied XY and unapplied Z modelling.

The source snapshot/cache checks remain full3D and bit-exact. Planar grouping
also requires every applied physical XY to match exactly. Physical XYZ errors
remain recorded and unqualified; none is fitted, subtracted or used as input.
"""
import json
from pathlib import Path
import struct

from .current_capture_2000938 import destination_dockcase_v1 as io
from .demo_file_io_v1 import pin_demo
from .audit_sampled_root_motion_v1 import catalog,checked_rows


def checked_domains(rows,raw_rows,xyz_refusals):
    channel_refusals=[r for r in xyz_refusals if not all(p['bit_exact']for p in r['source_snapshots'])or
                      (r['cache_applicable']and r['cache_hex']!=r['prediction']['position_hex'])]
    planar_refusals=[];residuals=[]
    for row,raw in zip(rows,raw_rows,strict=True):
        physical=struct.pack('<3f',*raw['pawn_root']).hex();equal=row['position_hex'][:16]==physical[:16]
        row['applied_root_xy_bit_exact']=equal
        if not equal:planar_refusals.append(dict(label=row['label'],client_frame=row['client_frame'],source_hex=row['position_hex'],physical_hex=physical))
        if row['position_hex']!=physical:
            residuals.append(dict(label=row['label'],client_frame=row['client_frame'],source_hex=row['position_hex'],physical_hex=physical,
                difference=[a-b for a,b in zip(raw['pawn_root'],row['position'])]))
    return channel_refusals,planar_refusals,residuals


def audit_loaded(audit_ref,audit,native,phase_ref,prefix,tools,channel):
    io.require(prefix.is_absolute()and prefix.is_relative_to(io.SCRATCH),'Dockcase planar motion audit required')
    path=Path(str(prefix)+'.json');io.require(not path.exists(),'Fresh planar source proof required');io.ordinary_path(path.parent,(io.SCRATCH,))
    values,proof=catalog(audit,native,prefix,tools);rows,counts,xyz_refusals=checked_rows(audit,native,values)
    channel_refusals,planar_refusals,residuals=checked_domains(rows,audit['rows'],xyz_refusals)
    counts.update(applied_planar_checks=len(rows),applied_planar_exact=len(rows)-len(planar_refusals),physical_xyz_mismatches=len(residuals))
    tools.check_unchanged();io.require(pin_demo(audit['source']['path'])==audit['source'],'Original source changed')
    result=dict(schema='source-sampled-planar-scene-origin-audit.v1',producer=io.pin(__file__),
        source_audit_producer=io.pin(Path(__file__).with_name('audit_sampled_root_motion_v1.py')),
        sampler_producer=io.pin(Path(__file__).with_name('source_scene_origin_v1.py')),motion=audit_ref,phase=phase_ref,
        observation=audit['observation'],source=audit['source'],candidate=audit['candidate'],channel=channel,catalog=values,
        catalog_proof=proof,tools=tools.receipt(),rows=rows,counts=counts,
        source_channel_refusals=channel_refusals,applied_planar_refusals=planar_refusals,physical_xyz_mismatches=residuals,
        source_origin_channel_qualified=not channel_refusals,source_planar_motion_qualified=not channel_refusals and not planar_refusals,
        full_applied_physical_root_xyz_qualified=not xyz_refusals,
        physical_z_offsets_fitted_or_subtracted=False,all_rows_retained=True,native_positions_used_as_input=False,
        groups_or_thresholds_changed=False,graph_generation_clock_qualified=False,conversion_qualified=False,promoted=False)
    with path.open('x',encoding='utf8',newline='')as f:json.dump(result,f,indent=2,allow_nan=False);f.write('\n')
    return io.pin(path),result
