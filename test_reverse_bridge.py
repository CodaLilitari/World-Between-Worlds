"""MotS -> JK reverse bridge. Synthetic fixtures only, except the retail suite.

Set WBW_RETAIL_BASELINES to a pinned JK/MotS baseline layout to run the
retail integration checks; they read owned archives and write nothing.
"""
import hashlib
import os
from pathlib import Path
import re
import unittest

import blackwing_catalog
import blackwing_revisions
import bridge
import recipe_adapters
import reverse_bridge as rb
from bridge import RecipeError

WORLD = '\n'.join([
    'SECTION: GEORESOURCE',
    'World surfaces 2',
    '0:\t0 0x4 0x0 4 3 1 -1 0 3 0,0 1,1 2,2  0.32 4.82 2.92 4.82\t1.74 0.5 0.5 1.74 .2 .2 .2 .2',
    '1: 1 0x4 0x0 4 3 1 -1 0 4 0,0 1,1 2,2 3,3 0 0 0 0 0.37 0.49 8.07 10.27 1 0.1 0 0.18 .5 .5 .5 .5',
    '#--- Surface normals ---',
    '0: 0 0 1',
    '1: 0 0 1',
    'Section: SECTORS',
    '',
])


def model(lods=1, meshes=1, vertices=3):
    text = '# original fixture\nSECTION: HEADER\n3DO 2.1\nSECTION: GEOMETRYDEF\nGEOSETS %d\n' % lods
    for lod in range(lods):
        text += 'GEOSET %d\nMESHES %d\n' % (lod, meshes)
        for mesh in range(meshes):
            text += 'MESH %d\nNAME m\nVERTICES %d\n' % (mesh, vertices - lod)
            for vertex in range(vertices - lod):
                text += '%d:\t%d 0 0  0.125%s\n' % (vertex, vertex, ' # keep' if vertex == 0 else '')
            text += 'TEXTURE VERTICES 1\n0: 0 0\n'
    return text + 'SECTION: HIERARCHYDEF\nHIERARCHY NODES 1\n0: 0x0 0x20 0 -1 -1 -1 0 0 0 0 0 0 0 0 0 0 m\n'


def record(meshes=1, vertices=3):
    return [[('%.2f' % (0.1 * (mesh + 1) + 0.01 * vertex), '1', '0', '0.5') for vertex in range(vertices)]
            for mesh in range(meshes)]


class Lighting(unittest.TestCase):
    def test_profiles(self):
        self.assertEqual(rb.scalar_light('0.32', '4.82', '2.92', '4.82', 'mono'), '0.32')
        self.assertEqual(rb.scalar_light('1.74', '0', '0', '0', 'mono'), '1.74')  # unclamped white
        self.assertEqual(rb.scalar_light('0.32', '4.82', '2.92', '4.82', 'peak'), '1')
        self.assertEqual(rb.scalar_light('1.74', '.5', '.5', '1.74', 'luma'), rb.number(0.299 * .5 + 0.587 * .5 + 0.114))
        with self.assertRaises(RecipeError):
            rb.scalar_light('1', '1', '1', '1', 'white')

    def test_surface_rows_keep_prefix_and_reduce_each_corner(self):
        value, report = rb.reduce_surface_lighting(WORLD, 'mono')
        self.assertEqual(report, {'surfaces': 2, 'vertices': 7, 'differs_from_mono': 0})
        rows = bridge.records(value, 'surfaces')
        self.assertEqual(rows[0].split(), '0: 0 0x4 0x0 4 3 1 -1 0 3 0,0 1,1 2,2 0.32 1.74 .2'.split())
        self.assertEqual(rows[1].split()[-4:], ['0', '0.37', '1', '.5'])
        self.assertIn('#--- Surface normals ---\n0: 0 0 1', value)
        _, peak = rb.reduce_surface_lighting(WORLD, 'peak')
        self.assertEqual(peak['differs_from_mono'], 4)

    def test_surface_refusals(self):
        scalar, _ = rb.reduce_surface_lighting(WORLD, 'mono')
        for bad in (scalar, WORLD.replace('1,1 2,2  0.32', '1;1 2,2  0.32'),
                    WORLD.replace('World surfaces 2', 'World surfaces 3'), 'SECTION: HEADER\n'):
            with self.subTest(bad=bad[:40]), self.assertRaises((RecipeError, ValueError)):
                rb.reduce_surface_lighting(bad, 'mono')

    def test_arch_section_parse_and_refusals(self):
        body = 'World things 0\nend\n'
        section = ('Section: ARCHLIGHTING\nNum ArchObjects 1\narchobject 0\nnummeshes: 1\nmesh 0\n'
                   'numvertices: 2\n0: .1 .2 .3 .4\n1: 1 1 1 1\nend\n')
        head, kept, objects = rb.arch_section(body + section)
        self.assertEqual(head, body)
        self.assertEqual(kept, section)
        self.assertEqual(objects, [[[('.1', '.2', '.3', '.4'), ('1', '1', '1', '1')]]])
        for bad in (body + section.replace('archobject 0', 'archobject 1'),
                    body + section.replace('1: 1 1 1 1', '1: 1 1 1'),
                    body + section.replace('end\n', ''),
                    body):
            with self.subTest(bad=bad[-30:]), self.assertRaises((RecipeError, ValueError)):
                rb.arch_section(bad)

    def test_model_bake_writes_every_lod_and_only_light_tokens(self):
        source = model(lods=2, meshes=2, vertices=4)
        baked = rb.bake_model(source, record(2, 4), 'mono')
        _, geosets = rb.model_vertices(baked)
        values = [[[match.group(10) for _, match in mesh] for mesh in geoset] for geoset in geosets]
        self.assertEqual(values[0], [[r[0] for r in mesh] for mesh in record(2, 4)])
        self.assertEqual(values[1], [[r[0] for r in mesh][:3] for mesh in record(2, 4)])
        self.assertIn('0:\t0 0 0  0.10 # keep', baked)
        strip = lambda text: re.sub(r'(?m)^(\s*\d+:\s+\S+\s+\S+\s+\S+\s+)\S+', r'\1L', text)
        self.assertEqual(strip(baked), strip(source))

    def test_model_admission_matches_the_engines(self):
        self.assertIsNotNone(rb.bake_model(model(1, 1, 3), record(3, 6), 'mono'))  # spare meshes/vertices
        self.assertIsNone(rb.bake_model(model(1, 2, 3), record(1, 3), 'mono'))     # fewer meshes
        self.assertIsNone(rb.bake_model(model(1, 1, 4), record(1, 3), 'mono'))     # fewer vertices
        self.assertIsNone(rb.bake_model(model(5, 1, 6), record(1, 6), 'mono'))     # more than four LODs
        with self.assertRaises(RecipeError):
            rb.model_vertices(model().replace('1:\t1 0 0', '2:\t1 0 0'))


class ScriptEdits(unittest.TestCase):
    def test_counted_and_span_edits(self):
        self.assertEqual(rb.apply_edits('a x b x', [{'old': 'x', 'new': 'y', 'count': 2, 'reason': 'r'}]), 'a y b y')
        with self.assertRaises(RecipeError):
            rb.apply_edits('a x', [{'old': 'x', 'new': 'y', 'count': 2, 'reason': 'r'}])
        value = 'head\nstart:\nbody\nend:\ntail'
        span = value[value.index('start:'):value.index('end:')]
        edit = {'start': 'start:', 'end': 'end:', 'bytes': len(span), 'new': '', 'count': 1, 'reason': 'r',
                'sha256': hashlib.sha256(span.encode()).hexdigest()}
        self.assertEqual(rb.apply_edits(value, [edit]), 'head\nend:\ntail')
        with self.assertRaises(RecipeError):
            rb.apply_edits(value.replace('body', 'b0dy'), [edit])

    def test_every_edit_is_pinned_and_explained(self):
        for name, rule in rb.COG_EDITS.items():
            self.assertRegex(rule['sha256'], r'^[0-9a-f]{64}$', name)
            for edit in rule['edits']:
                self.assertTrue(edit['reason'] and edit['count'] >= 1, name)
                found = ' '.join(str(edit.get(key, '')) for key in ('new',)).lower()
                self.assertFalse(rb.uses_mots_only(found), name)

    def test_mots_only_symbols(self):
        self.assertEqual(rb.uses_mots_only('code\nx = GetThingGuid(y);\n# SetThingParent(a)\n'), ['getthingguid'])


class Catalog(unittest.TestCase):
    def test_sixteen_maps_two_targets(self):
        self.assertEqual(len(rb.STOCK_MAPS), 16)
        ids = rb.recipe_ids()
        self.assertEqual(len(ids), 32)
        self.assertEqual({rb.split_id(item)[1] for item in ids}, {'retail', 'jkweb'})
        for item in ids:
            with self.subTest(item=item):
                self.assertEqual(blackwing_revisions.revision(item), 1)
                self.assertIs(recipe_adapters.for_recipe(item), rb)
                key, target = rb.split_id(item)
                name = blackwing_revisions.versioned_name(rb.output_name(key, target), 1)
                self.assertTrue(name.endswith('.gob'))

    def test_selectors_and_pins(self):
        self.assertEqual(rb.stock_selector('k1.jkl'), 'mots-k1')
        self.assertEqual(rb.stock_selector('Cloud City Gantry'), 'mots-gantry')
        self.assertEqual(rb.stock_selector('MDM10_GANTRY'), 'mots-gantry')
        self.assertEqual(rb.stock_selector('Cloud City'), 'mots-cloudcity')
        with self.assertRaises(RecipeError):
            rb.stock_selector('../k1.jkl')
        for key, spec in rb.STOCK_MAPS.items():
            self.assertRegex(spec['sha256'], r'^[0-9a-f]{64}$', key)
            self.assertRegex(spec['scripts_sha256'], r'^[0-9a-f]{64}$', key)
            self.assertTrue(spec['environment'], key)

    def test_catalog_rows_and_locks(self):
        rows = {row['id']: row for row in blackwing_catalog.recipes() if row['kind'] == 'reverse'}
        self.assertEqual(len(rows), 32)
        self.assertEqual(rows['mots-k1']['status'], 'supported')
        self.assertEqual(rows['mots-k1-jkweb']['gameplay'], ['mp', 'jkweb'])
        lock = blackwing_catalog.recipe_details('mots-k1')
        self.assertIsNone(lock['force_pickup_compatibility'])
        self.assertIsNone(lock['mots_arsenal_compatibility'])
        self.assertEqual(lock['recipe']['target_game'], 'jk')
        self.assertIn('00_multicam.cog', lock['recipe']['cog_edits'])
        self.assertIn('reverse_bridge.py', lock['engine_source_sha256'])

    def test_supplemental_rows_use_jedi_knight_scripts(self):
        for row in rb.SUPPLEMENTAL_TEMPLATES:
            cog = re.search(r'cog=(\S+)', row)
            if cog:
                self.assertFalse(cog.group(1).endswith('_m.cog'), row)


BASELINES = os.environ.get('WBW_RETAIL_BASELINES')


@unittest.skipUnless(BASELINES, 'Set WBW_RETAIL_BASELINES to run retail JK/MotS integration checks')
class Retail(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.archives = bridge.pinned_archives(Path(BASELINES))
        cls.built = {}
        for key in rb.STOCK_MAPS:
            for target in rb.TARGETS:
                cls.built[key, target] = rb.recipe(cls.archives, stock_map=key, target=target)

    def test_every_output_verifies_independently(self):
        for (key, target), (data, _) in self.built.items():
            with self.subTest(key=key, target=target):
                self.assertEqual(rb.verify(self.archives, data, key, target=target)['status'], 'structure-verified')

    def test_default_profile_is_peak(self):
        self.assertEqual(rb.DEFAULT_LIGHT, 'peak')
        self.assertEqual(self.built['mots-k1', 'retail'][1]['lighting']['profile'], 'peak')

    def test_deterministic(self):
        data, manifest = rb.recipe(self.archives, stock_map='mots-gantry')
        self.assertEqual(data, self.built['mots-gantry', 'retail'][0])

    def test_all_arch_placements_are_baked(self):
        total = sum(manifest['lighting']['arch']['baked_placements']
                    for (key, target), (_, manifest) in self.built.items() if target == 'retail')
        self.assertEqual(total, 634)
        for (key, target), (_, manifest) in self.built.items():
            self.assertFalse([k for k in manifest['lighting']['arch'] if k.startswith('dropped_')], key)

    def test_mono_world_keeps_mots_white_tokens(self):
        spec = rb.STOCK_MAPS['mots-k1']
        source = bridge.text(self.archives['motsmp'].read(spec['world']))
        data, _ = rb.recipe(self.archives, stock_map='mots-k1', light='mono')
        from gob import Gob
        world = bridge.text(Gob(data).read('jkl/rb_k1.jkl'))
        before = [row.split() for row in bridge.records(source, 'surfaces')][:int(bridge.block(source, 'surfaces').group(2))]
        after = [row.split() for row in bridge.records(world, 'surfaces')][:int(bridge.block(world, 'surfaces').group(2))]
        for old, new in zip(before, after):
            count = int(old[9])
            self.assertEqual(new[10 + count:], old[10 + count::4])

    def test_reviewed_omissions(self):
        expected = {'mots-k1': {'k1_sectorlightanim.cog', 'deactivate02.wav'}, 'mots-k2': {'deactivate02.wav'},
                    'mots-k3': {'deactivate02.wav'}, 'mots-k5': {'deactivate02.wav'},
                    'mots-palace': {'df_2-2.wav'}, 'mots-reactor': {'ltsaberhit012.wav'}}
        for key in rb.STOCK_MAPS:
            names = {item['name'] for item in self.built[key, 'retail'][1]['reviewed_source_omissions']}
            self.assertEqual(names, expected.get(key, set()), key)

    def test_no_mots_only_pickup_remains_placed(self):
        mots_only = {name for name, target in rb.PICKUPS.items() if name != target}
        from gob import Gob
        for (key, target), (data, _) in self.built.items():
            world = bridge.text(Gob(data).read('jkl/rb_' + rb.STOCK_MAPS[key]['tag'] + '.jkl'))
            placed = {row.split()[1].lower() for row in bridge.records(world, 'things')}
            self.assertFalse(placed & mots_only, key)


if __name__ == '__main__':
    unittest.main()
