"""Include the suffix's in-place vector scale in the machine-code oracle.

V1's refusal at0x848bf0 is retained. This admits the actual direct scalar helper,
not a Python replacement, so cache extrapolation runs its native instructions.
"""
from .recoil_evaluator_x64_oracle_2000947_v1 import Oracle as PreviousOracle
from .port.port_client_static import cfg
from .current_capture_2000938 import destination_dockcase_v1 as io


class Oracle(PreviousOracle):
    def __init__(self, client):
        super().__init__(client)
        instructions, external = cfg(self.image, 0x848bf0)
        io.require(not external and all(ins.mnemonic != 'call' for ins in instructions),
                   'Complete direct in-place vector scaling helper required')
        self.allowed.update(ins.address for ins in instructions)
