"""Bind the native cutoff to retained original helper summary and probe stream.
No inference that an external clock is the callback phase.
"""
import hashlib,json
from pathlib import Path
def require(ok,message):
    if not ok:raise ValueError(message)
def sha(path):return hashlib.sha256(Path(path).read_bytes()).hexdigest().upper()
def admit(summary,raw,public_tick,full_handle,out):
    require(type(public_tick) is int and public_tick>=0 and type(full_handle) is int and 0<full_handle<=0xffffffff,'Invalid requested capture identity')
    require(type(summary) is dict and type(summary.get('capture_id')) is int and summary['capture_id']>0,'Invalid helper capture ID')
    cid=summary['capture_id'];native=summary.get('native_server_tick');target=f'0x{full_handle:08x}'
    require(type(native) is int and -2147483648<=native<=2147483647,'Invalid helper native cutoff')
    require(summary.get('demo_tick')==summary.get('demo_tick_after')==public_tick and summary.get('target_full_handle')==full_handle,'Helper requested public tick/full handle differs')
    require(summary.get('handles')==[target],'Helper returned other target handles')
    for key in ('complete','capture_lifecycle_completed','single_native_server_tick','output_count_equals_bone_count'):
        require(summary.get(key) is True,'Helper capture qualification false: '+key)
    require(summary.get('samples')==1 and summary.get('output_count_mismatches')==[],'Helper exact-target sample count differs')
    scope=summary['paused_scope']
    require(all(type(scope.get(k)) is int and scope[k]==public_tick for k in ('demo_tick','demo_tick_after_probe','demo_tick_after_archive','demo_tick_after_actual')),'Helper public cursor changed during capture')
    require(scope.get('native_server_tick')==native and scope.get('single_native_server_tick') is True,'Helper native paused scope differs')
    require(type(raw) is bytes and raw.endswith(b'\n'),'Incomplete actual raw stream')
    selected=[r for r in map(json.loads,raw.splitlines()) if r.get('capture_id')==cid]
    require(len(selected)==3 and [r.get('kind') for r in selected]==['capture_start','pose','capture_end'],'Actual capture shape differs')
    start,row,end=selected
    require(summary.get('actual_capture_start')==start and summary.get('footer')==end,'Actual raw start/footer differ from helper stdout')
    require(start.get('stop_after_server_tick')==row.get('server_tick')==end.get('stop_after_server_tick')==native,'Actual raw cutoff/callback differ')
    require(start.get('target_full_handle')==end.get('target_full_handle')==target and row.get('entity_handle')==full_handle,'Actual raw full target differs')
    probe=summary['probe'];pid=probe.get('capture_id')
    require(type(pid) is int and pid>0 and pid!=cid and probe.get('complete') is True and probe.get('samples')==1 and probe.get('server_tick')==native,'Helper probe native identity/clock differs')
    path=Path(probe['archive_path']);expected=Path(out)/f'probe-demo-{public_tick}-server-{native}-capture-{pid}.jsonl'
    require(path.is_absolute() and path==expected and path.resolve()==path and path.is_file() and not path.is_symlink(),'Probe archive path differs from private original helper output')
    require(not path.stat().st_file_attributes&0x400 and not path.parent.stat().st_file_attributes&0x400,'Probe reparse path blocked')
    require(sha(path)==probe['archive_sha256'].upper(),'Probe archive hash changed')
    probe_raw=path.read_bytes();require(probe_raw.endswith(b'\n'),'Incomplete probe stream')
    rows=[r for r in map(json.loads,probe_raw.splitlines()) if r.get('capture_id')==pid]
    require(len(rows)==3 and [r.get('kind') for r in rows]==['capture_start','pose','capture_end'],'Probe must contain one closed exact-target native tick')
    a,r,b=rows
    require(a.get('target_full_handle')==b.get('target_full_handle')==target and r.get('entity_handle')==full_handle and r.get('server_tick')==native,'Probe target/native clock differs')
    require(a.get('target_filter_mode')==b.get('target_filter_mode')=='full_handle_exact' and b.get('complete') is True,'Probe exact target not complete')
    for key in ('queued_samples','written_samples','target_samples_queued'):require(type(b.get(key)) is int and b[key]==1,'Probe sample counter differs')
    for key in ('dropped_samples','queue_contention_drops','queue_full_drops','target_unresolved_entities','target_invalid_samples','invalid_samples','write_errors'):
        require(type(b.get(key)) is int and b[key]==0,'Probe loss or invalid samples: '+key)
    require(r.get('identity_metadata_status')=='stable_before_after','Probe callback identity unqualified')
    for key in ('entity_handle','entity_handle_hex','entity_index','entity_serial','entity_ptr','scene','model','bone_order_sha256','bone_count','stage'):
        require(r.get(key)==row.get(key),'Probe and actual target model/identity differ: '+key)
    return {'native_cutoff':native,'summary_capture_id':cid,'probe_capture_id':pid,
        'probe_archive':str(path),'probe_sha256':sha(path),'actual_raw_sha256':hashlib.sha256(raw).hexdigest().upper(),
        'public_tick':public_tick,'full_handle':full_handle,'cutoff_source':'original helper native probe and closed actual pass',
        'external_clock_phase_qualified':False,'physical_acceptance':False}
