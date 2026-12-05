"""Workbench regression tests for the five full gameplay overlays and Ninja Kage."""
from pathlib import Path
import json
import os
import re
import tempfile
import unittest

import blackwing_catalog as catalog
import blackwing_service as service
import bridge
from gob import Gob

SOURCES = {
    'mod-goldeneye': ('goldeneye.zip', 33),
    'mod-uwp4': ('uwp4.zip', 0),
    'mod-ss3-beta9': ('ss3beta9.zip', 15),
    'mod-ss3-beta85b': ('ss3beta85bfull.zip', 14),
    'mod-iwp3': ('Iwp3.zip', 45),
    'mod-ss3-guns-v3': ('ss3guns_v3.zip', 0),
    'ninja-kage': ('ninjakage_v7.zip', 29),
}


class GameplayWorkbenchTests(unittest.TestCase):
    def test_independent_selections_and_original_inputs(self):
        for key in SOURCES:
            with self.subTest(key=key):
                row, = catalog.selection([key])
                self.assertEqual(row['kind'], 'mod')
                self.assertTrue(row['requires_archive'])
                self.assertTrue(row['startup_overlay'])
                self.assertTrue(service.original_hashes(key))
                self.assertNotIn(key, catalog.catalog()['default_selection'])

    def test_ss3_static_projectile_relay_preserves_native_calls(self):
        from gameplaymods_converter import translate_cog
        path = 'cog/weap_plasma.cog'
        declarations = "template projectile1=+plasma local\nsound fireSound1=plasma.wav local\n"
        original = "dummy = FireProjectile(player, projectile1, fireSound1, 8, '0.0168 0.1896 0.00', '0 0 0', 1.0, 0x30, autoAimFOV, autoAimFOV*2);"
        native = original.replace('projectile1', 'projectile2')
        body = declarations + original + '\n' + native
        self.assertEqual(translate_cog(body, {}, path, 'mod-ss3-guns-v3'),
                         declarations + 'SendTrigger(-1, 17807, 0, 0, autoAimFOV, 0);\n' + native)
        self.assertEqual(translate_cog(body, {}, path, 'mod-ss3-beta9'), body)
        with self.assertRaisesRegex(ValueError, "scale flags"):
            translate_cog(body.replace('0x30', '0x40'), {}, path, 'mod-ss3-guns-v3')
        with self.assertRaisesRegex(ValueError, "projectile identity"):
            translate_cog(body.replace('+plasma', '+other'), {}, path, 'mod-ss3-guns-v3')

    def test_ss3_beta85b_pins_only_the_mod_gob_of_its_bundle(self):
        row, = catalog.selection(['mod-ss3-beta85b'])
        self.assertEqual((row['status'], row['source_url']), ('prototype', 'https://www.massassi.net/levels/files/2589.shtml'))
        from gameplaymods_converter import recipe_details
        spec = recipe_details('mod-ss3-beta85b')
        self.assertEqual(spec['gob_member'], 'ss3resource.gob')
        self.assertTrue(any('ss3mplevels.GOB' in line for line in spec['source_limits']))

    def test_ss3_beta85b_pyro_triggers_keep_jk_slot_ten(self):
        from gameplaymods_converter import translate_cog
        path = 'cog/weap_pyro.cog'
        body = 'SendTrigger(-1, GetCurWeapon(player)*100+20, player, mode, GetPlayerTeam(player), 0);'
        self.assertEqual(translate_cog(body, {}, path, 'mod-ss3-beta85b'),
                         'SendTrigger(-1, 10*100+20, player, mode, GetPlayerTeam(player), 0);')
        # Beta 9 binds its pyro to slot 9, whose MotS ordinal already matches.
        self.assertEqual(translate_cog(body, {}, path, 'mod-ss3-beta9'), body)

    def test_ss3_beta85b_cached_weapon_ordinals_become_bins(self):
        from gameplaymods_converter import translate_cog
        path = 'cog/item_grenade.cog'
        body = ('lastweapon = GetCurWeapon(player);\nSendMessage(GetInvCog(player, lastweapon), deselected);\n'
                'else SelectWeapon(player, lastweapon);\n')
        expected = body.replace('player, lastweapon)', 'player, GetWeaponBin(lastweapon))')
        self.assertEqual(translate_cog(body, {}, path, 'mod-ss3-beta85b'), expected)
        self.assertEqual(translate_cog(body, {}, path, 'mod-ss3-beta9'), body)
        with self.assertRaisesRegex(ValueError, 'cached weapon calls'):
            translate_cog(body.replace('else SelectWeapon(player, lastweapon);\n', ''), {}, path, 'mod-ss3-beta85b')

    def test_character_export_requires_explicit_ninja_selection(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            jk, mots = root / 'jk', root / 'mots'
            jk.mkdir()
            mots.mkdir()
            player = jk / 'character.mpc'
            player.write_bytes(b'local input fixture')
            request = dict(ids=['mod-goldeneye'], jk_root=str(jk), mots_root=str(mots),
                           output_dir=str(root / 'out'), ninja_character=str(player))
            with self.assertRaisesRegex(ValueError, 'requires Ninja Kage'):
                service.validate_request(request)
            request['ids'] = ['ninja-kage']
            self.assertEqual(service.validate_request(request)[1]['ninja_character'], player.resolve())

    @unittest.skipUnless(os.environ.get('WBW_RETAIL_BASELINES') and os.environ.get('WBW_GAMEPLAY_ORIGINALS'),
                         'Supply owned retail baselines and the seven pinned original ZIPs')
    def test_workbench_rebuilds_and_preserves_native_roster_and_personalities(self):
        base = Path(os.environ['WBW_RETAIL_BASELINES'])
        inputs = Path(os.environ['WBW_GAMEPLAY_ORIGINALS'])
        native = bridge.pinned_archives(base)['motsres'].read('misc/models.dat')
        def rows(table):
            return [line.split(b'#')[0].split() for line in table.splitlines()
                    if re.match(rb'^\s*\d+:', line)]
        stock = rows(native)
        self.assertEqual(len(stock), 55)
        with tempfile.TemporaryDirectory() as out:
            request = dict(ids=list(SOURCES), jk_root=str(base/'jkdf2-steam-clean'),
                           mots_root=str(base/'mots-retail-clean'), output_dir=out,
                           archives={k:str(inputs/f) for k,(f,_) in SOURCES.items()})
            first = service.convert_selected(request)
            second = service.convert_selected(request)
            self.assertEqual(len(first), len(SOURCES))
            for one, two in zip(first, second):
                with self.subTest(recipe=one['id']):
                    self.assertEqual(one['status'], 'verified', one)
                    self.assertEqual(two['status'], 'verified', two)
                    self.assertTrue(two['reused'])
                    self.assertEqual(one['sha256'], two['sha256'])
                    mod = Gob.open(one['output'])
                    table = mod.read('misc/models.dat') if 'misc/models.dat' in mod.entries else native
                    roster = rows(table)
                    self.assertEqual(roster[:55], stock)
                    self.assertEqual(len(roster) - 55, SOURCES[one['id']][1])
                    self.assertTrue(all(len(row) == 4 for row in roster[55:]))
                    receipt = json.loads(Path(one['receipt']).read_bytes())
                    self.assertEqual(receipt['original_archive_sha256'],
                                     service.digest(inputs / SOURCES[one['id']][0]))
                    self.assertTrue(receipt['tracked_archives'])
