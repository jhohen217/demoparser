def admit_query_worker(binding,r):
    require(r['pins'].get(str(simple.FAST_GUARD))==simple.FAST_GUARD_SHA and r['pins'].get(str(simple.WORKER_EXE))==sha(simple.WORKER_EXE),'Binding exact query backend inputs absent')
    files=[Path(binding).parent/'ownership-query-worker-installed.json',Path(binding).parent/'ownership-query-worker-exit.json']
    require(all(p.is_file() for p in files),'Binding worker installation/exit evidence absent')
    installed,closed=[json.loads(p.read_text()) for p in files]
    require(installed.get('adapter')=='fast-owned-session-guard.14188.v2' and installed.get('session_assert_owned_body_replaced') is False and installed.get('one_fixed_cim_query_only') is True and installed.get('owner_checks_weakened') is False,'Binding original owner checks replaced or weakened')
    require(installed.get('powershell5_worker_path')==str(simple.WORKER_EXE.resolve()) and installed.get('worker_executable_sha256')==sha(simple.WORKER_EXE) and installed.get('adapter_sha256')==simple.FAST_GUARD_SHA,'Binding worker source/executable differs')
    pid=installed.get('powershell_worker_pid');require(type(pid) is int and pid>0 and type(closed.get('pid')) is int and closed['pid']==pid,'Binding worker exit identity differs')
    require(closed.get('backend_identity_verified') is True and closed.get('inherited_queries_restored') is True and closed.get('session_guard_method_unchanged') is True,'Binding owner-query restoration failed')
    require('socket_close_error' in closed and type(closed.get('exit_code')) is int and closed['exit_code']==0 and closed.get('normal_stdin_eof') is True and closed.get('socket_close_error') is None and not any(k.endswith('_error') and v is not None for k,v in closed.items()),'Binding query worker did not retire normally')
    return {str(p):sha(p) for p in files}
