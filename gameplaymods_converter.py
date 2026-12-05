"""Convert original JK gameplay mods to MotS and repair SavageX’s Guns for native JK."""
import copy
from collections import deque
import hashlib
import io
import json
from pathlib import Path
import re
import struct
import zipfile

import bridge
import gameplaymods_catalog as catalog
from gob import Gob, build_gob
import ninja_converter as tables
from ninja_catalog import WEAPON_BINS
from skinmods_converter import model_rows, models_table


def digest(data):
    return hashlib.sha256(data).hexdigest()


def require(condition, message):
    if not condition:
        raise ValueError(message)


def recipe_details(recipe_id):
    return {**copy.deepcopy(catalog.SPECS[recipe_id]),
            'source_limits': list(catalog.SOURCE_LIMITS[recipe_id])}


def original_hashes(recipe_id):
    return {catalog.SPECS[recipe_id]['zip_sha256']}


def catalog_entries():
    return [{**{k: copy.deepcopy(s[k]) for k in ('id', 'title', 'author', 'source_url', 'download_url',
             'archive_hint', 'status', 'startup_overlay', 'runtime_test')}, 'kind': 'mod', 'gameplay': ['mp'],
             'requires_archive': True, 'output_filename': s['filename'],
             'legacy_filenames': [s['filename'], *s.get('prior_filenames', [])],
             'summary': 'Locally built gameplay overlay for one MotS multiplayer level profile.'}
            for s in catalog.SPECS.values()]


def read_original(path, spec):
    path = Path(path)
    require(path.stat().st_size == spec['zip_bytes'], 'Select the exact original Massassi ZIP')
    raw = path.read_bytes()
    require(digest(raw) == spec['zip_sha256'], 'Original ZIP SHA256 mismatch')
    with zipfile.ZipFile(io.BytesIO(raw)) as archive:
        data = archive.read(spec['gob_member'])
        notices = {name: archive.read(name) for name in spec['notices']}
    require(len(data) == spec['gob_bytes'] and digest(data) == spec['gob_sha256'], 'Original GOB differs')
    require(all(digest(payload) == spec['notices'][name] for name, payload in notices.items()),
            'Original notice mismatch')
    if spec['id'] == 'mod-goldeneye':
        # The exact reviewed archive puts a leading separator on patchinfo.txt.
        position = 16 + 136 * 296 + 8
        field = struct.Struct('128s')
        name = field.unpack_from(data, position)[0].split(b'\0')[0]
        require(name in (b'/patchinfo.txt', b'\\patchinfo.txt'), 'GoldenEye directory repair mismatch')
        data = data[:position] + field.pack(b'patchinfo.txt') + data[position + field.size:]
    return Gob(data, spec['gob_member']), notices


def inventory_plan(native, jk, source, original, spec):
    """Apply authored deltas to the native inventory, reserving native weapon ordinals."""
    native_rows, jk_rows, source_rows = map(tables.items, (native, jk, source))
    remap = {**WEAPON_BINS, **{i: i + 50 for i in source_rows if 120 <= i <= 140}}
    selected, controls = {}, {}
    for number, row in source_rows.items():
        target = remap.get(number, number)
        old = jk_rows.get(number, {})
        cog = row['extra'].lower().removeprefix('cog=')
        owns_controller = 'cog/' + cog in original.entries
        differs = any(row[k] != old.get(k) for k in ('name', 'min', 'max', 'flags', 'extra'))
        if not owns_controller and not differs:
            continue
        # Preserve the MotS controller for simple ammunition/limit differences.
        if not owns_controller and old and target in native_rows and row['extra'] == old.get('extra'):
            cog_binding = native_rows[target]['extra']
        else:
            cog_binding = row['extra']
        flags = row['flags']
        if number in WEAPON_BINS:
            # Keep native weapon/selection flags, especially the special secondary slot.
            flags = native_rows[target]['flags']
        selected[target] = f"{row['name']} {target} {row['min']:g} {row['max']:g} 0x{flags:x} {cog_binding}".rstrip()
        if flags & 0x100:
            controls[target] = number
    lines = []
    for line in native.splitlines():
        match = tables.ITEM_ROW.fullmatch(line.split('#', 1)[0].rstrip())
        if match and int(match[3]) in selected:
            line = selected.pop(int(match[3]))
        elif line.strip().lower() == 'end':
            lines.extend(selected[k] for k in sorted(selected))
        lines.append(line)
    result = '\n'.join(lines) + '\n'
    require(len(tables.action_bins(result)) <= 32, 'More hotkeys than the MotS engine can expose')
    return result, remap, controls


# These arguments refer to inventory descriptors. Do not translate damage, timers,
# weapon modes, message IDs or arbitrary integer literals with the same values.
BIN_CALL = re.compile(r'(\b(?:GetInv(?:Cog|Min|Max)?|SetInv(?:Available|Activated)?|ChangeInv|IsInv(?:Available|Activated)|'
                      r'SelectWeapon|SetCurWeapon|GetWeaponPriority)\s*\(\s*(?:\w+|\w+\([^()]*\))\s*,\s*)(\d+)(?=\s*[,\)])', re.I)
BIN_SYMBOL = re.compile(r'(?im)^(\s*int\s+\w*bin\d*\s*=\s*)(\d+)\b')
CURRENT_WEAPON = re.compile(r'(\bGetCurWeapon\s*\([^()]*\)\s*(?:==|!=)\s*)(5|10)\b', re.I)
AUTOSELECT = re.compile(r'(\bSelectWeapon\s*\(\s*\w+\s*,\s*)(AutoSelectWeapon\s*\([^()]*\))', re.I)
ORDINAL_ARGUMENT = re.compile(r'(\b(?:SelectWeapon|GetInv(?:Cog)?|ChangeInv|GetWeaponPriority)\s*\(\s*\w+\s*,\s*)'
                              r'(GetCurWeapon\s*\(\s*\w+\s*\)|autoselect_weapon\b)', re.I)
CACHED_WEAPON = re.compile(r'(\b(?:GetInv(?:Cog)?|ChangeInv|SelectWeapon)\s*\(\s*\w+\s*,\s*)(lastweapon|weapon)\b', re.I)


# The source GOB is pinned before this conversion. These indices identify the
# individual reviewed fire events in sorted weapon-script and source order.
SS3_FIRST_EVENT = {
    'cog/weap_bazooka.cog': 17800, 'cog/weap_laser.cog': 17801,
    'cog/weap_m16.cog': 17804, 'cog/weap_pistol.cog': 17806,
    'cog/weap_plasma.cog': 17807, 'cog/weap_shotgun.cog': 17808,
    'cog/weap_uzi.cog': 17816,
}
SS3_EVENT_SIGNATURES = (
    ('+missle', 'rocket.wav', '18', True),
    ('+laser3', 'sprobegun01.wav', '8', True),
    ('+laser1', 'trprsht1.wav', '8', True),
    ('+laser2', 'repeat-1.wav', '8', True),
    ('+m16shot', 'machgun.wav', '8', True),
    ('+bulletshell', '-1', '-1', False),
    ('+pistolshot', 'pistol.wav', '8', True),
    ('+plasma', 'plasma.wav', '8', True),
    ('+shotgunblast1', 'shotgunfire.wav', '18', True),
    ('+shotgunblast2', '-1', '18', True),
    ('+shotgunblast2', '-1', '18', True),
    ('+shotgunblast2', '-1', '18', True),
    ('+shotgunblast2', '-1', '18', True),
    ('+shotgunblast2', '-1', '18', True),
    ('+shotgunblast2', '-1', '18', True),
    ('+shotgunshell', '-1', '-1', False),
    ('+uzishot', 'uzifire.wav', '8', True),
    ('+bulletshell', '-1', '-1', False),
)
SS3_FIRE_LINE = re.compile(r'(?im)^([ \t]*)dummy\s*=\s*FireProjectile\(([^;\n]+)\);')
SS3_HELPER = """# WBW compatibility for SS3 Guns: one shooter event, one native local shot at each receiver.
flags=0x240
symbols
message trigger
thing shooter local
thing shot local
vector spread local
int eventId local
template tbulletshell=+bulletshell local
template tlaser1=+laser1 local
template tlaser2=+laser2 local
template tlaser3=+laser3 local
template tm16shot=+m16shot local
template tmissle=+missle local
template tpistolshot=+pistolshot local
template tplasma=+plasma local
template tshotgunblast1=+shotgunblast1 local
template tshotgunblast2=+shotgunblast2 local
template tshotgunshell=+shotgunshell local
template tuzishot=+uzishot local
sound smachgunwav=machgun.wav local
sound spistolwav=pistol.wav local
sound splasmawav=plasma.wav local
sound srepeat1wav=repeat-1.wav local
sound srocketwav=rocket.wav local
sound sshotgunfirewav=shotgunfire.wav local
sound ssprobegun01wav=sprobegun01.wav local
sound strprsht1wav=trprsht1.wav local
sound suzifirewav=uzifire.wav local
end
code
trigger:
    eventId = GetSourceRef();
    if ((eventId < 17800) || (eventId >= 17818)) return;
    shooter = GetSenderRef();
    if (GetThingType(shooter) != 10) return;
    spread = VectorSet(GetParam(0), GetParam(1), 0);
    if (eventId == 17800)
        shot = FireProjectileLocal(shooter, tmissle, srocketwav, 18, '0.0168 0.1896 0.00', spread, 1.0, 0x30, GetParam(2), GetParam(2)*2);
    else if (eventId == 17801)
        shot = FireProjectileLocal(shooter, tlaser3, ssprobegun01wav, 8, '0.0168 0.1896 0.00', spread, 1.0, 0x30, GetParam(2), GetParam(2)*2);
    else if (eventId == 17802)
        shot = FireProjectileLocal(shooter, tlaser1, strprsht1wav, 8, '0.0168 0.1896 0.00', spread, 1.0, 0x30, GetParam(2), GetParam(2)*2);
    else if (eventId == 17803)
        shot = FireProjectileLocal(shooter, tlaser2, srepeat1wav, 8, '0.0168 0.1896 0.00', spread, 1.0, 0x30, GetParam(2), GetParam(2)*2);
    else if (eventId == 17804)
        shot = FireProjectileLocal(shooter, tm16shot, smachgunwav, 8, '0.0168 0.1896 0.00', spread, 1.0, 0x30, GetParam(2), GetParam(2)*2);
    else if (eventId == 17805)
        shot = FireProjectileLocal(shooter, tbulletshell, -1, -1, '0.0168 0.1896 0.00', spread, 1.0, 0x30, -1, -1);
    else if (eventId == 17806)
        shot = FireProjectileLocal(shooter, tpistolshot, spistolwav, 8, '0.0168 0.1896 0.00', spread, 1.0, 0x30, GetParam(2), GetParam(2)*2);
    else if (eventId == 17807)
        shot = FireProjectileLocal(shooter, tplasma, splasmawav, 8, '0.0168 0.1896 0.00', spread, 1.0, 0x30, GetParam(2), GetParam(2)*2);
    else if (eventId == 17808)
        shot = FireProjectileLocal(shooter, tshotgunblast1, sshotgunfirewav, 18, '0.0168 0.1896 0.00', spread, 1.0, 0x30, GetParam(2), GetParam(2)*2);
    else if (eventId == 17809)
        shot = FireProjectileLocal(shooter, tshotgunblast2, -1, 18, '0.0168 0.1896 0.00', spread, 1.0, 0x30, GetParam(2), GetParam(2)*2);
    else if (eventId == 17810)
        shot = FireProjectileLocal(shooter, tshotgunblast2, -1, 18, '0.0168 0.1896 0.00', spread, 1.0, 0x30, GetParam(2), GetParam(2)*2);
    else if (eventId == 17811)
        shot = FireProjectileLocal(shooter, tshotgunblast2, -1, 18, '0.0168 0.1896 0.00', spread, 1.0, 0x30, GetParam(2), GetParam(2)*2);
    else if (eventId == 17812)
        shot = FireProjectileLocal(shooter, tshotgunblast2, -1, 18, '0.0168 0.1896 0.00', spread, 1.0, 0x30, GetParam(2), GetParam(2)*2);
    else if (eventId == 17813)
        shot = FireProjectileLocal(shooter, tshotgunblast2, -1, 18, '0.0168 0.1896 0.00', spread, 1.0, 0x30, GetParam(2), GetParam(2)*2);
    else if (eventId == 17814)
        shot = FireProjectileLocal(shooter, tshotgunblast2, -1, 18, '0.0168 0.1896 0.00', spread, 1.0, 0x30, GetParam(2), GetParam(2)*2);
    else if (eventId == 17815)
        shot = FireProjectileLocal(shooter, tshotgunshell, -1, -1, '0.0168 0.1896 0.00', spread, 1.0, 0x30, -1, -1);
    else if (eventId == 17816)
        shot = FireProjectileLocal(shooter, tuzishot, suzifirewav, 8, '0.0168 0.1896 0.00', spread, 1.0, 0x30, GetParam(2), GetParam(2)*2);
    else if (eventId == 17817)
        shot = FireProjectileLocal(shooter, tbulletshell, -1, -1, '0.0168 0.1896 0.00', spread, 1.0, 0x30, -1, -1);
    if ((shot != -1) && (shooter != GetLocalPlayerThing()))
        SetThingFlags(shot, 0x100);
    return;
end
"""


def ss3_replicate_calls(value, path):
    """Relay authored spread only for startup templates; native level shots stay unchanged."""
    wanted = catalog.SS3_STATIC_FIRE[path]
    symbols = {m[1].lower(): m[2].lower() for m in
               re.finditer(r'(?im)^\s*(?:sound|template)\s+(\w+)=(\S+)', value)}
    event = SS3_FIRST_EVENT[path]
    seen = {}
    def replace(match):
        nonlocal event
        args = [a.strip() for a in match[2].split(',')]
        require(len(args) == 10 and args[0] == 'player', 'Changed SS3 fire arguments')
        symbol = args[1].lower()
        if symbol not in wanted:
            return match[0]
        require(args[6:8] == ['1.0', '0x30'], 'Changed SS3 projectile scale flags')
        require(args[4] == "'0.0168 0.1896 0.00'", 'Changed SS3 muzzle offset')
        require(args[8:] in (['autoAimFOV', 'autoAimFOV*2'], ['-1','-1']), 'Changed SS3 autoaim')
        signature = (symbols[symbol], symbols[args[2].lower()] if args[2] != '-1' else '-1',
                     args[3], args[8] != '-1')
        require(0 <= event - 17800 < len(SS3_EVENT_SIGNATURES)
                and signature == SS3_EVENT_SIGNATURES[event - 17800], 'Changed SS3 projectile identity')
        aim = args[5]
        if aim in ("'0 0 0'", "'0 90 0'"):
            x, y, _ = aim.strip("'").split()
        else:
            require(re.fullmatch(r'randVec[1-7]', aim), 'Changed SS3 spread argument')
            x, y = f'VectorX({aim})', f'VectorY({aim})'
        result = f'{match[1]}SendTrigger(-1, {event}, {x}, {y}, {args[8]}, 0);'
        event += 1
        seen[symbol] = seen.get(symbol, 0) + 1
        return result
    result = SS3_FIRE_LINE.sub(replace, value)
    require(seen == wanted, 'Changed SS3 static projectile calls')
    return result


def ss3_register_receiver(files):
    """Reserve one empty local inventory row and preload its single event handler."""
    helper_path = 'cog/wbwss3fire.cog'
    require(helper_path not in files, 'SS3 helper COG name is occupied')
    inventory = files['misc/items.dat'].decode('cp1252')
    require(170 not in tables.items(inventory), 'SS3 event helper inventory bin is occupied')
    inventory, count = re.subn(r'(?im)^end\s*\Z', 'wbwss3fire 170 0 0 0x0 cog=wbwss3fire.cog\nend\n', inventory)
    require(count == 1, 'Changed SS3 inventory ending')
    static = files['jkl/static.jkl'].decode('cp1252')
    section = re.search(r'(?ims)^(World scripts\s+(\d+)\s*\r?\n)(.*?)(^end\b)', static)
    require(section is not None, 'Missing SS3 script preload')
    rows = [line for line in section[3].splitlines() if re.match(r'^\d+:', line)]
    require(len(rows) == 9 and int(section[2]) > len(rows), 'Changed SS3 script preload slots')
    static = static[:section.start(4)] + '9: wbwss3fire.cog\n' + static[section.start(4):]
    files['jkl/static.jkl'] = static.encode('cp1252')
    files['misc/items.dat'] = inventory.encode('cp1252')
    files[helper_path] = SS3_HELPER.encode('ascii')


JK_GUNS_SOURCE = catalog.SPECS['mod-ss3-guns-v3']['gob_sha256']
JK_RECEIVER = 'cog/wbwss3jk.cog'
JK_INVENTORY = b'wbwss3jk 170 0 0 0x0 cog=wbwss3jk.cog\r\n'


def jk_remote_shots(value, path):
    """Leave native firing and effects on the shooter and relay successful static shots."""
    wanted = catalog.SS3_STATIC_FIRE[path]
    seen = {}
    event = SS3_FIRST_EVENT[path]

    def append_event(match):
        nonlocal event
        args = [arg.strip() for arg in match[2].split(',')]
        symbol = args[1].lower()
        if symbol not in wanted:
            return match[0]
        require(args[0] == 'player' and args[6:8] == ['1.0', '0x30'], 'Unexpected JK fire arguments')
        aim = args[5]
        if aim in ("'0 0 0'", "'0 90 0'"):
            x, y, _ = aim.strip("'").split()
        else:
            require(re.fullmatch(r'randVec[1-7]', aim), 'Unexpected JK spread')
            x, y = f'VectorX({aim})', f'VectorY({aim})'
        trigger = (f'if (IsMulti() && (dummy != -1) && ({args[1]} >= 32768)) '
                   f'SendTrigger(-1, {event}, {x}, {y}, 0, 0);')
        seen[symbol] = seen.get(symbol, 0) + 1
        event += 1
        return match[0] + '\r\n' + match[1] + trigger

    result = SS3_FIRE_LINE.sub(append_event, value)
    require(seen == wanted, 'Unexpected JK static projectile calls')
    return result


def jk_receiver():
    # The normal shot already plays the original sound and animation on every player.
    # Receivers use silent, single-shot native JK firing only for a missing static entity.
    templates = [row[0] for row in SS3_EVENT_SIGNATURES]
    lines = ['# World Between Worlds: missing JK static projectile replicas.',
             'flags=0x240', 'symbols', 'message trigger', 'thing shooter local',
             'thing shot local', 'int eventId local', 'vector spread local']
    for name in sorted(set(templates)):
        lines.append(f'template t{name[1:]}={name} local')
    lines.extend(['end', 'code', 'trigger:', '    eventId = GetSourceRef();',
                  '    if ((eventId < 17800) || (eventId >= 17818)) return;',
                  '    shooter = GetSenderRef();',
                  '    if ((shooter == GetLocalPlayerThing()) || (GetThingType(shooter) != 10)) return;',
                  '    spread = VectorSet(GetParam(0), GetParam(1), 0);'])
    for index, name in enumerate(templates):
        branch = 'if' if index == 0 else 'else if'
        lines.extend([f'    {branch} (eventId == {17800 + index})',
                      f"        shot = FireProjectile(shooter, t{name[1:]}, -1, -1, '0.0168 0.1896 0.00', spread, 1.0, 0, -1, -1);"])
    lines.extend(['    if (shot != -1) SetThingFlags(shot, 0x100);', '    return;', 'end', ''])
    return '\r\n'.join(lines).encode('ascii')


def repair_jk_guns(original: Gob) -> dict[str, bytes]:
    require(original.sha256 == JK_GUNS_SOURCE, 'Expected the original Space Soldiers 3 Guns v3 JK archive')
    files = {name: original.read(name) for name in original.entries}
    for path in catalog.SS3_STATIC_FIRE:
        files[path] = jk_remote_shots(files[path].decode('cp1252'), path).encode('cp1252')
    inventory = files['misc/items.dat']
    marker = b'\r\nend\r\n\r\n'
    require(inventory.endswith(marker) and not re.search(rb'(?im)^\w+\s+170\s', inventory), 'JK receiver inventory conflict')
    files['misc/items.dat'] = inventory[:-len(marker)] + b'\r\n' + JK_INVENTORY + marker[2:]
    before = b'World scripts 50\r\nend\r\n'
    require(files['jkl/static.jkl'].count(before) == 1, 'JK static script slot changed')
    files['jkl/static.jkl'] = files['jkl/static.jkl'].replace(before, b'World scripts 50\r\n0: wbwss3jk.cog\r\nend\r\n')
    require(JK_RECEIVER not in files, 'JK receiver COG name conflict')
    files[JK_RECEIVER] = jk_receiver()
    return files

def verify_jk_guns(original: Gob, files: dict[str, bytes]) -> dict:
    """Check unchanged input members, exact source lines, and the receiver's event table."""
    require(original.sha256 == JK_GUNS_SOURCE, 'Unexpected JK Guns verification source')
    require(set(files) == set(original.entries) | {JK_RECEIVER}, 'Unexpected JK resource list')
    exceptions = set(catalog.SS3_STATIC_FIRE) | {'misc/items.dat', 'jkl/static.jkl'}
    for name in set(original.entries) - exceptions:
        require(files[name] == original.read(name), 'Unrelated JK resource changed: ' + name)

    inventory = files['misc/items.dat']
    require(inventory.count(JK_INVENTORY) == 1 and
            inventory.replace(JK_INVENTORY, b'') == original.read('misc/items.dat'),
            'Original JK inventory was changed')
    preload = b'0: wbwss3jk.cog\r\n'
    static = files['jkl/static.jkl']
    require(static.count(preload) == 1 and static.replace(preload, b'') == original.read('jkl/static.jkl'),
            'Original JK static world was changed')
    receiver = files[JK_RECEIVER].decode('ascii')
    references = re.findall(r'\(eventId == (\d+)\)\s+shot = FireProjectile\(shooter, t(\w+), -1, -1,', receiver)
    expected = [(str(17800 + i), row[0][1:]) for i, row in enumerate(SS3_EVENT_SIGNATURES)]
    require(references == expected and 'FireProjectileLocal(' not in receiver, 'Unexpected JK receiver events')
    emitted = []
    unchanged_native_sites = 0
    call_count = 0
    for name in sorted(catalog.SS3_STATIC_FIRE):
        text = files[name].decode('cp1252')
        original_text = original.read(name).decode('cp1252')
        # All original text, including inventory changes and source call order, must survive byte for byte.
        cleaned, count = re.subn(r'(?m)^[ \t]*if \(IsMulti\(\) && \(dummy != -1\) && \(\w+ >= 32768\)\) SendTrigger\(-1, (\d+), [^;\r\n]+\);\r\n', '', text)
        require(cleaned == original_text and count == sum(catalog.SS3_STATIC_FIRE[name].values()), 'Changed authored JK code: ' + name)
        shots = list(SS3_FIRE_LINE.finditer(text))
        for match in shots:
            next_line = text[match.end():].partition('\r\n')[2].partition('\r\n')[0]
            event = re.search(r'SendTrigger\(-1, (\d+),', next_line)
            if event:
                emitted.append(event[1])
            else:
                unchanged_native_sites += 1
        call_count += len(shots)
    require(emitted == [v[0] for v in expected], 'Changed JK projectile event sequence')
    # Count native calls in source scripts outside the static event set as well.
    for name in original.entries:
        if name.startswith('cog/') and name not in catalog.SS3_STATIC_FIRE:
            count = len(re.findall(rb'(?im)^[ \t]*(?:\w+\s*=\s*)?FireProjectile\(', original.read(name)))
            unchanged_native_sites += count
            call_count += count
    require((unchanged_native_sites, call_count) == (3, 21), 'Unexpected number of original JK fire calls')
    return {'source_sha256': original.sha256, 'source_members': len(original.entries),
            'untouched_members': len(set(original.entries) - exceptions),
            'weapon_scripts': len(catalog.SS3_STATIC_FIRE), 'static_relay_sites': len(emitted),
            'preserved_native_calls': unchanged_native_sites, 'original_fire_calls': call_count,
            'preserved_original_inventory': True, 'receiver_inventory_bin': 170}


# Beta 8.5b binds the Pyro Blaster to JK slot 10 (Beta 9 used slot 9 and moved the
# taser to 10). Its receiver in item_mpguns.cog decodes triggers 1010/1015/1020.
RECIPE_TRIGGER_SLOTS = {'mod-ss3-beta85b': {'weap_pyro': 10}}
# Scripts that store GetCurWeapon's MotS ordinal and later pass it back as an
# inventory bin. Counts are the reviewed GetInvCog/SelectWeapon(player, lastweapon) sites.
SS3_BETA85B_CACHED_WEAPON = {
    'cog/item_grenade.cog': 2, 'cog/item_pipebombs.cog': 2,
    'cog/kyle.cog': 2, 'cog/skill_fakedeath.cog': 2,
}


# Original meshes that nothing in the mod loads and that the engine would reject
# (more than 768 UV rows). Copying them makes the static preload try, fail and
# substitute dflt.3do, which the original game never did.
UNUSED_OVERSIZED_MESHES = {'mod-ss3-beta85b': ('3do/pyroblast.3do',)}


def translate_cog(value, remap, path, recipe_id):
    def descriptor(m):
        return m[1] + str(remap.get(int(m[2]), int(m[2])))
    if recipe_id == 'mod-ss3-guns-v3' and path in catalog.SS3_STATIC_FIRE:
        value = ss3_replicate_calls(value, path)
    value = BIN_CALL.sub(descriptor, value)
    value = BIN_SYMBOL.sub(descriptor, value)
    value = CURRENT_WEAPON.sub(lambda m: m[1] + str(WEAPON_BINS[int(m[2])] - 120), value)
    value = AUTOSELECT.sub(r'\1GetWeaponBin(\2)', value)
    value = ORDINAL_ARGUMENT.sub(r'\1GetWeaponBin(\2)', value)
    value = re.sub(r'(GetCurWeapon\s*\([^()]*\))(\s*==\s*bin\b)', r'GetWeaponBin(\1)\2', value, flags=re.I)
    # The trigger protocol encodes *JK slot*, not the expanded MotS selection ordinal.
    # The reviewed firing scripts compute it only for their own registered weapon.
    source_weapon = re.search(r'\bcog/(weap_\w+)\.cog$', path)
    if source_weapon:
        slots = {'weap_crossbow': 5, 'weap_saber': 10, 'weap_uzi': 5, 'weap_taser': 10,
                 **RECIPE_TRIGGER_SLOTS.get(recipe_id, {})}
        jk_trigger_slot = slots.get(source_weapon[1])
        if jk_trigger_slot is not None:
            value = re.sub(r'\bGetCurWeapon\s*\(\s*player\s*\)(?=\s*\*)', str(jk_trigger_slot), value, flags=re.I)
    if recipe_id == 'mod-ss3-beta9':
        if path in ('cog/item_dropweapon.cog', 'cog/skill_fakedeath.cog'):
            value = CACHED_WEAPON.sub(r'\1GetWeaponBin(\2)', value)
        if path in ('cog/item_dropweapon.cog', 'cog/kyle.cog'):
            value = re.sub(r'(\bweapon\s*==\s*)(5|10)\b',
                           lambda m: m[1] + str(WEAPON_BINS[int(m[2])] - 120), value, flags=re.I)
    if recipe_id == 'mod-ss3-beta85b' and path in SS3_BETA85B_CACHED_WEAPON:
        value, count = CACHED_WEAPON.subn(r'\1GetWeaponBin(\2)', value)
        require(count == SS3_BETA85B_CACHED_WEAPON[path], 'Changed SS3 8.5b cached weapon calls: ' + path)
    return value


def compact_double_shotgun_uvs(text):
    """Merge identical coordinate pairs, preserving every face corner on this pinned mesh."""
    start = text.index('TEXTURE VERTICES 777\n')
    end = text.index('VERTEX NORMALS', start)
    coordinates, unique, remap = [], {}, []
    for row in text[start:end].splitlines()[1:]:
        if not row.strip():
            continue
        ordinal, values = row.split(':', 1)
        require(int(ordinal) == len(coordinates) and len(values.split()) == 2, 'Unexpected source UV row')
        pair = tuple(values.split())
        coordinates.append(pair)
        remap.append(unique.setdefault(pair, len(unique)))
    require(len(coordinates) == 777 and len(unique) == 475, 'Unexpected double-shotgun UV table')
    reduced = list(unique)
    rows = [f'{i}: {u} {v}' for i, (u, v) in enumerate(reduced)]
    text = text[:start] + f'TEXTURE VERTICES {len(rows)}\n' + '\n'.join(rows) + '\n\n' + text[end:]
    start, end = text.index('FACES 171\n'), text.index('FACE NORMALS')
    def corner(match):
        before = int(match[2])
        require(0 <= before < len(remap), 'Face UV exceeds source mesh')
        after = remap[before]
        require(reduced[after] == coordinates[before], 'Face corner coordinate changed')
        return match[1] + str(after)
    faces = re.sub(r'(\b\d+\s*,\s*)(\d+)', corner, text[start:end])
    return text[:start] + faces + text[end:]


def native_skin_resources(archives):
    native = bridge.Catalog([(k, archives[k]) for k in ('motsres', 'motssnd')])
    native_models = model_rows(archives['motsres'].read('misc/models.dat'))
    protected = set()
    queue = deque([name for _, model, sound in native_models for name in (model, sound)])
    while queue:
        name = queue.popleft()
        if name in protected:
            continue
        protected.add(name)
        _, path, archive = native.get(name)
        if Path(path).suffix in ('.3do', '.snd'):
            queue.extend(bridge.references(bridge.text(archive.read(path))))
    return protected


def resource_names(archives, original, spec, protected):
    native = bridge.Catalog([(k, archives[k]) for k in ('motsres', 'motssnd')])
    owned = bridge.Catalog([('original', original)] + [(k, archives[k]) for k in ('jkres', 'jksnd')])
    names, private = {}, {}
    for path in sorted(original.entries):
        basename = Path(path).name
        if basename in protected:
            _, native_path, native_archive = native.get(basename)
            if original.read(path) != native_archive.read(native_path):
                private[basename] = path
    models = []
    if 'misc/models.dat' in original.entries:
        source_models = original.read('misc/models.dat')
        source_labels = tables.uni_rows(bridge.text(original.read('ui/jkstrings.uni')))
        native_labels = tables.uni_rows(bridge.text(archives['motssnd'].read('ui/jkstrings.uni')))
        used_labels = {native_labels[key][1].casefold() for _, model, _ in model_rows(
                       archives['motsres'].read('misc/models.dat')) if (key := Path(model).stem.upper()) in native_labels}
        edition = {'mod-iwp3': 'IWP3', 'mod-ss3-beta9': 'SS3', 'mod-ss3-beta85b': 'SS3 8.5b',
                   'mod-goldeneye': 'GoldenEye'}[spec['id']]
        for idx, model, sound in model_rows(source_models):
            # Copy the exact source selection to a distinct new name, including
            # JK baseline models inherited by a mod. Source rosters have no class.
            _, path, arc = owned.get(model)
            private[model] = path
            source_label = source_labels.get(Path(model).stem.upper())
            require(source_label is not None, 'Authored selector label missing: ' + model)
            label = source_label[1]
            if label.casefold() in used_labels:
                label += ' (' + edition + ')'
            require(label.casefold() not in used_labels, 'Ambiguous selector label: ' + label)
            used_labels.add(label.casefold())
            # Two IWP3 model rows name voice sets absent from the original, JK
            # and MotS. Use explicit native MP voice classes for selectable rows.
            fallbacks = {'cbaoth.3do': ('male4.snd', 'ky.snd'),
                         'exar.3do': ('mp2officer.snd', 'kyipcom.snd')} if spec['id'] == 'mod-iwp3' else {}
            fallback = fallbacks.get(model)
            if fallback:
                require(sound == fallback[0], 'IWP3 missing voice registration changed')
            models.append(dict(source_model=model, source_sound=sound, source_label=source_label[1], display_name=label,
                               sound_fallback=fallback[1] if fallback else None, personality=1))
    for i, (name, path) in enumerate(sorted(private.items())):
        names[name] = 'w' + spec['prefix'] + str(i) + Path(name).suffix
    for row in models:
        row['output_model'] = names[row['source_model']]
        row['output_soundclass'] = row['sound_fallback'] or names.get(row['source_sound'], row['source_sound'])
    return names, models, owned


def ui_strings(native, jk, source, native_items, authored_items, output_items, controls, remap, models, stock_keys):
    nrows, jrows, srows = map(tables.uni_rows, (native, jk, source))
    protected = stock_keys | {m['source_model'].split('.')[0].upper() for m in models}
    changes = {k: row for k, row in srows.items() if jrows.get(k) != row
               and not k.startswith(('ACTIVATE', 'GUI_')) and k.upper() not in protected}
    for row in models:
        changes[Path(row['output_model']).stem.upper()] = (0, row['display_name'])
    sactions = {num: srows.get(f'ACTIVATE{i}') for i, num in enumerate(tables.action_bins(authored_items))}
    nactions = {num: nrows.get(f'ACTIVATE{i}') for i, num in enumerate(tables.action_bins(native_items))}
    for i, num in enumerate(tables.action_bins(output_items)):
        label = sactions.get(controls.get(num)) or nactions.get(num)
        if not label:
            label = (0, tables.items(output_items)[num]['name'].replace('_', ' '))
        changes['ACTIVATE' + str(i)] = label
    for old, new in remap.items():
        key = f'COG_{old:05d}'
        if key in srows and (old in WEAPON_BINS or jrows.get(key) != srows[key]):
            changes[f'COG_{new:05d}'] = srows[key]
    return tables._write_uni(native, changes)


def build(archives, original, spec):
    require(original.sha256 == spec.get('normalized_sha256', spec['gob_sha256']), 'Unreviewed original GOB')
    for key in ('motsres', 'motssnd', 'jkres', 'jksnd'):
        require(archives[key].sha256 == bridge.HASHES[key], 'Owned archive SHA256 differs: ' + key)
    native, jk = archives['motsres'], archives['jkres']
    protected = native_skin_resources(archives)
    names, models, owned = resource_names(archives, original, spec, protected)
    native_items, authored_items = [bridge.text(g.read('misc/items.dat')) for g in (native, original)]
    inventory, remap, controls = inventory_plan(native_items, bridge.text(jk.read('misc/items.dat')),
                                                authored_items, original, spec)
    files, origins = {}, {}
    special = {'jkl/static.jkl', 'misc/items.dat', 'misc/models.dat', 'ui/jkstrings.uni', 'misc/sithstrings.uni'}
    # Explicitly select the authored player and pickups on native MotS levels.
    for path in original.entries:
        stem = Path(path).stem
        if path.startswith('cog/') and (stem == 'kyle' or stem.startswith('pow_')):
            target = 'cog/' + stem + '_m.cog'
            if target in native.entries:
                names[Path(path).name] = Path(target).name
    def materialize(path, arc, provider):
        basename = Path(path).name
        target = str(Path(path).with_name(names.get(basename, basename))).replace('\\', '/')
        if basename in protected and basename not in names:
            return target
        data = arc.read(path)
        if Path(path).suffix in bridge.TEXT_EXTENSIONS:
            text = bridge.rename_resource_text(bridge.text(data), names, suffix=Path(path).suffix,
                                               profile='pup-snd-comments-v1')
            if path.endswith('.cog'):
                text = translate_cog(text, remap, path, spec['id'])
            # Both betas ship the same 777-row first-person mesh; the engine rejects > 768 UVs.
            if spec['id'] in ('mod-ss3-beta9', 'mod-ss3-beta85b') and path == '3do/dblshotgungf.3do':
                text = compact_double_shotgun_uvs(text)
            data = tables.encoded(text)
        files[target] = data
        origins[target] = dict(provider=provider, source_path=path, source_sha256=digest(arc.read(path)))
        return target
    unused = UNUSED_OVERSIZED_MESHES.get(spec['id'], ())
    for path in unused:
        rows = [int(n) for n in re.findall(r'TEXTURE VERTICES (\d+)', bridge.text(original.read(path)))]
        require(rows and max(rows) > 0x300, 'Unused mesh now fits the UV limit: ' + path)
        require(not any(Path(path).name.lower() in bridge.text(original.read(other)).lower()
                        for other in original.entries
                        if other != path and Path(other).suffix in bridge.TEXT_EXTENSIONS | {'.dat'}),
                'Unused oversized mesh is now referenced: ' + path)
    for path in sorted(original.entries):
        if path not in special and path not in unused:
            materialize(path, original, 'original')
    native_basenames = {Path(path).name for path in native.entries}
    for row in models:
        for name in ([row['source_model']] if row['sound_fallback'] else [row['source_model'], row['source_sound']]):
            label, path, arc = owned.get(name)
            if name in names or name not in native_basenames:
                materialize(path, arc, label)
    nstatic = bridge.text(native.read('jkl/static.jkl'))
    ostatic = bridge.text(original.read('jkl/static.jkl'))
    templates = [row for row in bridge.records(ostatic, 'templates') if row.strip().lower() != 'end']
    templates_text = bridge.rename_resource_text('\n'.join(templates), names, suffix='.jkl')
    static = nstatic.rstrip() + f'\n\nSection: templates\nWorld templates {len(templates)}\n' + templates_text + '\nend\n'
    native_ui = bridge.text(archives['motssnd'].read('ui/jkstrings.uni'))
    jk_ui = bridge.text(archives['jksnd'].read('ui/jkstrings.uni'))
    source_ui = bridge.text(original.read('ui/jkstrings.uni')) if 'ui/jkstrings.uni' in original.entries else jk_ui
    stock_keys = {Path(row[1]).stem.upper() for row in model_rows(native.read('misc/models.dat'))}
    files['misc/items.dat'] = tables.encoded(bridge.rename_resource_text(inventory, names, suffix='.dat'))
    if spec['id'] == 'mod-iwp3':
        for name in ('icf_thr8.bm', 'icf_thr16.bm', 'icf_lig8.bm', 'icf_lig16.bm'):
            path = 'ui/bm/' + name
            materialize(path, archives['jksnd'], 'jksnd')
    files['jkl/static.jkl'] = tables.encoded(static)
    if models:
        files['misc/models.dat'] = models_table(native.read('misc/models.dat'), {'native_model_count': 55, 'models_added': models})
    files['ui/jkstrings.uni'] = tables.encoded(ui_strings(native_ui, jk_ui, source_ui, native_items,
                                         authored_items, inventory, controls, remap, models, stock_keys))
    if 'misc/sithstrings.uni' in original.entries:
        files['misc/sithstrings.uni'] = tables.encoded(tables.merge_uni(*[bridge.text(g.read('misc/sithstrings.uni'))
                                                               for g in (native, jk, original)]))
    native_names = bridge.Catalog([(k, archives[k]) for k in ('motsres', 'motssnd', 'motsmp')])
    known = {Path(k).name for k in files}
    unresolved = set()
    queue = deque(files)
    while queue:
        path = queue.popleft()
        if Path(path).suffix not in bridge.TEXT_EXTENSIONS | {'.dat'}:
            continue
        for token in sorted(bridge.references(bridge.text(files[path]))):
            if token in known or token in native_names.by_name:
                continue
            if token not in owned.by_name:
                unresolved.add((path, token))
                continue
            label, dependency, arc = owned.get(token)
            target = materialize(dependency, arc, label)
            known.add(Path(target).name)
            queue.append(target)
    # Static templates resolve model handles at parse time. Having the file in
    # JKMRES alone does not register it in this pre-episode world's resource pool.
    resident = dict(files)
    for name in bridge.references(templates_text):
        if name.endswith('.3do') and name in native_names.by_name:
            _, path, _ = native_names.get(name)
            resident.setdefault(path, b'')
    files['jkl/static.jkl'] = tables.encoded(tables._preload_static(tables._grow_capacities(static, resident), resident))
    expected_omissions = {(p, name) for p, nameset in catalog.OMISSIONS[spec['id']].items() for name in nameset}
    require(expected_omissions == unresolved,
            'Unreviewed dependency delta: ' + str(sorted(expected_omissions.symmetric_difference(unresolved))))
    if spec['id'] == 'mod-ss3-guns-v3':
        ss3_register_receiver(files)
    payload = build_gob(files)
    manifest = {'schema': 1, 'recipe': spec['recipe'], 'startup_overlay': spec['startup_overlay'],
                'source_url': spec['source_url'], 'author': spec['author'], 'source_zip_sha256': spec['zip_sha256'],
                'source_gob_sha256': spec['gob_sha256'], 'output_sha256': digest(payload), 'models_added': models,
                'weapon_bins': WEAPON_BINS, 'inventory_remap': remap, 'unresolved_literals': sorted(unresolved),
                'source_limits': catalog.SOURCE_LIMITS[spec['id']],
                'resources': [{'path': k, 'sha256': digest(v), 'bytes': len(v),
                               'origin': origins.get(k, {'provider': 'derived'})} for k, v in sorted(files.items())],
                'native_overrides': [k for k in sorted(files) if k in native.entries or k in archives['motssnd'].entries]}
    return payload, manifest


def verify(archives, original, payload, spec):
    require(original.sha256 == spec.get('normalized_sha256', spec['gob_sha256']), 'Verifier original hash differs')
    output = Gob(payload, spec['filename'])
    stock = archives['motsres']
    indexed = tables.items(bridge.text(output.read('misc/items.dat')))
    for row in indexed.values():
        for name in bridge.references(row['extra']):
            require('cog/' + name in output.entries or 'cog/' + name in stock.entries, 'Unresolved inventory COG: ' + name)
    authored = tables.items(bridge.text(original.read('misc/items.dat')))
    for number, bin_id in WEAPON_BINS.items():
        binding = authored[number]['extra'].removeprefix('cog=')
        if binding and 'cog/' + binding in original.entries:
            require(indexed[bin_id]['extra'].lower() == 'cog=' + binding.lower(),
                    'Authored weapon controller not bound at MotS bin ' + str(bin_id))
            require('cog/' + binding in output.entries, 'Missing authored weapon controller: ' + binding)
    def mots_rows(data):
        # The fourth field controls which personality can see the skin.
        entries = model_rows(data)
        descriptors = [parts for line in bridge.active_lines(bridge.text(data)).splitlines()
                       if (parts := line.split()) and re.fullmatch(r'\d+:', parts[0])]
        require(len(descriptors) == len(entries) and all(len(parts) == 4 for parts in descriptors),
                'Malformed MotS personality registration')
        return [(i, m, s, int(parts[3])) for (i, m, s), parts in zip(entries, descriptors)]
    stock_rows = mots_rows(stock.read('misc/models.dat'))
    roster = mots_rows(output.read('misc/models.dat')) if 'misc/models.dat' in output.entries else stock_rows
    require(roster[:55] == stock_rows, 'Native MotS multiplayer model registrations changed')
    native_ui = tables.uni_rows(bridge.text(archives['motssnd'].read('ui/jkstrings.uni')))
    out_ui = tables.uni_rows(bridge.text(output.read('ui/jkstrings.uni')))
    for _, model, _, _ in stock_rows:
        key = Path(model).stem.upper()
        require(native_ui.get(key) == out_ui.get(key), 'Native model selector label changed: ' + key)
    for key, row in native_ui.items():
        if key.startswith('GUI_'):
            require(out_ui.get(key) == row, 'Native GUI label changed: ' + key)
    protected = native_skin_resources(archives)
    require(not any(Path(k).name in protected for k in output.entries), 'Native model, texture or voice override')
    for _, model, sound, personality in roster[55:]:
        require(personality == 1, 'Added model personality changed')
        require('3do/' + model in output.entries, 'Missing selectable model: ' + model)
        require(any('misc/snd/' + sound in g.entries for g in (output, stock)), 'Missing model sound: ' + sound)
    return {'status': 'structural-pass', 'sha256': digest(payload), 'resources': len(output.entries),
            'native_model_count': len(stock_rows), 'added_models': len(roster) - len(stock_rows)}


def build_to_directory(archives, original_path, stage, recipe_id):
    spec = recipe_details(recipe_id)
    stage = Path(stage)
    require(not stage.resolve().is_relative_to(Path(__file__).resolve().parent), 'Keep converted assets outside the source checkout')
    root = stage / spec['startup_overlay']
    require(not root.exists(), 'Output directory already exists')
    original, notices = read_original(original_path, spec)
    payload, manifest = build(archives, original, spec)
    verification = verify(archives, original, payload, spec)
    root.mkdir(parents=True)
    filename = spec['filename']
    (root / filename).write_bytes(payload)
    manifest_name = filename + '.manifest.json'
    (root / manifest_name).write_text(json.dumps(manifest, indent=2) + '\n', encoding='utf-8')
    for name, data in notices.items():
        (root / ('ORIGINAL-' + name)).write_bytes(data)
    limits = ''.join('- ' + line + '\n' for line in spec['source_limits'])
    (root / 'README.txt').write_text(f"{spec['title']} by {spec['author']}\n{spec['source_url']}\n"
                                     f"MotS multiplayer launch options: -motsCompat -path {root.name}\n"
                                     "Load one optional gameplay overlay per launch. Original notices accompany this build.\n"
                                     + ("For multiplayer, each player loads the same WBW recipe v3 overlay. "
                                        "It works on the December 2 and December 4 OpenJKDF2-MotS-Fixes builds. "
                                        "Use a separate startup folder from recipe v2.\n"
                                        if recipe_id == 'mod-ss3-guns-v3' else '')
                                     + ('\nOriginal source limitations\n' + limits if limits else ''),
                                     encoding='utf-8')
    require((root / filename).read_bytes() == payload, 'Written gameplay archive differs')
    return {'filename': (root / filename).relative_to(stage).as_posix(),
            'manifest_filename': (root / manifest_name).relative_to(stage).as_posix(),
            'verification': verification, 'startup_overlay': root.name}
