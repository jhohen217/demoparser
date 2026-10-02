"""Create-only Pose16: actor-key JSON correction and explicit Pose15 lineage."""
import hashlib
from pathlib import Path
HERE=Path(__file__).resolve().parent
PARENT=HERE/'run_corrected_combined_exact_pose_14188_v15.py'
PARENT_SHA='A318D7CD23B8E96EBCFCE6CBA536019F7BB26BFD55A98E3302EAB516E65851B9'
def source():
    raw=PARENT.read_bytes()
    if hashlib.sha256(raw).hexdigest().upper()!=PARENT_SHA:raise ValueError('Frozen Pose15 changed')
    s=raw.decode('utf-8')
    replacements={
        '"""Additive observed two-public-tick geometry: 30 exact poses at1547/1549/1551.':'"""Pose16: JSON-safe actor keys; unchanged30 poses at1547/1549/1551.',
        'corrected-combined-context-pose-plan.14188.v15':'corrected-combined-context-pose-plan.14188.v16',
        'corrected-combined-context-pose-run.14188.v15':'corrected-combined-context-pose-run.14188.v16',
        "p['source_expected'].update({str(t):simple.expected_at(t) for t in (1547,1549,1551)})":"p['source_expected'].update({str(t):{str(k):v for k,v in simple.expected_at(t).items()} for t in (1547,1549,1551)})",
        "    parent_v6=HERE/'run_corrected_combined_exact_pose_14188_v6.py';":"    parent_v15=HERE/'run_corrected_combined_exact_pose_14188_v15.py';require(sha(parent_v15)=='"+PARENT_SHA+"','Frozen Pose15 source changed')\n    parent_v6=HERE/'run_corrected_combined_exact_pose_14188_v6.py';",
        "    p['pins'][str(parent_v6)]=sha(parent_v6)":"    p['pins'][str(parent_v6)]=sha(parent_v6)\n    p['pins'][str(parent_v15)]=sha(parent_v15)"
    }
    for old,new in replacements.items():
        if s.count(old)!=1:raise ValueError('Parent source marker differs: '+old)
        s=s.replace(old,new)
    return s.encode('utf-8')
if __name__=='__main__':
    target=HERE/'run_corrected_combined_exact_pose_14188_v16.py'
    with target.open('xb') as f:f.write(source())
    print(hashlib.sha256(target.read_bytes()).hexdigest().upper())
