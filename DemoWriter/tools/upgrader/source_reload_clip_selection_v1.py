"""Select the compiled partial/empty-mag reload template from source ammo."""
from .source_action_timing_v1 import select_action_clip,selected_clip_nodes


def select_source_reload_clip(graph,clips,*,prefix,ammo_before_reload):
    if (type(ammo_before_reload) is not int or not 0<=ammo_before_reload<=1024
            or prefix not in ('actions/Actions/SM/Reload/SM/Reload0','actions/Actions/SM/Reload/SM/Reload1')):
        raise ValueError('Observed pre-reload ammo and a normal reload stage required')
    candidates=[n for p,n in zip(graph['m_nodePaths'],graph['m_nodes'])
        if p.startswith(prefix+'/') and n['_class']=='CNmClipNode::CDefinition' and n['m_nDataSlotIdx']>=0]
    if len({graph['m_resources'][n['m_nDataSlotIdx']] for n in candidates})==1:
        return select_action_clip(graph,clips,prefix)
    nodes,paths=graph['m_nodes'],graph['m_nodePaths']
    def node(index,kind):
        if (type(index) is not int or not 0<=index<len(nodes)
                or nodes[index]['m_nNodeIdx']!=index or nodes[index]['_class']!=kind):
            raise ValueError('Compiled normal/empty reload selector shape differs')
        return nodes[index]
    found=[n for p,n in zip(paths,nodes) if p==prefix+'/ReloadSelector']
    if len(found)!=1:raise ValueError('Named normal/empty reload selector is absent')
    selector=node(found[0]['m_nNodeIdx'],'CNmClipSelectorNode::CDefinition')
    options,conditions=selector['m_optionNodeIndices'],selector['m_conditionNodeIndices']
    if len(options)!=2 or len(conditions)!=2:raise ValueError('Unknown reload selector options')
    inverse=node(conditions[0],'CNmNotNode::CDefinition')
    empty=node(conditions[1],'CNmFloatComparisonNode::CDefinition')
    param=empty['m_nInputValueNodeIdx'];node(param,'CNmControlParameterFloatNode::CDefinition')
    if (inverse['m_nInputValueNodeIdx']!=conditions[1] or param>=len(graph['m_controlParameterIDs'])
            or graph['m_controlParameterIDs'][param]!='weapon_ammo'
            or empty['m_nComparandValueNodeIdx']!=-1 or empty['m_comparison']!='NearEqual'
            or empty['m_flEpsilon']!=0 or empty['m_flComparisonValue']!=0):
        raise ValueError('Reload choice is not an exact source-ammo zero comparison')
    for index,suffix in zip(options,('partial_mag_reload','empty_mag_reload')):
        node(index,'CNmClipNode::CDefinition')
        if paths[index]!=prefix+'/'+suffix:raise ValueError('Reload option belongs to a different template')
    if {n['m_nNodeIdx'] for n in candidates}!=set(options):
        raise ValueError('Additional reload variants are not source-resolved')
    return selected_clip_nodes(graph,clips,[nodes[options[ammo_before_reload==0]]])
