import unittest

from .prove_source_weapon_sequence_v1 import finished_draw_seed
from .test_viewmodel_draw_builder_v1 import resources


def fixture():
    _,g,clip=resources()
    g=dict(m_skeleton=g['m_skeleton'],m_resources=['draw'],m_nodes=[
        dict(_class='CNmStateNode::CDefinition',m_nNodeIdx=0,
            m_bUseActualElapsedTimeInStateForTimedEvents=False,m_timedRemainingEvents=[
                dict(m_ID='WPN_ACTION_COMPLETE',m_comparisionOperator='LessThanEqual',m_flTimeValueSeconds=.1)]),
        dict(_class='CNmClipNode::CDefinition',m_nNodeIdx=1,m_nDataSlotIdx=0,m_flSpeedMultiplier=1,
            m_nStartSyncEventOffset=0,m_nResetTimeValueNodeIdx=-1,m_nPlayInReverseValueNodeIdx=-1)],
        m_nodePaths=['actions/Actions/SM/Deploying','actions/Actions/SM/Deploying/Clip'])
    class Bank:
        def weapon(self,name):return {},g,{'draw':clip}
    return Bank(),dict(m_flWeaponGameplayAnimStateTimestamp=735/64,m_nDeployTick=677,m_bInReload=False)


class FinishedDrawSeedTests(unittest.TestCase):
    def test_original_completion_and_deploy_clocks_reconstruct_transition_without_pose_bytes(self):
        bank,state=fixture()
        self.assertEqual(finished_draw_seed(bank,'weapon_usp_silencer',state,
            dict(tick=582,recorded_server_tick=740),1/64,[],dict(tick=519)),520)

    def test_reload_or_intervening_action_cannot_be_mislabelled_a_finished_draw(self):
        for events,deploy in (([dict(tick=550)],677),([],678)):
            bank,state=fixture();state['m_nDeployTick']=deploy
            with self.assertRaises(ValueError):
                finished_draw_seed(bank,'weapon_usp_silencer',state,
                    dict(tick=582,recorded_server_tick=740),1/64,events,dict(tick=519))


if __name__=='__main__':unittest.main()
