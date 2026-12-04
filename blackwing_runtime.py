"""Original Jedi Knight repairs. Produce local GOBs beside their audit receipts."""
import hashlib
import io
import json
import zipfile
from pathlib import Path

import bridge
import gameplaymods_catalog
from gob import Gob, build_gob


FELICITY = 'jk-repair-perfect-dark-felicity'
GUNS = 'jk-repair-ss3-guns-v3'
FELICITY_RESULT = 'de037de6416e848abc249bab7b2d6f10b812b5d2d83bfe841f12c6350225af2a'
GUNS_RESULT = 'dd267a49b0308ad5ab0061452b6fbdb7df5c6bed1c8d2f632d8973df343a7ef4'
TILES = {
    'mat/pdtileblack1.mat': '9c68c3bba735e2f77c370ea7416593177be9c932e1bd3bcd3b038ad8b3e7b6ae',
    'mat/pdtilewhite1.mat': '2b79631f64815bf2cc759699b20f79674b27585084ef595581f3f88a0917052b',
}
SPECS = {
    FELICITY: dict(title='Perfect Dark: Felicity', author='SM Sith Lord', filename='jk-felicity.gob',
                   archive='pdfelicity.zip', zip_bytes=1080145, member='pdfelicity.gob', source_url='https://www.massassi.net/levels/files/1691.shtml',
                   zip_sha256='e06d3489db8f46b1adedd9f9886c5fed855f90660a2c616cd55175f831f30add',
                   gob_sha256='a6db4f5dea80320925479ee8179883d3ccf3963cf068533f8737bf5fa0d0e8a1',
                   readme_sha256='580f572cf68eda9c4b03be04385b83bfe1c83c1e93098934c82e83c33f7d2611',
                   summary='Restore the original white and dark tile textures. The repair changes two bytes in the original JK level GOB.',
                   startup_overlay=None),
    GUNS: dict(title='Space Soldiers 3 Guns v3', author='SavageX', filename='jk-ss3guns.gob',
               archive='ss3guns_v3.zip', zip_bytes=524911, member='ss3guns.gob', source_url='https://www.massassi.net/levels/files/666.shtml',
               zip_sha256=gameplaymods_catalog.SPECS['mod-ss3-guns-v3']['zip_sha256'],
               gob_sha256=gameplaymods_catalog.SPECS['mod-ss3-guns-v3']['gob_sha256'],
               readme_sha256=gameplaymods_catalog.SPECS['mod-ss3-guns-v3']['notices']['readme.txt'],
               summary='Repair multiplayer weapon firing in a new JK startup GOB while keeping the original Jedi Knight inventory.',
               startup_overlay='jk-ss3guns-repaired'),
}


def catalog_entries():
    return [dict(id=key, kind='repair', target_game='jk', title=s['title'], author=s['author'],
                 source_url=s['source_url'], archive_hint=s['archive'], requires_archive=True,
                 status='prototype', gameplay=['mp'], legacy_filenames=[s['filename']],
                 output_filename=s['filename'], startup_overlay=s['startup_overlay'], summary=s['summary'],
                 runtime_test=dict(status='tested', scope=('Native JK before-and-after rendering of both repaired tile materials.' if key == FELICITY else 'Native JK host and guest firing on December 2 and December 4 OpenJKDF2 builds, including reciprocal pistol damage and a third observer.'), full_gameplay=False))
            for key, s in SPECS.items()]


def recipe_details(key):
    return dict(SPECS[key], source_game='jk', target_game='jk', mode='original-jk-repair')


def original_hashes(key):
    return {SPECS[key]['zip_sha256']}


def digest(data):
    return hashlib.sha256(data).hexdigest()


def repair_felicity(archive):
    repaired = bytearray(archive.data)
    for path, pin in TILES.items():
        entry = archive.entries[path]
        repaired[entry.offset:entry.offset + entry.size] = bridge.three_level_tile(archive.read(path), pin)
    result = bytes(repaired)
    if digest(result) != FELICITY_RESULT:
        raise ValueError('The JK Felicity repair differs from its verified two-byte result')
    return result


def build_to_directory(archives, original_path, stage, key):
    spec = SPECS[key]
    if archives['jkres'].sha256 != bridge.HASHES['jkres']:
        raise ValueError('Unsupported owned Jedi Knight resource archive')
    path = Path(original_path)
    if path.stat().st_size != spec['zip_bytes']:
        raise ValueError('Choose the reviewed original ' + spec['archive'])
    raw = path.read_bytes()
    if digest(raw) != spec['zip_sha256']:
        raise ValueError('Choose the reviewed original ' + spec['archive'])
    with zipfile.ZipFile(io.BytesIO(raw)) as source:
        data = source.read(spec['member'])
        readme = source.read('readme.txt')
    if digest(data) != spec['gob_sha256'] or digest(readme) != spec['readme_sha256']:
        raise ValueError('Original JK archive or author notice differs')
    original = Gob(data)
    gun_checks = {}
    if key == FELICITY:
        repaired = repair_felicity(original)
    else:
        from gameplaymods_converter import repair_jk_guns, verify_jk_guns
        resources = repair_jk_guns(original)
        gun_checks = verify_jk_guns(original, resources)
        repaired = build_gob(resources)
        if digest(repaired) != GUNS_RESULT:
            raise ValueError('The JK Guns repair differs from its verified multiplayer GOB')
    output = Gob(repaired)
    changed = sorted(name for name in original.entries.keys() & output.entries.keys()
                     if original.read(name) != output.read(name))
    added = sorted(output.entries.keys() - original.entries.keys())
    if original.entries.keys() - output.entries.keys():
        raise ValueError('Original JK repair removed an archive member')
    if key == FELICITY and (set(changed) != set(TILES) or added):
        raise ValueError('Unexpected changes in the JK Felicity repair')
    folder = stage/spec['startup_overlay'] if spec['startup_overlay'] else stage
    folder.mkdir(parents=True, exist_ok=True)
    filename = folder/spec['filename']
    filename.write_bytes(repaired)
    if digest(filename.read_bytes()) != output.sha256:
        raise ValueError('JK repair failed readback')
    (folder/'ORIGINAL-readme.txt').write_bytes(readme)
    instructions = ('Copy the GOB into the Episode folder of Jedi Knight and choose Perfect Dark: Felicity in multiplayer. Keep only one active copy of this episode in that folder.'
                    if key == FELICITY else 'Place this folder next to the Jedi Knight executable. Launch in JK mode with -path ' + spec['startup_overlay'] + ' and use an ordinary JK multiplayer episode.')
    (folder/'README.txt').write_text(f"{spec['title']} by {spec['author']}\nOriginal Jedi Knight repair\n\n{instructions}\nUse the same repaired GOB on every peer. Keep the original download separately.\n", encoding='utf8')
    manifest = folder/'repair-manifest.json'
    checks = dict(source_game='jk', target_game='jk', source_gob_sha256=original.sha256,
                  repaired_gob_sha256=output.sha256, original_members=len(original.entries),
                  changed_members=changed, added_members=added, **gun_checks)
    manifest.write_text(json.dumps(checks, indent=2) + '\n', encoding='utf8')
    return dict(filename=filename.relative_to(stage).as_posix(),
                manifest_filename=manifest.relative_to(stage).as_posix(),
                verification=checks, startup_overlay=spec['startup_overlay'])
