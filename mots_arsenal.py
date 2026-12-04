"""MotS weapon, accessory and ammo template normalization and smart placement.

Maps standard Jedi Knight multiplayer/single-player pickups to their canonical
Mysteries of the Sith templates and native 3DO visuals, supplies the complete
retail MotS pickup template set, and deterministically populates MotS-specific
weapons, accessories and ammo within verified convex sector floor bounds.
"""
from collections import Counter, deque
import hashlib
import math
import re


ARSENAL_REVISION = 'wbw-mots-arsenal-v1'
MAX_PLACED_THINGS = 640
PICKUP_FLOOR_OFFSET = 0.05
WALL_CLEARANCE = 0.12
MIN_THING_SEPARATION = 0.25

# Retail JK pow_bryar.cog grants the default MP sidearm; in MotS MP (k1.jkl)
# both bryarpistol and blastechpistol bind pow_blastech_m.cog (DL-44 bin 132).
# Maps whose authored environment scripts save/strip only JK weapon slots 2..10
# keep pow_bryar_m.cog (bin 122, ordinal 2) and skip extra MotS weapon bins.
RUNTIME_COG_OVERRIDES = {
    'pow_bryar.cog': 'pow_blastech_m.cog',
}
RESTRICTED_WEAPON_INVENTORY_COGS = frozenset({
    'nteleport&noguns.cog', 'gunhandling.cog', 'nogunsector.cog',
})

# Pinned retail MotS worlds establishing the supplemental pickup templates
# absent from JKM_MP.GOO:jkl/k1.jkl and JKM.GOO:jkl/s1l1_rebelbase.jkl.
NATIVE_TEMPLATE_WORLD_PINS = {
    ('motsmp', 'jkl/k1.jkl'): '6ff496d6aa2434fc392da0bf1a160e3f48b312cd54c3da677bf5669ff6cfb681',
    ('motsmp', 'jkl/k2.jkl'): '79192605df083e7ad3881b7274a26eb056bff6e9f695528a662ed3c989012dca',
    ('motsmp', 'jkl/mdm07_vaporator.jkl'): '04a7904f200614579eadf94b66efc5a0f5014fdb028fcbaa4992d90681d0dd2d',
    ('motssp', 'jkl/s1l1_rebelbase.jkl'): 'b53d0e80f8001b86e63ededde1d96fc081c8576898878f3689d8d6faa9c6925d',
    ('motssp', 'jkl/s1l2_astcrust.jkl'): 'e9ad8f9e055e86e453c6f1c58f18f47a2e0346d777b1ecc66192059b95503fb6',
    ('motssp', 'jkl/s2l1_palace.jkl'): '521f1fbc6b2e0647ce6df026df893f6e03a08880e8f333873398a8defde312ea',
    ('motssp', 'jkl/s4l1_escortship.jkl'): 'ef121f70319360e9821f823bdb486a150c1df255d077daa82b77c4b4ff10ca3e',
}

# Exact retail MotS template definitions for pickups absent from k1.jkl / s1l1.
# Dependencies resolve completely against JKMRES.GOO and JKMSNDLO.GOO.
NATIVE_ARSENAL_EXTRAS = (
    'powerboost _powerup thingflags=0x400 model3d=boost.3do cog=pow_powerboost.cog respawn=60',
    'srailcharges _cpowerup thingflags=0x400 model3d=scrg.3do cog=pow_srailcharges_m.cog',
    'greedopistol _powerup thingflags=0x400 model3d=ggun.3do cog=pow_blastech_m.cog',
    'npscope scope typeflags=0x9',
    'ewebammo _powerup thingflags=0x400 model3d=epack.3do cog=pow_ewebammo_m.cog',
    'eweb _powerup type=cog move=path thingflags=0x400 model3d=eweb.3do cog=pow_eweb_m.cog',
)

SP_ARSENAL_EXTRAS = (
    'fivepellets _cpowerup thingflags=0x400 model3d=cbnpk5.3do cog=pow_carbpellets_m.cog',
    'flash_bombs _cpowerup thingflags=0x400 model3d=flsp.3do cog=pow_flashbombs_m.cog',
    *NATIVE_ARSENAL_EXTRAS,
)

REQUIRED_ARSENAL_TEMPLATES = frozenset({
    'scope', 'carbgun', 'fivepellets', 'railseek', 'srailcharges',
    'flash_bombs', 'singleflashbomb', 'crossbow', 'blastechpistol',
})

ALL_MOTS_ARSENAL_TEMPLATES = frozenset({
    *REQUIRED_ARSENAL_TEMPLATES, 'npscope', 'greedopistol', 'eweb', 'ewebammo', 'powerboost',
})

MOTSRES_MODEL_SHA256 = {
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
}

MOTSRES_COG_SHA256 = {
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

# Standard JK1 pickup templates -> (canonical MotS template, runtime COG,
# retail JK 3DO, native MotS 3DO, standard respawn seconds).
STANDARD_PICKUPS = {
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

# Maps (runtime_cog, jk_model) -> native MotS 3DO for namespaced JK templates
# (including +fp* Force-Pulled drop templates and m5railgun / m5concrifle).
PICKUP_VISUAL_BY_COG_MODEL = {
    **{(cog, jk_model): mots_model for _, cog, jk_model, mots_model, _ in STANDARD_PICKUPS.values()},
    ('pow_bryar_m.cog', 'bryp.3do'): 'blsp.3do',
}

DIRECT_THING_ALIASES = {
    'bowcaster': 'crossbow',
    'raildet': 'railgun',
    'thermdet': 'detonator',
    'bryarpistol': 'blastechpistol',
}

# Maps runtime pickup COGs to logical weapon/item roles for arsenal analysis.
COG_TO_ROLE = {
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

FIREARM_EXPLOSIVE_ROLES = frozenset({
    'blastechpistol', 'strifle', 'detonator', 'singledetonator',
    'flash_bombs', 'singleflashbomb', 'crossbow', 'repeatergun',
    'railgun', 'railseek', 'seqcharge', 'singleseqcharge',
    'concrifle', 'carbgun', 'eweb',
})


def _sha256(data):
    return hashlib.sha256(data).hexdigest()


def _text(data):
    return data.decode('cp1252').replace('\r', '')


def _block(value, label, error_cls=ValueError):
    pattern = re.compile(
        r'(^World ' + re.escape(label) + r'\s+(\d+)[^\n]*\n)(.*?)(?=^(?:World\s|Section:\s|end\b)|\Z)',
        re.I | re.M | re.S,
    )
    match = pattern.search(value)
    if not match:
        raise error_cls(f'Missing World {label} block')
    return match


def _records(value, label, error_cls=ValueError):
    return [
        line.strip() for line in _block(value, label, error_cls).group(3).splitlines()
        if line.strip() and not line.lstrip().startswith('#')
    ]


def verify_native_arsenal_sources(archives, *, include_motssp=False, error_cls=ValueError):
    """Verify retail MotS pickup models, COGs and template-basis world pins."""
    for path, expected in {**MOTSRES_MODEL_SHA256, **MOTSRES_COG_SHA256}.items():
        if path not in archives['motsres'].entries:
            raise error_cls('Missing native MotS arsenal resource: ' + path)
        if _sha256(archives['motsres'].read(path)) != expected:
            raise error_cls('Unreviewed native MotS arsenal resource hash: ' + path)
    for (owner, path), expected in NATIVE_TEMPLATE_WORLD_PINS.items():
        if owner == 'motssp' and not include_motssp:
            continue
        if owner not in archives or path not in archives[owner].entries:
            raise error_cls(f'Missing native MotS template world {owner}:{path}')
        raw = archives[owner].read(path)
        if _sha256(raw) != expected:
            raise error_cls(f'Unreviewed native MotS template world {owner}:{path}')
    k2_rows = {r.split()[0].lower(): ' '.join(r.split())
               for r in _records(_text(archives['motsmp'].read('jkl/k2.jkl')), 'templates', error_cls)}
    mdm07_rows = {r.split()[0].lower(): ' '.join(r.split())
                  for r in _records(_text(archives['motsmp'].read('jkl/mdm07_vaporator.jkl')), 'templates', error_cls)}
    if k2_rows.get('powerboost') != NATIVE_ARSENAL_EXTRAS[0]:
        raise error_cls('Native MotS powerboost template row changed')
    if mdm07_rows.get('srailcharges') != NATIVE_ARSENAL_EXTRAS[1]:
        raise error_cls('Native MotS srailcharges template row changed')
    if mdm07_rows.get('greedopistol') != NATIVE_ARSENAL_EXTRAS[2]:
        raise error_cls('Native MotS greedopistol template row changed')
    if include_motssp:
        s1l2_rows = {r.split()[0].lower(): ' '.join(r.split())
                     for r in _records(_text(archives['motssp'].read('jkl/s1l2_astcrust.jkl')), 'templates', error_cls)}
        s2l1_rows = {r.split()[0].lower(): ' '.join(r.split())
                     for r in _records(_text(archives['motssp'].read('jkl/s2l1_palace.jkl')), 'templates', error_cls)}
        s4l1_rows = {r.split()[0].lower(): ' '.join(r.split())
                     for r in _records(_text(archives['motssp'].read('jkl/s4l1_escortship.jkl')), 'templates', error_cls)}
        for row, table in (
            (SP_ARSENAL_EXTRAS[0], s4l1_rows),
            (SP_ARSENAL_EXTRAS[1], s2l1_rows),
            (NATIVE_ARSENAL_EXTRAS[1], s1l2_rows),
            (NATIVE_ARSENAL_EXTRAS[3], s1l2_rows),
            (NATIVE_ARSENAL_EXTRAS[4], s1l2_rows),
            (NATIVE_ARSENAL_EXTRAS[5], s1l2_rows),
        ):
            if table.get(row.split()[0].lower()) != row:
                raise error_cls('Native MotS SP arsenal template row changed: ' + row.split()[0])


def supplement_native_templates(native_templates, *, sp_mode=False):
    """Append missing retail MotS arsenal templates after their base parents."""
    existing = {row.split()[0].lower() for row in native_templates}
    extras = SP_ARSENAL_EXTRAS if sp_mode else NATIVE_ARSENAL_EXTRAS
    result = list(native_templates)
    added = []
    for row in extras:
        name, parent, *_ = row.split()
        if name.lower() not in existing and parent.lower() in existing:
            result.append(row)
            existing.add(name.lower())
            added.append(name.lower())
    return result, added


def effective_template_fields(rows):
    """Compute ordered effective template key=value dictionaries."""
    effective = {}
    for row in rows:
        words = row.split()
        fields = dict(effective.get(words[1].lower(), {}))
        fields.update(word.lower().split('=', 1) for word in words[2:] if '=' in word)
        effective[words[0].lower()] = fields
    return effective


def native_arsenal_pickup_visuals(rows, *, custom_models=frozenset(), prefix='br_', error_cls=ValueError):
    """Use native MotS pickup 3DOs on standard runtime pickups while preserving custom models."""
    custom_lower = {name.lower() for name in custom_models}
    effective = {}
    converted_effective = {}
    rewritten = []
    changed = []
    for row in rows:
        words = row.split()
        fields = dict(effective.get(words[1].lower(), {}))
        fields.update(word.lower().split('=', 1) for word in words[2:] if '=' in word)
        effective[words[0].lower()] = fields
        cog = fields.get('cog', '')
        model = fields.get('model3d', '')
        target_model = None
        if model.startswith(prefix):
            jk_model = model[len(prefix):]
            if jk_model not in custom_lower:
                target_model = PICKUP_VISUAL_BY_COG_MODEL.get((cog, jk_model))
        if target_model is not None:
            positions = [i for i, word in enumerate(words[2:], 2) if word.lower().startswith('model3d=')]
            if len(positions) > 1:
                raise error_cls('Duplicate pickup model assignment: ' + words[0])
            replacement = 'model3d=' + target_model
            if positions:
                words[positions[0]] = replacement
            else:
                words.append(replacement)
            changed.append(dict(template=words[0], runtime_cog=cog,
                                original_model=model, native_model=target_model))
        else:
            parent_converted = converted_effective.get(words[1].lower(), {})
            explicit_models = [word for word in words[2:] if word.lower().startswith('model3d=')]
            if not explicit_models and model and parent_converted.get('model3d') != model:
                words.append('model3d=' + model)
        actual = dict(converted_effective.get(words[1].lower(), {}))
        actual.update(word.lower().split('=', 1) for word in words[2:] if '=' in word)
        converted_effective[words[0].lower()] = actual
        rewritten.append(' '.join(words))
    return rewritten, changed


# Remaining effective fields observed on standard pickups in the nine pinned JK
# MP/CTF worlds. A custom inherited field must survive on its own template.
PICKUP_FIELDS_HANDLED = {'type', 'move', 'cog', 'model3d', 'respawn', 'typeflags', 'thingflags'}
STOCK_PICKUP_PHYSICS = {
    'orient': '(0.000000/0.000000/0.000000)', 'angvel': '(0.000000/90.000000/0.000000)',
    'physflags': '0x400000', 'collide': 1, 'size': 0.1, 'movesize': 0.01,
    'surfdrag': 3, 'airdrag': 1, 'mass': 10, 'height': 0.05,
}


def has_custom_pickup_physics(fields):
    for field in fields.keys() - PICKUP_FIELDS_HANDLED:
        expected = STOCK_PICKUP_PHYSICS.get(field)
        actual = fields[field]
        if isinstance(expected, (int, float)):
            try:
                actual = float(actual)
            except ValueError:
                return True
        if actual != expected:
            return True
    return False


def canonical_pickup_template_map(source_template_rows, runtime_substitutions, *,
                                  native_template_names, custom_models=frozenset(),
                                  template_aliases=None, native_template_overrides=None):
    """Map uncustomized standard JK1 pickup templates to canonical MotS templates."""
    aliases = {k.lower(): v for k, v in (template_aliases or {}).items()}
    overrides = {k.lower() for k in (native_template_overrides or {})}
    native_names = {name.lower() for name in native_template_names}
    custom_lower = {name.lower() for name in custom_models}
    substitutions = {k.lower(): v.lower() for k, v in runtime_substitutions.items()}
    effective = effective_template_fields(source_template_rows)
    canonical = {}
    for name, fields in effective.items():
        if name not in STANDARD_PICKUPS or name in aliases or has_custom_pickup_physics(fields):
            continue
        mots_tpl, expected_cog, jk_model, mots_model, expected_respawn = STANDARD_PICKUPS[name]
        if mots_tpl in overrides or mots_tpl not in native_names:
            continue
        raw_cog = fields.get('cog', '')
        mapped_cog = substitutions.get(raw_cog, raw_cog)
        model = fields.get('model3d', '')
        if fields.get('type') != 'item' or fields.get('move') != 'physics':
            continue
        if mapped_cog != expected_cog:
            continue
        if model not in {jk_model, mots_model} or model in custom_lower:
            continue
        try:
            typeflags = int(fields.get('typeflags', '0x1'), 0)
            thingflags = int(fields.get('thingflags', '0x400'), 0)
            respawn = float(fields.get('respawn', '30'))
        except ValueError:
            continue
        if typeflags not in (0x1, 0x11) or thingflags not in (0x400, 0x408):
            continue
        if not abs(respawn - expected_respawn) <= 1e-4:
            continue
        canonical[name] = mots_tpl
    return canonical


def thing_template_lookup(base_template_names, canonical_map, native_template_names):
    """Build the scene-object template lookup including direct JK1/MotS aliases."""
    native_names = {name.lower() for name in native_template_names}
    lookup = dict(base_template_names)
    for name, target in canonical_map.items():
        lookup[name] = target
    for alias, target in DIRECT_THING_ALIASES.items():
        if alias not in lookup and target in native_names:
            lookup[alias] = target
    for native_name in ALL_MOTS_ARSENAL_TEMPLATES:
        if native_name not in lookup and native_name in native_names:
            lookup[native_name] = native_name
    return lookup


def protected_cog_thing_ids(world_text, source_catalog, *, missing_cogs=frozenset()):
    """Return placed Thing indices referenced by any environmental COG argument."""
    protected = set()
    missing_lower = {name.lower() for name in missing_cogs}
    for row in _records(world_text, 'cogs'):
        tokens = row.split()
        cog_name = tokens[1].lower()
        if cog_name in missing_lower or cog_name not in source_catalog.by_name:
            continue
        _, path, archive = source_catalog.get(cog_name)
        active = '\n'.join(
            line.split('#', 1)[0].split('//', 1)[0]
            for line in _text(archive.read(path)).splitlines()
        )
        match = re.search(r'^\s*symbols\s*$(.*?)^\s*end\s*$', active, re.I | re.M | re.S)
        if not match:
            continue
        kinds = [
            line.split()[0].lower() for line in match.group(1).splitlines()
            if line.strip() and line.split()[0].lower() != 'message'
            and not re.search(r'\blocal\b', line, re.I)
        ]
        for value, kind in zip(tokens[2:], kinds):
            if kind == 'thing' and value != '-1':
                try:
                    index = int(value)
                except ValueError:
                    continue
                if index >= 0:
                    protected.add(index)
    return frozenset(protected)


def _parse_world_geometry(world_text):
    """Parse vertices, adjoins, surfaces+normals and convex sectors from a JKL."""
    vert_match = re.search(
        r'^World vertices\s+(\d+)\s*$(.*?)^(?:World\s|Section:\s|end\b)',
        world_text, re.I | re.M | re.S,
    )
    surf_match = re.search(
        r'^World surfaces\s+(\d+)\s*$(.*?)^(?:World\s+sectors\b|Section:\s*sectors\b)',
        world_text, re.I | re.M | re.S,
    )
    sec_match = re.search(
        r'^(?:Section:\s*sectors\s*\n)?World sectors\s+(\d+)\s*$(.*?)(?=^Section:\s|\Z)',
        world_text, re.I | re.M | re.S,
    )
    if not vert_match or not surf_match or not sec_match:
        return None
    vert_count = int(vert_match.group(1))
    surf_count = int(surf_match.group(1))
    sec_count = int(sec_match.group(1))
    if vert_count == 0 or surf_count == 0 or sec_count == 0:
        return None

    vertices = {}
    for line in vert_match.group(2).splitlines():
        tokens = line.split('#', 1)[0].split()
        if len(tokens) >= 4 and re.fullmatch(r'\d+:', tokens[0]):
            vertices[int(tokens[0][:-1])] = (float(tokens[1]), float(tokens[2]), float(tokens[3]))
    if len(vertices) != vert_count:
        return None

    adjoins = {}
    adj_match = re.search(
        r'^World adjoins\s+(\d+)\s*$(.*?)^World surfaces\b',
        world_text, re.I | re.M | re.S,
    )
    if adj_match:
        for line in adj_match.group(2).splitlines():
            tokens = line.split('#', 1)[0].split()
            if len(tokens) >= 3 and re.fullmatch(r'\d+:', tokens[0]):
                adjoins[int(tokens[0][:-1])] = (int(tokens[1], 0), int(tokens[2]))

    surf_rows = [
        line.split('#', 1)[0].split()
        for line in surf_match.group(2).splitlines()
        if re.match(r'^\s*\d+:', line)
    ]
    if len(surf_rows) < surf_count * 2:
        return None
    surfaces = {}
    for row, nrow in zip(surf_rows[:surf_count], surf_rows[surf_count:surf_count * 2]):
        sid = int(row[0][:-1])
        nverts = int(row[9])
        vids = tuple(int(tok.split(',')[0]) for tok in row[10:10 + nverts])
        normal = (float(nrow[1]), float(nrow[2]), float(nrow[3]))
        surfaces[sid] = dict(
            surfflags=int(row[2], 0),
            adjoin=int(row[7]),
            vids=vids,
            v0=vertices[vids[0]],
            normal=normal,
        )

    sectors = {}
    adjoin_to_sector = {}
    current = None
    for raw_line in sec_match.group(2).splitlines():
        line = raw_line.split('#', 1)[0].strip()
        if not line:
            continue
        tokens = line.split()
        if tokens[0].upper() == 'SECTOR' and len(tokens) >= 2:
            current = int(tokens[1])
            sectors[current] = dict(flags=0, surfaces=())
        elif current is not None and tokens[0].upper() == 'FLAGS' and len(tokens) >= 2:
            sectors[current]['flags'] = int(tokens[1], 0)
        elif current is not None and tokens[0].upper() == 'SURFACES' and len(tokens) >= 3:
            start, count = int(tokens[1]), int(tokens[2])
            sids = tuple(range(start, start + count))
            sectors[current]['surfaces'] = sids
            for sid in sids:
                aid = surfaces[sid]['adjoin']
                if aid >= 0:
                    adjoin_to_sector[aid] = current

    return dict(vertices=vertices, adjoins=adjoins, surfaces=surfaces,
                sectors=sectors, adjoin_to_sector=adjoin_to_sector)


def _floor_z_on_surface(surface, px, py):
    nx, ny, nz = surface['normal']
    v0x, v0y, v0z = surface['v0']
    return v0z - (nx * (px - v0x) + ny * (py - v0y)) / nz


def _sector_grounded_z(geom, sec_id, px, py, ref_z, max_drop):
    """Return pickup Z if (px, py) is strictly inside sec_id over a solid floor."""
    sector = geom['sectors'].get(sec_id)
    if sector is None or (sector['flags'] & 0x40) != 0:
        return None
    surfaces = geom['surfaces']
    best_fz = None
    best_sid = None
    for sid in sector['surfaces']:
        surf = surfaces[sid]
        if surf['adjoin'] >= 0 or surf['normal'][2] <= 0.7071:
            continue
        fz = _floor_z_on_surface(surf, px, py)
        if fz > ref_z + 0.15 or (ref_z - fz) > max_drop:
            continue
        if best_fz is None or fz > best_fz:
            best_fz = fz
            best_sid = sid
    if best_fz is None:
        return None
    pz = round(best_fz + PICKUP_FLOOR_OFFSET, 6)
    for sid in sector['surfaces']:
        if sid == best_sid:
            continue
        surf = surfaces[sid]
        nx, ny, nz = surf['normal']
        v0x, v0y, v0z = surf['v0']
        dist = (px - v0x) * nx + (py - v0y) * ny + (pz - v0z) * nz
        if surf['adjoin'] < 0:
            if dist < WALL_CLEARANCE:
                return None
        elif dist < -1e-5:
            return None
    return pz


def _anchor_is_grounded(geom, sec_id, ax, ay, az):
    sector = geom['sectors'].get(sec_id)
    if sector is None or (sector['flags'] & 0x40) != 0:
        return False
    surfaces = geom['surfaces']
    for sid in sector['surfaces']:
        surf = surfaces[sid]
        if surf['adjoin'] < 0 and surf['normal'][2] > 0.7071:
            fz = _floor_z_on_surface(surf, ax, ay)
            if az - 0.35 <= fz <= az + 0.15:
                return True
    return False


def _reachable_sectors(geom, start_sec, max_hops=2):
    """Return passable-portal BFS sectors up to max_hops, excluding 0x40 pits."""
    if start_sec not in geom['sectors'] or (geom['sectors'][start_sec]['flags'] & 0x40) != 0:
        return ()
    order = [start_sec]
    seen = {start_sec: 0}
    queue = deque([start_sec])
    while queue:
        sec_id = queue.popleft()
        depth = seen[sec_id]
        if depth >= max_hops:
            continue
        for sid in geom['sectors'][sec_id]['surfaces']:
            surf = geom['surfaces'][sid]
            aid = surf['adjoin']
            if aid < 0 or (surf['surfflags'] & 0x2) != 0:
                continue
            aflags, mirror_aid = geom['adjoins'].get(aid, (0, -1))
            if (aflags & 0x2) == 0:
                continue
            neighbor = geom['adjoin_to_sector'].get(mirror_aid)
            if neighbor is None or neighbor in seen:
                continue
            if (geom['sectors'][neighbor]['flags'] & 0x40) != 0:
                continue
            seen[neighbor] = depth + 1
            order.append(neighbor)
            queue.append(neighbor)
    return tuple(order)


def _find_paired_spot(geom, anchor, things):
    """Find a deterministic grounded floor coordinate beside anchor."""
    ax, ay, az, ayaw, asec = anchor['x'], anchor['y'], anchor['z'], anchor['yaw'], anchor['sec']
    if not _anchor_is_grounded(geom, asec, ax, ay, az):
        return None
    candidate_sectors = _reachable_sectors(geom, asec, max_hops=4)
    if not candidate_sectors:
        return None
    radii = (0.40, 0.55, 0.30, 0.60, 0.70, 0.85)
    rel_angles = (90.0, -90.0, 0.0, 180.0, 45.0, -45.0, 135.0, -135.0)
    min_sep_sq = MIN_THING_SEPARATION * MIN_THING_SEPARATION
    for max_drop in (0.35, 0.90):
        for radius in radii:
            for delta_deg in rel_angles:
                theta = math.radians(ayaw + delta_deg)
                px = round(ax + radius * math.cos(theta), 6)
                py = round(ay + radius * math.sin(theta), 6)
                for csec in candidate_sectors:
                    pz = _sector_grounded_z(geom, csec, px, py, az, max_drop)
                    if pz is None:
                        continue
                    if any((px - item['x']) ** 2 + (py - item['y']) ** 2 + (pz - item['z']) ** 2 < min_sep_sq
                           for item in things):
                        continue
                    return px, py, pz, csec
    return None


def _parse_things(rows):
    parsed = []
    for row in rows:
        tokens = row.split()
        parsed.append(dict(
            idx=int(tokens[0][:-1]),
            tpl=tokens[1].lower(),
            raw_tpl=tokens[1],
            name=tokens[2],
            x=float(tokens[3]),
            y=float(tokens[4]),
            z=float(tokens[5]),
            pitch=tokens[6],
            yaw=float(tokens[7]),
            yaw_token=tokens[7],
            roll=tokens[8],
            sec=int(tokens[9]),
            archlight=tokens[10],
            extra=tokens[11:],
        ))
    return parsed


def _format_thing(item):
    if item.get('appended'):
        return (f"{item['idx']}: {item['raw_tpl']} {item['name']} "
                f"{item['x']:.6f} {item['y']:.6f} {item['z']:.6f} "
                f"0.000000 {item['yaw']:.6f} 0.000000 {item['sec']} -1")
    tokens = [
        f"{item['idx']}:", item['raw_tpl'], item['name'],
        item['raw_x'], item['raw_y'], item['raw_z'],
        item['pitch'], item['yaw_token'], item['roll'],
        str(item['sec']), item['archlight'], *item['extra'],
    ]
    return ' '.join(tokens)


def enrich_mots_arsenal(world_text, *, is_ctf=False, episode_type=2,
                        restricted_inventory=False,
                        protected_thing_ids=frozenset(), native_template_names=frozenset()):
    """Deterministically populate MotS weapons, accessories and ammo on armed maps."""
    if episode_type == 16:
        return world_text, dict(revision=ARSENAL_REVISION, status='skipped-saber-episode',
                                upgraded_in_place=[], added_paired=[])
    if restricted_inventory:
        return world_text, dict(revision=ARSENAL_REVISION, status='skipped-restricted-weapon-inventory',
                                upgraded_in_place=[], added_paired=[])
    native_lower = {name.lower() for name in native_template_names}
    if not REQUIRED_ARSENAL_TEMPLATES <= native_lower:
        return world_text, dict(revision=ARSENAL_REVISION, status='skipped-missing-native-templates',
                                upgraded_in_place=[], added_paired=[])

    template_rows = _records(world_text, 'templates')
    effective = effective_template_fields(template_rows)
    tpl_to_role = {
        name: COG_TO_ROLE[fields['cog']]
        for name, fields in effective.items()
        if fields.get('cog') in COG_TO_ROLE
    }
    for role_tpl in COG_TO_ROLE.values():
        tpl_to_role.setdefault(role_tpl, role_tpl)
    tpl_to_role.setdefault('npscope', 'scope')

    raw_thing_rows = _records(world_text, 'things')
    things = []
    for row in raw_thing_rows:
        tokens = row.split()
        things.append(dict(
            idx=int(tokens[0][:-1]),
            tpl=tokens[1].lower(),
            raw_tpl=tokens[1],
            name=tokens[2],
            x=float(tokens[3]),
            y=float(tokens[4]),
            z=float(tokens[5]),
            raw_x=tokens[3],
            raw_y=tokens[4],
            raw_z=tokens[5],
            pitch=tokens[6],
            yaw=float(tokens[7]),
            yaw_token=tokens[7],
            roll=tokens[8],
            sec=int(tokens[9]),
            archlight=tokens[10],
            extra=tokens[11:],
            appended=False,
        ))

    if not any(tpl_to_role.get(item['tpl']) in FIREARM_EXPLOSIVE_ROLES for item in things):
        return world_text, dict(revision=ARSENAL_REVISION, status='skipped-unarmed-world',
                                upgraded_in_place=[], added_paired=[])

    geom = _parse_world_geometry(world_text)
    if geom is None:
        return world_text, dict(revision=ARSENAL_REVISION, status='skipped-no-geometry',
                                upgraded_in_place=[], added_paired=[])

    protected = set(protected_thing_ids)
    upgraded_ids = set()
    upgraded_records = []
    added_records = []

    def role_of(item):
        return tpl_to_role.get(item['tpl'])

    def role_items(role):
        return [item for item in things if role_of(item) == role]

    def upgradable_items(canonical_tpl):
        return [
            item for item in things
            if item['tpl'] == canonical_tpl
            and item['idx'] not in protected
            and item['idx'] not in upgraded_ids
            and item['sec'] in geom['sectors']
            and (geom['sectors'][item['sec']]['flags'] & 0x40) == 0
        ]

    def upgrade_in_place(item, new_tpl, reason):
        old_tpl = item['tpl']
        item['tpl'] = new_tpl
        item['raw_tpl'] = new_tpl
        item['name'] = new_tpl
        upgraded_ids.add(item['idx'])
        upgraded_records.append(dict(
            thing=item['idx'], from_template=old_tpl, to_template=new_tpl,
            sector=item['sec'], reason=reason,
        ))
        return item

    def try_append_paired(anchors, new_tpl, reason, *, min_xy_from=None):
        if len(things) >= MAX_PLACED_THINGS:
            return None
        ordered_anchors = list(anchors)
        if min_xy_from is not None:
            far = [a for a in ordered_anchors
                   if (a['x'] - min_xy_from[0]) ** 2 + (a['y'] - min_xy_from[1]) ** 2 >= 4.0]
            near = [a for a in ordered_anchors if a not in far]
            ordered_anchors = far + near
        for anchor in ordered_anchors:
            spot = _find_paired_spot(geom, anchor, things)
            if spot is not None:
                px, py, pz, csec = spot
                new_idx = len(things)
                created = dict(
                    idx=new_idx, tpl=new_tpl, raw_tpl=new_tpl, name=new_tpl,
                    x=px, y=py, z=pz, yaw=anchor['yaw'], sec=csec,
                    archlight='-1', extra=[], appended=True,
                )
                things.append(created)
                added_records.append(dict(
                    thing=new_idx, template=new_tpl, anchor_thing=anchor['idx'],
                    anchor_template=anchor['tpl'], sector=csec,
                    position=[px, py, pz], reason=reason,
                ))
                return created
        return None

    def anchors_for_roles(roles):
        found = []
        for role in roles:
            found.extend(item for item in things if role_of(item) == role)
        return found

    # Step 1: Stormtrooper Scope (scope) paired beside overwatch strifle(s).
    strifles = [item for item in role_items('strifle')
                if item['sec'] in geom['sectors'] and (geom['sectors'][item['sec']]['flags'] & 0x40) == 0]
    if strifles and not role_items('scope'):
        target_scopes = 2 if (is_ctf and len(strifles) >= 2) else 1
        by_height = sorted(strifles, key=lambda item: (-item['z'], item['idx']))
        first_scope = try_append_paired(by_height, 'scope', 'pair-overwatch-strifle')
        if first_scope is None:
            ref = by_height[0]
            nearby = sorted(
                anchors_for_roles(('energycell', 'crossbow', 'repeatergun', 'blastechpistol')),
                key=lambda item: ((item['x'] - ref['x']) ** 2 + (item['y'] - ref['y']) ** 2 + (item['z'] - ref['z']) ** 2, item['idx']),
            )
            first_scope = try_append_paired(nearby, 'scope', 'pair-rifle-ammo-scope')
        if first_scope is None and len(upgradable_items('strifle')) >= 3:
            first_scope = upgrade_in_place(upgradable_items('strifle')[-1], 'scope', 'upgrade-redundant-strifle')
        if target_scopes == 2 and first_scope is not None and len(role_items('scope')) < 2:
            by_far = sorted(
                strifles,
                key=lambda item: (
                    -((item['x'] - first_scope['x']) ** 2 + (item['y'] - first_scope['y']) ** 2),
                    -item['z'],
                    item['idx'],
                ),
            )
            try_append_paired(by_far, 'scope', 'pair-second-ctf-strifle')

    # Step 2: Carbonite Gun (carbgun) + Carbonite Pellets (fivepellets).
    if not role_items('carbgun'):
        placed_carb = None
        min_keep = {'repeatergun': 2, 'concrifle': 2, 'crossbow': 2, 'strifle': 3}
        for candidate_tpl in ('repeatergun', 'concrifle', 'crossbow', 'strifle'):
            if len(role_items(candidate_tpl)) >= min_keep[candidate_tpl]:
                pool = upgradable_items(candidate_tpl)
                if pool:
                    placed_carb = upgrade_in_place(pool[-1], 'carbgun', f'upgrade-redundant-{candidate_tpl}')
                    break
        if placed_carb is None:
            placed_carb = try_append_paired(
                anchors_for_roles(('repeatergun', 'concrifle', 'crossbow', 'strifle', 'blastechpistol')),
                'carbgun', 'pair-midrange-weapon-pad',
            )
    carbguns = role_items('carbgun')
    if carbguns:
        if not role_items('fivepellets'):
            try_append_paired(carbguns, 'fivepellets', 'pair-carbgun-ammo')
        while len(role_items('fivepellets')) < 2:
            if len(upgradable_items('powercell')) >= 4:
                upgrade_in_place(upgradable_items('powercell')[-1], 'fivepellets', 'upgrade-redundant-powercell')
                continue
            if len(upgradable_items('energycell')) >= 5:
                upgrade_in_place(upgradable_items('energycell')[-1], 'fivepellets', 'upgrade-redundant-energycell')
                continue
            origin = ((role_items('fivepellets')[0]['x'], role_items('fivepellets')[0]['y'])
                      if role_items('fivepellets') else None)
            added = try_append_paired(
                anchors_for_roles(('repeatergun', 'powercell', 'energycell', 'carbgun', 'strifle')),
                'fivepellets', 'pair-secondary-carbgun-ammo', min_xy_from=origin,
            )
            if added is None:
                break

    # Step 3: Seeker Rail (railseek) + Seeker Rail Charges (srailcharges).
    if not role_items('railseek'):
        placed_seek = None
        if len(role_items('railgun')) >= 2 and upgradable_items('railgun'):
            placed_seek = upgrade_in_place(upgradable_items('railgun')[-1], 'railseek', 'upgrade-redundant-railgun')
        if placed_seek is None:
            placed_seek = try_append_paired(
                anchors_for_roles(('railcharges', 'concrifle', 'railgun', 'repeatergun', 'strifle', 'blastechpistol')),
                'railseek', 'pair-heavy-weapon-pad',
            )
    railseeks = role_items('railseek')
    if railseeks:
        target_srail = 2 if (is_ctf or len(role_items('railcharges')) >= 4) else 1
        while len(role_items('srailcharges')) < target_srail:
            if len(role_items('railcharges')) >= 2 and upgradable_items('railcharges'):
                upgrade_in_place(upgradable_items('railcharges')[-1], 'srailcharges', 'upgrade-redundant-railcharges')
                continue
            origin = ((role_items('srailcharges')[0]['x'], role_items('srailcharges')[0]['y'])
                      if role_items('srailcharges') else None)
            added = try_append_paired(
                railseeks + anchors_for_roles(('railcharges', 'railgun', 'concrifle', 'strifle')),
                'srailcharges', 'pair-railseek-ammo', min_xy_from=origin,
            )
            if added is None:
                break

    # Step 4: Flash Bombs (flash_bombs / singleflashbomb).
    if not role_items('flash_bombs') and not role_items('singleflashbomb'):
        target_flash = 2 if (is_ctf or len(role_items('detonator')) >= 3) else 1
        while len(role_items('flash_bombs')) + len(role_items('singleflashbomb')) < target_flash:
            if len(role_items('detonator')) >= 2 and upgradable_items('detonator'):
                upgrade_in_place(upgradable_items('detonator')[-1], 'flash_bombs', 'upgrade-redundant-detonator')
                continue
            if len(role_items('seqcharge')) >= 3 and upgradable_items('seqcharge'):
                upgrade_in_place(upgradable_items('seqcharge')[-1], 'flash_bombs', 'upgrade-redundant-seqcharge')
                continue
            if target_flash == 1 and len(role_items('singledetonator')) >= 2 and upgradable_items('singledetonator'):
                upgrade_in_place(upgradable_items('singledetonator')[-1], 'singleflashbomb', 'upgrade-redundant-singledetonator')
                break
            origin = ((role_items('flash_bombs')[0]['x'], role_items('flash_bombs')[0]['y'])
                      if role_items('flash_bombs') else None)
            added = try_append_paired(
                anchors_for_roles(('detonator', 'seqcharge', 'singledetonator', 'singleseqcharge',
                                   'strifle', 'crossbow', 'blastechpistol')),
                'flash_bombs', 'pair-explosive-pad', min_xy_from=origin,
            )
            if added is None:
                break

    # Step 5: Ensure Tusken Crossbow (crossbow) and BlasTech DL-44 (blastechpistol).
    if not role_items('crossbow'):
        if len(role_items('strifle')) >= 3 and upgradable_items('strifle'):
            upgrade_in_place(upgradable_items('strifle')[-1], 'crossbow', 'upgrade-redundant-strifle-crossbow')
        else:
            try_append_paired(
                anchors_for_roles(('strifle', 'blastechpistol', 'repeatergun', 'energycell')),
                'crossbow', 'pair-crossbow',
            )
    if not role_items('blastechpistol'):
        try_append_paired(
            anchors_for_roles(('energycell', 'strifle', 'crossbow', 'repeatergun')),
            'blastechpistol', 'pair-blastechpistol',
        )

    source_match = _block(world_text, 'things')
    source_capacity = int(source_match.group(2))
    source_count = len(raw_thing_rows)
    spare = max(source_capacity - source_count, 0)
    if source_capacity <= MAX_PLACED_THINGS:
        output_capacity = min(MAX_PLACED_THINGS, max(len(things) + spare, source_capacity))
    else:
        output_capacity = max(source_capacity, len(things) + spare)

    formatted_rows = [_format_thing(item) for item in things]
    updated = (world_text[:source_match.start()]
               + f'World things {output_capacity}\n'
               + '\n'.join(formatted_rows) + '\n'
               + world_text[source_match.end():])

    role_counts = Counter(role_of(item) for item in things if role_of(item) is not None)
    return updated, dict(
        revision=ARSENAL_REVISION,
        status='enriched' if (upgraded_records or added_records) else 'already-complete',
        source_placed_things=source_count,
        output_placed_things=len(things),
        source_thing_capacity=source_capacity,
        output_thing_capacity=output_capacity,
        upgraded_in_place=upgraded_records,
        added_paired=added_records,
        arsenal_counts=dict(sorted(role_counts.items())),
    )
