"""Preserve V8 drafts; explicit three-body NoimageV9 prerequisite."""
import hashlib
from pathlib import Path
HERE=Path(__file__).resolve().parent
NOIMAGE8='307EE5C79FE6734293606944C6B9672B4DC0C21780AD281CE15489DC312AB0D4'
NOIMAGE9='9C98DC3BC3D4547DAF4142773AEC457176A167F2E7BD44AED0AEC23452363DDF'
def sha(p):return hashlib.sha256(p.read_bytes()).hexdigest().upper()
def transform_pose(s):
    return s.replace('run_corrected_combined_noimage_14188_v8.py','run_corrected_combined_noimage_14188_v9.py').replace(NOIMAGE8,NOIMAGE9).replace('Frozen NoimageV8','Frozen NoimageV9').replace('binding_v8_api','binding_v9_api').replace('corrected-combined-noimage-run.14188.v8','corrected-combined-noimage-run.14188.v9').replace('explicit V8 contract','explicit V9 contract').replace('Binding V8 source','Binding V9 source').replace('corrected-combined-context-pose-plan.14188.v8','corrected-combined-context-pose-plan.14188.v9').replace('corrected-combined-context-pose-run.14188.v8','corrected-combined-context-pose-run.14188.v9')
def main():
    old=HERE/'run_corrected_combined_exact_pose_14188_v8.py';new=HERE/'run_corrected_combined_exact_pose_14188_v9.py'
    with new.open('x',encoding='utf-8') as f:f.write(transform_pose(old.read_text()))
    metric=HERE/'audit_named_weapon_attachment_14188_v2.py'
    with metric.open('x',encoding='utf-8') as f:f.write((HERE/'audit_named_weapon_attachment_14188_v1.py').read_text().replace('attachment-model-orders-14188-v2.json','attachment-model-orders-14188-v3.json'))
    source=(HERE/'run_named_weapon_attachment_14188_v2.py').read_text().replace('run_corrected_combined_exact_pose_14188_v8.py','run_corrected_combined_exact_pose_14188_v9.py').replace(sha(old),sha(new)).replace(NOIMAGE8,NOIMAGE9).replace('audit_named_weapon_attachment_14188_v1.py','audit_named_weapon_attachment_14188_v2.py').replace('attachment-model-orders-14188-v2.json','attachment-model-orders-14188-v3.json').replace('named-weapon-attachment-plan.14188.v2','named-weapon-attachment-plan.14188.v3').replace('named-weapon-attachment-run.14188.v2','named-weapon-attachment-run.14188.v3')
    with (HERE/'run_named_weapon_attachment_14188_v3.py').open('x',encoding='utf-8') as f:f.write(source)
    source=(HERE/'export_context_recipe_inputs_14188_v3.py').read_text().replace('run_corrected_combined_exact_pose_14188_v8.py','run_corrected_combined_exact_pose_14188_v9.py').replace(sha(old),sha(new)).replace('pose-v8-candidate-recipe-export.v3','pose-v9-candidate-recipe-export.v4')
    with (HERE/'export_context_recipe_inputs_14188_v4.py').open('x',encoding='utf-8') as f:f.write(source)
if __name__=='__main__':main()
