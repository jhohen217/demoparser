"""Pinned current-client weapon idle driver facts, from static instructions."""
from functools import lru_cache
import struct

from .current_capture_2000938 import destination_dockcase_v1 as io


CLIENT_SHA='99A6720B29D8B477D55F0A2D7FD4333B5DF13F354BA723804E996BEAD1231AA8'
RANGES=dict(parameter_registration=(0x8f829d,0x8f8467),
    event_and_idle_update=(0x90c6f0,0x90cb40),
    timestamp_seed=(0x90daf2,0x90db2d),state_change_guard=(0x90ded4,0x90def5),
    idle_state_entry=(0x90dfbc,0x90e057))


@lru_cache(maxsize=1)
def driver_profile():
    import pefile
    path=io.GAME/'csgo/bin/win64/client.dll';reference=io.pin(path)
    io.require(reference['sha256']==CLIENT_SHA,'Weapon idle driver requires a reviewed client build')
    pe=pefile.PE(str(path),fast_load=True)
    def floating(rva,expected):
        value=struct.unpack('<f',pe.get_data(rva,4))[0]
        io.require(value==expected,'Weapon idle driver constant differs')
        return value
    result=dict(client=reference,minimum_idle_seconds=floating(0x1abfebc,3),
        variation_increment=floating(0x1abfeb4,1),timestamp_rate=floating(0x1abfed4,64),
        timestamp_rounding=floating(0x1abfeb0,.5),class_name='CCS2WeaponGraphController',
        idle_seconds_member=0x2c8,action_reset_binding=0xe0,idle_variation_binding=0x1e8)
    pe.close();return result
