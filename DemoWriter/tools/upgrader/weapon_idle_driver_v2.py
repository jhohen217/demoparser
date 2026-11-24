"""Select a reviewed weapon idle driver for the installed client bytes."""

from functools import lru_cache
from pathlib import Path

from .current_capture_2000938 import destination_dockcase_v1 as io
from .weapon_idle_driver_2000943_v1 import CLIENT_SHA as LEGACY_SHA, driver_profile as legacy_driver


PROFILES = Path(__file__).with_name('profiles')
REVIEWED_BUILDS = {
    '07103341BC9E0AE2C596B2929075C5094CB397D7E370EA00986C720ED72414E1': 2000948,
    'AFE9CF1FFD9770831BEDB0E6FC51E3F217B77358B8B537539BA1A1CD38502493': 2000950,
}


@lru_cache(maxsize=1)
def driver_profile():
    client = io.pin(io.GAME/'csgo/bin/win64/client.dll')
    if client['sha256'] == LEGACY_SHA:
        return legacy_driver()
    build = REVIEWED_BUILDS.get(client['sha256'])
    io.require(build is not None, 'Weapon idle driver requires a reviewed installed client')
    ref, document = io.document(PROFILES/f'weapon_idle_driver_{build}.json')
    io.require(document['schema'] == f'weapon-idle-driver-static.{build}.v1'
               and document['client'] == document['profile']['client'] == client,
               'Weapon idle driver requires a reviewed installed client')
    return dict(document['profile'], static_proof=ref)
