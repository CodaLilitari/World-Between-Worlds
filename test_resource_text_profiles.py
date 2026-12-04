"""Shared config files must not depend on unrelated world resource names."""
import unittest
from unittest.mock import patch

import bridge
from gob import Gob, build_gob
import mp_pack_converter
import verify_retail


PROFILE = 'pup-snd-comments-v1'


class ResourceTextProfileTests(unittest.TestCase):
    def setUp(self):
        self.names = {'walk.key': 'br_walk.key', 'fire.wav': 'br_fire.wav',
                      'model.3do': 'br_model.3do', 'retired.wav': 'br_retired.wav'}

    def both(self, text, suffix='.snd', profile=PROFILE):
        return [function(text, self.names, suffix=suffix, profile=profile) for function in
                (bridge.rename_resource_text, verify_retail.reconstruct_resource_text)]

    def test_active_aliases_comments_spacing_and_line_endings(self):
        source = ('# model.3do\r\n'
                  '  0 WALK.KEY 0x0 # WALK.KEY and model.3do\r\n'
                  '\r\n; retired.wav # another comment\r\n'
                  'fire FIRE.WAV 0 # retired.wav')
        expected = source.replace('0 WALK.KEY 0x0', '0 br_walk.key 0x0').replace(
            'fire FIRE.WAV 0', 'fire br_fire.wav 0')
        for suffix in ('.pup', '.snd'):
            with self.subTest(suffix=suffix):
                self.assertEqual(self.both(source, suffix), [expected, expected])

    def test_shared_resource_is_independent_of_comment_only_world_dependencies(self):
        source = '# model.3do\nfire fire.wav 0\n# retired.wav\n'
        narrow = {'fire.wav': 'br_fire.wav'}
        for function in (bridge.rename_resource_text, verify_retail.reconstruct_resource_text):
            self.assertEqual(function(source, narrow, suffix='.snd', profile=PROFILE),
                             function(source, self.names, suffix='.snd', profile=PROFILE))

    def test_control_separators_do_not_end_engine_comments(self):
        source = '# header\vfire.wav\n; header\ffire.wav\nfire.wav # tail\x1cwalk.key\n'
        expected = '# header\vfire.wav\n; header\ffire.wav\nbr_fire.wav # tail\x1cwalk.key\n'
        self.assertEqual(self.both(source), [expected, expected])

    def test_absent_profile_preserves_legacy_whole_text_result(self):
        source = '# model.3do\nfire fire.wav 0\n'
        expected = '# br_model.3do\nfire br_fire.wav 0\n'
        self.assertEqual(self.both(source, profile=None), [expected, expected])

    def test_other_grammars_keep_legacy_behavior(self):
        for suffix in ('.cog', '.3do', '.jkl'):
            with self.subTest(suffix=suffix):
                self.assertEqual(self.both('# fire.wav\n', suffix),
                                 ['# br_fire.wav\n', '# br_fire.wav\n'])

    def test_slashes_and_inline_semicolons_are_not_new_config_comment_syntax(self):
        source = 'fire.wav ; fire.wav\n// fire.wav\n'
        expected = 'br_fire.wav ; br_fire.wav\n// br_fire.wav\n'
        self.assertEqual(self.both(source), [expected, expected])

    def test_unknown_profile_is_rejected_by_both(self):
        with self.assertRaises(bridge.RecipeError):
            bridge.rename_resource_text('', {}, suffix='.snd', profile='unreviewed')
        with self.assertRaises(AssertionError):
            verify_retail.reconstruct_resource_text('', {}, suffix='.snd', profile='unreviewed')

    def test_independent_full_source_check_rejects_changed_comments_or_active_refs(self):
        source = b'# model.3do\nfire fire.wav 0\n'
        expected = b'# model.3do\nfire br_fire.wav 0\n'
        graph = {'test.snd': ('misc/snd/test.snd', source)}
        names = dict(self.names, **{'test.snd': 'br_test.snd'})
        spec = {'resource_text_profile': PROFILE}
        path = 'misc/snd/br_test.snd'
        with patch.object(bridge, 'recipe', side_effect=RuntimeError('builder disabled')), \
                patch.object(bridge, 'rename_resource_text', side_effect=RuntimeError('producer disabled')):
            verify_retail.check_community_resources(Gob(build_gob({path: expected})), spec, graph, names, {})
            for changed in (expected.replace(b'# model.3do', b'# br_model.3do'),
                            expected.replace(b'br_fire.wav', b'wrong.wav')):
                with self.subTest(changed=changed), self.assertRaisesRegex(AssertionError, 'complete source reconstruction'):
                    verify_retail.check_community_resources(Gob(build_gob({path: changed})), spec, graph, names, {})

    def test_real_config_difference_still_fails_strict_union(self):
        path = 'misc/snd/br_shared.snd'
        left = Gob(build_gob({path: b'fire br_fire.wav 0\n'}))
        right = Gob(build_gob({path: b'fire br_fire.wav 1\n'}))
        with self.assertRaises(mp_pack_converter.PackError):
            mp_pack_converter.resource_union([('one', left), ('two', right)])


if __name__ == '__main__':
    unittest.main()
