"""Resolve viewmodel sync keys through installed graph definitions.

Keys are node indices, not weapon ordinals. Follow the actual weapon_type
entry comparisons and referenced-graph slots; no hand-written weapon list is
needed. Compound conditions are reported for a later explicit selection rule.
"""


def weapon_branches(graph):
    nodes = graph['m_nodes']
    paths = graph['m_nodePaths']
    parameters = graph['m_controlParameterIDs']
    resources = graph['m_resources']
    if len(nodes) != len(paths) or any(node['m_nNodeIdx'] != i for i, node in enumerate(nodes)):
        raise ValueError('Ordered graph node identities and paths required')
    slots = {}
    for slot in graph['m_referencedGraphSlots']:
        index, resource = slot['m_nNodeIdx'], slot['m_dataSlotIdx']
        if index in slots or not 0 <= index < len(nodes) or not 0 <= resource < len(resources):
            raise ValueError('Unique bounded referenced graph resource slots required')
        slots[index] = resources[resource]

    result, unresolved = {}, []
    for machine in nodes:
        if machine['_class'] != 'CNmStateMachineNode::CDefinition':
            continue
        for state in machine['m_stateDefinitions']:
            condition_index = state['m_nEntryConditionNodeIdx']
            if not 0 <= condition_index < len(nodes):
                continue
            condition = nodes[condition_index]
            if condition['_class'] != 'CNmIDComparisonNode::CDefinition':
                continue
            parameter = condition['m_nInputValueNodeIdx']
            if not 0 <= parameter < len(parameters) or parameters[parameter] != 'weapon_type':
                continue
            if condition['m_comparison'] != 'Matches':
                unresolved.append(dict(condition=condition_index, reason='Non-matching weapon comparison'))
                continue
            state_index = state['m_nStateNodeIdx']
            if not 0 <= state_index < len(nodes):
                raise ValueError('State node lies outside its compiled graph')
            selected = nodes[state_index]
            if selected['_class'] != 'CNmStateNode::CDefinition':
                raise ValueError('State definition does not select a state node')
            child_index = selected['m_nChildNodeIdx']
            if not 0 <= child_index < len(nodes):
                raise ValueError('Weapon child lies outside its compiled graph')
            child = nodes[child_index]
            if child['_class'] != 'CNmReferencedGraphNode::CDefinition' or child_index not in slots:
                unresolved.append(dict(condition=condition_index, state=state_index,
                                       weapons=condition['m_comparisionIDs'],
                                       reason='Weapon state requires a compound graph selection'))
                continue
            for weapon in condition['m_comparisionIDs']:
                entry = dict(weapon=weapon, node_key=child_index, node_path=paths[child_index],
                             graph_resource=slots[child_index], state_node=state_index,
                             condition_node=condition_index)
                if weapon in result:
                    raise ValueError('Ambiguous weapon graph selection: ' + weapon)
                result[weapon] = entry
    if not result:
        raise ValueError('No direct weapon_type graph selections found')
    return dict(weapons=result, unresolved=unresolved)


def layer_records(graph):
    """Expose real unsynchronized layer keys; activity is selected separately."""
    result = []
    for i, node in enumerate(graph['m_nodes']):
        if node['_class'] != 'CNmLayerBlendNode::CDefinition':
            continue
        if node['m_nNodeIdx'] != i:
            raise ValueError('Layer node index differs from its graph position')
        layers = [dict(index=j, input_node=layer['m_nInputNodeIdx'],
                       state_machine_layer=layer['m_bIsStateMachineLayer'])
                  for j, layer in enumerate(node['m_layerDefinition']) if not layer['m_bIsSynchronized']]
        if layers:
            result.append(dict(node_key=i, path=graph['m_nodePaths'][i], layers=layers))
    return result
