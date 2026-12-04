"""Hash-pinned, per-map startup adaptations built only from owned game assets."""
import hashlib
import math
from pathlib import Path
import re

from custom_registry import apply_cog_edits
from gob import build_gob


def patch_native_templates(native_rows, source_rows, rules, resource_names):
    """Transfer only reviewed authored fields into the MotS weapon templates."""
    source = {row.split()[0].lower(): row for row in source_rows}
    result = list(native_rows)
    applied = []
    for name, rule in rules.items():
        positions = [i for i, row in enumerate(result) if row.split()[0].lower() == name]
        if len(positions) != 1 or not rule.get('reason'):
            raise ValueError('Unreviewed native template override: ' + name)
        original = source[rule.get('source_template', name)]
        for field in rule['fields']:
            pattern = r'(?<!\S)' + re.escape(field) + r'=([^\s]+)'
            matches = re.findall(pattern, original, re.I)
            if len(matches) != 1:
                raise ValueError('Expected one source template field: ' + name + '.' + field)
            value = resource_names.get(matches[0].lower(), matches[0])
            replacement = field + '=' + value
            index = positions[0]
            if len(re.findall(pattern, result[index], re.I)) > 1:
                raise ValueError('Duplicate native template field')
            if re.search(pattern, result[index], re.I):
                result[index] = re.sub(pattern, lambda _: replacement, result[index], flags=re.I)
            else:
                result[index] += ' ' + replacement
            applied.append({'template': name, 'field': field, 'value': value, 'reason': rule['reason']})
    return result, applied


def startup_files(spec, target, source, resources, name_map, rename_refs):
    """Native filenames must exist before static player/inventory initialization."""
    files = {}
    changes = []
    for name, rule in spec.get('native_cog_edits', {}).items():
        _, path, archive = target.get(name)
        original = archive.read(path)
        if hashlib.sha256(original).hexdigest() != rule['sha256']:
            raise ValueError('Unreviewed native COG hash: ' + name)
        value = original.decode('cp1252').replace('\r', '')
        files[path] = apply_cog_edits(value, rule['edits']).encode('cp1252')
        changes.append({'kind': 'native-cog', 'path': path, 'source_sha256': rule['sha256'], 'edits': rule['edits']})
    for requested_path, rule in spec.get('native_text_edits', {}).items():
        _, path, archive = target.get(Path(requested_path).name)
        original = archive.read(path)
        if path != requested_path or hashlib.sha256(original).hexdigest() != rule['sha256']:
            raise ValueError('Unreviewed native text asset: ' + requested_path)
        files[path] = apply_cog_edits(original.decode('cp1252').replace('\r', ''), rule['edits']).encode('cp1252')
        changes.append({'kind': 'native-text', 'path': path, 'source_sha256': rule['sha256'], 'edits': rule['edits']})
    for native_path, rule in spec.get('native_resource_overrides', {}).items():
        _, path, archive = source.get(Path(rule['source_path']).name)
        original = archive.read(path)
        if path != rule['source_path'] or hashlib.sha256(original).hexdigest() != rule['sha256'] or not rule.get('reason'):
            raise ValueError('Unreviewed player model override: ' + native_path)
        # Model material references point to the namespaced copies. Include the
        # namespaced graph in the overlay too: model selection precedes the map.
        files[native_path] = rename_refs(original.decode('cp1252').replace('\r', '')).encode('cp1252')
        changes.append({'kind': 'native-resource', 'path': native_path, **rule})
    if spec.get('native_resource_overrides'):
        for path, data in resources.items():
            if not path.endswith('.jkl') and path not in ('episode.jk', 'misc/cogstrings.uni'):
                files.setdefault(path, data)
    if not files:
        return None
    return {'archive_name': 'bridge-' + spec['tag'] + '-startup.goo',
            'folder_name': 'bridge-' + spec['tag'] + '-startup',
            'data': build_gob(files), 'changes': changes,
            'files': {path: hashlib.sha256(data).hexdigest() for path, data in sorted(files.items())}}


CLIENT_SOURCE_SHA256 = "0925db72f915528205c533fb28e4f27db4f8d2943710e4f8660606588be68ac8"
WORLD_SOURCE_SHA256 = "58d8a8e06a0e55b926d7d1e30834de8e18253d391e7a51e2ca6e205b8686e137"

def felicity_swing_client(original):
    if hashlib.sha256(original).hexdigest() != CLIENT_SOURCE_SHA256:
        raise ValueError("Unexpected original Felicity swing client")
    return MOTS_SWING_CLIENT.encode("ascii")

def felicity_swing_world(original, converted):
    """Bind the original door hinges to the numbered COG instances in the converted world."""
    if hashlib.sha256(original).hexdigest() != WORLD_SOURCE_SHA256:
        raise ValueError("Unexpected original Felicity world")
    source = original.decode("cp1252").replace("\r", "")
    world = _apply_felicity_hinges(source, converted)
    return add_felicity_swing_frames(world, SWING_INSTANCES)


# The authored click targets are four paired and four single swinging doors.
# Sliding doors reuse some of these templates and must keep their own frames.
SWING_INSTANCES = ((1, 2), (3, 4), (5, 6), (7, 8),
                   (51, -1), (52, -1), (53, -1), (54, -1))


def _apply_felicity_hinges(source, converted):
    leaves = {leaf for pair in SWING_INSTANCES for leaf in pair if leaf != -1}
    poses = {}
    for line in source.splitlines():
        thing = re.match(r"^(\d+):\s+pddoor[12]\s+pddoor[12]\s", line)
        if not thing or int(thing[1]) not in leaves:
            continue
        leaf = int(thing[1])
        frames = re.findall(r"frame=\(([^/]+)/([^/]+)/([^:]+):([^/]+)/([^/]+)/([^/)]+)\)", line)
        if leaf in poses or len(frames) != 2:
            raise ValueError(f"Expected two authored frames on Felicity door {leaf}")
        closed, hinge = frames
        if float(closed[2]) != float(hinge[2]) or hinge[3:] not in (("0","90","0"),("0","-90","0")):
            raise ValueError(f"Expected a horizontal quarter-turn on Felicity door {leaf}")
        poses[leaf] = (hinge[0], hinge[1], hinge[4])
    if poses.keys() != leaves:
        raise ValueError("Expected all twelve authored Felicity swing leaves")

    seen = []
    def append_hinges(match):
        first, second = int(match[1]), int(match[2])
        seen.append((first, second))
        other = poses[second] if second != -1 else ("0", "0", "0")
        return match[0] + " " + " ".join(poses[first] + other)

    result = re.sub(r"(?m)^\d+:\s+br_slswing_ct\.cog\s+(\d+)[ \t]+(-?\d+)[ \t]*$",
                    append_hinges, converted)
    if tuple(seen) != SWING_INSTANCES:
        raise ValueError("Unexpected Felicity swing client bindings")
    return result


def add_felicity_swing_frames(converted, instances):
    """Append four native movement frames per direction to the reviewed swinging leaves."""
    leaves = {leaf for pair in instances for leaf in pair if leaf >= 0}
    seen = set()

    def number(value):
        if abs(value) < 0.00000005:
            return "0"
        return f"{value:.7f}".rstrip("0").rstrip(".")

    def expand(match):
        line = match[0]
        leaf = int(match[1])
        if leaf not in leaves:
            return line
        frames = re.findall(r"frame=\(([^/]+)/([^/]+)/([^:]+):([^/]+)/([^/]+)/([^/)]+)\)", line)
        if leaf in seen or len(frames) != 2 or line.count("numframes=2") != 1:
            raise ValueError(f"Unexpected native path on Felicity leaf {leaf}")
        (x, y, z, pitch, yaw, roll), (hx, hy, hz, hp, turn, hr) = [
            tuple(map(float, frame)) for frame in frames
        ]
        if (pitch, roll, hp, hr) != (0, 0, 0, 0) or hz != z or abs(turn) != 90:
            raise ValueError(f"Expected a horizontal quarter-turn on Felicity leaf {leaf}")
        seen.add(leaf)
        line = line.replace("numframes=2", "numframes=10")
        for direction in (1, -1):
            for step in range(1, 5):
                angle = direction * turn * step / 4
                cosine = math.cos(math.radians(angle))
                sine = math.sin(math.radians(angle))
                next_x = hx + (x - hx) * cosine - (y - hy) * sine
                next_y = hy + (x - hx) * sine + (y - hy) * cosine
                line += f" frame=({number(next_x)}/{number(next_y)}/{number(z)}:0/{number(yaw + angle)}/0)"
        if len(line) >= 2048:
            raise ValueError("Felicity door exceeds the native path line buffer")
        return line

    result = re.sub(r"(?m)^(\d+):\s+br_pddoor[12]\s+pddoor[12][^\r\n]*", expand, converted)
    if seen != leaves:
        raise ValueError("Expected every Felicity swing leaf")
    return result


MOTS_SWING_CLIENT = """# WBW MotS adaptation of SM Sith Lord's Felicity swing-door client.
# The corresponding unmodified authored server controls both sides and the timer.
flags=0x240

symbols
message startup
message activated
message trigger
message pulse
thing door1=-1 linkid=0
thing door2=-1 linkid=1
flex pivotX1
flex pivotY1
flex yaw1
flex pivotX2
flex pivotY2
flex yaw2
vector closed1 local
vector closed2 local
vector facing1 local
vector facing2 local
int lastGoal=0 local
int goal=0 local
int dir=1 local
int moving=0 local
int step1=0 local
int step2=0 local
int step local
int fr local
thing leaf local
vector center local
vector facing local
vector closed local
vector offset local
flex px local
flex py local
flex dx local
flex dy local
flex cs local
flex sn local
flex speed1 local
flex speed2 local
flex speed local
flex duration local
end
code
startup:
    closed1 = GetThingPos(door1);
    facing1 = GetThingLVec(door1);
    if (door2 != -1)
    {
        closed2 = GetThingPos(door2);
        facing2 = GetThingLVec(door2);
    }
    return;

activated:
    if (door1 != -1)
        SendTrigger(-1, door1, GetLocalPlayerThing(), 0, 0, 0);
    return;


trigger:
    if (GetSourceRef() != door1 + 420 || moving) return;
    duration = GetParam(0);
    if (duration == 0) return;
    dir = 1;
    if (duration < 0) { dir = -1; duration = -duration; }
    goal = lastGoal + dir * 4;
    if (goal < -4 || goal > 4) return;
    moving = 1;
    speed1 = 80 * Sin(11.25) * VectorDist(closed1, VectorSet(pivotX1, pivotY1, VectorZ(closed1))) / duration;
    leaf=door1; step=step1+dir; speed=speed1; call nextmove;
    if (door2 != -1) {
        speed2 = 80 * Sin(11.25) * VectorDist(closed2, VectorSet(pivotX2, pivotY2, VectorZ(closed2))) / duration;
        leaf=door2; step=step2+dir; speed=speed2; call nextmove;
    }
    SetPulse(0.016);
    return;

nextmove:
    fr=0;
    if (step > 0) fr=1+step;
    if (step < 0) fr=5-step;
    SkipToFrame(leaf, fr, speed);
    return;

pulse:
    call bothposes;
    if (step1 != goal && !IsThingMoving(door1)) {
        step1=step1+dir;
        if (step1 != goal) { leaf=door1; speed=speed1; step=step1+dir; call nextmove; }
    }
    if (door2 != -1 && step2 != goal && !IsThingMoving(door2)) {
        step2=step2+dir;
        if (step2 != goal) { leaf=door2; speed=speed2; step=step2+dir; call nextmove; }
    }
    if (step1 == goal && (door2 == -1 || step2 == goal)) {
        lastGoal=goal;
        moving=0;
        SetPulse(0);
        SendTrigger(-1,door1+5150,0,0,0,0);
    }
    return;

bothposes:
    leaf=door1; closed=closed1; facing=facing1; px=pivotX1; py=pivotY1; call pose;
    if (door2 != -1) {
        leaf=door2; closed=closed2; facing=facing2; px=pivotX2; py=pivotY2; call pose;
    }
    return;

pose:
    center=GetThingPos(leaf);
    dx=VectorX(closed)-px; dy=VectorY(closed)-py;
    cs=dx*(VectorX(center)-px)+dy*(VectorY(center)-py);
    sn=dx*(VectorY(center)-py)-dy*(VectorX(center)-px);
    offset=VectorSet(VectorX(facing)*cs-VectorY(facing)*sn, VectorX(facing)*sn+VectorY(facing)*cs, 0);
    SetThingLook(leaf,offset);
    return;

end
"""
