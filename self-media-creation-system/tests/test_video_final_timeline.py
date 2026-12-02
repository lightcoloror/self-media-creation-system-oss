"""Synthetic contract tests. Real encoded v7 is checked separately through CLI."""
import copy
from pathlib import Path
import sys
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'scripts'))
import rough_cut_checks as checks
import video_delivery as delivery


class FinalTimelineTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.serial = 0
        self.rough = self.file('rough.mp4', b'synthetic rough')
        self.final = self.file('final.mp4', b'synthetic final')
        probe = lambda path: SimpleNamespace(duration_seconds=3.0 if Path(path).name == 'rough.mp4' else 1.6)
        module = patch.object(delivery, 'vkp_modules', return_value=(None, probe))
        module.start()
        self.addCleanup(module.stop)
        validate = patch.object(checks, '_mvp', return_value=SimpleNamespace(validate_ffmpeg_execution_receipt=lambda receipt: None))
        validate.start()
        self.addCleanup(validate.stop)
        self.basis = self.save(dict(accepted_rough_input=self.rough,
            segments=[dict(start=0,end=3,speed=2,name='Synthetic tempo change',target=0)]))
        self.receipt = self.save(dict(inputs=[dict(artifact=self.rough),dict(artifact=self.basis)],
            command=['ffmpeg','-filter_complex',
                     '[src0]trim=start=0:end=3,setpts=(PTS-STARTPTS)/2[v0];'
                     '[aud0]atrim=start=0:end=3,asetpts=PTS-STARTPTS,atempo=2[a0]']))
        self.clock = dict(schema='self-media.final-timeline.v1',candidate=self.final,source_media=self.rough,
            edit_plan_ref=self.basis,edit_render_receipt_ref=self.receipt,
            timeline=dict(duration_seconds=1.6,trailing_media_padding_seconds=.1,expected_audio=[],
                segments=[dict(id='final-001',source_ref=self.rough,source_start=0,source_end=3,
                               target_start=0.,target_end=1.5,speed=2,purpose='Synthetic tempo change')]))
        self.manifest = dict(edited_media=self.rough,render_chain_refs=[self.receipt],
            render_receipt_ref=self.receipt,final_timeline_ref=self.save(self.clock),
            timeline=dict(duration_seconds=3,segments=[dict(id='rough-001',source_ref=self.rough,source_start=0,
                source_end=3,target_start=0,target_end=3,speed=1,purpose='Synthetic original')],expected_audio=[]))

    def file(self,name,data):
        path=self.root/name
        path.write_bytes(data)
        return checks.ref(path)

    def save(self,data):
        self.serial+=1
        path=self.root/f'proof-{self.serial}.json'
        checks.write_new(path,data)
        return checks.ref(path)

    def test_separate_rough_and_final_clocks_and_padding(self):
        self.assertEqual(delivery.timeline(self.manifest)['duration_seconds'],3)
        self.assertEqual(delivery.final_timeline(self.manifest,self.final)['duration_seconds'],1.6)
        self.assertEqual(self.manifest['timeline']['segments'][0]['speed'],1)

    def test_missing_final_map_cannot_use_rough_duration(self):
        self.manifest.pop('final_timeline_ref')
        with self.assertRaisesRegex(ValueError,'timeline_duration_mismatch'):
            delivery.final_timeline(self.manifest,self.final)

    def test_changed_video_cannot_reuse_final_map(self):
        changed=self.file('other.mp4',b'another version')
        with self.assertRaisesRegex(ValueError,'media_or_source_changed'):
            delivery.final_timeline(self.manifest,changed)

    def test_changed_edit_speed_and_map_are_rejected(self):
        self.clock['timeline']['segments'][0]['speed']=1.9
        self.manifest['final_timeline_ref']=self.save(self.clock)
        with self.assertRaisesRegex(ValueError,'disagrees_with_edit_plan'):
            delivery.final_timeline(self.manifest,self.final)

    def test_edit_receipt_must_belong_to_current_render_chain(self):
        self.manifest['render_chain_refs']=[]
        self.manifest['render_receipt_ref']=None
        with self.assertRaisesRegex(ValueError,'not_in_current_render_chain'):
            delivery.final_timeline(self.manifest,self.final)

    def test_undeclared_tail_padding_is_rejected(self):
        self.clock['timeline'].pop('trailing_media_padding_seconds')
        self.manifest['final_timeline_ref']=self.save(self.clock)
        with self.assertRaisesRegex(ValueError,'timeline_tail_unmapped'):
            delivery.final_timeline(self.manifest,self.final)

    def test_wrong_rough_source_is_rejected(self):
        self.clock['source_media']=self.final
        self.manifest['final_timeline_ref']=self.save(self.clock)
        with self.assertRaisesRegex(ValueError,'media_or_source_changed'):
            delivery.final_timeline(self.manifest,self.final)


if __name__ == '__main__':
    unittest.main()
