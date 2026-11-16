"""Resolve the compiled normal/last-bullet shot template from source ammo.

This validates a small, named selector template; it does not run graph state
machines or infer conditions from nearby native recipe bytes. Scoped rifle
selectors need their own source iron-sight parameter and remain rejected.
"""
from .source_action_timing_v1 import select_action_clip,selected_clip_nodes


def select_source_fire_clip(graph,clips,*,weapon,ammo_after_shot):
    if (not isinstance(weapon,str) or not weapon.startswith('weapon_')
            or type(ammo_after_shot) is not int or not 0<=ammo_after_shot<=1024):
        raise ValueError('Exact source weapon and observed post-shot clip ammo required')
    candidates=[n for p,n in zip(graph['m_nodePaths'],graph['m_nodes'])
        if p.startswith('actions/Attack/') and n['_class']=='CNmClipNode::CDefinition'
        and n['m_nDataSlotIdx']>=0]
    if len({graph['m_resources'][n['m_nDataSlotIdx']] for n in candidates})==1:
        return select_action_clip(graph,clips,'actions/Attack')
    nodes=graph['m_nodes'];params=graph['m_controlParameterIDs'];paths=graph['m_nodePaths']
    def node(index,kind):
        if (type(index) is not int or not 0<=index<len(nodes)
                or nodes[index]['m_nNodeIdx']!=index or nodes[index]['_class']!=kind):
            raise ValueError('Compiled normal/empty-shot selector shape differs')
        return nodes[index]
    def parameter(index,name,kind):
        node(index,kind)
        if not 0<=index<len(params) or params[index]!=name:
            raise ValueError('Shot selector parameter is not source-resolved: '+name)
    def ammo_zero(index):
        n=node(index,'CNmFloatComparisonNode::CDefinition')
        parameter(n['m_nInputValueNodeIdx'],'weapon_ammo','CNmControlParameterFloatNode::CDefinition')
        if (n['m_nComparandValueNodeIdx']!=-1 or n['m_comparison']!='NearEqual'
                or n['m_flEpsilon']!=0 or n['m_flComparisonValue']!=0):
            raise ValueError('Shot selector requires a different source ammo comparison')
    def inverted(index):return node(index,'CNmNotNode::CDefinition')['m_nInputValueNodeIdx']
    def iron_sight_false(index):
        n=node(index,'CNmAndNode::CDefinition')
        if len(n['m_conditionNodeIndices'])!=2:raise ValueError('Unknown iron-sight selector')
        typ,amount=n['m_conditionNodeIndices'];typ=node(typ,'CNmIDComparisonNode::CDefinition')
        parameter(typ['m_nInputValueNodeIdx'],'weapon_type','CNmControlParameterIDNode::CDefinition')
        if typ['m_comparison']!='Matches' or weapon in typ['m_comparisionIDs']:
            raise ValueError('This weapon needs a source-resolved iron-sight amount')
        amount=node(amount,'CNmFloatComparisonNode::CDefinition')
        parameter(amount['m_nInputValueNodeIdx'],'weapon_ironsight_amount','CNmControlParameterFloatNode::CDefinition')
        if (amount['m_nComparandValueNodeIdx']!=-1 or amount['m_comparison']!='GreaterThanEqual'
                or amount['m_flEpsilon']!=0 or amount['m_flComparisonValue']<=0):
            raise ValueError('Unknown iron-sight comparison')
    chosen=[];covered=set()
    for state in ('ATK0','ATK2'):
        prefix='actions/Attack/SM/'+state
        matches=[n for p,n in zip(paths,nodes) if p==prefix+'/Selector']
        if len(matches)!=1:raise ValueError('Named shot selector template is absent')
        selector=node(matches[0]['m_nNodeIdx'],'CNmSelectorNode::CDefinition')
        options,conditions=selector['m_optionNodeIndices'],selector['m_conditionNodeIndices']
        if len(options)!=3 or len(conditions)!=3:raise ValueError('Unknown shot selector options')
        normal=node(conditions[0],'CNmAndNode::CDefinition')['m_conditionNodeIndices']
        empty=node(conditions[2],'CNmAndNode::CDefinition')['m_conditionNodeIndices']
        if len(normal)!=2 or len(empty)!=2:raise ValueError('Unknown shot ammo conjunction')
        iron=conditions[1];iron_sight_false(iron)
        if inverted(normal[0])!=iron or inverted(empty[0])!=iron:
            raise ValueError('Shot options do not share the resolved iron-sight condition')
        ammo_zero(inverted(normal[1]));ammo_zero(empty[1])
        for option,suffix in zip(options,('Shoot','ShootIronsight','ShootLastBullet')):
            clip=node(option,'CNmClipNode::CDefinition')
            if paths[option]!=prefix+'/'+suffix:raise ValueError('Shot clip does not belong to the validated selector')
            if clip['m_nDataSlotIdx']>=0:covered.add(option)
        chosen.append(node(options[2 if ammo_after_shot==0 else 0],'CNmClipNode::CDefinition'))
    if {n['m_nNodeIdx'] for n in candidates}!=covered:
        raise ValueError('Additional shot variants are not covered by the source ammo template')
    return selected_clip_nodes(graph,clips,chosen)
