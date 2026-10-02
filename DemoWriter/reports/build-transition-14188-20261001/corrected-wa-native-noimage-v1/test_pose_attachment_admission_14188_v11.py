"""Actual admission reused for explicit frozen transport successor; no native."""
import types,unittest
from pathlib import Path
HERE=Path(__file__).resolve().parent;p=HERE/'test_pose_attachment_admission_14188_v10.py'
t=p.read_text().replace('run_corrected_combined_exact_pose_14188_v10.py','run_corrected_combined_exact_pose_14188_v11.py').replace('corrected-combined-noimage-run.14188.v10','corrected-combined-noimage-run.14188.v11').replace('explicit V10','explicit V11').replace('corrected-combined-context-pose-run.14188.v10','corrected-combined-context-pose-run.14188.v11').replace('run_named_weapon_attachment_14188_v5.py','run_named_weapon_attachment_14188_v6.py').replace('named-weapon-attachment-run.14188.v5','named-weapon-attachment-run.14188.v6').replace('build_pose_attachment_admission_14188_v10.py','build_pose_attachment_admission_14188_v11.py')
# Compare execute against its actual previous version, never against itself.
t=t.replace("old=(HERE/'run_corrected_combined_exact_pose_14188_v9.py')","old=(HERE/'run_corrected_combined_exact_pose_14188_v10.py')").replace(".replace('corrected-combined-context-pose-run.14188.v9','corrected-combined-context-pose-run.14188.v11')",".replace('corrected-combined-context-pose-run.14188.v10','corrected-combined-context-pose-run.14188.v11')")
t=t.replace("old=(HERE/'run_named_weapon_attachment_14188_v4.py')","old=(HERE/'run_named_weapon_attachment_14188_v5.py')").replace(".replace('named-weapon-attachment-run.14188.v4','named-weapon-attachment-run.14188.v6')",".replace('named-weapon-attachment-run.14188.v5','named-weapon-attachment-run.14188.v6')")
module=types.ModuleType('actual_eleven_admission');module.__file__=str(p);exec(compile(t,str(p),'exec'),module.__dict__)
class Admission(module.Admission):
    def test_v10_cannot_masquerade(self):
        with self.assertRaisesRegex(ValueError,'explicit V11'):self.run_case(lambda r:r.update(schema='corrected-combined-noimage-run.14188.v10'))
if __name__=='__main__':unittest.main(verbosity=2)
