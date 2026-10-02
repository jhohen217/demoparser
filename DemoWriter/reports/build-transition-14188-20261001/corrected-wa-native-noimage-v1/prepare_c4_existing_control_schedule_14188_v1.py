"""CPU evidence package only. Does not prepare a launch plan or control CS2."""
import hashlib,json
from pathlib import Path
HERE=Path(__file__).resolve().parent;ROOT=HERE.parents[2]
def sha(p):return hashlib.sha256(Path(p).read_bytes()).hexdigest().upper()
def pin(p):return {'path':str(p),'sha256':sha(p)}
def write(p,v):
    with p.open('x') as f:json.dump(v,f,indent=2);f.write('\n')
def main():
    out=HERE/'c4-current-control-v1';out.mkdir()
    run=ROOT/'.scratch/ag2-v29-14188-preaction-run-root-v1-wB/run-db0ad14a48';demo=run/'ag2replay_db0ad14a48.dem';result=run/'result.json';inventory=run/'pre-record-inventory-replies.txt'
    csv=ROOT/'.scratch/current-controls-v1/b-syfers-c4-pose.csv';fields=ROOT/'reports/build-transition-14188-20261001/physical-controls-current-v1'
    raw=[result,demo,inventory,csv,*sorted(fields.glob('b-*.txt')),HERE/'attachment-model-orders-14188-v4.json',Path(__file__)]
    model='characters/models/tm_phoenix/tm_phoenix.vmdl';manifest=json.loads((HERE/'attachment-model-orders-14188-v4.json').read_text())
    # Exact path comes from previously current-qualified Phoenix model, not name guessing.
    model=next(x['model'] for x in manifest['models'] if '/tm_phoenix/' in x['model'])
    q={'schema':'current-closed-sourceTV-control.14188.v1','original_result':pin(result),'demo':pin(demo),'inputs':[pin(x) for x in raw],'pose_csv':pin(csv),'inventory':pin(inventory),
       'recorded_actor':{'source_pawn':298,'index':330,'controller_index':15,'name':'Syfers','model':model,'model_resource_id':14379379687539722497,'recorded_pawn_handle':5177674,'recorded_controller_handle':12451855,'native_handle_namespace':'fresh readback required'},
       'active_control':{'public_ticks':[6546,6547,6548],'net_ticks':[15908,15909,15910],'recorded_active_handle':7061648,'recorded_weapon_entity':144,'designer':'weapon_c4','subclass_id':3748345010,'native_inventory_item_definition':49,'allowed_live_item_definitions':[49],'weapon_model':'weapons/models/c4/weapon_c4.vmdl'},
       'runtime_requirements':['Fresh typed controller/pawn reciprocity, full current handles, owner/model/econ, clock and callback brackets are mandatory.','Exact C_C4 RTTI string must be returned by current typed reader; string existence alone is not runtime class proof.'],
       'calibration_scope':'Current exact named root local to animated wpn, three ordinary ticks and two held brackets each; not GPU or universal animation correctness.','native_execution':False}
    proof=out/'closed-current-b-c4-proof.json';write(proof,q)
    schedule={'schema':'named-weapon-attachment-schedule.14188.v2','observer_control_index':330,'mapping_proof':pin(proof),'samples':[
        {'label':'C4control'+str(t),'geometry_key':'PhoenixC4','seek':6545,'steps':list(range(6546,t+1)),'tick':t,'target_index':330,'pawn_model':model,'weapon_model':'weapons/models/c4/weapon_c4.vmdl','active_rtti':'.?AVC_C4@@','item_definition_index':49,'subclass_id':3748345010} for t in [6546,6547,6548]]}
    write(out/'schedule.json',schedule)
    print(json.dumps({'proof':pin(proof),'schedule':pin(out/'schedule.json'),'native_execution':False},indent=2))
if __name__=='__main__':main()
