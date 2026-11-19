"""Pure value-selection branch of server setter0x3e1f60, before side effects.

Callers must bind scene parent/owner and exact-generation controller resolution.
An absent recorded field is unknown, not a disabled private noclip flag.
"""
import math
import struct


def actual_move_type(*,network_move_type,parent_has_owner,is_player_pawn,
                     controller_resolved,controller_noclip,move_done_time=None):
    if type(network_move_type)is not int or not 0<=network_move_type<=255:
        raise ValueError('Exact byte movement type required')
    if any(type(v)is not bool for v in(parent_has_owner,is_player_pawn)):
        raise ValueError('Bound parent-owner and pawn predicate required')
    if parent_has_owner:
        if network_move_type==6:
            if type(move_done_time)not in(int,float):raise ValueError('Bound move-done time required for parented type6')
            value=struct.unpack('<f',struct.pack('<f',move_done_time))[0]
            # COMISS 0,time / JB continues for positive or unordered time.
            if not math.isnan(value)and value<=0:return 0
        elif network_move_type!=8:return 0
    if is_player_pawn:
        if type(controller_resolved)is not bool:raise ValueError('Exact-generation controller resolution required')
        if controller_resolved:
            if type(controller_noclip)is not bool:raise ValueError('Private controller noclip flag is unknown')
            if controller_noclip:return 7
    return network_move_type
