"""Select an exact spectator target using console controls and read-only witnesses."""
from ..current_capture_2000938 import destination_dockcase_v1 as io


def follow(send,read,observe,*,player,mode,wire,trace=None,controller_index=None):
    use_controller=player and player[0].isdigit() and controller_index is not None
    if use_controller:
        io.require(type(controller_index)is int and 1<=controller_index<=64,'Source controller slot required')
    command='spec_player '+str(controller_index)if use_controller else'spec_player "'+player+'"'
    send(command);read(.1)
    send('spec_mode '+str(mode));read(.1)
    # Numeric-prefix names can be interpreted as player indices by spec_player.
    # The source plan has ten players. Cycle a bounded ten times and retain the
    # same exact-generation witness requirement instead of guessing an index.
    for steps in range(11):
        for _ in range(30 if steps==0 else 5):
            read(.1);witness=observe()
            if trace is not None:trace.append(dict(player=player,mode=mode,expected_wire=wire,cycle_steps=steps,witness=witness))
            if witness.get('mode')==mode and witness.get('target_wire_handle')==wire:
                return dict(method=('source_controller_slot'if use_controller else'name')if steps==0 else'verified_spec_next',cycle_steps=steps,witness=witness)
            if witness.get('target_wire_handle')==wire and witness.get('mode')!=mode:
                send('spec_mode '+str(mode));read(.1)
        if steps<10:
            send('spec_next');read(.1)
    raise ValueError('Followed player did not settle to the selected pawn after ten verified cycles')
