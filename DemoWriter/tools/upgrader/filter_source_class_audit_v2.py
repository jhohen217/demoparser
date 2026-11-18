"""Admit an existing source-weapon-class domain without filtering pose errors.

Dense observation can expose the known one-frame equip-clock disagreement.
Keep the complete raw audit. Select by original source handle/class only,
require every retained identity to match, and prove that no pair eligible for
the already-declared class-specific seam screen was removed or changed.
"""
import argparse
import collections
import hashlib
import json
from pathlib import Path

from .current_capture_2000938 import destination_dockcase_v1 as io
from .numeric_report_io_v1 import document
from .native_label_seam_screen_v1 import boundary_rows


def select_source_class(audit,name):
    classes={row['wire_handle']:row['class_name']for row in audit['observed_weapon_classes']}
    io.require(name in classes.values(),'Declared class absent from exact source handle catalog')
    selected=[];excluded=collections.Counter()
    for row in audit['rows']:
        source=row['source_active_weapon_wire_handle']
        io.require(source in classes,'Original source handle has no exact class binding')
        if classes[source]==name:selected.append(row)
        else:excluded[classes[source]]+=1
    io.require(selected and all(row['source_active_weapon_matches']for row in selected),
               'Every retained source-class identity must match;no mismatch filtering is allowed')
    return selected,dict(excluded)


def eligible_signature(audit,rules,starts):
    rows=[row for row in boundary_rows(audit,rules,starts)if row['group']is not None]
    return len(rows),hashlib.sha256(json.dumps(rows,sort_keys=True,separators=(',',':')).encode()).hexdigest().upper()


def main(argv=None):
    p=argparse.ArgumentParser(description=__doc__,allow_abbrev=False)
    p.add_argument('--audit',type=Path,required=True);p.add_argument('--design',type=Path,required=True)
    p.add_argument('--training-name',choices=['aim','low_aim','independent_control'],required=True);p.add_argument('--out',type=Path,required=True)
    a=p.parse_args(argv);ar,audit=document(a.audit);dr,design=io.document(a.design)
    io.require(a.out.is_absolute()and a.out.is_relative_to(io.SCRATCH)and not a.out.exists(),'Fresh Dockcase domain audit required')
    io.ordinary_path(a.out.parent,(io.SCRATCH,));entry=design['independent_control']if a.training_name=='independent_control'else next(row for row in design['training']if row['name']==a.training_name)
    selected,excluded=select_source_class(audit,design['eligibility']['weapon_class'])
    result=dict(audit,rows=selected,producer=io.pin(__file__),accepted_frames=len(selected),
        unique_labels=len({row['demo_label']for row in selected}),
        excluded_observation_frames=audit['total_observation_frames']-len(selected),
        identity_offset_scores={'0':{'match':len(selected)}})
    result.pop('presentation_label_offset_scores',None)
    before=eligible_signature(audit,design['eligibility'],entry['starts'])
    # Source motion outside this class can still supply angle-jump lookback.
    # The time-screen successor must therefore use the pinned full raw audit
    # for eligibility context, not recompute it on the restricted row list.
    admitted={(row['demo_label'],row['client_frame'])for row in selected};first={}
    for row in audit['rows']:first.setdefault(row['demo_label'],row)
    for row in boundary_rows(audit,design['eligibility'],entry['starts']):
        if row['group']is None:continue
        for label in (row['previous_demo_label'],row['demo_label']):
            source_row=first[label]
            io.require((label,source_row['client_frame'])in admitted,
                       'An originally eligible pose was removed;domain restriction is not admitted')
    result['source_domain_filter']=dict(producer=io.pin(__file__),full_scope_audit=ar,design=dr,
        allowed_source_class=design['eligibility']['weapon_class'],excluded_by_source_class=excluded,
        raw_scope_source_mismatches=sum(not row['source_active_weapon_matches']for row in audit['rows']),
        retained_source_mismatches=0,selection_uses_identity_match_flag=False,selection_uses_pose_error=False,
        original_eligible_pairs=before[0],eligible_pair_content_sha256=before[1],all_original_eligible_pairs_unchanged=True,
        eligibility_context_requires_full_scope_audit=True,
        scope='Class-specific reference calibration only. The complete raw audit retains equip-clock disagreements outside this source class. No general source/client/body clock alignment is inferred.')
    io.require(io.pin(a.audit)==ar and io.pin(a.design)==dr,'Domain audit inputs changed')
    with a.out.open('x',encoding='utf8',newline='')as f:json.dump(result,f,indent=2);f.write('\n')
    print(json.dumps(dict(report=io.pin(a.out),frames=len(selected),excluded=excluded,eligible_pairs=before[0])))


if __name__=='__main__':main()
