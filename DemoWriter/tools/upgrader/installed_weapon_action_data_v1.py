"""Read typed weapon action durations from the installed compiled VData.

VRF output stays in bounded memory. Preserve only resource identities and the
selected scalar fields in reports; never extract or copy a runtime tree.
"""
import subprocess

from .current_capture_2000938 import destination_dockcase_v1 as io
from .weapon_model_resources_v1 import read_vpk_entry
from tools.weapon_zoo.catalog import _root_records,_direct_fields


class WeaponActionData:
    def __init__(self,bank):
        self.bank=bank;self.exporter=bank.library/'Source2Viewer-CLI.exe'
        self.exporter_ref=io.opened(self.exporter,roots=(bank.library,))[0]
        path='scripts/weapons.vdata_c'
        _,payload=read_vpk_entry(bank.vpk,bank.data_start,bank.entries[path])
        done=subprocess.run([str(self.exporter),'-i',str(bank.vpk),'-f',path,'-b','DATA'],
            check=True,capture_output=True,timeout=60)
        io.require(0<len(done.stdout)<=2*1024**2,'Bounded weapon VData metadata required')
        self.values={}
        for name,block in _root_records(done.stdout.decode('utf8')):
            if not name.startswith('weapon_'):continue
            io.require(name not in self.values,'Unique installed weapon root required')
            fields=_direct_fields(block)
            self.values[name]={k:fields[k]for k in ('m_flDisallowAttackAfterReloadStartDuration','m_flDeployDuration',
                'm_nZoomLevels','m_flZoomTime0','m_flZoomTime1','m_flZoomTime2')if k in fields}
        self.source=dict(path=path,**payload)
        self.check_unchanged()

    def get(self,weapon):
        io.require(weapon in self.values,'Installed weapon action data absent: '+weapon)
        return dict(self.values[weapon])

    def check_unchanged(self):
        self.bank.check_unchanged()
        io.require(io.opened(self.exporter,roots=(self.bank.library,))[0]==self.exporter_ref,'Weapon VData exporter changed')

    def receipt(self,weapons):
        self.check_unchanged()
        return dict(producer=io.pin(__file__),vpk=self.bank.vpk_ref,exporter=self.exporter_ref,
            resource=self.source,weapons={w:self.get(w)for w in sorted(set(weapons))},raw_export_retained=False)
