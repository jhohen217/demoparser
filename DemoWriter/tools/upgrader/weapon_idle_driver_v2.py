"""Select a reviewed weapon idle driver for the installed client bytes."""

from functools import lru_cache
from pathlib import Path

from .current_capture_2000938 import destination_dockcase_v1 as io
from .weapon_idle_driver_2000943_v1 import CLIENT_SHA as LEGACY_SHA, driver_profile as legacy_driver


PROFILE = Path(__file__).with_name('profiles')/'weapon_idle_driver_2000948.json'


@lru_cache(maxsize=1)
def driver_profile():
    client = io.pin(io.GAME/'csgo/bin/win64/client.dll')
    if client['sha256'] == LEGACY_SHA:
        return legacy_driver()
    ref, document = io.document(PROFILE)
    io.require(document['schema'] == 'weapon-idle-driver-static.2000948.v1'
               and document['client'] == document['profile']['client'] == client,
               'Weapon idle driver requires a reviewed installed client')
    return dict(document['profile'], static_proof=ref)
