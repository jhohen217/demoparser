"""CPU-only additive builder; copies frozen, reviewed graceful closure verbatim."""
import hashlib
from pathlib import Path
HERE=Path(__file__).resolve().parent
def build():
    parent=HERE/'run_corrected_combined_exact_pose_14188_v6.py';s=parent.read_text()
    begin=s.index('        if attempted and (out/\'session.json\').exists():');end=s.index('    if failure:raise failure',begin)
    block=s[begin:end].replace("write(out/'pose-validation-receipt.json',receipt)","write(out/'attachment-validation-receipt.json',receipt)")
    p=HERE/'run_named_weapon_attachment_14188_v1.py';v=p.read_text();marker='        # CLOSURE_BLOCK inserted verbatim from frozen PoseV6 by the additive builder.\n        pass\n';assert v.count(marker)==1
    p.write_text(v.replace(marker,block))
if __name__=='__main__':build()
