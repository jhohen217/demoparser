"""Transport-version admission only; strict startup/capture/closure preserved."""
import hashlib
from pathlib import Path
HERE=Path(__file__).resolve().parent
def sha(p):return hashlib.sha256(p.read_bytes()).hexdigest().upper()
def main():
    old_pose=HERE/'run_corrected_combined_exact_pose_14188_v10.py';assert sha(old_pose)=='BD296CD40D1A790EF1F3C182B723D1AE69119A84C9969D913DDA7437D099D79F'
    old_attach=HERE/'run_named_weapon_attachment_14188_v5.py';assert sha(old_attach)=='62C4E1C88BF6A903ED1DCFDB98A77086EFF471804E0C6790E694AA0138ED32D8'
    new_noimage='1BB2718F0B0CCB1179C86E64E2FAFA6D8DBBC9CFA80BE855845079AA201B2C27';assert sha(HERE/'run_corrected_combined_noimage_14188_v11.py')==new_noimage
    t=old_pose.read_text().replace('run_corrected_combined_noimage_14188_v10.py','run_corrected_combined_noimage_14188_v11.py').replace('binding_v10_api','binding_v11_api').replace('A79E8EE0A995F651B0A91FFEA8F105F74C0141EBC8C1244A1720C01C464D1BC5',new_noimage).replace('Frozen NoimageV10','Frozen NoimageV11').replace('corrected-combined-noimage-run.14188.v10','corrected-combined-noimage-run.14188.v11').replace('explicit V10 contract','explicit V11 contract').replace('Binding V10 source','Binding V11 source').replace('corrected-combined-context-pose-plan.14188.v10','corrected-combined-context-pose-plan.14188.v11').replace('corrected-combined-context-pose-run.14188.v10','corrected-combined-context-pose-run.14188.v11')
    t=t.replace("    p['pins'][str(parent_v6)]=sha(parent_v6)","    p['pins'][str(parent_v6)]=sha(parent_v6)\n    parent_v10=HERE/'run_corrected_combined_exact_pose_14188_v10.py';require(sha(parent_v10)=='BD296CD40D1A790EF1F3C182B723D1AE69119A84C9969D913DDA7437D099D79F','Frozen PoseV10 changed');p['pins'][str(parent_v10)]=sha(parent_v10)")
    new_pose=HERE/'run_corrected_combined_exact_pose_14188_v11.py'
    with new_pose.open('x') as f:f.write(t)
    t=old_attach.read_text().replace('run_corrected_combined_exact_pose_14188_v10.py','run_corrected_combined_exact_pose_14188_v11.py').replace('BD296CD40D1A790EF1F3C182B723D1AE69119A84C9969D913DDA7437D099D79F',sha(new_pose)).replace('A79E8EE0A995F651B0A91FFEA8F105F74C0141EBC8C1244A1720C01C464D1BC5',new_noimage).replace('named-weapon-attachment-plan.14188.v5','named-weapon-attachment-plan.14188.v6').replace('named-weapon-attachment-run.14188.v5','named-weapon-attachment-run.14188.v6')
    t=t.replace("    pins[str(original)]=sha(original)","    pins[str(original)]=sha(original)\n    previous_admission=HERE/'run_named_weapon_attachment_14188_v5.py';require(sha(previous_admission)=='62C4E1C88BF6A903ED1DCFDB98A77086EFF471804E0C6790E694AA0138ED32D8','Frozen Attachment5 changed');pins[str(previous_admission)]=sha(previous_admission)")
    with (HERE/'run_named_weapon_attachment_14188_v6.py').open('x') as f:f.write(t)
    print('Pose11',sha(new_pose));print('Attachment6',sha(HERE/'run_named_weapon_attachment_14188_v6.py'))
if __name__=='__main__':main()
