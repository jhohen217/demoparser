"""Observe reload starts from dense source fields, including eventless auto-reload."""


def reload_edges(samples):
    result=[];previous=None;last_tick=None
    for sample in samples:
        tick=sample['tick'];state=sample['source']['m_bInReload']
        if type(tick) is not int or tick<0 or type(state) is not bool:
            raise ValueError('Typed original reload field and tick required')
        if last_tick is not None and tick!=last_tick+1:
            raise ValueError('A reload edge needs consecutive source snapshots')
        if previous is False and state:
            result.append(dict(tick=tick,kind='reload',origin='source_m_bInReload_rising_edge',
                               original_event_required=False))
        previous,last_tick=state,tick
    return result


def merge_reload_intents(event_actions,edges):
    actions=dict(event_actions);inferred=[]
    for edge in edges:
        tick=edge['tick']
        if tick in actions:
            if actions[tick]!='reload':raise ValueError('Same-tick fire/reload ordering needs source command phase')
        else:actions[tick]='reload';inferred.append(edge)
    return actions,inferred


def recorded_reload_observations(samples):
    """Keep gaps explicit instead of assigning an unobserved command tick."""
    chunks=[];chunk=[];gaps=[]
    for sample in samples:
        if chunk:
            before=chunk[-1]
            if sample['tick']<=before['tick']:raise ValueError('Chronological source snapshots required')
            if sample['tick']!=before['tick']+1:
                gaps.append(dict(previous_tick=before['tick'],next_tick=sample['tick'],
                    previous_reload=before['source']['m_bInReload'],
                    next_reload=sample['source']['m_bInReload'],
                    unobserved_reload_start=(before['source']['m_bInReload'] is False
                                            and sample['source']['m_bInReload'] is True)))
                chunks.append(chunk);chunk=[]
        chunk.append(sample)
    if chunk:chunks.append(chunk)
    return dict(starts=[edge for group in chunks for edge in reload_edges(group)],snapshot_gaps=gaps)
