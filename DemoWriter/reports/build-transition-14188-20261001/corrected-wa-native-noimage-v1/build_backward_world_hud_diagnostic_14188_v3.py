"""Create-only diagnostic continuation; immutable executed V2 ancestry."""
import hashlib
from pathlib import Path
HERE=Path(__file__).resolve().parent
PARENT=HERE/'run_backward_world_hud_diagnostic_14188_v2_EXECUTED_96BED.py'
PARENT_SHA='96BED4C4162DA261CBB907D8C20F575BE5411E1DB8D36642927C2FD599AEB506'
OUTPUT=HERE/'run_backward_world_hud_diagnostic_14188_v3.py'
HELPER='''def diagnostic_checks(readback,expected):
    comparison=readback['comparison']
    if comparison['verified'] is not True:
        return {'pass':False,'raw_unqualified_comparison':comparison,
            'scope':'Retained diagnostic observation; no stable-census or presentation qualification',
            'presentation_prerequisites':{'pass':False,'qualified':False,'auditor_invoked':False,
                'reason':'Stable typed census required','raw_unqualified_comparison':comparison}}
    checks=numeric_checks(readback,expected)
    try:
        presentation=load(AUDITOR,'active_presentation_audit').audit(readback)
    except ValueError as error:
        presentation={'pass':False,'qualified':False,'auditor_invoked':True,
            'error_type':type(error).__name__,'error':str(error),
            'scope':'Retained typed presentation-auditor refusal; no presentation qualification'}
        checks['pass']=False
    checks['presentation_prerequisites']=presentation
    return checks

'''
def render():
    assert hashlib.sha256(PARENT.read_bytes()).hexdigest().upper()==PARENT_SHA
    s=PARENT.read_text().replace('owned-backward-world-hud-diagnostic-plan.14188.v2','owned-backward-world-hud-diagnostic-plan.14188.v3').replace('owned-backward-world-hud-diagnostic-run.14188.v2','owned-backward-world-hud-diagnostic-run.14188.v3')
    s=s.replace('def prepare(out,candidate,candidate_sha):\n',f"def prepare(out,candidate,candidate_sha):\n    require(sha(HERE/'{PARENT.name}')=='{PARENT_SHA}','Executed V2 ancestry changed')\n",1)
    marker='    return p\n\ndef collect_backward_schedule'
    assert s.count(marker)==1
    s=s.replace(marker,f"    p['pins'][str(HERE/'{PARENT.name}')]='{PARENT_SHA}'\n    p['presentation_refusals_are_diagnostic_only']=True\n"+marker,1)
    marker='def execute(plan_path,plan_sha):'
    assert s.count(marker)==1;s=s.replace(marker,HELPER+marker,1)
    old="""        checks=numeric_checks(r,plan['source_expected'][str(tick)]) if r['comparison']['verified'] is True else {'pass':False,'raw_unqualified_comparison':r['comparison'],'scope':'Retained diagnostic observation; no stable-census or presentation qualification'}
        presentation=load(AUDITOR,'active_presentation_audit').audit(r)
        checks['presentation_prerequisites']=presentation
"""
    assert s.count(old)==1
    s=s.replace(old,"        checks=diagnostic_checks(r,plan['source_expected'][str(tick)])\n",1)
    return s
if __name__=='__main__':
    with OUTPUT.open('x',encoding='utf-8',newline='\n') as f:f.write(render())
    print(OUTPUT,hashlib.sha256(OUTPUT.read_bytes()).hexdigest().upper())
