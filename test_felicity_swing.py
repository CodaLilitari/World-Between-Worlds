"""Asset-free coverage for the native path used by Felicity's swinging leaves."""
import unittest

from community_runtime import add_felicity_swing_frames
from verify_retail import verify_felicity_leaf_path


class FelicitySwingPathTest(unittest.TestCase):
    def setUp(self):
        self.fields = 'numframes=2 frame=(1/0/0.1:0/90/0) frame=(0/0/0.1:0/90/0)'
        self.leaf = '1: br_pddoor1 pddoor1 ' + self.fields
        self.slider = '2: br_pddoor1 pddoor1 ' + self.fields
        self.instances = ((1, -1),)

    def test_signed_quarter_turns_keep_the_authored_frames_and_unbound_slider(self):
        result = add_felicity_swing_frames(self.leaf + '\n' + self.slider, self.instances)
        leaf, slider = result.splitlines()
        self.assertEqual(slider, self.slider)
        fields = leaf.split()[3:]
        self.assertEqual(fields[1:3], self.fields.split()[1:])
        self.assertEqual(fields[6], 'frame=(0/1/0.1:0/180/0)')
        self.assertEqual(fields[-1], 'frame=(0/-1/0.1:0/0/0)')
        verify_felicity_leaf_path(self.fields.split(), fields)
        with self.assertRaises(AssertionError):
            verify_felicity_leaf_path(self.fields.split(), fields[:-1])
        with self.assertRaises(AssertionError):
            verify_felicity_leaf_path(self.fields.split(), fields[:-1] + [fields[6]])

    def test_missing_duplicate_or_changed_hinges_stop_conversion(self):
        for invalid in (self.slider, self.leaf + '\n' + self.leaf,
                        self.leaf.replace('frame=(0/0/0.1:0/90/0)', 'frame=(0/0/0.1:0/45/0)')):
            with self.subTest(invalid=invalid), self.assertRaises(ValueError):
                add_felicity_swing_frames(invalid, self.instances)


if __name__ == '__main__':
    unittest.main()
