"""Independent scene invariants and repeat-build checks against user-owned inputs."""
import argparse
from collections import Counter, deque
import hashlib
import json
import math
from pathlib import Path
import re

import bridge
import custom_registry
import blackwing_revisions
from gob import Gob, build_gob


# Kept independently of the recipe table so a recipe selecting the wrong world
# cannot validate itself. These names come from the owned JK episode directory.
STOCK_WORLDS = {
    'nar-shaddaa': ('jkmp', 'jkl/m2.jkl', 'br_narshaddaa'),
    'bespin': ('jkmp', 'jkl/m4.jkl', 'br_bespin'),
    'blades-of-death': ('jkmp', 'jkl/m5.jkl', 'br_blades'),
    'canyon-oasis': ('jkmp', 'jkl/m10.jkl', 'br_canyon'),
    'valley': ('jkmp', 'jkl/m_boss15.jkl', 'br_valley'),
    'battleground': ('jkmp', 'jkl/m_boss17.jkl', 'br_battleground'),
    'ctf-duel': ('jkctf', 'jkl/c1.jkl', 'br_ctf_duel'),
    'ctf-arena': ('jkctf', 'jkl/c2.jkl', 'br_ctf_arena'),
    'ctf-challenge': ('jkctf', 'jkl/c3.jkl', 'br_ctf_challenge'),
}
INDEPENDENT_TEMPLATE_FIELDS = frozenset({
    'creatething', 'debris', 'explode', 'fleshhit', 'trailthing', 'weapon', 'weapon2',
})
INDEPENDENT_THING_TYPES = frozenset({
    'free', 'camera', 'actor', 'weapon', 'debris', 'item',
    'explosion', 'cog', 'ghost', 'corpse', 'player', 'particle',
})
INDEPENDENT_MOVE_TYPES = frozenset({'none', 'path', 'physics'})


def check_template_parameter_enums(output_rows, *, source_rows=None, template_aliases=None):
    """Independently enforce Sith thing type/move enums and template-ref order."""
    known = {'none'}
    aliases = {k.lower(): v.lower() for k, v in (template_aliases or {}).items()}
    source_defined = ({row.split()[0].lower() for row in source_rows}
                      if source_rows is not None else None)
    source_by_output = {}
    if source_rows is not None:
        for row in source_rows:
            src_tokens = row.split()
            src_name = src_tokens[0].lower()
            out_br = aliases.get(src_name, 'br_' + src_name)
            out_bs = 'walkplayer' if src_name == 'walkplayer' else aliases.get(src_name, 'bs_' + src_name)
            source_by_output[out_br] = src_tokens[2:]
            source_by_output[out_bs] = src_tokens[2:]
    for row in output_rows:
        tokens = row.split()
        assert len(tokens) >= 2, f'Malformed output template row: {row}'
        name, parent = tokens[0].lower(), tokens[1].lower()
        assert parent in known, (name, parent)
        src_params = source_by_output.get(name)
        src_field_vals = {}
        if src_params is not None:
            for st in src_params:
                if '=' in st:
                    sk, sv = st.split('=', 1)
                    src_field_vals.setdefault(sk.lower(), []).append(sv.lower())
        seen_field_idx = Counter()
        for token in tokens[2:]:
            if '=' not in token:
                continue
            field, value = token.split('=', 1)
            key = field.lower()
            lowered = value.lower()
            if key == 'type':
                assert lowered in INDEPENDENT_THING_TYPES, (
                    f'Invalid Sith thing type enum on template {name}: {token}'
                )
            elif key == 'move':
                assert lowered in INDEPENDENT_MOVE_TYPES, (
                    f'Invalid Sith move enum on template {name}: {token}'
                )
            elif key in INDEPENDENT_TEMPLATE_FIELDS:
                idx = seen_field_idx[key]
                seen_field_idx[key] += 1
                must_resolve = True
                if source_defined is not None and src_params is not None:
                    orig_vals = src_field_vals.get(key, [])
                    if idx < len(orig_vals) and orig_vals[idx] not in source_defined and orig_vals[idx] != 'none':
                        must_resolve = False
                if must_resolve:
                    assert lowered in known, (
                        f'Unresolved or out-of-order template reference on {name}: {token}'
                    )
        known.add(name)


def game_payload(generated, expected_recipe, *, role='primary'):
    """Validate tracking and expose only the canonical game archive to checks.

    A marker does not establish conversion correctness: the returned payload
    still passes the existing source reconstruction and repeat-build checks.
    """
    allowed = {expected_recipe} if isinstance(expected_recipe, str) else set(expected_recipe)
    marker = blackwing_revisions.validate_archive(generated.data)
    if marker is None:
        return generated, None
    assert marker['id'] in allowed, 'Tracked archive belongs to a different selected recipe'
    assert marker['role'] == role, 'Tracked archive has the wrong primary/startup role'
    payload = Gob(build_gob({name: generated.read(name) for name in generated.entries
                             if name != blackwing_revisions.MARKER_NAME}), generated.label)
    assert payload.sha256 == marker['payload_sha256'], 'Tracked game-payload hash mismatch'
    return payload, marker


def resolve_output(directory, legacy_filename, expected_recipe, *, role='primary'):
    """Select one legacy output or a valid marked output, including renamed ones.

    A suffixed filename without a marker cannot assert identity. Multiple
    matching outputs are rejected instead of choosing whichever loads first.
    """
    directory = Path(directory).absolute()
    allowed = {expected_recipe} if isinstance(expected_recipe, str) else set(expected_recipe)
    catalog = [dict(id=key, title=key, kind='verification',
                    revision=blackwing_revisions.RECIPE_REVISIONS.get(key, 1),
                    legacy_filenames=[legacy_filename]) for key in sorted(allowed)]
    report = blackwing_revisions.scan_installation(directory, catalog)
    assert not report['truncated'], 'Archive lookup was incomplete: ' + '; '.join(report['warnings'])
    candidates = []
    for row in report['results']:
        path = Path(row['path'])
        # A startup/episode lookup refers to this exact directory; do not select
        # a similarly marked archive from another family's nested output folder.
        if path.parent != directory:
            continue
        legacy_name = path.name.lower() == legacy_filename.lower()
        marked_identity = row['id'] in allowed and row['role'] == role
        if not legacy_name and not marked_identity:
            continue
        generated = Gob.open(path)
        _, marker = game_payload(generated, allowed, role=role)
        assert marker is not None or legacy_name, 'Unmarked renamed archive has no verified recipe identity'
        candidates.append(path)
    assert len(candidates) == 1, ('Expected exactly one output for ' + ', '.join(sorted(allowed))
                                  + '; found ' + str(len(candidates)))
    return candidates[0]


def tracked_result(result, original, payload, marker):
    """Report the actual delivered hash separately from its verified payload."""
    if marker is not None:
        result.update(sha256=original.sha256, payload_sha256=payload.sha256,
                      tracking=marker)
    return result


# Independent compatibility contract. Never derive this from the converter's
# tables: a wrong producer binding or edited game script must fail verification.
FORCE_PICKUP_BINDINGS = {
    'pow_mana.cog': 'wbw_forceboost.cog',
    'pow_lightside.cog': 'wbw_forcesurge.cog',
    'pow_darkside.cog': 'wbw_forcesurge.cog',
}
FORCE_PICKUP_SOURCES = {
    'wbw_forceboost.cog': ('cog/pow_mana.cog',
        '8147b03115c1d9e8ff8c883a547c6ffe689751a46d27b84dc6ac7544bf3ace11', 2, 3),
    'wbw_forcesurge.cog': ('cog/pow_darkside.cog',
        'e57ec1e2e0421e303015b97266d4a2c502aeb0f9ed1ca05a8375ba295f650ddf', 1, 1),
}
FORCE_PICKUP_VISUALS = {
    'wbw_forceboost.cog': ('dark.3do', 'manaboost', 'pow_mana.cog',
        '3do/dark.3do', '83710448bde751d04df8b378c7de5f7ef56cd701054dfb72b405c03358561fc0',
        {'mat/00twinkle.mat': '2905c646dd2bf5020e5b0ca666dc43040045aaf7e645be34a6d05bf5a2ca2967'}),
    'wbw_forcesurge.cog': ('mana1.3do', 'darkside', 'pow_darkside.cog',
        '3do/mana1.3do', 'f62e393d4f391000118a33275071217cea3efb019f14992ecd1d9610fb684ed6',
        {'3do/mat/dark.mat': '6ac61efc7e39ca34d1485d528ae06acac556b45db213f8e58cc9dafc3cbbb5c1'}),
}

# Independent MotS arsenal compatibility contract: never import or call
# mots_arsenal producer helpers here.
ARSENAL_RUNTIME_OVERRIDES = {'pow_bryar.cog': 'pow_blastech_m.cog'}
ARSENAL_RESTRICTED_INVENTORY_COGS = frozenset({
    'nteleport&noguns.cog', 'gunhandling.cog', 'nogunsector.cog',
})
ARSENAL_WORLD_PINS = {
    'jkl/k1.jkl': '6ff496d6aa2434fc392da0bf1a160e3f48b312cd54c3da677bf5669ff6cfb681',
    'jkl/k2.jkl': '79192605df083e7ad3881b7274a26eb056bff6e9f695528a662ed3c989012dca',
    'jkl/mdm07_vaporator.jkl': '04a7904f200614579eadf94b66efc5a0f5014fdb028fcbaa4992d90681d0dd2d',
}
ARSENAL_EXTRA_ROWS = (
    ('powerboost', '_powerup', 'thingflags=0x400', 'model3d=boost.3do', 'cog=pow_powerboost.cog', 'respawn=60'),
    ('srailcharges', '_cpowerup', 'thingflags=0x400', 'model3d=scrg.3do', 'cog=pow_srailcharges_m.cog'),
    ('greedopistol', '_powerup', 'thingflags=0x400', 'model3d=ggun.3do', 'cog=pow_blastech_m.cog'),
    ('npscope', 'scope', 'typeflags=0x9'),
    ('ewebammo', '_powerup', 'thingflags=0x400', 'model3d=epack.3do', 'cog=pow_ewebammo_m.cog'),
    ('eweb', '_powerup', 'type=cog', 'move=path', 'thingflags=0x400', 'model3d=eweb.3do', 'cog=pow_eweb_m.cog'),
)
ARSENAL_RESOURCE_PINS = {
    '3do/blsp.3do': '0fc78b223c7f167be544b24b122e0bbcedc9975c46f125519ecb720171df2829',
    '3do/ggun.3do': '662ecbd50339c3454822df634c6238757e3bcce578a8501dcb377991a4c101b3',
    '3do/strp.3do': '481af0a9c04d510769ff7d18901fdd95e158fe8d19990f456398e02323aba8ce',
    '3do/scpe.3do': 'dbe1618931de9d6968b0490f3adb166cc54532c075d3fb5be1d5fd716cdc3f88',
    '3do/detp.3do': '8e4a1d0ae8bcc8a8029f05ff28af46ba06bdb617337f399849100a4c343708c2',
    '3do/detp_1.3do': '30117e90c0af26f181904b91d71fbfc885d2615909ce6f1d79e0ba2813c593e9',
    '3do/flsp.3do': '08d0ddacbd34b3cb40e932ccbb53c4772e0b83fab860cd76206b357dd23c5ed6',
    '3do/flsp_1.3do': '4ef28d81a491d487fa346b5a6550b09d4c8bbcaadab0349c41208894ea37551e',
    '3do/bowp.3do': '6edc9ebac36cca2f2675c0351d03f83a1b5a410ae8bd86ace1fa40df9b1bc5a4',
    '3do/rptp.3do': '7fdf865161ea0658ffa59b4c579a6e7d1285cb1bdb5f198517d6740710de4596',
    '3do/rldp.3do': '09432dba5a66b20b224a62585cead7ff7f61945ad2b6a4a3b4f955a0d3c15e15',
    '3do/rcrg.3do': 'aa134b00798ae6b90bfab68e8325be6823ed8e977c33d3e3fd4501c892a06e65',
    '3do/skrp.3do': 'd3730daf00b2e4b8874bb1562f69728d6ed66aa305ac4dca2675a07840e964df',
    '3do/scrg.3do': '174759778aab9010a9822101a3d62b610d58118c09a1c01c93ead2f30bbe1f49',
    '3do/seqp.3do': '08b4c22fcd73d08cc38677254c93b95c1e106d4ddf56f0e9172d65030079fd3a',
    '3do/seqp_1.3do': '9ad46519c264ba4eeca5116c59dec3510ecbb8970d937a8e5c170d2b1a18c178',
    '3do/conp.3do': '3c936b87b89bfda8e9b5e787fe973ffc20d34975d553123a0522a700f7633cc7',
    '3do/cbnp.3do': '7d013e37f8f96daa682a793261edcd2bb5368c316b827543f42ad1e058f68785',
    '3do/cbnpk5.3do': '9076487ad0a0493550c495eeb9d285a3be9863ba4108a49d84d88a654a59ec4c',
    '3do/sabp.3do': '85a6bb1c0328b6b5df07ede32401a161c49a5158bc9eabcf63a1c88c96ee228b',
    '3do/ecel.3do': 'e31ff4aa16c08b9756b186497a2623a3e90f4fab724e3137e66152468d68cdf0',
    '3do/pcel.3do': '43531a0a9a626ae30c3e188e74db75274898f85b52e3f6839d31c7c4187c5cc0',
    '3do/battery.3do': '7e86ad536535efce77ed019a042dc209ddf09e5d299abe56e882402c3df27632',
    '3do/boost.3do': '99d8a3193c0623dcb9466414fee3f916e4aa6f760f894e192c37be2373469f43',
    '3do/bact.3do': '127b3b8d895df72bc5df5595bad308e6d3463429122450422c7e336ec535ffa6',
    '3do/hepk.3do': 'd683544da2b4e4c2fa38b12071cebdaef471d6ffcb102a5f705acfd0d5b4ac01',
    '3do/shld.3do': '7e3d5f87006805e6054110e32615ce002f642d3d8d6f70b681fd8de388757d33',
    '3do/vest.3do': '9a40bde65086ad583e0dfb9b8fcadb92ef8f5f79b7198d5ffc9190b75312d477',
    '3do/vestl.3do': 'cd8409720e878873559fe4e877501628eed9b4e52dbead7e9dfc45eccd135421',
    '3do/gogl.3do': '2392c0bd6181d1dadf4e620bbc59078c9d105d3d20f32858889a6c4ed76d0361',
    '3do/packrev.3do': 'a5ad54ff3f3085e6ca557c6bac37cc07bafe38d1a2ab4768f07390fb4e03677a',
    '3do/eweb.3do': '7a810480f06823c5874ebce77691ef5aebe1d833fea32898e5c4db1c53db7365',
    '3do/epack.3do': '1dfce8b3b7fec0cfced98449bfdee47cc60076609929d92b16773123707a7f4f',
    'cog/pow_carbgun_m.cog': '6678d7772d03c170d39a775ef57a2bb018bb87065a480068a819de65919c2b57',
    'cog/pow_carbpellets_m.cog': '3d8bf6c0f62fe234a076cc872151c27fb03863f7435825f770a06c99cc13df80',
    'cog/pow_scope_m.cog': 'c6db6c3fdd077686b07f1d270a32646795d4c16ba35d325bfb58277078f816a0',
    'cog/pow_flashbombs_m.cog': '7d2d9410843b2b5a8a98ca0c0785f8aabc1a4b558bacfe0150b300486c8dec29',
    'cog/pow_single_flashbomb_m.cog': '872c40335412ba75584253738d6b4cf62ee36ec185e30a1bf40521d89565cc0e',
    'cog/pow_railseek_m.cog': 'f3beb0efadd9034aa113bf41b4339a9e299dccbcf56d14880d2d6a6c4f4cdc05',
    'cog/pow_srailcharges_m.cog': '76b43fbb5d1c40e938315e243100d2ce5354e778b098d20bbb876ba3856a8d37',
    'cog/pow_crossbow_m.cog': 'db38dec5d8c2399dda3903836be1fc186ae6ed60b6530dc512e9803f9e1f269c',
    'cog/pow_blastech_m.cog': 'c35d76940c60eef241162dc041b8cf93757f2c19b3fa53cb8aece1bc4ae40d4a',
    'cog/pow_eweb_m.cog': 'f9be2389dfb92eb6ed85a3575d7e695e7ef3938f18a0ec59bdd1e7cc3d54eaf3',
    'cog/pow_ewebammo_m.cog': '67eba92dbc2284d96d8df142161df0e673a1769bc503b47da9b1a9c22e3d2140',
    'cog/pow_powerboost.cog': '39d97eb086c351d278ff688243ce643b6609586293e0ddf4279a690d40e822c2',
}
ARSENAL_STANDARD_PICKUPS = {
    'bryarpistol': ('blastechpistol', 'pow_blastech_m.cog', 'bryp.3do', 'blsp.3do', 30.0),
    'blastechpistol': ('blastechpistol', 'pow_blastech_m.cog', 'blsp.3do', 'blsp.3do', 30.0),
    'strifle': ('strifle', 'pow_strifle_m.cog', 'strp.3do', 'strp.3do', 30.0),
    'detonator': ('detonator', 'pow_thermal_m.cog', 'detp.3do', 'detp.3do', 30.0),
    'thermdet': ('detonator', 'pow_thermal_m.cog', 'detp.3do', 'detp.3do', 30.0),
    'singledetonator': ('singledetonator', 'pow_single_thermal_m.cog', 'detp_1.3do', 'detp_1.3do', 30.0),
    'crossbow': ('crossbow', 'pow_crossbow_m.cog', 'bowp.3do', 'bowp.3do', 30.0),
    'bowcaster': ('crossbow', 'pow_crossbow_m.cog', 'bowp.3do', 'bowp.3do', 30.0),
    'repeatergun': ('repeatergun', 'pow_repeater_m.cog', 'rptp.3do', 'rptp.3do', 30.0),
    'railgun': ('railgun', 'pow_railgun_m.cog', 'rldp.3do', 'rldp.3do', 60.0),
    'raildet': ('railgun', 'pow_railgun_m.cog', 'rldp.3do', 'rldp.3do', 60.0),
    'railcharges': ('railcharges', 'pow_railcharges_m.cog', 'rcrg.3do', 'rcrg.3do', 30.0),
    'seqcharge': ('seqcharge', 'pow_sequencer_m.cog', 'seqp.3do', 'seqp.3do', 30.0),
    'singleseqcharge': ('singleseqcharge', 'pow_single_sequencer_m.cog', 'seqp_1.3do', 'seqp_1.3do', 30.0),
    'concrifle': ('concrifle', 'pow_concrifle_m.cog', 'conp.3do', 'conp.3do', 60.0),
    'lightsaber': ('lightsaber', 'pow_saber_m.cog', 'sabp.3do', 'sabp.3do', 30.0),
    'energycell': ('energycell', 'pow_energy_m.cog', 'ecel.3do', 'ecel.3do', 30.0),
    'powercell': ('powercell', 'pow_power_m.cog', 'pcel.3do', 'pcel.3do', 30.0),
    'battery': ('battery', 'pow_battery_m.cog', 'battery.3do', 'battery.3do', 30.0),
    'powerboost': ('powerboost', 'pow_powerboost.cog', 'boost.3do', 'boost.3do', 60.0),
    'bactatank': ('bactatank', 'pow_bacta.cog', 'bact.3do', 'bact.3do', 60.0),
    'healthpack': ('healthpack', 'pow_health.cog', 'hepk.3do', 'hepk.3do', 30.0),
    'shieldrecharge': ('shieldrecharge', 'pow_shields.cog', 'shld.3do', 'shld.3do', 30.0),
    'fullshield': ('fullshield', 'pow_vest.cog', 'vest.3do', 'vest.3do', 60.0),
    'supershield': ('supershield', 'pow_supershield.cog', 'vestl.3do', 'vestl.3do', 60.0),
    'goggles': ('goggles', 'pow_goggles.cog', 'gogl.3do', 'gogl.3do', 60.0),
    'revivepack': ('revivepack', 'pow_revive.cog', 'packrev.3do', 'packrev.3do', 60.0),
}
ARSENAL_VISUAL_MAP = {
    **{(cog, jk_model): mots_model for _, cog, jk_model, mots_model, _ in ARSENAL_STANDARD_PICKUPS.values()},
    ('pow_bryar_m.cog', 'bryp.3do'): 'blsp.3do',
}
ARSENAL_DIRECT_ALIASES = {
    'bowcaster': 'crossbow',
    'raildet': 'railgun',
    'thermdet': 'detonator',
    'bryarpistol': 'blastechpistol',
}
ARSENAL_COG_ROLES = {
    'pow_blastech_m.cog': 'blastechpistol',
    'pow_bryar_m.cog': 'blastechpistol',
    'pow_strifle_m.cog': 'strifle',
    'pow_scope_m.cog': 'scope',
    'pow_thermal_m.cog': 'detonator',
    'pow_single_thermal_m.cog': 'singledetonator',
    'pow_flashbombs_m.cog': 'flash_bombs',
    'pow_single_flashbomb_m.cog': 'singleflashbomb',
    'pow_crossbow_m.cog': 'crossbow',
    'pow_repeater_m.cog': 'repeatergun',
    'pow_railgun_m.cog': 'railgun',
    'pow_railcharges_m.cog': 'railcharges',
    'pow_railseek_m.cog': 'railseek',
    'pow_srailcharges_m.cog': 'srailcharges',
    'pow_sequencer_m.cog': 'seqcharge',
    'pow_single_sequencer_m.cog': 'singleseqcharge',
    'pow_concrifle_m.cog': 'concrifle',
    'pow_carbgun_m.cog': 'carbgun',
    'pow_carbpellets_m.cog': 'fivepellets',
    'pow_eweb_m.cog': 'eweb',
    'pow_ewebammo_m.cog': 'ewebammo',
    'pow_energy_m.cog': 'energycell',
    'pow_power_m.cog': 'powercell',
    'pow_saber_m.cog': 'lightsaber',
}
ARSENAL_FIREARM_ROLES = frozenset({
    'blastechpistol', 'strifle', 'detonator', 'singledetonator',
    'flash_bombs', 'singleflashbomb', 'crossbow', 'repeatergun',
    'railgun', 'railseek', 'seqcharge', 'singleseqcharge',
    'concrifle', 'carbgun', 'eweb',
})
ARSENAL_UPGRADE_TARGETS = frozenset({
    'carbgun', 'fivepellets', 'railseek', 'srailcharges',
    'flash_bombs', 'singleflashbomb', 'crossbow', 'scope',
})
ARSENAL_PAIRED_TARGETS = frozenset({
    'scope', 'carbgun', 'fivepellets', 'railseek', 'srailcharges',
    'flash_bombs', 'singleflashbomb', 'crossbow', 'blastechpistol',
})


ARSENAL_SP_EXTRA_ROWS = (
    ('fivepellets', '_cpowerup', 'thingflags=0x400', 'model3d=cbnpk5.3do', 'cog=pow_carbpellets_m.cog'),
    ('flash_bombs', '_cpowerup', 'thingflags=0x400', 'model3d=flsp.3do', 'cog=pow_flashbombs_m.cog'),
    *ARSENAL_EXTRA_ROWS,
)


def supplement_native_arsenal_rows(native_rows, *, sp_mode=False):
    """Independently append missing retail MotS arsenal rows after base parents."""
    result = list(native_rows)
    known = {row.split()[0].lower() for row in result}
    for extra in (ARSENAL_SP_EXTRA_ROWS if sp_mode else ARSENAL_EXTRA_ROWS):
        if extra[0] not in known and extra[1] in known:
            result.append(' '.join(extra))
            known.add(extra[0])
    return result


def native_arsenal_pickup_rows(rows, *, custom_models=frozenset(), prefix='br_'):
    """Independently rewrite standard JK pickup models to native MotS 3DOs."""
    custom_lower = {name.lower() for name in custom_models}
    inherited = {}
    converted = {}
    result = []
    for row in rows:
        values = {**inherited.get(row[1].lower(), {})}
        values.update(field.lower().split('=', 1) for field in row[2:] if '=' in field)
        inherited[row[0].lower()] = values
        copied = list(row)
        model = values.get('model3d', '')
        target_model = None
        if model.startswith(prefix):
            jk_model = model[len(prefix):]
            if jk_model not in custom_lower:
                target_model = ARSENAL_VISUAL_MAP.get((values.get('cog', ''), jk_model))
        if target_model is not None:
            positions = [i for i in range(2, len(copied)) if copied[i].lower().startswith('model3d=')]
            assert len(positions) <= 1, 'Independent duplicate pickup model declaration: ' + row[0]
            if positions:
                copied[positions[0]] = 'model3d=' + target_model
            else:
                copied.append('model3d=' + target_model)
        else:
            parent_actual = converted.get(copied[1].lower(), {})
            has_model = any(token.lower().startswith('model3d=') for token in copied[2:])
            if not has_model and model and parent_actual.get('model3d') != model:
                copied.append('model3d=' + model)
        actual = dict(converted.get(copied[1].lower(), {}))
        actual.update(field.lower().split('=', 1) for field in copied[2:] if '=' in field)
        converted[copied[0].lower()] = actual
        result.append(copied)
    return result


def check_native_arsenal_resources(archives, generated, output_world_text):
    """Independently check MotS arsenal source pins, templates and preloads."""
    for world_path, expected_sha in ARSENAL_WORLD_PINS.items():
        raw = archives['motsmp'].read(world_path)
        assert hashlib.sha256(raw).hexdigest() == expected_sha, 'Independent MotS arsenal template world pin: ' + world_path
    k2_templates = {r.split()[0].lower(): tuple(r.split())
                    for r in bridge.records(bridge.text(archives['motsmp'].read('jkl/k2.jkl')), 'templates')}
    mdm07_templates = {r.split()[0].lower(): tuple(r.split())
                       for r in bridge.records(bridge.text(archives['motsmp'].read('jkl/mdm07_vaporator.jkl')), 'templates')}
    assert k2_templates.get('powerboost') == ARSENAL_EXTRA_ROWS[0], 'Independent native powerboost template pin'
    assert mdm07_templates.get('srailcharges') == ARSENAL_EXTRA_ROWS[1], 'Independent native srailcharges template pin'
    assert mdm07_templates.get('greedopistol') == ARSENAL_EXTRA_ROWS[2], 'Independent native greedopistol template pin'
    for path, expected_sha in ARSENAL_RESOURCE_PINS.items():
        original = archives['motsres'].read(path)
        assert hashlib.sha256(original).hexdigest() == expected_sha, 'Independent native MotS arsenal pin: ' + path
        overrides = [entry for entry in generated.entries if Path(entry).name.lower() == Path(path).name.lower()]
        assert all(generated.read(entry) == original for entry in overrides), 'Independent unauthorized native arsenal override: ' + path
    output_templates = {r.split()[0].lower(): tuple(r.split()) for r in bridge.records(output_world_text, 'templates')}
    for extra in ARSENAL_EXTRA_ROWS:
        assert output_templates.get(extra[0]) == extra, 'Independent supplemental MotS arsenal template missing: ' + extra[0]
    for required in ('carbgun', 'fivepellets', 'scope', 'flash_bombs', 'singleflashbomb', 'railseek', 'crossbow', 'blastechpistol'):
        assert required in output_templates, 'Independent native MotS arsenal template missing: ' + required
    models = {row.split()[1].lower() for row in bridge.records(output_world_text, 'models')}
    scripts = {row.split()[1].lower() for row in bridge.records(output_world_text, 'scripts')}
    for model in ('cbnp.3do', 'cbnpk5.3do', 'scpe.3do', 'flsp.3do', 'flsp_1.3do', 'skrp.3do', 'scrg.3do', 'bowp.3do', 'blsp.3do', 'boost.3do', 'ggun.3do', 'eweb.3do', 'epack.3do'):
        assert model in models, 'Independent MotS arsenal model preload missing: ' + model
    for script in ('pow_carbgun_m.cog', 'pow_carbpellets_m.cog', 'pow_scope_m.cog', 'pow_flashbombs_m.cog', 'pow_single_flashbomb_m.cog', 'pow_railseek_m.cog', 'pow_srailcharges_m.cog', 'pow_crossbow_m.cog', 'pow_blastech_m.cog', 'pow_powerboost.cog', 'pow_eweb_m.cog', 'pow_ewebammo_m.cog'):
        assert script in scripts, 'Independent MotS arsenal script preload missing: ' + script


def independent_canonical_thing_map(source_template_rows, runtime_names, native_names, *,
                                    custom_models=frozenset(), template_aliases=None,
                                    native_template_overrides=None, prefix='br_'):
    """Independently compute standard JK1 -> canonical MotS Thing template map."""
    aliases = {k.lower(): v for k, v in (template_aliases or {}).items()}
    overrides = {k.lower() for k in (native_template_overrides or {})}
    custom_lower = {m.lower() for m in custom_models}
    native_lower = {n.lower() for n in native_names}
    effective = {}
    for row in source_template_rows:
        words = row.split()
        fields = dict(effective.get(words[1].lower(), {}))
        fields.update(tok.lower().split('=', 1) for tok in words[2:] if '=' in tok)
        effective[words[0].lower()] = fields
    # Accept only stock physics values on a pickup replaced wholesale. Exact
    # vector spellings come from the pinned stock worlds. Other fields must
    # survive on an authored, namespaced template.
    stock_scalars = {'collide': 1, 'size': .1, 'movesize': .01, 'surfdrag': 3,
                     'airdrag': 1, 'mass': 10, 'height': .05}
    stock_literals = {'orient': '(0.000000/0.000000/0.000000)',
                      'angvel': '(0.000000/90.000000/0.000000)', 'physflags': '0x400000'}
    compared = {'type', 'move', 'model3d', 'cog', 'respawn', 'typeflags', 'thingflags'}
    mapping = {}
    for name, fields in effective.items():
        if name == 'walkplayer' and prefix == 'bs_':
            mapping[name] = 'walkplayer'
            continue
        if name in aliases:
            mapping[name] = aliases[name]
            continue
        spec = ARSENAL_STANDARD_PICKUPS.get(name)
        try:
            normal_physics = all(
                (float(fields[k]) == stock_scalars[k] if k in stock_scalars
                 else fields[k] == stock_literals.get(k)) for k in fields.keys() - compared)
        except ValueError:
            normal_physics = False
        if spec is not None and normal_physics:
            mots_tpl, expected_cog, jk_model, mots_model, expected_respawn = spec
            mapped_cog = runtime_names.get(fields.get('cog', ''), fields.get('cog', ''))
            model = fields.get('model3d', '')
            if (mots_tpl not in overrides and mots_tpl in native_lower
                    and fields.get('type') == 'item' and fields.get('move') == 'physics'
                    and mapped_cog == expected_cog
                    and model in {jk_model, mots_model} and model not in custom_lower
                    and int(fields.get('typeflags', '0x1'), 0) in (0x1, 0x11)
                    and int(fields.get('thingflags', '0x400'), 0) in (0x400, 0x408)
                    and abs(float(fields.get('respawn', '30')) - expected_respawn) <= 1e-4):
                mapping[name] = mots_tpl
                continue
        mapping[name] = prefix + name
    for alias, target in ARSENAL_DIRECT_ALIASES.items():
        if alias not in mapping and target in native_lower:
            mapping[alias] = target
    for native_tpl in (*ARSENAL_PAIRED_TARGETS, 'npscope', 'greedopistol', 'eweb', 'ewebammo', 'powerboost'):
        if native_tpl not in mapping and native_tpl in native_lower:
            mapping[native_tpl] = native_tpl
    return mapping


def _independent_geometry(world_text):
    """Independently parse convex sector planes, floors and portal adjoins."""
    vert_match = re.search(
        r'^World vertices\b[^\n]*\n(.*?)(?=^(?:World\s|Section:\s|end\b)|\Z)',
        world_text, re.I | re.M | re.S,
    )
    verts = {int(r[0][:-1]): (float(r[1]), float(r[2]), float(r[3])) for r in numeric_rows(vert_match.group(1))}
    adj_match = re.search(
        r'^World adjoins\b[^\n]*\n(.*?)(?=^World surfaces\b)',
        world_text, re.I | re.M | re.S,
    )
    adjoins = ({int(r[0][:-1]): (int(r[1], 0), int(r[2])) for r in numeric_rows(adj_match.group(1))}
               if adj_match else {})
    surf_count = int(re.search(r'^World surfaces\s+(\d+)', world_text, re.I | re.M).group(1))
    surf_body = segment(world_text, r'^World surfaces\b[^\n]*', r'^(?:Section:\s*sectors\b|World sectors\b)')
    srows = numeric_rows(surf_body)
    surfaces = {}
    for row, nrow in zip(srows[:surf_count], srows[surf_count:surf_count * 2]):
        sid = int(row[0][:-1])
        v0 = verts[int(row[10].split(',')[0])]
        surfaces[sid] = (int(row[2], 0), int(row[7]), v0, (float(nrow[1]), float(nrow[2]), float(nrow[3])))
    sec_match = re.search(
        r'^(?:Section:\s*sectors\s*\n)?World sectors\b[^\n]*\n(.*?)(?=^Section:|\Z)',
        world_text, re.I | re.M | re.S,
    )
    sectors = {}
    adjoin_owner = {}
    current = None
    for raw_line in sec_match.group(1).splitlines():
        line = raw_line.split('#', 1)[0].strip()
        if not line:
            continue
        parts = line.split()
        if parts[0].upper() == 'SECTOR':
            current = int(parts[1])
            sectors[current] = [0, ()]
        elif current is not None and parts[0].upper() == 'FLAGS':
            sectors[current][0] = int(parts[1], 0)
        elif current is not None and parts[0].upper() == 'SURFACES':
            sids = tuple(range(int(parts[1]), int(parts[1]) + int(parts[2])))
            sectors[current][1] = sids
            for sid in sids:
                if surfaces[sid][1] >= 0:
                    adjoin_owner[surfaces[sid][1]] = current
    return surfaces, sectors, adjoins, adjoin_owner


def check_arsenal_scene_things(old_world, new_world, thing_map, *, protected_ids,
                               episode_type, is_ctf, restricted_inventory,
                               is_stock_armed, swing_leaves=()):
    """Independently verify original scene objects, upgrades and grounded MotS placements."""
    old_rows = [line.split() for line in bridge.records(old_world, 'things')]
    new_rows = [line.split() for line in bridge.records(new_world, 'things')]
    assert len(new_rows) >= len(old_rows), 'Placed scene objects lost'
    old_cap = int(re.search(r'^World things\s+(\d+)\s*$', old_world, re.I | re.M).group(1))
    new_cap = int(re.search(r'^World things\s+(\d+)\s*$', new_world, re.I | re.M).group(1))
    if len(old_rows) <= 640:
        assert len(new_rows) <= 640, ('Placed things exceed 640 retail ceiling', len(new_rows))
    spare = max(old_cap - len(old_rows), 0)
    expected_cap = min(640, max(len(new_rows) + spare, old_cap)) if old_cap <= 640 else max(old_cap, len(new_rows) + spare)
    assert new_cap == expected_cap, ('Independent World things capacity mismatch', new_cap, expected_cap)

    out_templates = {}
    for row in bridge.records(new_world, 'templates'):
        words = row.split()
        fields = dict(out_templates.get(words[1].lower(), {}))
        fields.update(tok.lower().split('=', 1) for tok in words[2:] if '=' in tok)
        out_templates[words[0].lower()] = fields

    def role_for_tpl(tpl_name):
        name = tpl_name.lower()
        if name == 'npscope':
            return 'scope'
        cog = out_templates.get(name, {}).get('cog', '')
        return ARSENAL_COG_ROLES.get(cog, name if name in ARSENAL_COG_ROLES.values() else None)

    surfaces, sectors, adjoins, adjoin_owner = _independent_geometry(new_world)
    old_mapped_tpls = [
        'walkplayer' if left[1].lower() == 'walkplayer'
        else thing_map.get(left[1].lower(), 'br_' + left[1].lower())
        for left in old_rows
    ]
    old_roles = Counter(role_for_tpl(tpl) for tpl in old_mapped_tpls if role_for_tpl(tpl) is not None)
    has_firearms = any(role in ARSENAL_FIREARM_ROLES for role in old_roles)
    upgraded_count = 0

    for idx, (left, expected_tpl) in enumerate(zip(old_rows, old_mapped_tpls)):
        right = new_rows[idx]
        assert right[0] == left[0] == f'{idx}:', ('Scene object index changed', left[0], right[0])
        assert right[3:10] == left[3:10], ('Scene object coordinates/rotations/sector changed', left[0])
        assert right[10] == '-1', ('Scene object archlight changed', left[0])
        if idx in swing_leaves:
            verify_felicity_leaf_path(left[10:], right[11:])
        else:
            assert right[11:] == left[10:], ('Scene object frame arguments changed', left[0])
        if right[1] == expected_tpl:
            assert right[2] == left[2], ('Unchanged scene object name changed', left[0])
            continue
        upgraded_count += 1
        assert idx not in protected_ids, ('COG-referenced Thing was mutated', idx)
        sec_id = int(left[9])
        assert sec_id in sectors and (sectors[sec_id][0] & 0x40) == 0, ('Thing in fall-death sector mutated', idx)
        old_role = role_for_tpl(expected_tpl)
        assert old_role is not None and old_roles[old_role] >= 2, ('Non-redundant Thing upgraded in place', idx, expected_tpl)
        assert expected_tpl == old_role, ('Customized br_* pickup upgraded in place', idx, expected_tpl)
        assert right[1] in ARSENAL_UPGRADE_TARGETS and right[2] == right[1], ('Invalid in-place upgrade target', right)

    if episode_type == 16 or restricted_inventory or not has_firearms:
        assert upgraded_count == 0 and len(new_rows) == len(old_rows), 'Unarmed/saber/restricted world mutated'
        return dict(upgraded_in_place=0, added_paired=0, arsenal_counts=dict(sorted(old_roles.items())))

    def reachable_within_4(start_sec):
        seen = {start_sec: 0}
        queue = deque([start_sec])
        while queue:
            cur = queue.popleft()
            if seen[cur] >= 4:
                continue
            for sid in sectors[cur][1]:
                sflags, aid, _, _ = surfaces[sid]
                if aid < 0 or (sflags & 0x2) != 0:
                    continue
                aflags, mirror = adjoins.get(aid, (0, -1))
                if (aflags & 0x2) == 0:
                    continue
                nxt = adjoin_owner.get(mirror)
                if nxt is not None and nxt not in seen and (sectors[nxt][0] & 0x40) == 0:
                    seen[nxt] = seen[cur] + 1
                    queue.append(nxt)
        return seen

    all_coords = [(float(r[3]), float(r[4]), float(r[5])) for r in new_rows]
    for idx in range(len(old_rows), len(new_rows)):
        right = new_rows[idx]
        assert len(right) == 11 and right[0] == f'{idx}:', ('Malformed appended arsenal Thing', right)
        assert right[1] in ARSENAL_PAIRED_TARGETS and right[2] == right[1], ('Invalid appended arsenal template', right)
        assert right[6] == '0.000000' and right[8] == '0.000000' and right[10] == '-1', ('Invalid appended arsenal orientation/archlight', right)
        px, py, pz = all_coords[idx]
        sec_id = int(right[9])
        assert sec_id in sectors and (sectors[sec_id][0] & 0x40) == 0, ('Appended Thing in invalid or 0x40 pit sector', idx, sec_id)
        floor_candidates = []
        for sid in sectors[sec_id][1]:
            _, aid, (v0x, v0y, v0z), (nx, ny, nz) = surfaces[sid]
            if aid < 0 and nz > 0.7071:
                fz = v0z - (nx * (px - v0x) + ny * (py - v0y)) / nz
                if abs((pz - 0.05) - fz) <= 1e-3:
                    floor_candidates.append(sid)
        assert floor_candidates, ('Appended Thing is not grounded at floor_z + 0.05', idx, right)
        floor_sid = floor_candidates[0]
        for sid in sectors[sec_id][1]:
            if sid == floor_sid:
                continue
            _, aid, (v0x, v0y, v0z), (nx, ny, nz) = surfaces[sid]
            dist = (px - v0x) * nx + (py - v0y) * ny + (pz - v0z) * nz
            if aid < 0:
                assert dist >= 0.12 - 1e-4, ('Appended Thing violates solid wall/ceiling clearance', idx, sid, dist)
            else:
                assert dist >= -1e-4, ('Appended Thing lies outside sector portal plane', idx, sid, dist)
        for other_idx, (ox, oy, oz) in enumerate(all_coords):
            if other_idx != idx:
                dist_sq = (px - ox) ** 2 + (py - oy) ** 2 + (pz - oz) ** 2
                assert dist_sq >= (0.25 - 1e-4) ** 2, ('Appended Thing overlaps existing Thing', idx, other_idx)
        anchor_found = False
        for prior_idx in range(idx):
            prior_role = role_for_tpl(new_rows[prior_idx][1])
            if prior_role is None:
                continue
            ax, ay, _ = all_coords[prior_idx]
            if math.hypot(px - ax, py - ay) <= 0.85 + 1e-3:
                asec = int(new_rows[prior_idx][9])
                if asec in sectors and sec_id in reachable_within_4(asec):
                    anchor_found = True
                    break
        assert anchor_found, ('Appended Thing has no reachable weapon/ammo anchor within 0.85 JKU', idx, right)

    new_roles = Counter(role_for_tpl(r[1]) for r in new_rows if role_for_tpl(r[1]) is not None)
    for core_role in ('concrifle', 'railgun', 'repeatergun', 'strifle', 'crossbow', 'blastechpistol', 'lightsaber'):
        if old_roles[core_role] >= 1:
            assert new_roles[core_role] >= 1, ('Sole core weapon lost during enrichment', core_role)
    if is_stock_armed:
        assert new_roles['carbgun'] >= 1 and new_roles['fivepellets'] >= 2, ('Missing stock MotS carbgun/fivepellets', new_roles)
        assert new_roles['railseek'] >= 1 and new_roles['srailcharges'] >= 1, ('Missing stock MotS railseek/srailcharges', new_roles)
        assert new_roles['flash_bombs'] + new_roles['singleflashbomb'] >= 1, ('Missing stock MotS flash_bombs', new_roles)
        assert new_roles['crossbow'] >= 1 and new_roles['blastechpistol'] >= 1, ('Missing stock MotS crossbow/blastechpistol', new_roles)
        assert new_roles['scope'] >= (2 if is_ctf else 1), ('Missing stock MotS scope', new_roles)
    return dict(
        upgraded_in_place=upgraded_count,
        added_paired=len(new_rows) - len(old_rows),
        arsenal_counts=dict(sorted(new_roles.items())),
    )


def native_force_pickup_rows(rows):
    """Independently substitute only each effective Force binding's model field."""
    inherited = {}; converted = {}; result = []
    for row in rows:
        values = {**inherited.get(row[1].lower(), {})}
        values.update(field.lower().split('=', 1) for field in row[2:] if '=' in field)
        inherited[row[0].lower()] = values
        copied = list(row)
        if values.get('cog') in FORCE_PICKUP_VISUALS:
            model = FORCE_PICKUP_VISUALS[values['cog']][0]
            positions = [i for i in range(2, len(row)) if row[i].lower().startswith('model3d=')]
            assert len(positions) <= 1, 'Independent duplicate Force model declaration'
            if positions:
                copied[positions[0]] = 'model3d=' + model
            else:
                copied.append('model3d=' + model)
        actual = dict(converted.get(copied[1].lower(), {}))
        actual.update(field.lower().split('=', 1) for field in copied[2:] if '=' in field)
        if values.get('cog') not in FORCE_PICKUP_VISUALS:
            assert actual.get('model3d') == values.get('model3d'), 'Independent non-Force inherited model changed: ' + row[0]
        converted[row[0].lower()] = actual
        result.append(copied)
    return result


def check_native_force_visual_resources(archives, generated, selected):
    """Check native visual pins and reject archive overrides of those resources."""
    if not selected:
        return []
    raw = archives['motsmp'].read('jkl/k1.jkl')
    assert hashlib.sha256(raw).hexdigest() == '6ff496d6aa2434fc392da0bf1a160e3f48b312cd54c3da677bf5669ff6cfb681', 'Independent native Force template world pin'
    rows = {row.split()[0].lower(): row.split() for row in bridge.records(bridge.text(raw), 'templates')}
    models = []
    for cog in sorted(selected):
        model, template, native_cog, path, digest, materials = FORCE_PICKUP_VISUALS[cog]
        fields = dict(token.lower().split('=', 1) for token in rows[template][2:] if '=' in token)
        assert fields.get('model3d') == model and fields.get('cog') == native_cog, 'Independent native Force visual template binding'
        for member, expected in {path: digest, **materials}.items():
            original = archives['motsres'].read(member)
            assert hashlib.sha256(original).hexdigest() == expected, 'Independent native Force visual source pin: ' + member
            overrides = [name for name in generated.entries if Path(name).name.lower() == Path(member).name.lower()]
            assert all(generated.read(name) == original for name in overrides), 'Independent native Force visual archive override: ' + member
        models.append(model)
    return models


def reconstruct_force_pickup(original, player_assignments, rank_limits):
    """Reconstruct owned native bytes without production transformation code."""
    value = original.decode('cp1252').replace('\r', '')
    for before, after, count in (
        ('symbols\n', 'symbols\n\nflex wbw_maximum local\n', 1),
        ('player = GetSourceRef();',
         'player = GetSourceRef();\n   call wbw_get_maximum;', player_assignments),
        ('GetInv(player, 20) * 50', 'wbw_maximum', rank_limits),
    ):
        pieces = value.split(before)
        assert len(pieces) == count + 1, 'Independent Force pickup anchor count: ' + before
        value = after.join(pieces)
    ends = list(re.finditer(r'\nend', value))
    assert ends and not value[ends[-1].end():].strip(), 'Independent Force pickup final terminator'
    insertion = ('\n\nwbw_get_maximum:\n'
                 '   wbw_maximum = GetInv(player, 20) * 50;\n'
                 '   if(IsMulti())\n'
                 '      wbw_maximum = GetInv(player, 69);\n'
                 '   Return;\n')
    return (value[:ends[-1].start()] + insertion + value[ends[-1].start():]).encode('cp1252')


def check_force_pickup_resources(archives, generated, runtime):
    """Check exact compatibility files, source pins and complete COG contents."""
    bindings = {name: converted for name, converted in FORCE_PICKUP_BINDINGS.items() if name in runtime}
    selected = set(bindings.values())
    present = {path for path in generated.entries if Path(path).name in FORCE_PICKUP_SOURCES}
    assert present == {'cog/' + name for name in selected}, 'Independent Force pickup member set'
    for name in selected:
        path, sha256, players, ranks = FORCE_PICKUP_SOURCES[name]
        original = archives['motsres'].read(path)
        assert hashlib.sha256(original).hexdigest() == sha256, 'Independent native Force pickup source pin: ' + path
        expected = reconstruct_force_pickup(original, players, ranks)
        assert generated.read('cog/' + name) == expected, 'Independent complete Force pickup source reconstruction: ' + name
    return bindings


def shared_force_surge_rows(rows):
    """Independently require one inherited COG instance for all Surge roots."""
    controller = 'wbw_surge_base'
    roots = [index for index, row in enumerate(rows)
             if 'cog=wbw_forcesurge.cog' in [field.lower() for field in row[2:]]]
    if not roots:
        return rows
    assert controller not in {row[0].lower() for row in rows}, 'Independent reserved Surge controller collision'
    parents = {rows[index][1] for index in roots}
    assert len(parents) == 1, 'Independent shared Surge original parent mismatch'
    result = []
    for index, row in enumerate(rows):
        if index == roots[0]:
            result.append([controller, next(iter(parents)), 'cog=wbw_forcesurge.cog'])
        if index in roots:
            assert sum(field.lower().startswith('cog=') for field in row[2:]) == 1, 'Independent duplicate Surge COG declaration'
            result.append([row[0], controller] + [field for field in row[2:]
                                                 if field.lower() != 'cog=wbw_forcesurge.cog'])
        else:
            result.append(row)
    return result


def check_force_pickup_templates(source_rows, output_rows, bindings, resource_names, template_map):
    """Require native Force models; preserve all other inherited template fields."""
    source = {row.split()[0].lower(): row.split() for row in source_rows}
    output = {row.split()[0].lower(): row.split() for row in output_rows}
    templates = {name: template_map.get(name, 'br_' + name) for name in source}
    effective = {}
    for name, row in source.items():
        fields = dict(effective.get(row[1].lower(), {}))
        fields.update(token.lower().split('=', 1) for token in row[2:] if '=' in token)
        effective[name] = fields
    affected = {name: fields for name, fields in effective.items() if fields.get('cog') in bindings}
    required = set(affected)
    for name in list(required):
        parent = source[name][1].lower()
        while parent in source:
            required.add(parent)
            parent = source[parent][1].lower()
    expected_rows = []
    for name in source:
        def renamed(match):
            original = match[1].lower()
            return resource_names.get(original, 'br_' + original)
        tokens = RESOURCE_LITERAL.sub(renamed, ' '.join(source[name])).split()
        tokens[0] = templates[name]
        tokens[1] = 'none' if tokens[1].lower() == 'none' else templates.get(tokens[1].lower(), tokens[1])
        for index, token in enumerate(tokens[2:], 2):
            if '=' in token:
                field, value = token.split('=', 1)
                if field.lower() in INDEPENDENT_TEMPLATE_FIELDS:
                    tokens[index] = field + '=' + templates.get(value.lower(), value)
        expected_rows.append(tokens)
    expected_rows = shared_force_surge_rows(native_force_pickup_rows(expected_rows))
    expected = {row[0]: row for row in expected_rows}
    for name in required:
        assert output.get(templates[name]) == expected[templates[name]], 'Independent Force pickup template fields: ' + name
    if 'wbw_surge_base' in expected:
        assert output.get('wbw_surge_base') == expected['wbw_surge_base'], 'Independent shared Surge controller fields'
        ordered = [row.split()[0].lower() for row in output_rows]
        first_root = expected_rows[[row[0] for row in expected_rows].index('wbw_surge_base') + 1][0]
        assert ordered.count('wbw_surge_base') == 1, 'Independent shared Surge controller count'
        assert ordered.index('wbw_surge_base') + 1 == ordered.index(first_root), 'Independent shared Surge controller order'
    else:
        assert 'wbw_surge_base' not in output, 'Independent unexpected shared Surge controller'
    return affected


def check_force_pickup_script_indices(source_rows, output_rows, bindings):
    """Original preload indices must still resolve to the intended pickup COG."""
    output = {row.split()[0]: row.split()[1:] for row in output_rows}
    assert len(output) == len(output_rows), 'Independent duplicate script table index'
    for row in source_rows:
        index, name = row.split()
        if name.lower() in bindings:
            assert output.get(index) == [bindings[name.lower()]], 'Independent Force pickup script table index: ' + index


def check_cog_instance_capacity(source_world, output_world, native_rows):
    """Check the instance allocation budget separately from the script table."""
    def declared(value):
        headers = re.findall(r'^World cogs\s+(\d+)\s*$', value, re.M | re.I)
        assert len(headers) == 1, 'Independent unique COG capacity header'
        return int(headers[0])

    def explicit_bindings(rows):
        return sum(sum(token.lower().startswith('cog=') for token in row.split()) for row in rows)

    templates = bridge.records(output_world, 'templates')
    controller_count = sum(row.split()[0].lower() == 'wbw_surge_base' for row in templates)
    assert controller_count in (0, 1), 'Independent shared controller allocation count'
    original_capacity = declared(source_world)
    native_instances = explicit_bindings(native_rows)
    explicit_instances = (explicit_bindings(templates) + len(bridge.records(output_world, 'cogs'))
                          + explicit_bindings(bridge.records(output_world, 'things')))
    expected = max(original_capacity + native_instances + controller_count, explicit_instances)
    actual = declared(output_world)
    assert actual == expected, ('Independent COG instance capacity', actual, expected)
    return {'source_capacity': original_capacity, 'native_template_instances': native_instances,
            'shared_surge_instances': controller_count, 'explicit_instance_floor': explicit_instances,
            'output_capacity': actual}


def source_resource(archives, name, custom=None, *, is_ctf=False):
    """Find an exact source filename without using the converter's scanner."""
    order = (('jkctf',) if is_ctf else ()) + ('jkmp', 'jkres', 'jksnd', 'jksp')
    candidates = ([custom] if custom else []) + [
        archives[key] for key in order
        if key in archives]
    for archive in candidates:
        for path in archive.entries:
            if path.rsplit('/', 1)[-1].lower() == name.lower():
                return path, archive.read(path)
    raise AssertionError('Missing original resource: ' + name)


def source_cog(archives, name, custom=None, *, is_ctf=False):
    return bridge.text(source_resource(archives, name, custom, is_ctf=is_ctf)[1])


def source_graph_references(archives, world, runtime, requested, custom=None, *, is_ctf=False):
    """Trace one original dependency without consulting produced files/metadata."""
    def active_refs(value):
        active = '\n'.join(line.split('#', 1)[0].split('//', 1)[0] for line in value.splitlines())
        return {match[1].lower() for match in RESOURCE_LITERAL.finditer(active)}

    pending = sorted(active_refs(world))
    seen = set()
    for name in pending:
        if name in runtime or name in seen:
            continue
        seen.add(name)
        try:
            path, data = source_resource(archives, name, custom, is_ctf=is_ctf)
        except AssertionError:
            # Existing omission checks separately verify absent authored edges;
            # an absent edge cannot establish a copied material binding.
            continue
        if name == requested:
            return True
        if Path(path).suffix in TEXT_RESOURCES:
            pending.extend(sorted(active_refs(data.decode('cp1252').replace('\r', '')) - seen))
    return False


def cog_argument_symbols(value):
    symbols = segment(value, r'^\s*symbols\s*$', r'^\s*end\s*$')
    kinds = []
    for line in symbols.splitlines():
        line = line.split('#', 1)[0].split('//', 1)[0].strip()
        if not line:
            continue
        tokens = line.lower().split()
        if tokens[0] != 'message' and 'local' not in tokens:
            kinds.append((tokens[0], tokens[1].split('=')[0]))
    return kinds


def cog_argument_types(value):
    return [kind for kind, _ in cog_argument_symbols(value)]


def expected_argument(value, kind, *, resources=None, templates=None):
    # Numeric indices, vectors, masks, timing and other gameplay parameters must
    # remain exact. Resource and template symbols alone gain a namespace.
    if value == '-1':
        return value
    if kind == 'template':
        return (templates or {}).get(value.lower(), 'br_' + value.lower())
    if kind in {'sound', 'material', 'model', 'keyframe', 'cog', 'aiclass'}:
        if re.search(r'\.(wav|mat|3do|key|cog|ai)$', value, re.I):
            return (resources or {}).get(value.lower(), 'br_' + value.lower())
    return value


def check_source_omissions(archives, generated, custom, spec, source_world, output_world, resource_names):
    """Check each original absent edge without trusting a generated manifest."""
    def contains_reference(data, name):
        value = '\n'.join(line.split('#', 1)[0].split('//', 1)[0] for line in bridge.text(data).splitlines())
        return re.search(r'(?<![\w.&~+\-])' + re.escape(name) + r'(?![\w.&~+\-])', value, re.I) is not None

    native = [archives[k] for k in ('motsmp', 'motsres', 'motssnd') if k in archives]
    available = {Path(path).name for archive in [generated] + native for path in archive.entries}
    for rule in spec.get('source_omissions', []):
        name, referrer = rule['name'], rule['referrer']
        path, original = source_resource(archives, Path(referrer).name, custom)
        assert path == referrer and hashlib.sha256(original).hexdigest() == rule['referrer_sha256'], 'Original omission referrer hash'
        assert contains_reference(original, name), 'Original omission reference is absent: ' + name
        try:
            source_resource(archives, name, custom)
        except AssertionError:
            pass
        else:
            raise AssertionError('Reviewed original omission unexpectedly exists: ' + name)
        renamed = resource_names.get(name, 'br_' + name)
        target = (output_world if referrer == source_world else
                  referrer.rsplit('/', 1)[0] + '/' + resource_names.get(Path(referrer).name, 'br_' + Path(referrer).name))
        assert renamed not in available, 'Reviewed output omission unexpectedly exists: ' + renamed
        assert contains_reference(generated.read(target), renamed), ('Missing preserved omission edge', target, renamed)


def segment(value, start, stop):
    a = re.search(start, value, re.M | re.I)
    b = re.search(stop, value[a.end():], re.M | re.I)
    return value[a.end():a.end() + b.start()]


def numeric_rows(value):
    return [line.split() for line in value.splitlines()
            if re.match(r'^\s*\d+:', line)]


# Deliberately separate from bridge.references and its transformation helpers.
RESOURCE_LITERAL = re.compile(r'(?<![\w.~&])([\w+.~&-]+\.(?:mat|cmp|3do|key|pup|snd|cog|wav|spr|par|ai))(?![\w.~&])', re.I)
TEXT_RESOURCES = {'.jkl', '.3do', '.pup', '.snd', '.cog', '.spr', '.par', '.ai'}


def rename_resource_literals(value, names):
    return RESOURCE_LITERAL.sub(lambda match: names.get(match[1].lower(), match[1]), value)


def reconstruct_resource_text(value, names, *, suffix, profile=None):
    """Independent complete-byte reconstruction of the reviewed config rule."""
    assert profile in (None, 'pup-snd-comments-v1'), 'Unreviewed resource text profile'
    if profile is None or suffix not in ('.pup', '.snd'):
        return rename_resource_literals(value, names)
    # Capturing split retains exact comment bytes and line endings. Only the
    # non-comment spans undergo alias substitution; no producer helper is used.
    spans = re.split(r'(?m)(^;[^\n]*|#[^\n]*)', value)
    return ''.join(span if index % 2 else rename_resource_literals(span, names)
                   for index, span in enumerate(spans))


def counted_source_edits(value, edits):
    """Reconstruct exact edited bytes without calling the production editor."""
    for edit in edits:
        assert edit.get('reason') and edit.get('old') and type(edit.get('count')) is int and edit['count'] > 0, 'Unreviewed exact edit'
        pieces = value.split(edit['old'])
        assert len(pieces) - 1 == edit['count'], 'Independent exact edit occurrence count'
        value = edit['new'].join(pieces)
    return value


def community_source_graph(archives, custom, spec, old, runtime_names):
    """Independently enumerate literal source edges, including absent edges."""
    def refs(value):
        active = '\n'.join(line.split('#', 1)[0].split('//', 1)[0] for line in value.splitlines())
        return {match[1].lower() for match in RESOURCE_LITERAL.finditer(active)}

    names = dict(runtime_names)
    pending = [(spec['world'], name) for name in sorted(refs(old))]
    pending += [(spec['world'], Path(rule['source_path']).name) for rule in spec.get('native_resource_overrides', {}).values()]
    graph = {}
    environment = spec['environment'].split() if isinstance(spec['environment'], str) else spec['environment']
    for referrer, name in pending:
        if name in runtime_names:
            continue
        try:
            path, data = source_resource(archives, name, custom)
        except AssertionError:
            rules = [rule for rule in spec.get('source_omissions', []) if rule['name'] == name and rule['referrer'] == referrer]
            assert len(rules) == 1, ('Independent unreviewed missing source edge', referrer, name)
            names[name] = spec.get('resource_aliases', {}).get(name, 'br_' + name)
            continue
        if name in graph:
            continue
        assert not name.endswith('.cog') or name in environment, 'Independent unreviewed environmental COG: ' + name
        names[name] = spec.get('resource_aliases', {}).get(name, 'br_' + name)
        graph[name] = (path, data)
        if Path(name).suffix in TEXT_RESOURCES:
            pending.extend((path, child) for child in sorted(refs(data.decode('cp1252').replace('\r', ''))))
    return names, graph


CHAOS_TEMPLATE_SOURCE = '2ef0acee7c1368fbeeed808ff8550ecfe743f57e00bbf340a3cb75e7da516235'
CHAOS_AI_SOURCE = '82b729d9856d749432b004e73f795c78dd430b00344f0882caeea4944cdd390c'
CHAOS_AI_SCHEMA = '6b4caab758d443abec0fc89f75efeae86e41c27e62d53c107273a7d57cffda6a'
# Independent pins: original world bytes, placed AI count, and ordered complete
# token rows serialized as compact ASCII JSON. They are not producer receipts.
CHAOS_TEMPLATE_WORLDS = {
    'jkl/academy.jkl': ('fdf918b8cd5d9637dddeef9a85c11037aff9e1e9893c92e377e99e809bec8178',
                        36, 'c874a0325313a8080dd3deec9a962133c037819ed961d43cdee09674822d64f5'),
    'jkl/club.jkl': ('4e7493b19a1ebecea2d65706a24fb74caf8efbdcbc4de24e302f3891631000fe',
                    52, '4e602cec18afcb3ed887bc544c5defe3f80f1a57f5d41c9d037c09a37a802888'),
    'jkl/catacombs.jkl': ('f2dc898ea7a0ece3d2f78db3f9e92ca4f7467ad9117ccf5741b76dc6b21c168e',
                         32, '7c0f21e4a318746b2cba6c86984a2eb6fd4894b06d2040527d924c983b875707'),
}
CHAOS_ABSENT_DEFAULTS = {'ais_st2': 'br_ais_st2', '+ais_laser': 'br_+ais_laser'}


def _chaos_active(value):
    return '\n'.join(line.split('#', 1)[0].split('//', 1)[0] for line in value.splitlines())


def _chaos_rows(value, section, *, optional=False):
    matches = list(re.finditer(r'^\s*World ' + re.escape(section) + r'\s+\d+\s*$(.*?)^\s*end\s*$',
                               _chaos_active(value), re.M | re.I | re.S))
    if optional and not matches:
        return []
    assert len(matches) == 1, 'Independent Chaos unique world section: ' + section
    return [line.split() for line in matches[0][1].splitlines() if line.strip()]


def _chaos_digest(value):
    return hashlib.sha256(json.dumps(value, separators=(',', ':'), ensure_ascii=True).encode('ascii')).hexdigest()


def check_chaos_template_omissions(archives, custom, spec, generated):
    """Prove two exact absent defaults and Club's guarded absent argument.

    This checker never calls the producer's omission helper or accepts a
    manifest waiver. It checks source semantics and reconstructs the whole AI
    resource independently; it makes no claim about executed combat or peers.
    """
    if 'template_omission_profile' not in spec:
        return {}
    assert spec['template_omission_profile'] == 'chaos-ai-absences-v1', 'Unreviewed template omission profile'
    assert custom is not None and custom.sha256 == CHAOS_TEMPLATE_SOURCE, 'Independent Chaos original archive pin'
    assert spec.get('gob_sha256') == CHAOS_TEMPLATE_SOURCE, 'Independent Chaos recipe archive pin'
    world_path = spec.get('world')
    assert world_path in CHAOS_TEMPLATE_WORLDS, 'Independent Chaos selected world'
    assert spec.get('sha256') == CHAOS_TEMPLATE_WORLDS[world_path][0], 'Independent Chaos recipe world pin'
    ai_name = 'ais_basic_jk.cog'
    ai_path = 'cog/' + ai_name
    ai_bytes = custom.read(ai_path)
    assert hashlib.sha256(ai_bytes).hexdigest() == CHAOS_AI_SOURCE, 'Independent Chaos AI source pin'
    assert spec.get('cog_sha256', {}).get(ai_name) == CHAOS_AI_SOURCE, 'Independent Chaos recipe AI pin'
    assert not spec.get('cog_edits', {}).get(ai_name), 'Chaos AI code edits are outside the omission contract'
    ai = ai_bytes.decode('cp1252').replace('\r', '')
    active = _chaos_active(ai)
    declarations = list(re.finditer(r'^\s*symbols\s*$(.*?)^\s*end\s*$', active, re.M | re.I | re.S))
    assert len(declarations) == 1, 'Independent Chaos symbols block'
    schema = [line.split() for line in declarations[0][1].splitlines()
              if line.strip() and line.split()[0].lower() != 'message'
              and not re.search(r'\blocal\b', line, re.I)]
    assert len(schema) == 41 and _chaos_digest(schema) == CHAOS_AI_SCHEMA, 'Independent Chaos 41-argument schema'
    assert schema[26][:2] == ['template', 'aitpl=ais_st2'], 'Independent Chaos actor default'
    assert schema[38][:2] == ['template', 'weapon=+ais_laser'], 'Independent Chaos projectile default'
    assert schema[39][:2] == ['template', 'punch=+ais_punch'], 'Independent Chaos punch default'
    lines = ai.splitlines()
    assert hashlib.sha256(lines[675].encode('cp1252')).hexdigest() == 'ffcf2f4212276087b3bc01f60514287c808eff5318b5333de3fc954209e3233a', 'Independent Chaos range predicate'
    assert hashlib.sha256(lines[683].encode('cp1252')).hexdigest() == 'f0936f2167114dfbdccddf0a64d54eb46f364b3aa2ab9231ac74e1b9d25a2692', 'Independent Chaos sole projectile call'
    token_lines = lambda token: [i for i, line in enumerate(active.splitlines(), 1)
                                 if re.search(r'\b' + token + r'\b', line, re.I)]
    assert token_lines('minrange') == [153, 676] and token_lines('maxrange') == [152, 676], 'Independent Chaos immutable range bounds'
    assert token_lines('weapon') == [183, 205, 684], 'Independent Chaos duplicate weapon and sole use'
    assert re.fullmatch(r'\s*int\s+weapon\s+local\s*', lines[204], re.I), 'Independent Chaos duplicate local preserved'

    absent = set(CHAOS_ABSENT_DEFAULTS) | set(CHAOS_ABSENT_DEFAULTS.values())
    source_worlds = {}
    for path, (world_hash, count, row_hash) in CHAOS_TEMPLATE_WORLDS.items():
        raw = custom.read(path)
        assert hashlib.sha256(raw).hexdigest() == world_hash, 'Independent Chaos source world pin: ' + path
        value = raw.decode('cp1252').replace('\r', '')
        templates = {row[0].lower() for row in _chaos_rows(value, 'templates')}
        assert not absent & templates, 'Chaos source unexpectedly supplies absent template'
        rows = [row for row in _chaos_rows(value, 'cogs') if row[1].lower() == ai_name]
        assert len(rows) == count and _chaos_digest(rows) == row_hash, 'Independent Chaos complete placed AI rows: ' + path
        assert len({row[0] for row in rows}) == count, 'Independent Chaos unique placed AI rows'
        for row in rows:
            assert len(row) == 43, 'Independent Chaos complete explicit argument vector'
            assert row[28].lower() in templates, 'Chaos actor default must be explicitly overridden'
            for index, declaration in enumerate(schema):
                if declaration[0].lower() != 'template':
                    continue
                argument = row[index + 2].lower()
                if path == 'jkl/club.jkl' and row[0] == '48:' and index == 38:
                    assert argument == '+ais_laser', 'Independent Chaos guarded missing projectile'
                    assert row[5] == '16' and row[15] == row[16] == '0', 'Independent Chaos Club zero-range guard arguments'
                    assert row[28] == 'a_reeyeesbhfist' and row[41] == '+ais_punch', 'Independent Chaos Club actor and punch'
                    assert row[41].lower() in templates, 'Independent Chaos valid punch template'
                else:
                    assert argument == '-1' or argument in templates, 'Unreviewed Chaos unresolved template argument'
        source_worlds[path] = (value, rows, templates)

    missing = spec.get('missing_template_arguments', [])
    if world_path == 'jkl/club.jkl':
        assert isinstance(missing, list) and len(missing) == 1, 'Independent Chaos sole Club omission rule'
        rule = missing[0]
        assert set(rule) == {'row', 'cog', 'symbol', 'name', 'reason'}, 'Independent Chaos omission rule fields'
        assert {key: rule[key] for key in ('row', 'cog', 'symbol', 'name')} == {
            'row': '48:', 'cog': ai_name, 'symbol': 'weapon', 'name': '+ais_laser'}, 'Independent Chaos exact Club omission rule'
        assert isinstance(rule['reason'], str) and rule['reason'].strip(), 'Independent Chaos omission explanation'
    else:
        assert missing == [], 'Other Chaos worlds have no missing placed-template arguments'

    def check_absence(archive, paths, owner):
        for path in paths:
            value = archive.read(path).decode('cp1252').replace('\r', '')
            names = {row[0].lower() for row in _chaos_rows(value, 'templates', optional=True)}
            assert not absent & names, ('Independent Chaos absence filled by provider', owner, path, sorted(absent & names))

    check_absence(custom, [path for path in custom.entries if path.endswith('.jkl')], 'original')
    for key in ('jkres', 'jksnd', 'motsres', 'motssnd'):
        assert key in archives, 'Missing Chaos static-resource provider: ' + key
        check_absence(archives[key], [path for path in archives[key].entries if path.endswith('.jkl')], key)
    assert 'jkl/k1.jkl' in archives['motsmp'].entries, 'Missing Chaos native template basis'
    check_absence(archives['motsmp'], ['jkl/k1.jkl'], 'native-basis')
    check_absence(generated, [path for path in generated.entries if path.endswith('.jkl')], 'generated')

    old, original_rows, templates = source_worlds[world_path]
    aliases = spec.get('template_aliases', {})
    template_map = {name: aliases.get(name, 'br_' + name) for name in templates}
    assert not absent & (set(template_map) | set(template_map.values())), 'Chaos absent alias overlaps a real template'
    runtime = spec['runtime_cogs'].split() if isinstance(spec['runtime_cogs'], str) else spec['runtime_cogs']
    environment = spec['environment'].split() if isinstance(spec['environment'], str) else spec['environment']
    assert ai_name in environment and ai_name not in runtime, 'Chaos AI must retain authored ownership'
    restricted_inv = bool({c.lower() for c in environment} & ARSENAL_RESTRICTED_INVENTORY_COGS)
    native_names = {Path(path).name for key in ('motsmp', 'motsres', 'motssnd') for path in archives[key].entries}
    runtime_names = {name: FORCE_PICKUP_BINDINGS.get(name,
                     ARSENAL_RUNTIME_OVERRIDES[name] if (not restricted_inv and name in ARSENAL_RUNTIME_OVERRIDES)
                     else (name[:-4] + '_m.cog' if name[:-4] + '_m.cog' in native_names else name)) for name in runtime}
    names, graph = community_source_graph(archives, custom, spec, old, runtime_names)
    assert graph[ai_name] == (ai_path, ai_bytes), 'Independent Chaos exact AI source provider'
    assert names[ai_name] == 'br_ais_basic_jk.cog', 'Independent Chaos isolated AI name'
    expected = rename_resource_literals(ai, names)
    defaults = {**template_map, **CHAOS_ABSENT_DEFAULTS}
    expected = re.sub(r'(^\s*template\s+\w+\s*=\s*)(\S+)',
                      lambda match: match[1] + defaults.get(match[2].lower(), match[2]),
                      expected, flags=re.M | re.I)
    assert generated.read('cog/' + names[ai_name]) == expected.encode('cp1252'), 'Independent complete Chaos AI reconstruction'
    output_path = 'jkl/br_' + spec['tag'] + '.jkl'
    output_rows = [row for row in _chaos_rows(generated.read(output_path).decode('cp1252'), 'cogs')
                   if row[1].lower() == names[ai_name]]
    expected_rows = [[row[0], names[ai_name]] + [expected_argument(value, declaration[0].lower(),
                     resources=names, templates=template_map) for value, declaration in zip(row[2:], schema)]
                     for row in original_rows]
    assert output_rows == expected_rows, 'Independent complete Chaos placed AI reconstruction'
    return {ai_name: dict(CHAOS_ABSENT_DEFAULTS)}


def verify_felicity_leaf_path(original, output):
    """Verify the existing frames, then each sampled position and orientation from its polar angle."""
    def coordinates(token):
        match = re.fullmatch(r'frame=\(([^()]*)\)', token)
        assert match, 'Expected a Felicity movement frame'
        values = [float(n) for n in re.split(r'[:/]', match[1])]
        assert len(values) == 6 and all(math.isfinite(n) for n in values)
        return values

    original_frames = [token for token in original if token.startswith('frame=')]
    assert len(original_frames) == 2 and original.count('numframes=2') == 1
    expected_prefix = ['numframes=10' if token == 'numframes=2' else token for token in original]
    assert len(output) == len(expected_prefix) + 8 and output[:len(expected_prefix)] == expected_prefix
    x, y, z, pitch, yaw, roll = coordinates(original_frames[0])
    px, py, pz, hinge_pitch, quarter, hinge_roll = coordinates(original_frames[1])
    assert z == pz and pitch == roll == hinge_pitch == hinge_roll == 0 and abs(quarter) == 90
    radius = math.hypot(x - px, y - py)
    initial_angle = math.atan2(y - py, x - px)
    for token, step in zip(output[len(expected_prefix):], (1, 2, 3, 4, -1, -2, -3, -4)):
        angle = quarter * step / 4
        theta = initial_angle + math.radians(angle)
        expected = (px + radius * math.cos(theta), py + radius * math.sin(theta), z, 0, yaw + angle, 0)
        assert all(math.isclose(actual, target, rel_tol=0, abs_tol=6e-8)
                   for actual, target in zip(coordinates(token), expected)), ('Felicity path sample', step)


def felicity_swing_arguments(original_bytes, old, new, original_cogs, output_cogs):
    """Reconstruct every new hinge argument independently from the submitted JK world."""
    assert hashlib.sha256(original_bytes).hexdigest() == '58d8a8e06a0e55b926d7d1e30834de8e18253d391e7a51e2ca6e205b8686e137'
    source = {row.split()[0]: row.split() for row in bridge.records(old, 'things')}
    converted = {row.split()[0]: row.split() for row in bridge.records(new, 'things')}
    swing = [row for row in original_cogs if row[1].lower() == 'slswing_ct.cog']
    output = [row for row in output_cogs if row[1].lower() == 'br_slswing_ct.cog']
    assert [r[0] for r in swing] == [r[0] for r in output] and len(swing) == 8
    seen = set()
    result = {}
    for idx, _, *things in swing:
        assert len(things) == 2
        values = []
        for leaf in things:
            if leaf == '-1':
                values.extend(['0', '0', '0'])
                continue
            assert leaf not in seen
            seen.add(leaf)
            s = source[leaf + ':']
            t = converted[leaf + ':']
            # One extra MotS spawn-flags field follows sector; all authored thing-frame tokens survive.
            assert t[2:10] == s[2:10] and t[10] == '-1'
            frames = [token for token in s if token.startswith('frame=')]
            assert len(frames) == 2 and 'numframes=2' in s
            pos, pyr = frames[1][7:-1].split(':')
            x, y, _ = pos.split('/')
            pitch, yaw, roll = pyr.split('/')
            assert pitch == roll == '0' and abs(float(yaw)) == 90
            values.extend([x, y, yaw])
        result[idx] = values
    assert seen == {str(n) for n in (*range(1,9), *range(51,55))}
    return result


def check_community_resources(generated, spec, graph, names, templates, *, omission_defaults=None):
    """Check complete code/text reconstruction and untouched binary payloads."""
    assert spec.get('resource_text_profile') in (None, 'pup-snd-comments-v1'), 'Unreviewed resource text profile'
    used_edits = set()
    omission_defaults = {} if omission_defaults is None else omission_defaults
    assert isinstance(omission_defaults, dict), 'Invalid missing-default maps'
    used_omissions = set()
    if omission_defaults:
        assert spec.get('template_omission_profile') == 'chaos-ai-absences-v1', 'Unreviewed missing-default reconstruction'
        assert omission_defaults == {'ais_basic_jk.cog': CHAOS_ABSENT_DEFAULTS}, 'Unreviewed missing-default map'
    for name, (path, data) in graph.items():
        if spec.get('swing_doors') == 'felicity-hinges-v1' and name == 'slswing_ct.cog':
            assert hashlib.sha256(data).hexdigest() == '0925db72f915528205c533fb28e4f27db4f8d2943710e4f8660606588be68ac8'
            target = path.rsplit('/', 1)[0] + '/' + names[name]
            assert hashlib.sha256(generated.read(target)).hexdigest() == '775d680baf0f92fdf7d98205ad8ec1f89d2b5dc9860ddac9f1d36de6f6d855ce', 'Felicity MotS swing client'
            continue
        if Path(name).suffix in TEXT_RESOURCES:
            value = data.decode('cp1252').replace('\r', '')
            edits = spec.get('cog_edits', {}).get(name, [])
            if edits:
                used_edits.add(name)
            value = reconstruct_resource_text(counted_source_edits(value, edits), names,
                suffix=Path(name).suffix, profile=spec.get('resource_text_profile'))
            if name.endswith('.cog'):
                missing = omission_defaults.get(name, {})
                assert not (set(missing) | set(missing.values())) & (set(templates) | set(templates.values())), 'Missing defaults overlap real templates'
                defaults = {**templates, **missing}
                if missing:
                    used_omissions.add(name)
                # The entire source is compared, so code, flags, comments and
                # unedited spacing cannot silently change with a passing test.
                lines = []
                for line in value.splitlines(keepends=True):
                    match = re.match(r'(\s*template\s+\w+\s*=\s*)(\S+)', line, re.I)
                    if match and match[2].lower() in defaults:
                        line = line[:match.start(2)] + defaults[match[2].lower()] + line[match.end(2):]
                    lines.append(line)
                value = ''.join(lines)
            expected = value.encode('cp1252')
        elif name in spec.get('material_mip_counts', {}):
            assert hashlib.sha256(data).hexdigest() == spec['material_mip_counts'][name], 'Tile source pin'
            assert int.from_bytes(data[136:140], 'little') == 4 and len(data) == 10892
            expected = data[:136] + bytes([3, 0, 0, 0]) + data[140:]
        else:
            expected = data
        target = path.rsplit('/', 1)[0] + '/' + names[name]
        assert generated.read(target) == expected, 'Independent complete source reconstruction: ' + target
    assert used_edits == set(spec.get('cog_edits', {})), 'Unused reviewed source edits'
    assert used_omissions == set(omission_defaults), 'Unused reviewed missing-default maps'


def check_community_templates(source_rows, native_rows, output_rows, spec, names, templates, *, custom_models=frozenset()):
    """Native parent/other fields and all authored templates remain exact."""
    native_rows = supplement_native_arsenal_rows(native_rows)
    source = {row.split()[0].lower(): row for row in source_rows}
    native = {row.split()[0].lower(): row for row in native_rows}
    rules = spec.get('native_template_overrides', {})
    assert set(rules) <= set(native), 'Unknown native template override'
    expected_rows = []
    for row in native_rows:
        tokens = row.split()
        rule = rules.get(tokens[0].lower())
        if rule:
            assert rule.get('reason') and rule.get('fields'), 'Unreviewed native template fields'
            original = source[rule.get('source_template', tokens[0].lower())].split()
            for field in rule['fields']:
                selected = [token.split('=', 1)[1] for token in original[2:] if token.lower().startswith(field.lower() + '=')]
                assert len(selected) == 1, 'Ambiguous authored template field'
                value = names.get(selected[0].lower(), selected[0])
                positions = [i for i, token in enumerate(tokens[2:], 2) if token.lower().startswith(field.lower() + '=')]
                assert len(positions) <= 1, 'Duplicate native template field'
                replacement = field + '=' + value
                if positions:
                    tokens[positions[0]] = replacement
                else:
                    tokens.append(replacement)
        expected_rows.append(tokens)
    for row in source_rows:
        tokens = rename_resource_literals(row, names).split()
        tokens[0] = templates[tokens[0].lower()]
        tokens[1] = 'none' if tokens[1].lower() == 'none' else templates.get(tokens[1].lower(), tokens[1])
        for index in range(2, len(tokens)):
            if '=' in tokens[index]:
                field, value = tokens[index].split('=', 1)
                if field.lower() in INDEPENDENT_TEMPLATE_FIELDS:
                    tokens[index] = field + '=' + templates.get(value.lower(), value)
        expected_rows.append(tokens)
    expected_rows = shared_force_surge_rows(
        native_arsenal_pickup_rows(native_force_pickup_rows(expected_rows), custom_models=custom_models)
    )
    assert expected_rows == [row.split() for row in output_rows], 'Independent native and authored template fields, parents and order'


def community_startup_resources(archives, generated, custom, spec, names):
    """Reconstruct expected startup members independently from original bytes."""
    expected = {}
    for name, rule in spec.get('native_cog_edits', {}).items():
        found = [(path, archive) for key in ('motsmp', 'motsres', 'motssnd')
                 for archive in [archives[key]] for path in archive.entries if Path(path).name == name]
        assert found, 'Missing original native startup COG'
        path, archive = found[0]
        assert path == 'cog/' + name, 'Native startup COG full path'
        original = archive.read(path)
        assert hashlib.sha256(original).hexdigest() == rule['sha256'], 'Native startup COG source pin'
        expected[path] = counted_source_edits(original.decode('cp1252').replace('\r', ''), rule['edits']).encode('cp1252')
    for requested_path, rule in spec.get('native_text_edits', {}).items():
        found = [(path, archive) for key in ('motsmp', 'motsres', 'motssnd')
                 for archive in [archives[key]] for path in archive.entries if Path(path).name == Path(requested_path).name]
        assert found, 'Missing original native startup text asset'
        path, archive = found[0]
        original = archive.read(path)
        assert path == requested_path and hashlib.sha256(original).hexdigest() == rule['sha256'], 'Native startup text source pin'
        assert path not in expected, 'Duplicate native startup override'
        expected[path] = counted_source_edits(original.decode('cp1252').replace('\r', ''), rule['edits']).encode('cp1252')
    for path, rule in spec.get('native_resource_overrides', {}).items():
        source_path, original = source_resource(archives, Path(rule['source_path']).name, custom)
        assert source_path == rule['source_path'] and rule.get('reason') and hashlib.sha256(original).hexdigest() == rule['sha256'], 'Native resource source pin'
        expected[path] = rename_resource_literals(original.decode('cp1252').replace('\r', ''), names).encode('cp1252')
    if spec.get('native_resource_overrides'):
        for path in generated.entries:
            if not path.endswith('.jkl') and path not in {'episode.jk', 'misc/cogstrings.uni'}:
                expected.setdefault(path, generated.read(path))
    return expected


def check_community_startup_payload(archives, generated, custom, spec, names, payload):
    """Check in-memory startup bytes without trusting production metadata."""
    expected = community_startup_resources(archives, generated, custom, spec, names)
    assert expected, 'Unexpected startup payload without reviewed source operations'
    original = Gob(payload)
    startup, marker = game_payload(original, spec.get('key', spec['tag']), role='startup')
    assert set(startup.entries) == set(expected), 'Independent startup archive member set'
    for path, data in expected.items():
        assert startup.read(path) == data, 'Independent exact startup source reconstruction: ' + path
    assert startup.data == build_gob(expected), 'Independent deterministic startup archive bytes'
    return tracked_result({'sha256': startup.sha256, 'member_count': len(expected),
                           'passed': ['complete startup source reconstruction and exact member set',
                                      'deterministic in-memory startup archive bytes'],
                           'runtime': 'Startup loading and gameplay are not executed by this verifier'},
                          original, startup, marker)


def check_community_startup(archives, generated, custom, spec, names, directory):
    """Verify required startup files from original bytes, never a manifest."""
    expected = community_startup_resources(archives, generated, custom, spec, names)
    if not expected:
        return None
    assert directory is not None, 'Required community startup directory was not supplied'
    directory = Path(directory)
    filename = 'bridge-' + spec['tag'] + '-startup.goo'
    assert directory.is_dir(), 'Required startup folder is missing or has extra files'
    target = resolve_output(directory, filename, spec.get('key', spec['tag']), role='startup')
    assert {path.name for path in directory.iterdir()} == {target.name, 'README.txt'}, 'Required startup folder is missing or has extra files'
    original_startup = Gob.open(target)
    startup, marker = game_payload(original_startup, spec.get('key', spec['tag']), role='startup')
    assert set(startup.entries) == set(expected), 'Independent startup archive member set'
    for path, data in expected.items():
        assert startup.read(path) == data, 'Independent exact startup source reconstruction: ' + path
    assert startup.data == build_gob(expected), 'Independent deterministic startup archive bytes'
    return tracked_result({'sha256': startup.sha256, 'member_count': len(expected),
            'passed': ['complete startup code/model source reconstruction and exact member set',
                       'required isolated startup folder and deterministic archive bytes'],
            'runtime': 'Startup loading and gameplay are not executed by this verifier'},
            original_startup, startup, marker)


def check_ctf_startup(archives, directory, *, recipe_id=None):
    """Independently verify the mandatory early-loaded CTF inventory overlay."""
    allowed = {recipe_id} if recipe_id is not None else {'ctf-duel', 'ctf-arena', 'ctf-challenge'}
    assert allowed <= {'ctf-duel', 'ctf-arena', 'ctf-challenge'}, 'Select a CTF recipe for its startup overlay'
    directory = Path(directory)
    target = resolve_output(directory, 'bridge-ctf-ui.goo', allowed, role='startup')
    assert len([path for path in directory.iterdir() if path.suffix.lower() == '.goo']) == 1, 'Ambiguous extra GOO in CTF startup folder'
    original = Gob.open(target)
    generated, marker = game_payload(original, allowed, role='startup')
    assert set(generated.entries) == {'misc/items.dat'}, 'Unexpected startup overlay member'
    lines = bridge.text(archives['motsres'].read('misc/items.dat')).splitlines(keepends=True)
    matches = 0
    for index, line in enumerate(lines):
        tokens = line.split()
        if len(tokens) >= 5 and tokens[1] == '81':
            assert tokens == ['ysalamiri', '81', '0', '1', '0x048'], 'Unexpected original descriptor81'
            lines[index] = line.replace('ysalamiri', 'redflag', 1)
            matches += 1
    assert matches == 1
    assert generated.read('misc/items.dat') == ''.join(lines).encode('cp1252'), 'Startup overlay changed unrelated native descriptors'
    return tracked_result({'sha256': generated.sha256, 'passed': ['only misc/items.dat is present in the game payload',
            'only descriptor81 name changes; all native flags, ranges, COGs and other descriptors unchanged'],
            'required_launch_arguments': ['-motsCompat', '-path', 'bridge-ctf-ui'],
            'runtime': 'Packaging verified here; actual startup descriptor loading requires runtime observation'},
            original, generated, marker)


def check(archives, generated, *, dojo=None, caesars=None, stock_map='valley', community=None, community_key=None, community_startup=None, community_spec=None, community_startup_payload=None):
    assert sum(value is not None for value in (dojo, caesars, community)) <= 1, 'Select one custom map'
    assert (community is None) == (community_key is None and community_spec is None), 'Supply the archive and one reviewed world specification'
    assert not any(value is not None for value in (dojo, caesars, community)) or stock_map == 'valley', 'Custom and stock selections cannot be combined'
    spec = custom_registry.reviewed_world(community_key, community_spec) if community is not None else {}
    selected_recipe = (spec['key'] if community is not None else 'caesars' if caesars is not None
                       else 'dojo' if dojo is not None else stock_map)
    original_generated = generated
    generated, tracking = game_payload(generated, selected_recipe)
    custom = caesars if caesars else dojo if dojo else community
    custom_tag = spec['tag'] if community is not None else 'caesars' if caesars else 'dojo'
    archive_key, stock_source, target_name = STOCK_WORLDS[stock_map]
    source_world = spec['world'] if community is not None else 'jkl/' + custom_tag + '.jkl' if custom else stock_source
    output_world = 'jkl/br_' + custom_tag + '.jkl' if custom else f'jkl/{target_name}.jkl'
    original_bytes = custom.read(source_world) if custom else archives[archive_key].read(source_world)
    if community is not None:
        assert custom.sha256 == spec['gob_sha256'] and hashlib.sha256(original_bytes).hexdigest() == spec['sha256'], 'Community original hashes'
    old = bridge.text(original_bytes)
    new = bridge.text(generated.read(output_world))
    if 'title_strings' in spec:
        source_table = bridge.text(custom.read('misc/cogstrings.uni'))
        output_table = bridge.text(generated.read('misc/cogstrings.uni'))
        rows = re.compile(r'^[ \t]*"([^"]+)"([ \t]+[0-9]+[ \t]+.*)$', re.M)
        source_stem = Path(source_world).stem.upper()
        output_stem = Path(output_world).stem.upper()
        expected = [(output_stem + key[len(source_stem):] if re.fullmatch(
            re.escape(source_stem) + r'(_TEXT_\d{2})?', key, re.I) else key, value)
                    for key, value in rows.findall(source_table)]
        assert rows.findall(output_table) == expected, 'Authored title, briefing and credits must resolve by the output world name'
        assert output_table.splitlines()[0].split() == ['MSGS', str(len(expected))], 'Briefing row count'
        assert output_table.endswith('END\n'), 'Native title table needs a terminated END line'
    is_ctf = stock_map.startswith('ctf-') and custom is None
    resource_names = dict(spec.get('resource_aliases', {}))
    if caesars:
        resource_names['00_sectorliteanimflicker2.cog'] = 'br_sectorliteanimflicker2.cog'
    original_scripts = {row.split(None, 1)[1].lower() for row in bridge.records(old, 'scripts')}
    runtime = spec.get('runtime_cogs', {name for name in original_scripts if name.startswith('pow_') or name in
                                      {'kyle.cog', 'class_sequencer.cog', '00_smoketrail.cog', '00_desttrail.cog'}})
    runtime = set(runtime.split()) if isinstance(runtime, str) else set(runtime)
    environment_cogs = (set(spec['environment'].split() if isinstance(spec['environment'], str) else spec['environment'])
                        if community is not None else (original_scripts - runtime))
    restricted_inventory = bool({c.lower() for c in environment_cogs} & ARSENAL_RESTRICTED_INVENTORY_COGS)
    native_names = {Path(path).name for key in ('motsmp', 'motsres', 'motssnd') for path in archives[key].entries}
    pickup_bindings = {name: target for name, target in FORCE_PICKUP_BINDINGS.items() if name in runtime}
    for name in runtime:
        if name in pickup_bindings:
            resource_names[name] = pickup_bindings[name]
            continue
        if not restricted_inventory and name in ARSENAL_RUNTIME_OVERRIDES:
            selected = ARSENAL_RUNTIME_OVERRIDES[name]
            assert selected in native_names, 'Missing native runtime COG: ' + selected
            resource_names[name] = selected
            continue
        alternate = name[:-4] + '_m.cog'
        selected = alternate if alternate in native_names else name
        assert selected in native_names, 'Missing native runtime COG: ' + selected
        resource_names[name] = selected
    template_map = dict(spec.get('template_aliases', {}))
    source_templates = {row.split()[0].lower() for row in bridge.records(old, 'templates')}
    omission_defaults = {}
    if community is not None:
        script_hash = hashlib.sha256('\n'.join(sorted(original_scripts)).encode()).hexdigest()
        assert script_hash == spec['scripts_sha256'], 'Independent original script set pin'
        for name, expected_hash in spec.get('cog_sha256', {}).items():
            assert hashlib.sha256(source_resource(archives, name, custom)[1]).hexdigest() == expected_hash, 'Independent original COG pin: ' + name
        template_map = {name: template_map.get(name, 'br_' + name) for name in source_templates}
        runtime_names = {name: resource_names[name] for name in runtime}
        resource_names, community_graph = community_source_graph(archives, custom, spec, old, runtime_names)
        omission_defaults = check_chaos_template_omissions(archives, custom, spec, generated)
    check_force_pickup_resources(archives, generated, runtime)
    native_force_models = check_native_force_visual_resources(archives, generated, set(pickup_bindings.values()))
    check_native_arsenal_resources(archives, generated, new)
    model_preloads = {row.split()[1].lower() for row in bridge.records(new, 'models')}
    assert set(native_force_models) <= model_preloads, 'Independent native Force model preloads'
    custom_models = ({Path(entry).name.lower() for entry in custom.entries if entry.lower().endswith('.3do')}
                     if custom is not None else frozenset())
    omitted_cogs = {rule['name'] for rule in spec.get('source_omissions', []) if rule['name'].endswith('.cog')}
    verified = []
    for start, stop, label in (
        (r'^World vertices\b[^\n]*', r'^World texture vertices\b', 'vertex positions and indices'),
        (r'^World texture vertices\b[^\n]*', r'^World adjoins\b', 'texture vertices and indices'),
        (r'^World adjoins\b[^\n]*', r'^World surfaces\b', 'adjoin records'),
        (r'^Section:\s*sectors\b[^\n]*', r'^Section:', 'sector boundaries and parameters'),
    ):
        expected = segment(old, start, stop)
        if label.startswith('sector'):
            expected = re.sub(r'(^SOUND\s+)([^\s]+\.wav)',
                              lambda m: m.group(1) + resource_names.get(m.group(2).lower(), 'br_' + m.group(2).lower()),
                              expected, flags=re.M | re.I)
        assert expected == segment(new, start, stop), label
        verified.append(label)
    a = numeric_rows(segment(old, r'^World surfaces\b[^\n]*', r'^World sectors\b'))
    b = numeric_rows(segment(new, r'^World surfaces\b[^\n]*', r'^World sectors\b'))
    # The region includes the separate normals array after the surface array.
    count = int(re.search(r'^World surfaces\s+(\d+)', old, re.I | re.M).group(1))
    assert len(a) == len(b)
    for left, right in zip(a[:count], b[:count]):
        n = int(left[9]); prefix = 10 + n
        assert left[:prefix] == right[:prefix]
        assert right[prefix:] == [x for val in left[prefix:] for x in [val] * 4]
    assert a[count:] == b[count:]
    verified.append('all surface topology, flags, UV references, normals and exact replicated light values')
    a = [line.split() for line in bridge.records(old, 'cogs')]
    b = [line.split() for line in bridge.records(new, 'cogs')]
    assert len(a) == len(b)
    used_missing_templates = set()
    missing_templates = spec.get('missing_template_arguments', [])
    protected_cog_things = set()
    swing_rows = {}
    if spec.get('swing_doors') == 'felicity-hinges-v1':
        swing_rows = felicity_swing_arguments(original_bytes, old, new, a, b)
        verified.append('twelve original door poses, eight hinge bindings, eight sampled path frames per leaf and exact client and server COGs')
    for left, right in zip(a, b):
        if caesars and left[1].lower() == 'riverthrust.cog':
            assert left[0] == '56:' and len(left) == 52
            assert [left[0], 'br_riverthrust.cog', *left[2:]] == right
            continue
        if left[1].lower() in omitted_cogs:
            expected = [left[0], resource_names.get(left[1].lower(), 'br_' + left[1].lower()), *left[2:]]
            assert [x.lower() for x in expected] == [x.lower() for x in right], 'Original missing COG placement'
            continue
        symbols = cog_argument_symbols(source_cog(archives, left[1], custom, is_ctf=is_ctf))
        assert len(left) - 2 <= len(symbols), ('COG argument count', left[0], left[1])
        for value, (kind, symbol) in zip(left[2:], symbols):
            if kind == 'thing' and value != '-1':
                try:
                    thing_idx = int(value)
                except ValueError:
                    thing_idx = -1
                if thing_idx >= 0:
                    protected_cog_things.add(thing_idx)
            if kind == 'template' and value != '-1' and value.lower() not in source_templates:
                matches = [i for i, rule in enumerate(missing_templates) if rule['row'] == left[0]
                           and rule['cog'].lower() == left[1].lower() and rule['symbol'].lower() == symbol
                           and rule['name'].lower() == value.lower() and rule.get('reason')]
                assert len(matches) == 1, ('Unreviewed missing template argument', left[0], symbol, value)
                used_missing_templates.add(matches[0])
        cog_name = resource_names.get(left[1].lower(), 'br_' + left[1].lower())
        expected = [left[0], cog_name] + [
            expected_argument(value, kind, resources=resource_names, templates=template_map) for value, (kind, _) in zip(left[2:], symbols)]
        if left[0] in swing_rows:
            expected += swing_rows[left[0]]
        assert [x.lower() for x in expected] == [x.lower() for x in right]
    assert used_missing_templates == set(range(len(missing_templates))), 'Unused missing template rule'
    verified.append('all environmental COG arguments, with resource and template namespaces checked by declared symbol type')
    supplemented_native_rows = supplement_native_arsenal_rows(
        bridge.records(bridge.text(archives['motsmp'].read('jkl/k1.jkl')), 'templates')
    )
    canonical_thing_map = independent_canonical_thing_map(
        bridge.records(old, 'templates'), resource_names,
        {row.split()[0].lower() for row in supplemented_native_rows},
        custom_models=custom_models,
        template_aliases=spec.get('template_aliases'),
        native_template_overrides=spec.get('native_template_overrides'),
    )
    episode_type = (spec.get('episode_type', 2) if community is not None
                    else (8 if is_ctf else 2))
    arsenal_verification = check_arsenal_scene_things(
        old, new, canonical_thing_map,
        protected_ids=protected_cog_things,
        episode_type=episode_type,
        is_ctf=is_ctf,
        restricted_inventory=restricted_inventory,
        is_stock_armed=(custom is None and stock_map not in {'valley', 'battleground'}),
        swing_leaves=(*range(1, 9), *range(51, 55)) if swing_rows else (),
    )
    verified.append('all scene object indices, names, coordinates, rotations, sectors, frames, flags and grounded MotS arsenal placements')
    template_names = [line.split()[0].lower() for line in bridge.records(new, 'templates')]
    assert len(template_names) == len(set(template_names))
    assert all('br_' + rule['name'].lower() not in template_names for rule in missing_templates), 'Original missing template unexpectedly supplied'
    check_template_parameter_enums(
        bridge.records(new, 'templates'),
        source_rows=bridge.records(old, 'templates'),
        template_aliases=spec.get('template_aliases'),
    )
    verified.append('unique template names and ordered inheritance')
    verified.append('Sith thing type/move parameter enums and template-field reference order')
    affected_pickups = check_force_pickup_templates(bridge.records(old, 'templates'),
        bridge.records(new, 'templates'), pickup_bindings, resource_names, template_map)
    check_force_pickup_script_indices(bridge.records(old, 'scripts'), bridge.records(new, 'scripts'), pickup_bindings)
    native_template_count = len(supplemented_native_rows)
    cog_capacity = check_cog_instance_capacity(old, new, bridge.records(new, 'templates')[:native_template_count])
    verified.append('independent COG instance capacity, preserving source budget and covering added template/placed-object allocations')
    for model in {fields['model3d'] for fields in affected_pickups.values() if 'model3d' in fields}:
        path, original = source_resource(archives, model, custom, is_ctf=is_ctf)
        expected = RESOURCE_LITERAL.sub(lambda match: resource_names.get(match[1].lower(), 'br_' + match[1].lower()),
                                        original.decode('cp1252').replace('\r', '')).encode('cp1252')
        target = path.rsplit('/', 1)[0] + '/' + resource_names.get(model, 'br_' + model)
        assert generated.read(target) == expected, 'Independent unchanged Force pickup model: ' + model
    if pickup_bindings:
        verified.append('independent complete Force pickup COG reconstruction, native MotS model/material pins, expected visual replacement and all other inherited fields')
    if community is not None:
        check_source_omissions(archives, generated, custom, spec, source_world, output_world, resource_names)
        verified.append('exact original omission edges, referrer hashes and continued namespaced absence')
        check_community_resources(generated, spec, community_graph, resource_names, template_map,
                                  omission_defaults=omission_defaults)
        verified.append('independent complete source resource reconstruction, counted code edits and untouched script segments')
        if omission_defaults:
            verified.append('independent exact Chaos AI defaults, all 120 explicit source rows, guarded Club omission and source/native/output template absence')
        check_community_templates(bridge.records(old, 'templates'),
                                  bridge.records(bridge.text(archives['motsmp'].read('jkl/k1.jkl')), 'templates'),
                                  bridge.records(new, 'templates'), spec, resource_names, template_map,
                                  custom_models=custom_models)
        verified.append('independent native template overrides, preserved parents/unrelated fields and complete authored templates')
        episode = bridge.text(generated.read('episode.jk'))
        assert re.search(r'^TYPE\s+' + str(spec.get('episode_type', 2)) + r'\s*$', episode, re.M)
        assert re.search(r'^SEQ\s+1\s*$', episode, re.M)
        assert Path(output_world).name in episode
        verified.append('community episode type and selected output world')
        assert community_startup_payload is None or community_startup is None, 'Choose startup payload or startup directory'
        startup_result = (check_community_startup_payload(archives, generated, custom, spec, resource_names, community_startup_payload)
                          if community_startup_payload is not None else
                          check_community_startup(archives, generated, custom, spec, resource_names, community_startup))
        if startup_result:
            verified.append('required community startup archive independently reconstructed from pinned source bytes')
    first, manifest = bridge.recipe(archives, dojo=dojo, caesars=caesars, stock_map=stock_map, community=community, community_key=community_key, community_spec=community_spec)
    second, _ = bridge.recipe(archives, dojo=dojo, caesars=caesars, stock_map=stock_map, community=community, community_key=community_key, community_spec=community_spec)
    assert first == second == generated.data
    verified.append('two repeat builds byte-identical to the verified game payload' if tracking is not None
                    else 'two repeat builds byte-identical to delivered archive')
    for item in manifest['source_resource_graph']:
        path = item['source_path'].rsplit('/', 1)[0] + '/' + item['output_name']
        if not any(path.endswith(ext) for ext in bridge.TEXT_EXTENSIONS):
            binary = generated.read(path)
            if Path(item['source_path']).name in spec.get('material_mip_counts', {}):
                assert binary[136:140] == bytes([3, 0, 0, 0])
                binary = binary[:136] + bytes([4, 0, 0, 0]) + binary[140:]
            assert hashlib.sha256(binary).hexdigest() == item['source_sha256']
    verified.append('binary resources match pinned source bytes after accounting for any reviewed mip count corrections')
    result = {'passed': verified, 'sha256': generated.sha256,
            'surface_count': count, 'placed_thing_count': len(bridge.records(new, 'things')),
            'resource_count': len(generated.entries), 'runtime': 'not executed by this verifier'}
    result['cog_instance_capacity'] = cog_capacity
    result['mots_arsenal'] = arsenal_verification
    if pickup_bindings:
        counts = {name: 0 for name in pickup_bindings}
        for row in bridge.records(old, 'things'):
            fields = affected_pickups.get(row.split()[1].lower(), {})
            if fields.get('cog') in counts:
                counts[fields['cog']] += 1
        result['force_pickups'] = {'bindings': pickup_bindings, 'original_placements_preserved': counts,
                                  'native_visual_models': native_force_models}
    if community is not None and startup_result:
        result['community_startup'] = startup_result
    return tracked_result(result, original_generated, generated, tracking)


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--baselines')
    parser.add_argument('--jk-root')
    parser.add_argument('--mots-root')
    selection = parser.add_mutually_exclusive_group(required=True)
    selection.add_argument('--archive')
    selection.add_argument('--all-stock-dir', type=Path,
                           help='Verify all nine stock outputs in this directory')
    custom_args = parser.add_mutually_exclusive_group()
    custom_args.add_argument('--dojo-archive', help='Original Jedi Dojo ZIP or GOB when verifying that recipe')
    custom_args.add_argument('--caesars-archive', help='Original Caesar ZIP or GOB when verifying that recipe')
    custom_args.add_argument('--community-archive', help='Original reviewed community ZIP or GOB')
    parser.add_argument('--community-key', help='Reviewed community recipe key, tag, or exact title')
    parser.add_argument('--community-startup', type=Path,
                        help='Required community startup folder; defaults to the recipe-specific sibling folder')
    parser.add_argument('--stock-map', choices=tuple(STOCK_WORLDS), default='valley')
    parser.add_argument('--ctf-startup', type=Path,
                        help='CTF startup directory; defaults to bridge-ctf-ui beside the episode(s)')
    args = parser.parse_args()
    if bool(args.community_archive) != bool(args.community_key):
        parser.error('--community-archive and --community-key are required together')
    if args.all_stock_dir and (args.dojo_archive or args.caesars_archive or args.community_archive):
        parser.error('Custom level archives cannot be combined with --all-stock-dir')
    if args.stock_map != 'valley' and (args.dojo_archive or args.caesars_archive or args.community_archive):
        parser.error('Custom level archives cannot be combined with --stock-map')
    community_key = custom_registry.select(args.community_key) if args.community_key else None
    community_spec = custom_registry.entries()[community_key] if community_key else {}
    archives = bridge.pinned_archives(args.baselines, jk_root=args.jk_root, mots_root=args.mots_root,
                                      include_jksp=bool(args.all_stock_dir) or args.stock_map == 'battleground' or community_spec.get('requires_jksp', False),
                                      include_jkctf=bool(args.all_stock_dir) or args.stock_map.startswith('ctf-'))
    if args.all_stock_dir:
        result = {}
        for key, (_, _, target_name) in STOCK_WORLDS.items():
            filename = 'bridge-' + target_name.removeprefix('br_') + ('-v2.goo' if key == 'valley' else '-v1.goo')
            target = resolve_output(args.all_stock_dir, filename, key)
            result[key] = check(archives, Gob.open(target), stock_map=key)
        result['_ctf_startup'] = check_ctf_startup(archives, args.ctf_startup or args.all_stock_dir / 'bridge-ctf-ui')
    else:
        result = check(archives, Gob.open(args.archive),
                       dojo=bridge.open_dojo(args.dojo_archive) if args.dojo_archive else None,
                       caesars=bridge.open_caesars(args.caesars_archive) if args.caesars_archive else None,
                       community=custom_registry.open_original(args.community_archive, community_key) if community_key else None,
                       community_key=community_key,
                       community_startup=(args.community_startup or Path(args.archive).parent / ('bridge-' + community_spec['tag'] + '-startup')) if community_key else None,
                       stock_map=args.stock_map)
        if args.stock_map.startswith('ctf-'):
            result['ctf_startup'] = check_ctf_startup(archives, args.ctf_startup or Path(args.archive).parent / 'bridge-ctf-ui',
                                                    recipe_id=args.stock_map)
    print(json.dumps(result, indent=2))
