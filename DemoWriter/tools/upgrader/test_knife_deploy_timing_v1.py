import copy
import unittest

from .knife_deploy_timing_v1 import deploy_profile


def fixture():
    nodes=[];paths=[]
    def append(path,node):
        n=dict(node,m_nNodeIdx=len(nodes));nodes.append(n);paths.append(path);return n
    for label in ('DeployOptions0','DeployOptions1'):
        prefix='actions/Deploying/SM/'+label
        selector=append(prefix+'/Parameterized Clip Selector',dict(_class='CNmParameterizedClipSelectorNode::CDefinition',
            m_parameterNodeIdx=0,m_bHasWeightsSet=True,m_optionWeights=[1,8,1],m_bIgnoreInvalidOptions=True))
        ids=[]
        for i,slot in enumerate((0,1,-1)):
            n=append(prefix+'/deploy'+str(i),dict(_class='CNmClipNode::CDefinition',m_nDataSlotIdx=slot,
                m_flSpeedMultiplier=1,m_nStartSyncEventOffset=0,m_nResetTimeValueNodeIdx=-1,
                m_nPlayInReverseValueNodeIdx=-1,m_bAllowLooping=False));ids.append(n['m_nNodeIdx'])
        selector['m_optionNodeIndices']=ids
    graph=dict(m_nodes=nodes,m_nodePaths=paths,m_controlParameterIDs=['deploy_variation'],
        m_resources=['draw1','draw2'],m_skeleton='viewmodel')
    clip=dict(m_skeleton='viewmodel',m_flDuration=1,m_nNumFrames=31,
        m_syncTrack=dict(m_nStartEventOffset=0,m_syncEvents=[dict(m_startTime=dict(m_flValue=0),m_duration=dict(m_flValue=1))]))
    return graph,{'draw1':clip,'draw2':copy.deepcopy(clip)}


class KnifeDeployTimingTests(unittest.TestCase):
    def test_pose_variants_with_identical_clocks_do_not_claim_a_selected_pose(self):
        graph,clips=fixture();profile=deploy_profile(graph,clips)
        self.assertEqual(profile['timing_equivalent_resources'],['draw1','draw2'])
        self.assertFalse(profile['clip_choice_resolved'])
        self.assertEqual(profile['selectors'][0]['weights'],[1,8,1])

    def test_different_duration_is_a_gap_and_invalid_options_require_authored_skip(self):
        graph,clips=fixture();clips['draw2']['m_flDuration']=1.5
        with self.assertRaisesRegex(ValueError,'different timing'):deploy_profile(graph,clips)
        graph,clips=fixture();graph['m_nodes'][0]['m_bIgnoreInvalidOptions']=False
        with self.assertRaisesRegex(ValueError,'not ignored'):deploy_profile(graph,clips)


if __name__=='__main__':unittest.main()
