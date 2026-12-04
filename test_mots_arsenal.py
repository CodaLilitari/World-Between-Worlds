"""Synthetic and optional owned-baseline tests for MotS arsenal conversion."""
import copy
import hashlib
import os
from pathlib import Path
import unittest
from unittest.mock import patch

import bridge
from gob import Gob, build_gob
import mots_arsenal
import sp_converter
import verify_retail


def _sha(data):
    return hashlib.sha256(data).hexdigest()


def _box_world(*, things, templates, cogs=(), thing_capacity=200, pit_sector=True):
    """Build a synthetic 2-room + optional 0x40 pit convex-sector JKL world.

    Sector 0: x in [-4, 0], y in [-4, 4], z in [0, 3], floor z=0.0.
    Sector 1: x in [0, 4], y in [-4, 4], z in [0, 3], floor z=0.0, joined at x=0.
    Sector 2 (optional): x in [4, 8], y in [-4, 4], z in [-5, 3], FLAGS 0x40 pit.
    """
    verts = [
        '0: -4.0 -4.0 0.0', '1: 0.0 -4.0 0.0', '2: 0.0 4.0 0.0', '3: -4.0 4.0 0.0',
        '4: -4.0 -4.0 3.0', '5: 0.0 -4.0 3.0', '6: 0.0 4.0 3.0', '7: -4.0 4.0 3.0',
        '8: 4.0 -4.0 0.0', '9: 4.0 4.0 0.0', '10: 4.0 -4.0 3.0', '11: 4.0 4.0 3.0',
        '12: 8.0 -4.0 -5.0', '13: 8.0 4.0 -5.0', '14: 8.0 -4.0 3.0', '15: 8.0 4.0 3.0',
        '16: 4.0 -4.0 -5.0', '17: 4.0 4.0 -5.0',
    ]
    adjoins = [
        '0: 0x7 1',
        '1: 0x7 0',
        '2: 0x7 3',
        '3: 0x7 2',
    ] if pit_sector else [
        '0: 0x7 1',
        '1: 0x7 0',
    ]
    # Every surface normal points strictly inward into its owning sector.
    surfaces = [
        # Sector 0 (0..5): floor, ceiling, west, south, north, east-portal->sec1
        '0: 0 0x4 0x0 4 1 0 -1 0.5 4 0,0 1,0 2,0 3,0 0.5 0.5 0.5 0.5',
        '1: 0 0x4 0x0 4 1 0 -1 0.5 4 4,0 7,0 6,0 5,0 0.5 0.5 0.5 0.5',
        '2: 0 0x4 0x0 4 1 0 -1 0.5 4 0,0 3,0 7,0 4,0 0.5 0.5 0.5 0.5',
        '3: 0 0x4 0x0 4 1 0 -1 0.5 4 0,0 4,0 5,0 1,0 0.5 0.5 0.5 0.5',
        '4: 0 0x4 0x0 4 1 0 -1 0.5 4 3,0 2,0 6,0 7,0 0.5 0.5 0.5 0.5',
        '5: -1 0x0 0x0 0 0 0 0 0.5 4 1,0 5,0 6,0 2,0 0.5 0.5 0.5 0.5',
        # Sector 1 (6..11): floor, ceiling, west-portal->sec0, south, north, east
        '6: 0 0x4 0x0 4 1 0 -1 0.5 4 1,0 8,0 9,0 2,0 0.5 0.5 0.5 0.5',
        '7: 0 0x4 0x0 4 1 0 -1 0.5 4 5,0 6,0 11,0 10,0 0.5 0.5 0.5 0.5',
        '8: -1 0x0 0x0 0 0 0 1 0.5 4 1,0 2,0 6,0 5,0 0.5 0.5 0.5 0.5',
        '9: 0 0x4 0x0 4 1 0 -1 0.5 4 1,0 10,0 8,0 5,0 0.5 0.5 0.5 0.5',
        '10: 0 0x4 0x0 4 1 0 -1 0.5 4 2,0 9,0 11,0 6,0 0.5 0.5 0.5 0.5',
        f'11: {-1 if pit_sector else 0} {"0x0" if pit_sector else "0x4"} 0x0 4 1 0 {2 if pit_sector else -1} 0.5 4 8,0 10,0 11,0 9,0 0.5 0.5 0.5 0.5',
    ]
    normals = [
        '0: 0.0 0.0 1.0', '1: 0.0 0.0 -1.0', '2: 1.0 0.0 0.0',
        '3: 0.0 1.0 0.0', '4: 0.0 -1.0 0.0', '5: -1.0 0.0 0.0',
        '6: 0.0 0.0 1.0', '7: 0.0 0.0 -1.0', '8: 1.0 0.0 0.0',
        '9: 0.0 1.0 0.0', '10: 0.0 -1.0 0.0', '11: -1.0 0.0 0.0',
    ]
    sectors = [
        'SECTOR 0\nFLAGS 0x0\nSURFACES 0 6',
        'SECTOR 1\nFLAGS 0x0\nSURFACES 6 6',
    ]
    if pit_sector:
        surfaces.extend([
            '12: 0 0x4 0x0 4 1 0 -1 0.5 4 16,0 12,0 13,0 17,0 0.5 0.5 0.5 0.5',
            '13: 0 0x4 0x0 4 1 0 -1 0.5 4 10,0 11,0 15,0 14,0 0.5 0.5 0.5 0.5',
            '14: -1 0x0 0x0 0 0 0 3 0.5 4 8,0 9,0 11,0 10,0 0.5 0.5 0.5 0.5',
            '15: 0 0x4 0x0 4 1 0 -1 0.5 4 16,0 14,0 12,0 10,0 0.5 0.5 0.5 0.5',
            '16: 0 0x4 0x0 4 1 0 -1 0.5 4 17,0 13,0 15,0 11,0 0.5 0.5 0.5 0.5',
            '17: 0 0x4 0x0 4 1 0 -1 0.5 4 12,0 14,0 15,0 13,0 0.5 0.5 0.5 0.5',
        ])
        normals.extend([
            '12: 0.0 0.0 1.0', '13: 0.0 0.0 -1.0', '14: 1.0 0.0 0.0',
            '15: 0.0 1.0 0.0', '16: 0.0 -1.0 0.0', '17: -1.0 0.0 0.0',
        ])
        sectors.append('SECTOR 2\nFLAGS 0x40\nSURFACES 12 6')
    return (
        'Section: GEORESOURCE\n'
        f'World vertices {len(verts)}\n' + '\n'.join(verts) + '\n'
        'World texture vertices 1\n0: 0.0 0.0\n'
        f'World adjoins {len(adjoins)}\n' + '\n'.join(adjoins) + '\n'
        f'World surfaces {len(surfaces)}\n' + '\n'.join(surfaces) + '\n'
        '#--- Surface normals ---\n' + '\n'.join(normals) + '\n'
        'Section: sectors\n'
        f'World sectors {len(sectors)}\n' + '\n'.join(sectors) + '\n'
        'Section: TEMPLATES\n'
        f'World templates {len(templates)}\n' + '\n'.join(templates) + '\n'
        'Section: THINGS\n'
        f'World things {thing_capacity}\n' + '\n'.join(things) + '\n'
        'Section: COGS\n'
        f'World cogs {max(32, len(cogs) + 8)}\n' + '\n'.join(cogs) + '\n'
        'Section: ARCHLIGHTING\nNum ArchObjects 0\nend\n'
    )


def _synthetic_native_templates():
    base = [
        'walkplayer none type=player',
        '_powerup none type=item collide=1 move=physics size=0.1 movesize=0.01 respawn=30 typeflags=0x1',
        '_cpowerup _powerup typeflags=0x11',
        'blastechpistol _powerup thingflags=0x400 model3d=blsp.3do cog=pow_blastech_m.cog',
        'bryarpistol _powerup thingflags=0x400 model3d=blsp.3do cog=pow_blastech_m.cog',
        'strifle _powerup thingflags=0x400 model3d=strp.3do cog=pow_strifle_m.cog',
        'scope _powerup thingflags=0x400 model3d=scpe.3do cog=pow_scope_m.cog',
        'detonator _cpowerup thingflags=0x400 model3d=detp.3do cog=pow_thermal_m.cog',
        'singledetonator _cpowerup thingflags=0x400 model3d=detp_1.3do cog=pow_single_thermal_m.cog',
        'flash_bombs _cpowerup thingflags=0x400 model3d=flsp.3do cog=pow_flashbombs_m.cog',
        'singleflashbomb _cpowerup thingflags=0x400 model3d=flsp_1.3do cog=pow_single_flashbomb_m.cog',
        'crossbow _powerup thingflags=0x400 model3d=bowp.3do cog=pow_crossbow_m.cog',
        'repeatergun _powerup thingflags=0x400 model3d=rptp.3do cog=pow_repeater_m.cog',
        'railgun _powerup thingflags=0x400 model3d=rldp.3do cog=pow_railgun_m.cog respawn=60',
        'railcharges _cpowerup thingflags=0x400 model3d=rcrg.3do cog=pow_railcharges_m.cog',
        'railseek _powerup thingflags=0x400 model3d=skrp.3do cog=pow_railseek_m.cog respawn=60',
        'seqcharge _cpowerup thingflags=0x400 model3d=seqp.3do cog=pow_sequencer_m.cog',
        'singleseqcharge _cpowerup thingflags=0x400 model3d=seqp_1.3do cog=pow_single_sequencer_m.cog',
        'concrifle _powerup thingflags=0x400 model3d=conp.3do cog=pow_concrifle_m.cog respawn=60',
        'carbgun _powerup thingflags=0x400 model3d=cbnp.3do cog=pow_carbgun_m.cog',
        'fivepellets _cpowerup thingflags=0x400 model3d=cbnpk5.3do cog=pow_carbpellets_m.cog',
        'energycell _powerup thingflags=0x400 model3d=ecel.3do cog=pow_energy_m.cog',
        'powercell _powerup thingflags=0x400 model3d=pcel.3do cog=pow_power_m.cog',
        'lightsaber _powerup thingflags=0x400 model3d=sabp.3do cog=pow_saber_m.cog',
    ]
    supplemented, _ = mots_arsenal.supplement_native_templates(base)
    return supplemented


def _synthetic_jk_templates():
    return [
        'walkplayer none type=player',
        '_powerup none type=item collide=1 move=physics size=0.1 movesize=0.01 respawn=30.000000 typeflags=0x1',
        'bryarpistol _powerup thingflags=0x400 model3d=bryp.3do cog=pow_bryar.cog',
        'strifle _powerup thingflags=0x400 model3d=strp.3do cog=pow_strifle.cog',
        'thermdet _powerup thingflags=0x400 model3d=detp.3do cog=pow_thermal.cog',
        'singledetonator _powerup thingflags=0x400 model3d=detp_1.3do cog=pow_single_thermal.cog',
        'bowcaster _powerup thingflags=0x400 model3d=bowp.3do cog=pow_crossbow.cog',
        'repeatergun _powerup thingflags=0x400 model3d=rptp.3do cog=pow_repeater.cog',
        'raildet _powerup thingflags=0x400 model3d=rldp.3do cog=pow_railgun.cog respawn=60.000000',
        'railcharges _powerup thingflags=0x400 model3d=rcrg.3do cog=pow_railcharges.cog',
        'seqcharge _powerup thingflags=0x400 model3d=seqp.3do cog=pow_sequencer.cog',
        'concrifle _powerup thingflags=0x400 model3d=conp.3do cog=pow_concrifle.cog respawn=60.000000',
        'm5concrifle _powerup thingflags=0x400 model3d=conp.3do cog=pow_concrifle.cog respawn=60.000000 typeflags=0x9',
        'energycell _powerup thingflags=0x400 model3d=ecel.3do cog=pow_energy.cog',
        'powercell _powerup thingflags=0x400 model3d=pcel.3do cog=pow_power.cog',
    ]


class ArsenalTemplateAndVisualTests(unittest.TestCase):
    def test_custom_pickup_physics_survives_canonical_name_and_inheritance(self):
        native = {'blastechpistol'}
        remap = {'pow_bryar.cog': 'pow_blastech_m.cog'}
        for extra in ('size=0.25', 'mass=1', 'light=0.5', 'collide=0'):
            with self.subTest(extra=extra):
                rows = ['_powerup none type=item move=physics ' + extra,
                        'bryarpistol _powerup model3d=bryp.3do cog=pow_bryar.cog']
                self.assertNotIn('bryarpistol', mots_arsenal.canonical_pickup_template_map(
                    rows, remap, native_template_names=native))
                independent = verify_retail.independent_canonical_thing_map(rows, remap, native)
                self.assertEqual(independent['bryarpistol'], 'br_bryarpistol')

    def test_supplement_native_templates_adds_all_six_mp_and_eight_sp_extras(self):
        base = ['_powerup none type=item', '_cpowerup _powerup typeflags=0x11', 'scope _powerup model3d=scpe.3do']
        mp_rows, added_mp = mots_arsenal.supplement_native_templates(base)
        self.assertEqual(added_mp, ['powerboost', 'srailcharges', 'greedopistol', 'npscope', 'ewebammo', 'eweb'])
        self.assertEqual(mp_rows, verify_retail.supplement_native_arsenal_rows(base))
        sp_rows, added_sp = mots_arsenal.supplement_native_templates(base, sp_mode=True)
        self.assertEqual(added_sp[:2], ['fivepellets', 'flash_bombs'])
        self.assertEqual(sp_rows, verify_retail.supplement_native_arsenal_rows(base, sp_mode=True))

    def test_direct_jk_equivalents_map_to_canonical_mots_templates_and_preserve_custom_variants(self):
        jk_rows = _synthetic_jk_templates() + [
            'fastconc _powerup thingflags=0x400 model3d=conp.3do cog=pow_concrifle.cog respawn=5.0',
            'customgun _powerup thingflags=0x400 model3d=p90.3do cog=pow_repeater.cog',
        ]
        subs = {
            'pow_bryar.cog': 'pow_blastech_m.cog',
            'pow_strifle.cog': 'pow_strifle_m.cog',
            'pow_thermal.cog': 'pow_thermal_m.cog',
            'pow_single_thermal.cog': 'pow_single_thermal_m.cog',
            'pow_crossbow.cog': 'pow_crossbow_m.cog',
            'pow_repeater.cog': 'pow_repeater_m.cog',
            'pow_railgun.cog': 'pow_railgun_m.cog',
            'pow_railcharges.cog': 'pow_railcharges_m.cog',
            'pow_sequencer.cog': 'pow_sequencer_m.cog',
            'pow_concrifle.cog': 'pow_concrifle_m.cog',
            'pow_energy.cog': 'pow_energy_m.cog',
            'pow_power.cog': 'pow_power_m.cog',
        }
        native_names = {r.split()[0].lower() for r in _synthetic_native_templates()}
        cmap = mots_arsenal.canonical_pickup_template_map(jk_rows, subs, native_template_names=native_names)
        self.assertEqual(cmap['bryarpistol'], 'blastechpistol')
        self.assertEqual(cmap['bowcaster'], 'crossbow')
        self.assertEqual(cmap['raildet'], 'railgun')
        self.assertEqual(cmap['thermdet'], 'detonator')
        self.assertNotIn('m5concrifle', cmap)
        self.assertNotIn('fastconc', cmap)
        self.assertNotIn('customgun', cmap)
        indep = verify_retail.independent_canonical_thing_map(jk_rows, subs, native_names)
        for key, target in cmap.items():
            self.assertEqual(indep[key], target)
        self.assertEqual(indep['m5concrifle'], 'br_m5concrifle')
        self.assertEqual(indep['fastconc'], 'br_fastconc')

    def test_pickup_visuals_swap_retail_jk_models_and_preserve_custom_or_non_pickup_children(self):
        rows = [
            'br__powerup none type=item move=physics',
            'br_bryarpistol br__powerup model3d=br_bryp.3do cog=pow_blastech_m.cog',
            'br_+fpbryar br_bryarpistol collide=0 respawn=0',
            'br_bowcaster br__powerup model3d=br_bowp.3do cog=pow_crossbow_m.cog',
            'br_m5concrifle br__powerup model3d=br_conp.3do cog=pow_concrifle_m.cog typeflags=0x9',
            'br_decoy br_bryarpistol cog=br_trap.cog',
        ]
        rewritten, changed = mots_arsenal.native_arsenal_pickup_visuals(
            rows, custom_models={'bowp.3do'})
        by_name = {r.split()[0]: r for r in rewritten}
        self.assertIn('model3d=blsp.3do', by_name['br_bryarpistol'])
        self.assertIn('model3d=blsp.3do', by_name['br_+fpbryar'])
        self.assertIn('model3d=br_bowp.3do', by_name['br_bowcaster'])
        self.assertIn('model3d=conp.3do', by_name['br_m5concrifle'])
        self.assertIn('model3d=br_bryp.3do', by_name['br_decoy'])
        self.assertEqual([r.split() for r in rewritten],
                         verify_retail.native_arsenal_pickup_rows(
                             [r.split() for r in rows], custom_models={'bowp.3do'}))
        self.assertEqual(len(changed), 3)


class SmartArsenalPlacementTests(unittest.TestCase):
    def _build_converted_world(self, jk_things, *, cogs=(), thing_capacity=200):
        native_tpls = _synthetic_native_templates()
        native_names = {r.split()[0].lower() for r in native_tpls}
        jk_tpls = _synthetic_jk_templates()
        subs = {
            'pow_bryar.cog': 'pow_blastech_m.cog',
            'pow_strifle.cog': 'pow_strifle_m.cog',
            'pow_thermal.cog': 'pow_thermal_m.cog',
            'pow_single_thermal.cog': 'pow_single_thermal_m.cog',
            'pow_crossbow.cog': 'pow_crossbow_m.cog',
            'pow_repeater.cog': 'pow_repeater_m.cog',
            'pow_railgun.cog': 'pow_railgun_m.cog',
            'pow_railcharges.cog': 'pow_railcharges_m.cog',
            'pow_sequencer.cog': 'pow_sequencer_m.cog',
            'pow_concrifle.cog': 'pow_concrifle_m.cog',
            'pow_energy.cog': 'pow_energy_m.cog',
            'pow_power.cog': 'pow_power_m.cog',
        }
        base_map = {r.split()[0].lower(): 'br_' + r.split()[0].lower() for r in jk_tpls}
        cmap = mots_arsenal.canonical_pickup_template_map(jk_tpls, subs, native_template_names=native_names)
        tmap = mots_arsenal.thing_template_lookup(base_map, cmap, native_names)
        source_world = _box_world(things=jk_things, templates=jk_tpls, cogs=cogs, thing_capacity=thing_capacity)
        converted, _ = bridge.convert_things(source_world, tmap)
        namespaced_jk = []
        for row in jk_tpls:
            parts = row.split()
            parts[0] = 'br_' + parts[0]
            if parts[1] != 'none':
                parts[1] = 'br_' + parts[1]
            for i in range(2, len(parts)):
                if parts[i].startswith('model3d='):
                    parts[i] = 'model3d=br_' + parts[i].split('=', 1)[1]
                elif parts[i].startswith('cog='):
                    c = parts[i].split('=', 1)[1]
                    parts[i] = 'cog=' + subs.get(c, c)
            namespaced_jk.append(' '.join(parts))
        namespaced_jk, _ = mots_arsenal.native_arsenal_pickup_visuals(namespaced_jk)
        converted = bridge.replace_block(converted, 'templates', native_tpls + namespaced_jk)
        return source_world, converted, tmap, native_names

    def test_sole_core_weapons_preserved_and_full_mots_arsenal_populated(self):
        jk_things = [
            '0: walkplayer walkplayer -2.0 0.0 0.05 0.0 0.0 0.0 0',
            '1: bryarpistol bryarpistol -2.0 -2.0 0.05 0.0 0.0 0.0 0',
            '2: strifle strifle -2.0 2.0 0.05 0.0 90.0 0.0 0',
            '3: bowcaster bowcaster -1.0 0.0 0.05 0.0 0.0 0.0 0',
            '4: repeatergun repeatergun 1.5 -2.0 0.05 0.0 0.0 0.0 1',
            '5: raildet raildet 1.5 2.0 0.05 0.0 0.0 0.0 1',
            '6: railcharges railcharges 2.5 2.0 0.05 0.0 0.0 0.0 1',
            '7: thermdet thermdet 2.5 -2.0 0.05 0.0 0.0 0.0 1',
            '8: concrifle concrifle 1.5 0.0 0.05 0.0 0.0 0.0 1',
            '9: energycell energycell -3.0 0.0 0.05 0.0 0.0 0.0 0',
            '10: powercell powercell 3.0 0.0 0.05 0.0 0.0 0.0 1',
        ]
        source_world, converted, tmap, native_names = self._build_converted_world(jk_things)
        enriched, report = mots_arsenal.enrich_mots_arsenal(
            converted, is_ctf=False, episode_type=2, native_template_names=native_names)
        counts = report['arsenal_counts']
        for expected_item in ('blastechpistol', 'strifle', 'scope', 'crossbow', 'repeatergun',
                              'railgun', 'railcharges', 'railseek', 'srailcharges',
                              'detonator', 'flash_bombs', 'concrifle', 'carbgun', 'fivepellets'):
            self.assertGreaterEqual(counts[expected_item], 1, expected_item)
        self.assertEqual(counts['fivepellets'], 2)
        self.assertEqual(report['upgraded_in_place'], [])
        # Verify independently without calling any producer function.
        with patch.object(mots_arsenal, 'enrich_mots_arsenal', side_effect=AssertionError('producer called')):
            verified = verify_retail.check_arsenal_scene_things(
                source_world, enriched, tmap, protected_ids=set(),
                episode_type=2, is_ctf=False, restricted_inventory=False, is_stock_armed=True)
        self.assertEqual(verified['arsenal_counts'], counts)

    def test_ctf_pairs_two_scopes_and_upgrades_redundant_pickups_while_protecting_cog_things(self):
        trap_cog = b'symbols\nmessage startup\nthing guarded_gun\nend\ncode\nstartup:\nReturn;\nend\n'
        source_cat = bridge.Catalog([('authored', Gob(build_gob({'cog/trap.cog': trap_cog})))])
        jk_things = [
            '0: strifle strifle -2.5 2.0 0.05 0.0 0.0 0.0 0',
            '1: strifle strifle 2.5 -2.0 0.05 0.0 180.0 0.0 1',
            '2: repeatergun repeatergun -1.5 -2.0 0.05 0.0 0.0 0.0 0',
            '3: repeatergun repeatergun 1.5 -2.0 0.05 0.0 0.0 0.0 1',
            '4: raildet raildet -1.5 2.0 0.05 0.0 0.0 0.0 0',
            '5: raildet raildet 1.5 2.0 0.05 0.0 0.0 0.0 1',
            '6: railcharges railcharges -2.5 0.0 0.05 0.0 0.0 0.0 0',
            '7: railcharges railcharges 2.5 0.0 0.05 0.0 0.0 0.0 1',
            '8: thermdet thermdet -1.0 0.0 0.05 0.0 0.0 0.0 0',
            '9: thermdet thermdet 1.0 0.0 0.05 0.0 0.0 0.0 1',
            '10: thermdet thermdet 0.0 -2.5 0.05 0.0 0.0 0.0 0',
            '11: bowcaster bowcaster -3.0 -2.0 0.05 0.0 0.0 0.0 0',
            '12: bryarpistol bryarpistol 3.0 2.0 0.05 0.0 0.0 0.0 1',
            # Thing 13 sits inside Sector 2 (0x40 fall-death pit) and must never be touched.
            '13: raildet raildet 6.0 0.0 -4.95 0.0 0.0 0.0 2',
            # Thing 14 floats mid-air at z=2.2 and must not anchor floor drops.
            '14: m5concrifle m5concrifle -2.0 -1.0 2.20 0.0 0.0 0.0 0',
        ]
        # Protect Thing 3 (second repeatergun) via COG thing argument so Thing 2 upgrades instead!
        source_world, converted, tmap, native_names = self._build_converted_world(
            jk_things, cogs=['0: trap.cog 3'])
        protected = mots_arsenal.protected_cog_thing_ids(source_world, source_cat)
        self.assertEqual(protected, frozenset({3}))
        enriched, report = mots_arsenal.enrich_mots_arsenal(
            converted, is_ctf=True, episode_type=8,
            protected_thing_ids=protected, native_template_names=native_names)
        counts = report['arsenal_counts']
        self.assertEqual(counts['scope'], 2)
        self.assertEqual(counts['flash_bombs'], 2)
        self.assertEqual(counts['carbgun'], 1)
        self.assertEqual(counts['railseek'], 1)
        out_things = [r.split() for r in bridge.records(enriched, 'things')]
        self.assertEqual(out_things[3][1], 'repeatergun')
        self.assertEqual(out_things[2][1], 'carbgun')
        self.assertEqual(out_things[13][1], 'railgun')
        self.assertEqual(out_things[14][1], 'br_m5concrifle')
        for row in out_things[len(jk_things):]:
            self.assertNotEqual(int(row[9]), 2)
        verify_retail.check_arsenal_scene_things(
            source_world, enriched, tmap, protected_ids=protected,
            episode_type=8, is_ctf=True, restricted_inventory=False, is_stock_armed=True)

    def test_saber_unarmed_and_restricted_inventory_worlds_remain_untouched(self):
        unarmed_things = [
            '0: walkplayer walkplayer -2.0 0.0 0.05 0.0 0.0 0.0 0',
            '1: energycell energycell 2.0 0.0 0.05 0.0 0.0 0.0 1',
        ]
        _, unarmed_conv, _, native_names = self._build_converted_world(unarmed_things)
        out, rep = mots_arsenal.enrich_mots_arsenal(unarmed_conv, native_template_names=native_names)
        self.assertEqual(out, unarmed_conv)
        self.assertEqual(rep['status'], 'skipped-unarmed-world')

        armed_things = [
            '0: walkplayer walkplayer -2.0 0.0 0.05 0.0 0.0 0.0 0',
            '1: strifle strifle 2.0 0.0 0.05 0.0 0.0 0.0 1',
        ]
        source_world, armed_conv, tmap, _ = self._build_converted_world(armed_things)
        out_saber, rep_saber = mots_arsenal.enrich_mots_arsenal(
            armed_conv, episode_type=16, native_template_names=native_names)
        self.assertEqual(out_saber, armed_conv)
        self.assertEqual(rep_saber['status'], 'skipped-saber-episode')

        out_restr, rep_restr = mots_arsenal.enrich_mots_arsenal(
            armed_conv, restricted_inventory=True, native_template_names=native_names)
        self.assertEqual(out_restr, armed_conv)
        self.assertEqual(rep_restr['status'], 'skipped-restricted-weapon-inventory')
        verify_retail.check_arsenal_scene_things(
            source_world, out_restr, tmap, protected_ids=set(),
            episode_type=2, is_ctf=False, restricted_inventory=True, is_stock_armed=False)

    def test_placed_thing_cap_640_is_strictly_respected(self):
        jk_things = ['0: strifle strifle -2.0 0.0 0.05 0.0 0.0 0.0 0']
        for i in range(1, 639):
            jk_things.append(f'{i}: walkplayer walkplayer 2.0 2.0 0.05 0.0 0.0 0.0 1')
        source_world, converted, tmap, native_names = self._build_converted_world(
            jk_things, thing_capacity=640)
        enriched, report = mots_arsenal.enrich_mots_arsenal(
            converted, native_template_names=native_names)
        self.assertEqual(report['output_placed_things'], 640)
        self.assertEqual(report['output_thing_capacity'], 640)
        self.assertEqual(len(report['added_paired']), 1)
        verify_retail.check_arsenal_scene_things(
            source_world, enriched, tmap, protected_ids=set(),
            episode_type=2, is_ctf=False, restricted_inventory=False, is_stock_armed=False)


class IndependentArsenalVerifierTests(unittest.TestCase):
    def setUp(self):
        jk_things = [
            '0: walkplayer walkplayer -2.0 0.0 0.05 0.0 0.0 0.0 0',
            '1: strifle strifle -2.0 2.0 0.05 0.0 0.0 0.0 0',
            '2: concrifle concrifle 1.5 0.0 0.05 0.0 0.0 0.0 1',
            '3: raildet raildet 1.5 2.0 0.05 0.0 0.0 0.0 1',
            '4: railcharges railcharges 2.5 2.0 0.05 0.0 0.0 0.0 1',
            '5: repeatergun repeatergun 1.5 -2.0 0.05 0.0 0.0 0.0 1',
            '6: thermdet thermdet 2.5 -2.0 0.05 0.0 0.0 0.0 1',
            '7: bowcaster bowcaster -3.5 0.0 0.05 0.0 0.0 0.0 0',
            '8: bryarpistol bryarpistol -2.0 -2.0 0.05 0.0 0.0 0.0 0',
        ]
        helper = SmartArsenalPlacementTests()
        self.source_world, converted, self.tmap, native_names = helper._build_converted_world(jk_things)
        self.valid_world, _ = mots_arsenal.enrich_mots_arsenal(
            converted, native_template_names=native_names)

    def _check(self, world_text, *, protected=frozenset(), episode_type=2):
        return verify_retail.check_arsenal_scene_things(
            self.source_world, world_text, self.tmap,
            protected_ids=protected, episode_type=episode_type,
            is_ctf=False, restricted_inventory=False, is_stock_armed=True)

    def test_verifier_rejects_deleted_sole_core_weapon_and_cog_protected_upgrade(self):
        rows = bridge.records(self.valid_world, 'things')
        damaged = list(rows)
        damaged[2] = damaged[2].replace('concrifle concrifle', 'carbgun carbgun', 1)
        bad_world = bridge.replace_block(self.valid_world, 'things', damaged,
                                         int(bridge.block(self.valid_world, 'things').group(2)))
        with self.assertRaisesRegex(AssertionError, 'Non-redundant Thing upgraded|Sole core weapon'):
            self._check(bad_world)

    def test_verifier_rejects_pit_sector_wall_clip_floating_and_overlapping_placements(self):
        rows = bridge.records(self.valid_world, 'things')
        cap = int(bridge.block(self.valid_world, 'things').group(2))
        last_idx = len(rows) - 1
        mutations = [
            # Put appended item in 0x40 fall-death sector 2
            (f'{last_idx}: flash_bombs flash_bombs 6.000000 0.000000 -4.950000 0.000000 0.000000 0.000000 2 -1', 'pit sector'),
            # Put appended item floating at z=0.50 over z=0.0 floor
            (f'{last_idx}: flash_bombs flash_bombs 2.000000 -2.000000 0.500000 0.000000 0.000000 0.000000 1 -1', 'not grounded'),
            # Put appended item 0.02 units from solid west wall x=-4.0 (< 0.12 clearance)
            (f'{last_idx}: flash_bombs flash_bombs -3.980000 0.000000 0.050000 0.000000 0.000000 0.000000 0 -1', 'wall/ceiling clearance'),
            # Put appended item overlapping Thing 6 at (2.5, -2.0, 0.05)
            (f'{last_idx}: flash_bombs flash_bombs 2.550000 -2.000000 0.050000 0.000000 0.000000 0.000000 1 -1', 'overlaps existing Thing'),
        ]
        for bad_row, expected_msg in mutations:
            damaged = list(rows[:-1]) + [bad_row]
            bad_world = bridge.replace_block(self.valid_world, 'things', damaged, cap)
            with self.subTest(expected_msg=expected_msg), self.assertRaisesRegex(AssertionError, expected_msg):
                self._check(bad_world)


class SingleplayerArsenalTests(unittest.TestCase):
    def test_sp_episode_mots_arsenal_builds_and_verifies_independently(self):
        native_tpls = _synthetic_native_templates()
        native_cogs = {}
        native_models = {}
        for row in native_tpls:
            for tok in row.split()[2:]:
                if tok.startswith('cog='):
                    c = tok.split('=', 1)[1]
                    native_cogs['cog/' + c] = b'symbols\nend\ncode\nend\n'
                elif tok.startswith('model3d='):
                    m = tok.split('=', 1)[1]
                    native_models['3do/' + m] = b'GEOSET 0\n'
        jk_tpls = [
            'walkplayer none type=player',
            '_powerup none type=item collide=1 move=physics size=0.1 movesize=0.01 respawn=30 typeflags=0x1',
            'bryarpistol _powerup thingflags=0x400 model3d=bryp.3do cog=pow_bryar.cog',
            'strifle _powerup thingflags=0x400 model3d=strp.3do cog=pow_strifle.cog',
            'bowcaster _powerup thingflags=0x400 model3d=bowp.3do cog=pow_crossbow.cog',
            'raildet _powerup thingflags=0x400 model3d=rldp.3do cog=pow_railgun.cog respawn=60',
            'railcharges _powerup thingflags=0x400 model3d=rcrg.3do cog=pow_railcharges.cog',
            'thermdet _powerup thingflags=0x400 model3d=detp.3do cog=pow_thermal.cog',
            'repeatergun _powerup thingflags=0x400 model3d=rptp.3do cog=pow_repeater.cog',
            'concrifle _powerup thingflags=0x400 model3d=conp.3do cog=pow_concrifle.cog respawn=60',
            'ghost none orient=(0.000000/0.000000/0.000000) type=ghost move=path',
        ]
        jk_things = [
            '0: walkplayer walkplayer -2.0 0.0 0.05 0.0 0.0 0.0 0',
            '1: bryarpistol bryarpistol -2.0 -2.0 0.05 0.0 0.0 0.0 0',
            '2: strifle strifle -2.0 2.0 0.05 0.0 0.0 0.0 0',
            '3: bowcaster bowcaster -1.0 0.0 0.05 0.0 0.0 0.0 0',
            '4: repeatergun repeatergun 1.5 -2.0 0.05 0.0 0.0 0.0 1',
            '5: raildet raildet 1.5 2.0 0.05 0.0 0.0 0.0 1',
            '6: railcharges railcharges 2.5 2.0 0.05 0.0 0.0 0.0 1',
            '7: thermdet thermdet 2.5 -2.0 0.05 0.0 0.0 0.0 1',
            '8: concrifle concrifle 1.5 0.0 0.05 0.0 0.0 0.0 1',
        ]
        geom_world = _box_world(things=jk_things, templates=jk_tpls, pit_sector=False)
        # Strip ARCHLIGHTING for raw JK1 source input and prepend resource tables.
        geom_world = geom_world.split('Section: ARCHLIGHTING')[0].rstrip() + '\n'
        jk_scripts = [
            'pow_bryar.cog', 'pow_strifle.cog', 'pow_crossbow.cog', 'pow_railgun.cog',
            'pow_railcharges.cog', 'pow_thermal.cog', 'pow_repeater.cog', 'pow_concrifle.cog',
        ]
        jk_models = ['bryp.3do', 'strp.3do', 'bowp.3do', 'rldp.3do', 'rcrg.3do', 'detp.3do', 'rptp.3do', 'conp.3do']
        tables = {}
        tables['models'] = [f'{i}: {m}' for i, m in enumerate(jk_models)]
        tables['scripts'] = [f'{i}: {s}' for i, s in enumerate(jk_scripts)]
        header = ''.join(
            f'World {label} {len(tables.get(label, []))}\n' +
            ('\n'.join(tables[label]) + '\n' if tables.get(label) else '')
            for label in bridge.TABLES
        )
        raw_world = (header + geom_world).encode('cp1252')
        ep_bytes = b'"Synthetic SP"\nTYPE 1\nSEQ 1\n10: 1 1 LEVEL sp1.jkl 0 0 -1 -1\nend\n'
        originals = {'episode': Gob(build_gob({'episode.jk': ep_bytes, 'jkl/sp1.jkl': raw_world}))}

        jkres_files = {
            **{'cog/' + s: f'# {s}\nsymbols\nend\ncode\nend\n'.encode() for s in jk_scripts},
            **{'3do/' + m: f'# {m}\nGEOSET 0\n'.encode() for m in jk_models},
        }
        # Strip fivepellets and flash_bombs from motssp base to exercise SP supplementation!
        motssp_base = [r for r in native_tpls if r.split()[0] not in {'fivepellets', 'flash_bombs', 'srailcharges', 'npscope', 'eweb', 'ewebammo'}]
        archives = {
            'jkres': Gob(build_gob(jkres_files)),
            'jksnd': Gob(build_gob({'sound/placeholder.wav': b'RIFF'})),
            'jksp': Gob(build_gob({'placeholder.txt': b'jksp'})),
            'motsres': Gob(build_gob({
                'jkl/static.jkl': b'World templates 0\n',
                'misc/items.dat': b'# synthetic items\n',
                **native_cogs, **native_models,
            })),
            'motssnd': Gob(build_gob({'sound/placeholder.wav': b'RIFF'})),
            'motssp': Gob(build_gob({
                'jkl/s1l1_rebelbase.jkl': ('World templates ' + str(len(motssp_base)) + '\n' + '\n'.join(motssp_base) + '\n').encode(),
            })),
        }
        bindings = {
            'pow_bryar.cog': 'pow_bryar_m.cog',
            'pow_strifle.cog': 'pow_strifle_m.cog',
            'pow_crossbow.cog': 'pow_crossbow_m.cog',
            'pow_railgun.cog': 'pow_railgun_m.cog',
            'pow_railcharges.cog': 'pow_railcharges_m.cog',
            'pow_thermal.cog': 'pow_thermal_m.cog',
            'pow_repeater.cog': 'pow_repeater_m.cog',
            'pow_concrifle.cog': 'pow_concrifle_m.cog',
        }
        spec = {
            'mots_arsenal': True,
            'require_full_arsenal': True,
            'owned_hashes': {k: v.sha256 for k, v in archives.items()},
            'archives': [{'sha256': originals['episode'].sha256}],
            'episode_rows': sp_converter.episode_rows(ep_bytes),
            'worlds': {'jkl/sp1.jkl': _sha(raw_world)},
            'native_world': 'jkl/s1l1_rebelbase.jkl',
            'native_cog_bindings': bindings,
            'native_binding_source_sha256': {s: _sha(jkres_files['cog/' + s]) for s in jk_scripts},
            'source_cog_sha256': {},
        }
        recipe_id = 'sp-synthetic-arsenal'
        with patch.dict(sp_converter.sp_catalog.RECIPES, {recipe_id: spec}):
            payload, manifest = sp_converter.build(archives, originals, recipe_id)
            self.assertEqual(manifest['mots_arsenal'], mots_arsenal.ARSENAL_REVISION)
            world_ar = manifest['worlds'][0]['mots_arsenal']['arsenal_counts']
            for item in ('blastechpistol', 'carbgun', 'fivepellets', 'scope',
                         'flash_bombs', 'railseek', 'srailcharges', 'crossbow'):
                self.assertGreaterEqual(world_ar[item], 1)
            with patch.object(sp_converter, 'build', side_effect=AssertionError('builder called')), \
                    patch.object(mots_arsenal, 'enrich_mots_arsenal', side_effect=AssertionError('producer called')):
                report = sp_converter.verify(archives, originals, recipe_id, payload)
            self.assertTrue(report['mots_arsenal_verified'])
            # Tampering with an enriched SP Thing must fail independent SP verification.
            out_gob = Gob(payload)
            sp_world_txt = bridge.text(out_gob.read('jkl/sp1.jkl'))
            self.assertIn('bs_ghost none orient=(0.000000/0.000000/0.000000) type=ghost move=path',
                          bridge.records(sp_world_txt, 'templates'))
            self.assertNotIn('type=bs_ghost', sp_world_txt)
            files = {p: out_gob.read(p) for p in out_gob.entries}
            files['jkl/sp1.jkl'] = files['jkl/sp1.jkl'].replace(b'carbgun carbgun', b'strifle strifle', 1)
            with self.assertRaises(sp_converter.SingleplayerError):
                sp_converter.verify(archives, originals, recipe_id, build_gob(files))
            bad_enum_files = {p: out_gob.read(p) for p in out_gob.entries}
            bad_enum_files['jkl/sp1.jkl'] = bad_enum_files['jkl/sp1.jkl'].replace(b'type=ghost', b'type=bs_ghost', 1)
            with self.assertRaisesRegex(sp_converter.SingleplayerError, 'Invalid template type enum'):
                sp_converter.verify(archives, originals, recipe_id, build_gob(bad_enum_files))


class TemplateParameterEnumTests(unittest.TestCase):
    def test_bridge_rewrite_template_fields_preserves_type_and_move_enums(self):
        names = {
            'ghost': 'br_ghost',
            'path': 'br_path',
            'physics': 'br_physics',
            'debris': 'br_debris',
            'weapon': 'br_weapon',
            'item': 'br_item',
            'cog': 'br_cog',
            '+firecloud': 'br_+firecloud',
            'shrapnel': 'br_shrapnel',
            '+grenade_exp': 'br_+grenade_exp',
            '+smoke': 'br_+smoke',
            '+ebolt': 'br_+ebolt',
            '+gamaxe': 'br_+gamaxe',
        }
        ghost_params = 'orient=(0.000000/0.000000/0.000000) type=ghost move=path'
        self.assertEqual(bridge.rewrite_template_fields(ghost_params, names), ghost_params)

        ref_params = (
            'type=weapon move=physics creatething=+firecloud debris=shrapnel debris=debris '
            'explode=+grenade_exp fleshhit=+grenade_exp trailthing=+smoke weapon=+ebolt weapon2=+gamaxe'
        )
        self.assertEqual(
            bridge.rewrite_template_fields(ref_params, names),
            'type=weapon move=physics creatething=br_+firecloud debris=br_shrapnel debris=br_debris '
            'explode=br_+grenade_exp fleshhit=br_+grenade_exp trailthing=br_+smoke '
            'weapon=br_+ebolt weapon2=br_+gamaxe',
        )
        with self.assertRaisesRegex(bridge.RecipeError, 'Invalid template type enum'):
            bridge.rewrite_template_fields('type=br_ghost move=path', names)
        with self.assertRaisesRegex(bridge.RecipeError, 'Invalid template move enum'):
            bridge.rewrite_template_fields('type=ghost move=br_path', names)

    def test_verify_retail_rejects_prefixed_type_and_move_enums_and_unresolved_refs(self):
        valid_rows = [
            'br_ghost none orient=(0.000000/0.000000/0.000000) type=ghost move=path',
            'br_shrapnel none type=debris move=physics',
            'br_grenade none type=weapon move=physics debris=br_shrapnel',
        ]
        verify_retail.check_template_parameter_enums(valid_rows)
        with self.assertRaisesRegex(AssertionError, 'Invalid Sith thing type enum'):
            verify_retail.check_template_parameter_enums([
                'br_ghost none orient=(0.000000/0.000000/0.000000) type=br_ghost move=path',
            ])
        with self.assertRaisesRegex(AssertionError, 'Invalid Sith move enum'):
            verify_retail.check_template_parameter_enums([
                'br_ghost none orient=(0.000000/0.000000/0.000000) type=ghost move=br_path',
            ])
        with self.assertRaisesRegex(AssertionError, 'Unresolved or out-of-order template reference'):
            verify_retail.check_template_parameter_enums([
                'br_grenade none type=weapon move=physics debris=br_later',
                'br_later none type=debris move=physics',
            ])


@unittest.skipUnless(os.environ.get('WBW_RETAIL_BASELINES'),
                     'Set WBW_RETAIL_BASELINES to run full retail JKDF2/MotS integration checks')
class RetailStockIntegrationTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.archives = bridge.pinned_archives(
            Path(os.environ['WBW_RETAIL_BASELINES']),
            include_jksp=True, include_jkctf=True,
        )

    def test_all_nine_stock_maps_pass_independent_verification_and_arsenal_contracts(self):
        ghost_maps = {
            'nar-shaddaa', 'bespin', 'canyon-oasis', 'battleground',
            'ctf-duel', 'ctf-arena', 'ctf-challenge',
        }
        for key in bridge.STOCK_MAPS:
            with self.subTest(stock_map=key):
                data, manifest = bridge.recipe(self.archives, stock_map=key)
                generated = Gob(data)
                with patch.object(mots_arsenal, 'verify_native_arsenal_sources',
                                  wraps=mots_arsenal.verify_native_arsenal_sources):
                    result = verify_retail.check(self.archives, generated, stock_map=key)
                jkl_paths = [p for p in generated.entries if p.lower().endswith('.jkl')]
                self.assertEqual(len(jkl_paths), 1)
                world_txt = bridge.text(generated.read(jkl_paths[0]))
                tpl_rows = bridge.records(world_txt, 'templates')
                self.assertFalse(any('type=br_' in r.lower() or 'move=br_' in r.lower() for r in tpl_rows))
                tpl_by_name = {r.split()[0].lower(): r for r in tpl_rows}
                if key in ghost_maps:
                    self.assertIn('br_ghost', tpl_by_name)
                    self.assertIn('type=ghost', tpl_by_name['br_ghost'].lower().split())
                ar = manifest['mots_arsenal']
                if key in {'valley', 'battleground'}:
                    self.assertEqual(ar['status'], 'skipped-unarmed-world')
                    self.assertEqual(result['mots_arsenal']['added_paired'], 0)
                    self.assertEqual(result['mots_arsenal']['upgraded_in_place'], 0)
                else:
                    counts = ar['arsenal_counts']
                    for required in ('carbgun', 'fivepellets', 'scope', 'flash_bombs',
                                     'railseek', 'srailcharges', 'crossbow', 'blastechpistol'):
                        self.assertGreaterEqual(counts[required], 1, f'{key} missing {required}')
                    self.assertLessEqual(result['placed_thing_count'], 640)


if __name__ == '__main__':
    unittest.main()
