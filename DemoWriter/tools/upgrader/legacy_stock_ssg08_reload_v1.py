"""Stock SSG 08 reload transitions validated on the installed 2000950 build."""

from .source_gameplay_timestamp_v1 import legacy_reload_start
from .ssg08_timing_clock_v1 import StockSSG08TimingClock


WEAPON = 'weapon_ssg08'
CLIENT = 'AFE9CF1FFD9770831BEDB0E6FC51E3F217B77358B8B537539BA1A1CD38502493'
VPK = 'A5C2E08FF7A93D8EA9C252BFE86E818A35394CB202AC7000B357F99C13C2C33F'
DRAW_AGES = (64, 66, 67)
LEGACY_RULE = {'item': 40, 'reload_lock_seconds': 56 / 15}


def supported(bank, client):
    return getattr(bank, 'ssg08_stock', False) and bank.vpk_ref['sha256'] == VPK and client['sha256'] == CLIENT


def source_reload_stamp(fields, previous, *, server_tick, interval):
    ammo = fields.get('m_iClip1')
    if (type(ammo) is not int or not 0 < ammo < 10 or previous.get('m_iClip1') != ammo
            or previous.get('m_iItemDefinitionIndex') != 40 or fields.get('m_hSequence') != 21
            or fields.get('m_zoomLevel') != 0 or previous.get('m_zoomLevel') != 0
            or fields.get('m_bIsInStealthReload') is True or fields.get('m_bReloadVisuallyComplete') is not False
            or fields.get('m_fLastShotTime') != previous.get('m_fLastShotTime')):
        return None
    return legacy_reload_start(fields, previous, server_tick=server_tick, interval=interval, rule=LEGACY_RULE)


def cancel_draw_return(clock, tick, stamp):
    if (stamp is None or not isinstance(clock, StockSSG08TimingClock) or clock.weapon != WEAPON
            or clock.phase != 'draw_return' or clock.next_tick != tick or clock.terminal_error
            or tick - clock.first not in DRAW_AGES):
        raise ValueError('Reload interrupts an unqualified stock SSG 08 draw transition')
    clock.phase = 'idle'
