"""Resolve a knife deploy clock without guessing between pose-only variants.

The current client owns the actual weighted deploy selector. Timing can be
built independently only when every valid authored choice has one identical
duration/sync signature. Different clocks remain an explicit variant gap.
"""
from .source_action_timing_v1 import selected_clip_nodes


def deploy_profile(graph,clips):
    pairs=list(zip(graph['m_nodePaths'],graph['m_nodes']))
    found=[n for p,n in pairs if p.startswith('actions/Deploying/')
        and n['_class']=='CNmClipNode::CDefinition' and n['m_nDataSlotIdx']>=0]
    if not found or any(n['m_bAllowLooping'] for n in found):
        raise ValueError('Unlooped installed knife deploy clips required')
    choices={}
    for n in found:
        resource,clip=selected_clip_nodes(graph,clips,[n]);choices[resource]=clip
    signature=lambda clip:tuple(clip[k]for k in ('m_skeleton','m_flDuration','m_nNumFrames','m_syncTrack'))
    first=next(iter(choices.values()))
    if first['m_flDuration']<=0 or any(signature(c)!=signature(first)for c in choices.values()):
        raise ValueError('Source knife deploy needs a qualified clip variant with different timing')
    selectors=[]
    if len(choices)>1:
        for label in ('DeployOptions0','DeployOptions1'):
            path='actions/Deploying/SM/'+label+'/Parameterized Clip Selector'
            rows=[n for p,n in pairs if p==path and n['_class']=='CNmParameterizedClipSelectorNode::CDefinition']
            if len(rows)!=1:raise ValueError('Known knife deploy selectors required for timing equivalence')
            node=rows[0];indices=node['m_optionNodeIndices']
            if (graph['m_controlParameterIDs'][node['m_parameterNodeIdx']]!='deploy_variation'
                or node['m_bHasWeightsSet'] and len(node['m_optionWeights'])!=len(indices)):
                raise ValueError('Unresolved knife deploy selector parameter/weights')
            selected=[]
            for index in indices:
                child=graph['m_nodes'][index]
                if child['_class']!='CNmClipNode::CDefinition':raise ValueError('Direct knife deploy options required')
                if child['m_nDataSlotIdx']==-1:
                    if not node['m_bIgnoreInvalidOptions']:raise ValueError('Invalid knife deploy option is not ignored')
                    continue
                resource,clip=selected_clip_nodes(graph,clips,[child]);selected.append(resource)
            if set(selected)!=set(choices):raise ValueError('Knife deploy selectors do not share the same timing choices')
            selectors.append(dict(node=node['m_nNodeIdx'],resources=selected,weights=list(node['m_optionWeights']),
                ignore_invalid=node['m_bIgnoreInvalidOptions']))
    resource=sorted(choices)[0]
    return dict(clip=choices[resource],timing_equivalent_resources=sorted(choices),selectors=selectors,
        representative_resource=resource,clip_choice_resolved=len(choices)==1,pose_choice_not_encoded_in_timing=True)
