"""Original, deliberately bounded MotS multiplayer -> Jedi Knight local recipe.

The bridge crossed the other way. Accepted conversions are the sixteen
hash-pinned retail Mysteries of the Sith multiplayer maps. Authored geometry,
environment scripts and placements are kept; MotS pickups and the player bind
native Jedi Knight templates; MotS four-channel vertex light is reduced to the
single scalar Jedi Knight stores (by default the brightest clamped RGB channel).

This is a structural recipe. A successful build is not a gameplay pass.
"""
import argparse
from collections import Counter, deque
import hashlib
import json
from pathlib import Path
import re

import bridge
from bridge import (RecipeError, Catalog, FILE_REF, TEMPLATE_PARAM, TEMPLATE_VALUE_FIELDS,
                    TEXT_EXTENSIONS, active_lines, block, records, references,
                    replace_block, text)
from gob import ArchiveError, Gob, build_gob
import reverse_colour as colour

REVISION = 'wbw-reverse-bridge-v1'
PREFIX = 'rb_'
NAME_LIMIT = 31
LIGHT_PROFILES = ('mono', 'luma', 'peak')
# Chosen from matched captures of five retail worlds (original MotS accelerated
# view vs each JK profile): peak tracks how bright coloured light looks, luma
# tracks luminance but crushes saturated rooms, mono is the software look.
DEFAULT_LIGHT = 'peak'
# JKWeb recipes keep MotS's per-corner red, green and blue after the scalar. JKWeb
# draws a JK-mode level's stored surface colour once its renderer has the
# "JK level's own colored surface light" change; before it, those rows draw grey.
JKWEB_CORNER_RGB = True
TARGETS = ('retail', 'jkweb')
SOURCE_ARCHIVES = ('motsmp', 'motsres', 'motssnd')
NATIVE_ARCHIVES = ('jkmp', 'jkres', 'jksnd')
# Retail Jedi Knight multiplayer worlds, in episode order. Their template rows
# agree wherever a name repeats, so the ordered union is the native set.
NATIVE_WORLDS = ('jkl/m2.jkl', 'jkl/m4.jkl', 'jkl/m5.jkl', 'jkl/m10.jkl',
                 'jkl/m_boss15.jkl', 'jkl/m_boss17.jkl')
NATIVE_WORLD_SHA256 = {
    'jkl/m2.jkl': '938f8a892bcdc90a7f54f25aed4fd58baba750293c5d01ac2dec68ef170eef9a',
    'jkl/m4.jkl': '150eda1c2e6c7f316c8b76a0f2f060ce5d49dcc9ae24bb43e4fb42a5df20d89c',
    'jkl/m5.jkl': '61713ac79aa60bba1b558f8457a1351f720b076c242469110975ac26b2dcff38',
    'jkl/m10.jkl': '87bb3e919ee1f3749595f1ee37965bc083dbb866148775fd64280b0170926ecc',
    'jkl/m_boss15.jkl': '1f8502deba0220a3f39a2a3fb2f638ecf71b214f127b74d47ac482194e907458',
    'jkl/m_boss17.jkl': '5c0795709ff3f2da525d0ad9ce4a3e41b13445febc1b5f88f727c864b606349f',
}
# Jedi Knight parses neither parameter. Both are removed, never reinterpreted.
MOTS_ONLY_PARAMS = frozenset({'treesize', 'respawnfactor'})
TABLES = bridge.TABLES
TABLE_EXTENSIONS = dict(zip(TABLES, ('.wav', '.mat', '.cmp', '.ai', '.3do',
                                     '.spr', '.key', '.pup', '.snd', '.cog')))
LEVELGEO = 0x8

# MotS template -> the Jedi Knight template that takes its place. A name maps
# to itself where Jedi Knight has the same pickup. MotS-only pickups take the
# nearest Jedi Knight pickup by weapon slot or, for the Carbonite Gun, by role.
PICKUPS = {
    'walkplayer': 'walkplayer',
    'bactatank': 'bactatank', 'healthpack': 'healthpack', 'shieldrecharge': 'shieldrecharge',
    'fullshield': 'fullshield', 'supershield': 'supershield', 'manaboost': 'manaboost',
    'powerboost': 'powerboost', 'revivepack': 'revivepack', 'goggles': 'goggles',
    'darkside': 'darkside', 'lightside': 'lightside',
    'bryarpistol': 'bryarpistol', 'strifle': 'strifle', 'detonator': 'detonator',
    'singledetonator': 'singledetonator', 'crossbow': 'crossbow',
    'repeatergun': 'repeatergun', 'railgun': 'railgun', 'railcharges': 'railcharges',
    'seqcharge': 'seqcharge', 'singleseqcharge': 'singleseqcharge',
    'concrifle': 'concrifle', 'lightsaber': 'lightsaber',
    'energycell': 'energycell', 'powercell': 'powercell',
    # MotS-only weapons and ammunition.
    'blastechpistol': 'bryarpistol', 'greedopistol': 'bryarpistol',
    'scope': 'strifle',
    'flash_bombs': 'detonator', 'singleflashbomb': 'singledetonator',
    'railseek': 'railgun', 'srailcharges': 'railcharges',
    'carbgun': 'repeatergun', 'fivepellets': 'powercell',
    # MotS item flag 0x8 has no Jedi Knight meaning; the base pickup remains.
    'npconcrifle': 'concrifle', 'npdarkside': 'darkside', 'npsupershield': 'supershield',
    # Retail Jedi Knight multiplayer worlds do not declare these rows; the
    # recipe supplies them below from Jedi Knight's own scripts and models.
    'battery': 'battery', 'smbp': 'smbp', 'stbp': 'stbp', 'rbacta': 'rbacta',
    '+dbactatank': '+dbactatank', '+dbattery': '+dbattery',
    '+denergycell': '+denergycell', '+dhealthpack': '+dhealthpack',
    '+dpowercell': '+dpowercell', '+dshield': '+dshield', '+dsmbp': '+dsmbp',
    '+mdm04concrifle': '+mdm04concrifle',
}
# The authored MotS rows with only the pickup script changed to its Jedi
# Knight counterpart. Every file named here must resolve in the owned Jedi
# Knight archives; nothing is copied from MotS for them.
SUPPLEMENTAL_TEMPLATES = (
    'battery _powerup thingflags=0x408 model3d=battery.3do cog=pow_battery.cog',
    'smbp _powerup thingflags=0x400 model3d=bpck.3do cog=pow_smbkpk.cog',
    'stbp _powerup thingflags=0x400 model3d=stpack.3do cog=pow_stbkpk.cog',
    'rbacta bactatank typeflags=0x2 respawn=30',
    '+dbactatank _droppowerup thingflags=0x400 model3d=bact.3do cog=pow_bacta.cog height=.028885',
    '+dbattery _droppowerup thingflags=0x408 model3d=battery.3do cog=pow_battery.cog height=.022909',
    '+denergycell _droppowerup thingflags=0x400 model3d=ecel.3do cog=pow_energy.cog height=.022435',
    '+dhealthpack _droppowerup thingflags=0x408 model3d=hepk.3do cog=pow_health.cog height=.023701',
    '+dpowercell _droppowerup thingflags=0x400 model3d=pcel.3do cog=pow_power.cog height=.017868',
    '+dshield _droppowerup thingflags=0x400 model3d=shld.3do cog=pow_shields.cog height=.021618',
    '+dsmbp _droppowerup thingflags=0x400 model3d=bpck.3do cog=pow_smbkpk.cog height=.036337',
    '+mdm04concrifle _powerup thingflags=0x400 model3d=conp.3do cog=pow_concrifle.cog typeflags=0x8 respawn=0',
)
# Each supplemental row restates this exact MotS row. A changed source row
# stops the recipe instead of silently keeping an outdated restatement.
SUPPLEMENTAL_SOURCES = {
    'battery': '_powerup thingflags=0x408 model3d=battery.3do cog=pow_battery_m.cog',
    'smbp': '_powerup thingflags=0x400 model3d=bpck.3do cog=pow_smbkpk.cog',
    'stbp': '_powerup thingflags=0x400 model3d=stpack.3do cog=pow_stbkpk.cog',
    'rbacta': 'bactatank typeflags=0x2 respawn=30',
    '+dbactatank': '_droppowerup thingflags=0x400 model3d=bact.3do cog=pow_bacta.cog height=.028885',
    '+dbattery': '_droppowerup thingflags=0x408 model3d=battery.3do cog=pow_battery_m.cog height=.022909',
    '+denergycell': '_droppowerup thingflags=0x400 model3d=ecel.3do cog=pow_energy_m.cog height=.022435',
    '+dhealthpack': '_droppowerup thingflags=0x408 model3d=hepk.3do cog=pow_health.cog height=.023701',
    '+dpowercell': '_droppowerup thingflags=0x400 model3d=pcel.3do cog=pow_power_m.cog height=.017868',
    '+dshield': '_droppowerup thingflags=0x400 model3d=shld.3do cog=pow_shields.cog height=.021618',
    '+dsmbp': '_droppowerup thingflags=0x400 model3d=bpck.3do cog=pow_smbkpk.cog height=.036337',
    '+mdm04concrifle': '_powerup thingflags=0x400 model3d=conp.3do cog=pow_concrifle_m.cog typeflags=0x8 respawn=0',
}

# Exact counted edits. Jedi Knight has neither verb: a trigger carries the
# thing itself, and nothing can re-parent a created thing, so trap kills stay
# uncredited exactly as in Jedi Knight's own m2_dettrap.cog.
_GUID = 'Jedi Knight has no GetThingGuid; its triggers carry the thing reference itself.'
_PARENT = ('Jedi Knight has no SetThingParent; the created detonator keeps no owner, '
           'as in retail m2_dettrap.cog. Trap kills are not credited.')
COG_EDITS = {
    'mdm00_dttrapserver.cog': {
        'sha256': 'b71c1da901a686e9e3956c15019b995858c3e3862ca201265de720e6aa7e4134',
        'edits': [{'old': 'GetThingGuid(GetSourceRef())', 'new': 'GetSourceRef()', 'count': 1, 'reason': _GUID}]},
    'mdm00_dttrapserver2.cog': {
        'sha256': '167102eb21cfedd5382f0cfaa74c4ebb399649ac71982c0a74be22918e7ece19', 'edits': [{'old': 'GetThingGuid(GetSourceRef())', 'new': 'GetSourceRef()', 'count': 1, 'reason': _GUID}]},
    'mdm05_coreserver.cog': {
        'sha256': '28ea15b7947043bf5f0cd6297320fbba6c6a97c072d73db7ade1e5bc0e0544dd', 'edits': [{'old': 'GetThingGuid(GetSourceRef())', 'new': 'GetSourceRef()', 'count': 1, 'reason': _GUID}]},
    'mdm04_thronetrap.cog': {
        'sha256': '34735356f013917815a91fd38bd01b2633cf606ed5260fab127ab82cf5a894b5', 'edits': [{'old': 'GetThingGuid(creditplayer)', 'new': 'creditplayer', 'count': 1, 'reason': _GUID}]},
    'mdm00_dttrapclient.cog': {
        'sha256': '2cae49c4228d5c9c4665ff3098d2f6e7d341273c7e79d2e25c6927c40da57f98', 'edits': [{'old': '      SetThingParent(dummy, GetParam(0));\n', 'new': '', 'count': 4, 'reason': _PARENT}]},
    'mdm00_dttrapclient2.cog': {
        'sha256': 'd832f1b4328a9f95710bc84b249c1569a22773eb9e1ed21a873f3594b30a62ea', 'edits': [{'old': '      SetThingParent(dummy, GetParam(0));\n', 'new': '', 'count': 4, 'reason': _PARENT}]},
    'mdm04_dttrapclient2.cog': {
        'sha256': '3b02f9fec907399c147bc99365172f4bc9103ebcffac7ceac5d9910a7348869a', 'edits': [{'old': '      SetThingParent(dummy, GetParam(0));\n', 'new': '', 'count': 5, 'reason': _PARENT}]},
    'mdm04_dttrapclient3.cog': {
        'sha256': '7525c7f41337b210b413af84e0982e0cf0456431b0d962e0e0c5734fe9e206c9', 'edits': [{'old': '      SetThingParent(dummy, GetParam(0));\n', 'new': '', 'count': 5, 'reason': _PARENT}]},
}
# Camera consoles capture the player's controls through MotS's playeraction
# message and SetActionCog; Jedi Knight has neither. The Jedi Knight port
# freezes the player with the documented immobile actor flag (0x40000) and
# lets the activate key, which still works while immobile, step through the
# cameras. Activating the console on the last camera returns the view. Death,
# damage or being moved still end the view, as in MotS.
_CAMERA = ('MotS camera console ported to Jedi Knight: activation steps through the cameras '
           'and leaves after the last one, instead of jump/crouch/strafe/turn control capture.')
COG_EDITS['00_multicam.cog'] = {
    'sha256': 'dc96b201788f58cea67355b6b22d148691a7f24de93df65ba4b67d9055409533',
    'edits': [
        {'old': 'message     playeraction\n', 'new': '', 'count': 1, 'reason': _CAMERA},
        {'old': ('   if(active) Return;\n\n   active = 1;\n\n   SetActorFlags(player, 0x80800000);\n\n'
                 '   StopThing(player);\n   SetActionCog(GetSelfCog(), 0x7FFFFFFF);\n'),
         'new': ('   if(active)\n   {\n'
                 '      // Jedi Knight: activate again for the next camera; leave after the last.\n'
                 '      if(activeCam >= numCameras - 1) call stop_cam;\n'
                 '      else call next_cam;\n'
                 '      Return;\n   }\n\n   active = 1;\n   activeCam = -1;\n\n'
                 '   SetActorFlags(player, 0x40000);\n\n   StopThing(player);\n'),
         'count': 1, 'reason': _CAMERA},
        {'start': 'playeraction:\n', 'end': 'pulse:\n   SetPulse(0.5);',
         'sha256': 'bb5d15e6d82aa475345d8ee2a98222b09e3bb245becc5d2d4cc6f6d80623da08', 'bytes': 1334,
         'new': '', 'count': 1, 'reason': 'Remove the MotS playeraction handler; Jedi Knight never sends it.'},
        {'old': '      if(!VectorEqual(startPosition, GetThingPos(player)))\n',
         'new': '      if(VectorDist(startPosition, GetThingPos(player)) > 0)\n', 'count': 1,
         'reason': 'Jedi Knight has no VectorEqual; a zero distance is the same test.'},
        {'old': ('   // Turn off control capture.\n   SetActionCog(-1, 0);\n\n'
                 '   ClearActorFlags(player, 0x80800000);\n'),
         'new': '   ClearActorFlags(player, 0x40000);\n', 'count': 1, 'reason': _CAMERA},
    ]}
# Carbonite. MotS freezes a player through skill 1035 in its kyle_m.cog; Jedi
# Knight's kyle.cog has no such handler. The chamber script keeps its MotS
# sequence and gains an original Jedi Knight freeze: the script runs on every
# machine (local, no sync), so each machine encases every player it sees in the
# sector in a local statue (the MotS +CarboniteChar asset) and hides that
# player's model, and freezes its own player with Jedi Knight's documented
# controls-disabled and immobile actor flags. While frozen, the owner's capture
# makes any hit lethal; the hit keeps its attacker, so the kill is credited.
# When a frozen player dies, every machine breaks that statue into the MotS
# debris; the model shows again on respawn. Thaw follows the chamber's own
# freezetime.
_CARBONITE = 'Original Jedi Knight carbonite freeze in place of MotS kyle_m.cog skill 1035.'
_CARBONITE_SYMBOLS = """message  pulse
message  timer
message  damaged

template statueTpl=+carbonitechar            local
template shard0=+carbodebris_0               local
template shard1=+carbodebris_1               local
template shard2=+carbodebris_2               local
template shard3=+carbodebris_3               local
template shard4=+carbodebris_4               local
template burstTpl=+carbsparks                local

sound    freezeSnd=freeze.wav                local
sound    thawSnd=thaw.wav                    local
sound    shatterSnd=carboniteshatter.wav     local

""" + ''.join('thing    statue%d                             local\n' % n if n < 10 else
              'thing    statue%d                            local\n' % n for n in range(32)) + '\n' + \
    ''.join('int      sig%d                                local\n' % n if n < 10 else
            'int      sig%d                               local\n' % n for n in range(32)) + '\n' + \
    ''.join('int      state%d=0                            local\n' % n if n < 10 else
            'int      state%d=0                           local\n' % n for n in range(32)) + """
int      victim                              local
int      i                                   local
int      tint=-1                             local
int      polling=0                           local

end
"""
_CARBONITE_CODE = """# ........................................................................................
// Jedi Knight carbonite (World Between Worlds). This script runs on every
// machine, so each one encases every player it sees in the chamber and hides
// that player's model; each machine freezes only its own player's controls.
// state: 0 free, 1 frozen, 2 broken and waiting for that player to respawn.

freeze_sector:
   for(i = 0; i < GetMaxPlayers() && i < 32; i = i + 1)
   {
      victim = GetPlayerThing(i);
      if(victim >= 0 && state0[i] == 0 && GetThingSector(victim) == freezesector && !(GetThingFlags(victim) & 0x80200))
      {
         statue0[i] = CreateThing(statueTpl, victim);
         sig0[i] = GetThingSignature(statue0[i]);
         AttachThingToThing(statue0[i], victim);
         SetThingFlags(victim, 0x10);
         state0[i] = 1;
         PlaySoundThing(freezeSnd, victim, 1.0, -1, -1, 0);
         if(victim == GetLocalPlayerThing())
         {
            SetActorFlags(victim, 0x240000);
            StopThing(victim);
            CaptureThing(victim);
            if(tint == -1) tint = NewColorEffect(0, 0, 1, 0.0, 0.0, 0.0, 0, 0, 0, 1.0);
         }
         SetTimerEx(freezetime, 100 + i, victim, sig0[i]);
      }
   }
   if(!polling)
   {
      polling = 1;
      SetTimerEx(0.1, 1, 0, 0);
   }
   Return;

# ........................................................................................

timer:
   if(GetSenderId() == 1)
   {
      call poll;
      Return;
   }
   i = GetSenderId() - 100;
   if(i < 0 || i >= 32) Return;
   if(state0[i] != 1 || sig0[i] != GetParam(1)) Return;
   victim = GetParam(0);
   call thaw;
   Return;

poll:
   polling = 0;
   for(i = 0; i < 32; i = i + 1)
   {
      if(state0[i] != 0)
      {
         polling = 1;
         victim = GetPlayerThing(i);
         if(victim < 0) call forget;
         else if(state0[i] == 1 && (GetThingFlags(victim) & 0x200)) call shatter;
         else if(state0[i] == 2 && !(GetThingFlags(victim) & 0x200)) call revive;
      }
   }
   if(polling) SetTimerEx(0.1, 1, 0, 0);
   Return;

thaw:
   if(GetThingSignature(statue0[i]) == sig0[i]) DestroyThing(statue0[i]);
   ClearThingFlags(victim, 0x10);
   PlaySoundThing(thawSnd, victim, 1.0, -1, -1, 0);
   state0[i] = 0;
   if(victim == GetLocalPlayerThing()) call release_local;
   Return;

shatter:
   if(GetThingSignature(statue0[i]) == sig0[i])
   {
      dummy = CreateThing(shard0, statue0[i]);
      dummy = CreateThing(shard1, statue0[i]);
      dummy = CreateThing(shard2, statue0[i]);
      dummy = CreateThing(shard3, statue0[i]);
      dummy = CreateThing(shard4, statue0[i]);
      dummy = CreateThing(burstTpl, statue0[i]);
      PlaySoundThing(shatterSnd, statue0[i], 1.0, -1, -1, 0);
      DestroyThing(statue0[i]);
   }
   state0[i] = 2;
   if(victim == GetLocalPlayerThing()) call release_local;
   Return;

revive:
   ClearThingFlags(victim, 0x10);
   state0[i] = 0;
   Return;

forget:
   if(GetThingSignature(statue0[i]) == sig0[i]) DestroyThing(statue0[i]);
   state0[i] = 0;
   Return;

release_local:
   ClearActorFlags(victim, 0x240000);
   ReleaseThing(victim);
   if(tint != -1)
   {
      FreeColorEffect(tint);
      tint = -1;
   }
   Return;

# ........................................................................................

damaged:
   // A frozen player breaks at the first hit. The hit keeps its attacker.
   victim = GetSenderRef();
   if(victim != GetLocalPlayerThing()) Return;
   i = GetPlayerNum(victim);
   if(i < 0 || i >= 32) Return;
   if(state0[i] != 1) Return;
   ReturnEx(GetThingHealth(victim) * 10 + 1000);
   Return;

end
"""
_LOCAL_FREEZE = ("   if(GetThingSector(GetLocalPlayerThing()) == freezesector)\n   {\n"
                 "      SendMessageEx(GetThingClassCog(GetLocalPlayerThing()), skill, 1035, freezetime, 0, 0);\n   }\n")
COG_EDITS['mdm02_carboclient.cog'] = {
    'sha256': '6ba6289880b85eb0a05dc1111d3ae919418300a5cdd2ed07e2c287cafdbc2821',
    'edits': [
        {'old': 'message  pulse\n\nend\n', 'new': _CARBONITE_SYMBOLS, 'count': 1, 'reason': _CARBONITE},
        {'old': '   // If the player actor is in the sector,\n' + _LOCAL_FREEZE,
         'new': '   call freeze_sector;\n', 'count': 1, 'reason': _CARBONITE},
        {'old': _LOCAL_FREEZE + '\n   Return;\n\nend\n',
         'new': '   call freeze_sector;\n\n   Return;\n\n' + _CARBONITE_CODE, 'count': 1, 'reason': _CARBONITE},
    ]}
# The statue follows a thing named in its user data through MotS's
# SetThingPosEx; Jedi Knight moves a thing onto another with TeleportThing.
COG_EDITS['00_carbstatue.cog'] = {
    'sha256': 'b8198248e01242c53162d99452e7bb2c88d7448c34f93c494a324c625fa47283',
    'edits': [{'old': 'SetThingPosEx(GetSenderRef(), GetThingPos(aThing), GetThingSector(aThing));',
               'new': 'TeleportThing(GetSenderRef(), aThing);', 'count': 1,
               'reason': 'Jedi Knight has no SetThingPosEx; TeleportThing moves the statue onto the frozen thing.'}]}
# Jedi Knight's ui/jkstrings.uni lacks the console's label; the episode's own
# misc/cogstrings.uni is searched first. Copied from the pinned MotS table.
COG_STRINGS = {'00_multicam.cog': ('COG_00365', 'Camera #')}
# Original omissions that belong to a carried script rather than to one world.
SCRIPT_OMISSIONS = {
    'deactivate02.wav': {'referrer': '00_multicam.cog',
                         'reason': 'Original retail 00_multicam.cog names SwitchOffSound=deactivate02.wav; '
                                   'no such sound ships in either game. Preserve the silent original.'},
}
# Verbs and messages Jedi Knight does not have. No emitted script may use one.
MOTS_ONLY_SYMBOLS = ('setthingparent', 'getthingguid', 'setactioncog', 'vectorequal',
                     'playeraction', 'playsoundthinglocal', 'getweaponbin', 'jkgetmultiparam',
                     'setthingposex', 'jkgetbubbledistance')
# Authored behaviour that survives the conversion only in part.
BEHAVIOR_NOTES = {
    'mdm02_carboclient.cog': ('MotS freezes through skill 1035 in kyle_m.cog. The Jedi Knight port freezes '
                              'every player in the chamber with an original local script: a statue on every '
                              'machine, frozen controls on the owner, a lethal credited hit while frozen, '
                              'and debris when a frozen player dies. Each machine judges who is in the sector '
                              'from its own view, so a player at the door can differ for a moment.'),
}

STOCK_MAPS = {}
_EPISODE = (
    ('freezer', 'mdm02_freezer', 'Carbon-freeze Chamber'),
    ('canopy', 'mdm03_canopy', 'Tree Canopy'),
    ('palace', 'mdm04_palace', 'Hutt Palace'),
    ('reactor', 'mdm05_reactor', 'Reactor'),
    ('throne', 'mdm14_throne', 'Imperial Throne Room'),
    ('vaporator', 'mdm07_vaporator', 'Moisture Vaporator Facility'),
    ('cargo', 'mdm08_cargo', 'Cargo Ship'),
    ('homestead', 'mdm15_homestead', 'Tatooine Homestead'),
    ('gantry', 'mdm10_gantry', 'Cloud City Gantry'),
    ('spaceport', 'mdm12_spaceport', 'Spaceport'),
    ('cloudcity', 'mdm17_bespin', 'Cloud City'),
    ('k1', 'k1', 'Tibanna Mining Outpost'),
    ('k2', 'k2', 'Imperial Fortress'),
    ('k3', 'k3', 'Imperial Training Facility'),
    ('k4', 'k4', 'Ruins of the Sith'),
    ('k5', 'k5', 'Reactor Coolant Facility'),
)
# Exact world, script-table and carried-script pins. An unlisted byte anywhere
# in a source world stops the recipe before any output exists.
_PINS = {
    'freezer': {'sha256': '8585a11a830a12ed01591d86de34c69af154059af5fac1c833016791e36693b6',
        'scripts_sha256': '43b689438b2638b8478c1d2c979e44ef460a0f6dca113fd8afeba761adbdb9de',
        'environment': '00_carbstatue.cog 00_door.cog 00_elev_switch.cog 00_particlesystem.cog 00_playambient.cog 00_sectorthrust.cog mdm02_carboclient.cog mdm02_carboserver.cog mdm02_forceswitch0.cog mdm02_lighttube2.cog',
    },
    'canopy': {'sha256': 'b77eca00a6b1ba709a0aee53abea4e24d81e47433a5123779e970415553e2a97',
        'scripts_sha256': '42f29e149bc8e38cfcb09b1ba6d4ab15f4e177a5396df8b598c2ca1f0b3f35d0',
        'environment': '00_elev_switch.cog',
    },
    'palace': {'source_omissions': [{'name': 'df_2-2.wav', 'reason': 'Original typo in retail mdm04_circledoor2.cog; no such sound ships in any retail MotS archive. Preserve the silent original; no substitute sound.'}],
        'sha256': '901821cac03fb451bd7a92096fb9caf5ed49dbba4e3f853b05b11d7b04efaca2',
        'scripts_sha256': '5c668027f8a1e62524a2c65d994e6cc7e9cf8d9b612e3c994a8bbe8de2a35f73',
        'environment': '00_door.cog 00_twoonebee.cog mdm00_dttrapclient.cog mdm00_dttrapserver.cog mdm00_dttrapserver2.cog mdm04_circledoor2.cog mdm04_dttrapclient2.cog mdm04_dttrapclient3.cog mdm04_slashgrate.cog mdm04_thronetrap.cog mdm04_traprelease.cog pow_concrifle_decoy.cog',
    },
    'reactor': {'source_omissions': [{'name': 'ltsaberhit012.wav', 'reason': 'Original typo in retail mdm05_coreclientff.cog (LTSaberHit012.wav); no such sound ships in any retail MotS archive. Preserve the silent original; no substitute sound.'}],
        'sha256': '76270f5a894263ce37f1c42b7784136deb4f683c08a7f63f0fb448e0adfc0399',
        'scripts_sha256': 'c0bd2efd8035a45675339e01fde98f0d999e55dfd08898efbab78328fd5a3f32',
        'environment': '00_elev_switch.cog mdm05_2switch.cog mdm05_coreclient.cog mdm05_coreclientff.cog mdm05_coredamage.cog mdm05_coreelevator1.cog mdm05_coreelevator2.cog mdm05_coreelevator3.cog mdm05_coreelevator4.cog mdm05_coreserver.cog s1l1_stormgen.cog',
    },
    'throne': {'sha256': 'f887410b8d85b94f1a4bfea362a22dd88f762f7e76a027afc46d60d489c7587c',
        'scripts_sha256': 'a75fe3353cc705c1769d82bd2a3de0e7bcd78492ef6c579094824fc0539fa057',
        'environment': '00_elev_switch.cog',
    },
    'vaporator': {'sha256': '04a7904f200614579eadf94b66efc5a0f5014fdb028fcbaa4992d90681d0dd2d',
        'scripts_sha256': '746a58cf74efab650c9d0115c02bd590f37eb5c42bd290d751bf5c1f50386242',
        'environment': '00_door.cog 00_doorswitch.cog 00_elev_switch.cog 00_elev_switch2.cog 00_elevcall.cog 00_playambient.cog 00_sectorthrust.cog 00_slashgrate.cog actor_cr.cog actor_wc.cog mdm07_doorswitch.cog',
    },
    'cargo': {'sha256': '8cf4890bb9fa47a9f7c5f3b1f5d0c1e755a593a0ae35e0e1a6fc66c2e8f06f1f',
        'scripts_sha256': '807bfa9fa6460b9f3654a7e7674e65010438a1217197dc5db9958f01887b457e',
        'environment': '00_elev_switch.cog 00_lightanim.cog 00_playambient.cog 00_sectorthrust.cog 00_surfanim.cog mdm00_dttrapclient.cog mdm00_dttrapclient2.cog mdm00_dttrapserver.cog mdm00_dttrapserver2.cog',
    },
    'homestead': {'sha256': 'c20c094efcd745347abe2829b6f76d08f3feaea22a1ea45dbf890fba977015d6',
        'scripts_sha256': '96484104f4ef68c3ced78e6a95bb2c3296f7fda1cd58181ed8ffa316a20b6ba1',
        'environment': '00_matanim.cog 00_playambient.cog',
    },
    'gantry': {'sha256': '12d8f16c2c1c2bd7c82d631be46f807f73e102dec3986604c0b50f266672cf58',
        'scripts_sha256': 'abeb354b08402070597240470f91f703829fe6de668df06e43bbe72bc47c4c1f',
        'environment': '00_door.cog 00_elev_switch3.cog mdm10_pipe.cog mdm10_window.cog',
    },
    'spaceport': {'sha256': '7ebccf0d294e31912498bd35d1ed1eb3d5054d7f501f2c21b17e194b98303c5f',
        'scripts_sha256': '7d32a782b97f8a4d079137e2e7e03ccb7a5f1395bc8476fa2a6caddd0e8bc7ae',
        'environment': '00_door.cog 00_doorswitch.cog 00_doubledoor.cog 00_slashgrate.cog 00_surfanim.cog mdm12_crow.cog',
    },
    'cloudcity': {'sha256': 'd363324b483db031abc8095f6e1010a9e01ae6746de932d809e026867b5ddee4',
        'scripts_sha256': '41492fe13af72f5d101f1e621ddf1c52312753c48390dc69117efe2a1e4e2185',
        'environment': '00_carbstatue.cog 00_door.cog 00_elev_switch.cog 00_elev_switch3.cog 00_particlesystem.cog 00_playambient.cog 00_sectorthrust.cog mdm02_carboclient.cog mdm02_carboserver.cog mdm02_forceswitch0.cog mdm02_lighttube2.cog mdm10_pipe.cog mdm10_window.cog',
    },
    'k1': {'sha256': '6ff496d6aa2434fc392da0bf1a160e3f48b312cd54c3da677bf5669ff6cfb681',
        'scripts_sha256': '55771844c981912468e7642fb13653e1f7134ccc79199cfb9bc51d6d5bfd654a',
        'environment': '00_multicam.cog k1_kfyroomelev.cog k1_lightning.cog k1_playambient.cog k1_sectorlightanim.cog',
        'source_omissions': [{'name': 'k1_sectorlightanim.cog', 'reason': 'Declared and placed in retail k1.jkl but absent from every retail MotS archive. Preserve the original omission; no substitute script.'}],
    },
    'k2': {'sha256': '79192605df083e7ad3881b7274a26eb056bff6e9f695528a662ed3c989012dca',
        'scripts_sha256': '7eed0c1d44f02a553a6203c50ae094cd2a6d4986b54bc85f88e555854ad459cb',
        'environment': '00_multicam.cog k2_mtrigelev.cog k2_playambient.cog k2_surfanim.cog k2_thrust.cog k2_thrustclient.cog',
    },
    'k3': {'sha256': '004f1f04a640c776aa26998d321ecf2de8c8c1e2d65917cbdbbdcbd946c80f18',
        'scripts_sha256': '88948029c4c5c58912f2d006a17af41a29c8805cf3ba81dd75eb11e577141a43',
        'environment': '00_multicam.cog k3_autodoor.cog k3_cameramove.cog k3_fuelexplode.cog k3_lightanim.cog k3_playambient.cog k3_sectordamage.cog k3_sectorlightanim.cog k3_sectorthrust.cog xtank1.cog xtank3.cog',
    },
    'k4': {'sha256': '8d7ed30a40b26ccfa97d9d7fdbde7c9dc14deab05efe45b30fa2b060a1846bef',
        'scripts_sha256': '72e17c8af8dd682355cb692fe09e14c3d4ab0cca39c59df338464c4f67443aba',
        'environment': 'k4_playambient.cog k4_randomambient.cog',
    },
    'k5': {'sha256': '4df9eba77fb4baa7772446ce0a0dce71defcdefb60003a133ad350fb5ea628d7',
        'scripts_sha256': '03d2f9647934dacc1a31dc20ee06d00815ba19ac56a41b331b7b90c8f3b67a90',
        'environment': '00_multicam.cog k3_playambient.cog k5_autodoor.cog k5_elevdoor.cog k5_mtrigelev.cog k5_pump.cog k5_sectorthrust.cog k5_surfanim.cog',
    },
}


def _register():
    for tag, stem, title in _EPISODE:
        pin = _PINS.get(tag, {})
        STOCK_MAPS['mots-' + tag] = {
            'world': 'jkl/' + stem + '.jkl', 'tag': tag, 'title': title,
            'sha256': pin.get('sha256', ''), 'scripts_sha256': pin.get('scripts_sha256', ''),
            'environment': pin.get('environment', ''),
            'source_omissions': pin.get('source_omissions', []),
        }


def stock_selector(value):
    """Accept recipe keys, tags, source JKL names and exact retail titles."""
    selected = value.strip().lower()
    matches = [key for key, spec in STOCK_MAPS.items()
               if selected in {key, spec['tag'], spec['title'].lower(), spec['world'],
                               Path(spec['world']).name, Path(spec['world']).stem}]
    if len(matches) != 1:
        raise RecipeError('Unsupported MotS stock map: ' + value)
    return matches[0]


def output_name(key, target='retail'):
    if target not in TARGETS:
        raise RecipeError('Unknown target: ' + str(target))
    return 'reverse-' + STOCK_MAPS[key]['tag'] + ('-jkweb' if target == 'jkweb' else '') + '-v1.gob'


# Engine search folders for a bare resource name (sithMaterial: "mat;3do\\mat",
# sithModel: "3do"). Used only where one archive holds a basename twice.
SEARCH_FOLDERS = {'.mat': ('mat', '3do/mat'), '.3do': ('3do',)}


def resolve(catalog, name):
    """Catalog lookup that settles a same-archive duplicate the way the engine does."""
    if name not in catalog.ambiguous:
        return catalog.get(name)
    for folder in SEARCH_FOLDERS.get(Path(name).suffix, ()):
        for label, archive in catalog.order:
            path = folder + '/' + name
            if path in archive.entries:
                return label, path, archive
    raise RecipeError(f'Ambiguous resource basename: {name}')


def digest(data):
    return hashlib.sha256(data).hexdigest()


def crlf(value):
    """Legacy text resources use CRLF; bridge.text() removed the returns."""
    return value.replace('\n', '\r\n').encode('cp1252')


def number(value):
    result = ('%.6f' % value).rstrip('0').rstrip('.')
    return result if result not in ('', '-0') else '0'


def scalar_light(mono, red, green, blue, profile):
    """One Jedi Knight intensity from MotS's stored white and RGB samples.

    mono is the token MotS itself stores for unaccelerated display and is
    copied without change. luma and peak are derived from the displayed,
    clamped colour and therefore new numbers.
    """
    if profile == 'mono':
        float(mono)
        return mono
    channels = [min(1.0, max(0.0, float(item))) for item in (red, green, blue)]
    if profile == 'luma':
        return number(0.299 * channels[0] + 0.587 * channels[1] + 0.114 * channels[2])
    if profile == 'peak':
        return number(max(channels))
    raise RecipeError('Unknown light profile: ' + str(profile))


def reduce_surface_lighting(value, profile, keep_rgb=False):
    """Keep every pre-intensity token; write one intensity for each W,R,G,B group.

    keep_rgb keeps MotS's red, green and blue after it, so each corner stays four
    values: the profile's scalar where MotS stored white, then the original channels.
    Engines that read one value per corner from four-channel rows read the scalar.
    """
    start = re.search(r'^World surfaces\s+(\d+)\s*$', value, re.M | re.I)
    if not start:
        raise RecipeError('Missing surfaces')
    lines = value[start.end():].splitlines(keepends=True)
    wanted = int(start.group(1)); seen = 0; vertices = 0; changed = 0
    for index, line in enumerate(lines):
        if seen == wanted:
            break
        tokens = line.split('#', 1)[0].split()
        if not tokens or not re.fullmatch(r'\d+:', tokens[0]):
            continue
        if len(tokens) < 10 or int(tokens[0][:-1]) != seen:
            raise RecipeError('Malformed/nonsequential surface record')
        count = int(tokens[9]); prefix = 10 + count
        if len(tokens) != prefix + 4 * count:
            raise RecipeError('Recipe requires MotS four-channel surface lighting')
        if not all(re.fullmatch(r'-?\d+,-?\d+', token) for token in tokens[10:prefix]):
            raise RecipeError('Malformed surface vertex pair')
        samples = tokens[prefix:]
        lights = [scalar_light(*samples[i:i + 4], profile) for i in range(0, len(samples), 4)]
        changed += sum(float(light) != float(samples[4 * i]) for i, light in enumerate(lights))
        vertices += count
        if keep_rgb:
            lights = [token for i, light in enumerate(lights) for token in [light] + samples[4 * i + 1:4 * i + 4]]
        lines[index] = '\t'.join(tokens[:prefix] + lights) + '\n'
        seen += 1
    if seen != wanted:
        raise RecipeError('Truncated surfaces')
    return value[:start.end()] + ''.join(lines), {'surfaces': seen, 'vertices': vertices,
                                                   'differs_from_mono': changed}


def arch_section(value):
    """Split a world at its ARCHLIGHTING section and parse every record."""
    match = re.search(r'^Section:\s*ARCHLIGHTING[^\n]*\n', value, re.I | re.M)
    if not match:
        raise RecipeError('Missing ARCHLIGHTING section')
    body = value[match.end():]
    rows = [line.split('#', 1)[0].split() for line in body.splitlines()]
    rows = [row for row in rows if row]
    cursor = 0

    def take(*head):
        nonlocal cursor
        if cursor >= len(rows) or [word.lower() for word in rows[cursor][:len(head)]] != list(head):
            raise RecipeError('Malformed ARCHLIGHTING near ' + ' '.join(head))
        cursor += 1
        return rows[cursor - 1]

    declared = int(take('num', 'archobjects')[2])
    objects = []
    for index in range(declared):
        if int(take('archobject')[1]) != index:
            raise RecipeError('Nonsequential ARCH object')
        meshes = []
        for mesh in range(int(take('nummeshes:')[1])):
            if int(take('mesh')[1]) != mesh:
                raise RecipeError('Nonsequential ARCH mesh')
            samples = []
            for vertex in range(int(take('numvertices:')[1])):
                row = rows[cursor] if cursor < len(rows) else []
                if len(row) != 5 or row[0] != str(vertex) + ':':
                    raise RecipeError('Malformed ARCH vertex')
                for token in row[1:]:
                    float(token)
                samples.append(tuple(row[1:]))
                cursor += 1
            meshes.append(samples)
        objects.append(meshes)
    take('end')
    if cursor != len(rows):
        raise RecipeError('Unexpected content after ARCHLIGHTING')
    return value[:match.start()], value[match.start():], objects


# A trailing comment, if any, is kept with the row's closing whitespace.
VERTEX_ROW = re.compile(r'^(\s*)(\d+)(:\s*)([^\s#]+)(\s+)([^\s#]+)(\s+)([^\s#]+)(\s+)([^\s#]+)(\s*(?:#.*)?)$')


def model_vertices(value):
    """Strict stored-vertex scanner: geosets -> meshes -> [(line, match)]."""
    lines = value.split('\n')
    geosets = []; declared_geosets = None; expected_meshes = None; index = 0
    while index < len(lines):
        words = lines[index].split('#', 1)[0].split()
        head = [word.upper() for word in words]
        if head[:1] == ['SECTION:'] and head[1:2] == ['HIERARCHYDEF']:
            break
        if head[:1] == ['GEOSETS'] and len(head) == 2:
            declared_geosets = int(words[1])
        elif head[:1] == ['GEOSET'] and len(head) == 2:
            if int(words[1]) != len(geosets):
                raise RecipeError('Nonsequential model geoset')
            geosets.append([]); expected_meshes = None
        elif head[:1] == ['MESHES'] and len(head) == 2:
            expected_meshes = int(words[1])
        elif head[:1] == ['MESH'] and len(head) == 2:
            if not geosets or int(words[1]) != len(geosets[-1]):
                raise RecipeError('Nonsequential model mesh')
            geosets[-1].append(None)
        elif head[:1] == ['VERTICES'] and len(head) == 2:
            if not geosets or not geosets[-1] or geosets[-1][-1] is not None:
                raise RecipeError('Model vertices outside a mesh')
            rows = []
            for vertex in range(int(words[1])):
                index += 1
                while index < len(lines) and not lines[index].split('#', 1)[0].strip():
                    index += 1
                match = VERTEX_ROW.match(lines[index]) if index < len(lines) else None
                if not match or int(match.group(2)) != vertex:
                    raise RecipeError('Malformed model vertex row')
                for group in (4, 6, 8, 10):
                    float(match.group(group))
                rows.append((index, match))
            geosets[-1][-1] = rows
            if expected_meshes is not None and len(geosets[-1]) > expected_meshes:
                raise RecipeError('Model declares fewer meshes than it stores')
        index += 1
    if declared_geosets is None or declared_geosets != len(geosets) or not geosets:
        raise RecipeError('Model geoset count differs')
    if any(mesh is None for geoset in geosets for mesh in geoset):
        raise RecipeError('Model mesh without vertices')
    return lines, geosets


def arch_fits(geosets, record):
    """The engines' own admission rule: every level of detail uses the same
    ARCH mesh slots, and a lower level of detail may use a vertex prefix."""
    return (0 < len(geosets) <= 4 and all(len(geoset) <= len(record) for geoset in geosets)
            and all(len(record[slot]) >= len(mesh) for geoset in geosets
                    for slot, mesh in enumerate(geoset)))


def same_geometry(left, right):
    """Positions agree vertex for vertex, so an ARCH record addresses both."""
    _, a = model_vertices(left); _, b = model_vertices(right)
    return ([len(g) for g in a] == [len(g) for g in b] and all(
        len(m) == len(n) and all(tuple(float(x.group(i)) for i in (4, 6, 8)) ==
                                 tuple(float(y.group(i)) for i in (4, 6, 8))
                                 for (_, x), (_, y) in zip(m, n))
        for g, h in zip(a, b) for m, n in zip(g, h)))


def bake_model(value, record, profile):
    """Write one ARCH record into a model's stored vertex intensities.

    Only the intensity token of each admitted vertex row changes. Returns None
    when the engines themselves would not apply this record to this model.
    """
    lines, geosets = model_vertices(value)
    if not arch_fits(geosets, record):
        return None
    for geoset in geosets:
        for slot, mesh in enumerate(geoset):
            for vertex, (line, match) in enumerate(mesh):
                light = scalar_light(*record[slot][vertex], profile)
                lines[line] = ''.join(match.group(i) for i in range(1, 10)) + light + match.group(11)
    return '\n'.join(lines)


def template_rows(value):
    """Ordered name -> (parent, parameter text, whole row)."""
    result = {}
    for row in records(value, 'templates'):
        words = row.split(None, 2)
        if len(words) < 2:
            raise RecipeError('Malformed template')
        name = words[0].lower()
        if name in result:
            raise RecipeError('Duplicate template: ' + name)
        result[name] = (words[1].lower(), words[2] if len(words) > 2 else '', row)
    return result


def inherited(templates, name, field):
    seen = set()
    while name and name != 'none' and name not in seen:
        seen.add(name)
        if name not in templates:
            raise RecipeError('Undefined parent template: ' + name)
        parent, params, _ = templates[name]
        found = [value for key, value in TEMPLATE_PARAM.findall(params) if key.lower() == field]
        if found:
            return found[-1]
        name = parent
    return None


def native_templates(archives):
    """Ordered union of the retail Jedi Knight multiplayer template rows."""
    rows = {}
    for world in NATIVE_WORLDS:
        data = archives['jkmp'].read(world)
        if digest(data) != NATIVE_WORLD_SHA256[world]:
            raise RecipeError('Unexpected native Jedi Knight world: ' + world)
        for name, item in template_rows(text(data)).items():
            if name in rows:
                if rows[name][:2] != item[:2]:
                    raise RecipeError('Native Jedi Knight templates disagree: ' + name)
            else:
                rows[name] = item
    result = [item[2] for item in rows.values()]
    for row in SUPPLEMENTAL_TEMPLATES:
        name, parent = row.split()[:2]
        if name.lower() in rows or parent.lower() not in rows:
            raise RecipeError('Supplemental template does not fit the native set: ' + name)
        rows[name.lower()] = (parent.lower(), row.split(None, 2)[2], row)
        result.append(row)
    return result, rows


def cog_symbols(source):
    match = re.search(r'^\s*symbols\s*$(.*?)^\s*end\s*$', active_lines(source), re.M | re.I | re.S)
    if not match:
        raise RecipeError('COG symbols block not found')
    result = []
    for line in match.group(1).splitlines():
        words = line.split()
        if not words or words[0].lower() == 'message' or len(words) < 2:
            continue
        name, _, default = words[1].partition('=')
        result.append((words[0].lower(), name.lower(), default,
                       bool(re.search(r'\blocal\b', line, re.I))))
    return result


def apply_edits(value, edits):
    for edit in edits:
        if 'start' in edit:
            # A hash-checked span: the removed text is pinned, not copied here.
            first = value.find(edit['start'])
            last = value.find(edit['end'], first + 1) if first >= 0 else -1
            if (edit.get('count') != 1 or value.count(edit['start']) != 1 or first < 0 or last < 0
                    or last - first != edit['bytes']
                    or digest(value[first:last].encode('cp1252')) != edit['sha256']):
                raise RecipeError('Unexpected COG source for reviewed edit: ' + edit['reason'])
            value = value[:first] + edit['new'] + value[last:]
            continue
        if not edit.get('reason') or not edit.get('old') or edit.get('count', 0) < 1:
            raise RecipeError('A COG edit requires source text, positive count and reason')
        if value.count(edit['old']) != edit['count']:
            raise RecipeError('Unexpected COG source for reviewed edit: ' + edit['reason'])
        value = value.replace(edit['old'], edit['new'])
    return value


def uses_mots_only(source):
    code = active_lines(source).lower()
    return sorted(word for word in MOTS_ONLY_SYMBOLS if re.search(r'\b' + word + r'\b', code))


def recipe(archives, *, stock_map, light=DEFAULT_LIGHT, target='retail'):
    """Generate bytes in memory. Asset bytes never become part of tool source."""
    for key, expected in bridge.HASHES.items():
        if key not in archives or archives[key].sha256 != expected:
            raise RecipeError(f'Unsupported source hash for {key}')
    if light not in LIGHT_PROFILES:
        raise RecipeError('Unknown light profile: ' + str(light))
    if target not in TARGETS:
        raise RecipeError('Unknown target: ' + str(target))
    key = stock_selector(stock_map)
    spec = STOCK_MAPS[key]; tag = spec['tag']
    source = Catalog([(name, archives[name]) for name in SOURCE_ARCHIVES])
    source.order = [(name, archives[name]) for name in SOURCE_ARCHIVES]
    native = Catalog([(name, archives[name]) for name in NATIVE_ARCHIVES])
    world_path = spec['world']
    original_bytes = archives['motsmp'].read(world_path)
    if digest(original_bytes) != spec['sha256']:
        raise RecipeError('Unexpected stock world hash; requires separate semantic review')
    original = text(original_bytes)
    if not re.search(r'^Version\s+1\s*$', original, re.I | re.M):
        raise RecipeError('Unsupported source JKL version')
    scripts = {re.sub(r'^\d+:\s*', '', line).lower() for line in records(original, 'scripts')}
    if digest('\n'.join(sorted(scripts)).encode()) != spec['scripts_sha256']:
        raise RecipeError('Unexpected stock script set; requires separate semantic review')
    omissions = {rule['name']: rule for rule in spec['source_omissions']}

    mots = template_rows(original)
    native_rows, natives = native_templates(archives)
    for name, expected in SUPPLEMENTAL_SOURCES.items():
        if name in mots and ' '.join(mots[name][2].split()[1:]) != expected:
            raise RecipeError('Supplemental template source row changed: ' + name)

    # --- Which authored templates and scripts the converted world still uses.
    kept = {}                      # MotS name -> namespaced name, insertion ordered
    used_natives = Counter()
    carried = set()                # MotS scripts emitted under the namespace
    pending = deque()

    def bind(name, referrer):
        name = name.lower()
        if name in PICKUPS:
            if PICKUPS[name] not in natives:
                raise RecipeError('Pickup maps to an undefined Jedi Knight template: ' + name)
            used_natives[PICKUPS[name]] += 1
            return PICKUPS[name]
        if name not in mots:
            raise RecipeError(f'Undefined template {name} referenced by {referrer}')
        if name not in kept:
            kept[name] = PREFIX + name
            pending.append(name)
        return kept[name]

    def read_cog(name):
        if name in omissions:
            if name in source.by_name:
                raise RecipeError('Reviewed original omission unexpectedly resolved: ' + name)
            return None
        _, path, archive = source.get(name)
        return text(archive.read(path))

    def carry(name, referrer):
        name = name.lower()
        if name in carried:
            return
        carried.add(name)
        code = read_cog(name)
        if code is None:
            return
        if name in COG_EDITS:
            # Reviewed edits can name templates of their own; bind what the emitted script uses.
            code = apply_edits(code, COG_EDITS[name]['edits'])
        for kind, _, default, _ in cog_symbols(code):
            if kind == 'template' and default and default != '-1':
                bind(default, name)

    things = [row.split() for row in records(original, 'things')]
    for tokens in things:
        if len(tokens) < 11 or not re.fullmatch(r'\d+:', tokens[0]) or '=' in tokens[10]:
            raise RecipeError('Recipe requires MotS thing rows with a positional ARCH index')
        for token in tokens[3:9]:
            float(token)
        int(tokens[9]); int(tokens[10])
    cog_rows = [row.split() for row in records(original, 'cogs')]
    for tokens in cog_rows:
        carry(tokens[1], world_path)
        code = read_cog(tokens[1].lower())
        if code is None:
            continue
        exposed = [item for item in cog_symbols(code) if not item[3]]
        if len(tokens) - 2 > len(exposed):
            raise RecipeError(f'Too many COG placement arguments: {tokens[0]} {tokens[1]}')
        for (kind, _, _, _), value in zip(exposed, tokens[2:]):
            if kind == 'template' and value != '-1':
                bind(value, tokens[1])
    for tokens in things:
        bind(tokens[1], world_path)
    while pending:
        name = pending.popleft()
        parent, params, _ = mots[name]
        if parent != 'none':
            bind(parent, name)
        for field, value in TEMPLATE_PARAM.findall(params):
            if field.lower() in TEMPLATE_VALUE_FIELDS:
                bind(value, name)
            elif field.lower() == 'cog':
                carry(value, name)
    if carried != set(spec['environment'].split()):
        raise RecipeError('Unreviewed carried MotS script set: ' + ' '.join(sorted(carried)))
    for name, rule in SCRIPT_OMISSIONS.items():
        if rule['referrer'] in carried:
            omissions[name] = {'name': name, **rule}

    # --- Carried scripts: exact edits, then nothing MotS-only may remain.
    scripts_out = {}; cog_report = []
    for name in sorted(carried):
        code = read_cog(name)
        if code is None:
            continue
        _, path, archive = source.get(name)
        entry = {'name': name, 'source_sha256': digest(archive.read(path)), 'edits': []}
        rule = COG_EDITS.get(name)
        if rule:
            if entry['source_sha256'] != rule['sha256']:
                raise RecipeError('Unreviewed original COG hash: ' + name)
            code = apply_edits(code, rule['edits'])
            entry['edits'] = [dict(edit) for edit in rule['edits']]
        found = uses_mots_only(code)
        if found:
            raise RecipeError(f'Carried script {name} still uses MotS-only symbols: ' + ', '.join(found))
        defaults = {default.lower(): bind(default, name) for kind, _, default, _ in cog_symbols(code)
                    if kind == 'template' and default and default != '-1'}
        code = re.sub(r'(^\s*template\s+\w+\s*=\s*)([^\s]+)',
                      lambda m: m.group(1) + defaults.get(m.group(2).lower(), m.group(2)),
                      code, flags=re.M | re.I)
        if name in BEHAVIOR_NOTES:
            entry['behavior_note'] = BEHAVIOR_NOTES[name]
        scripts_out[name] = code
        cog_report.append(entry)
    if pending:
        raise RecipeError('Template set changed while adapting scripts')

    # --- ARCH lighting: read it, then either retain it or bake it.
    body, arch_text, arch_objects = arch_section(original)
    arch_used = Counter(int(tokens[10]) for tokens in things if int(tokens[10]) >= 0)
    if any(index >= len(arch_objects) for index in arch_used):
        raise RecipeError('Thing addresses a missing ARCH record')

    # --- Literal MotS dependency closure of what remains.
    kept_rows = {name: mots[name][2] for name in kept}
    seeds = set()
    for label in ('materials', 'colormaps'):
        seeds |= references('\n'.join(records(original, label)))
    sectors = re.search(r'^Section:\s*SECTORS.*?(?=^Section:)', original, re.I | re.M | re.S)
    if not sectors:
        raise RecipeError('Missing sectors')
    seeds |= references(sectors.group(0))
    seeds |= references('\n'.join(' '.join(tokens) for tokens in cog_rows))
    seeds |= references('\n'.join(kept_rows.values()))
    seeds |= set(carried)
    name_map = {}; resources = {}; inventory = []; accepted = []
    queue = deque((world_path, name) for name in sorted(seeds))
    for name, code in scripts_out.items():
        queue.extend(('cog/' + name, ref) for ref in sorted(references(code)))
    visited = set()
    while queue:
        referrer, name = queue.popleft()
        if name in visited:
            continue
        visited.add(name)
        renamed = PREFIX + name
        if len(renamed.encode('cp1252')) > NAME_LIMIT:
            raise RecipeError(f'Legacy resource identifier would exceed 31 bytes: {renamed}')
        if name in omissions:
            rule = omissions[name]
            if name in source.by_name or not rule.get('reason'):
                raise RecipeError('Reviewed original omission unexpectedly resolved: ' + name)
            name_map[name] = renamed
            accepted.append({'name': name, 'output_name': renamed, 'reason': rule['reason']})
            continue
        label, path, archive = resolve(source, name)
        if name.endswith('.cog') and name not in carried:
            raise RecipeError(f'Unreviewed source COG: {name} referenced by {referrer}')
        name_map[name] = renamed
        data = archive.read(path)
        inventory.append({'source_archive': label, 'source_path': path,
                          'source_sha256': digest(data), 'output_name': renamed})
        if name in source.ambiguous:
            inventory[-1]['engine_search_order'] = list(SEARCH_FOLDERS[Path(name).suffix])
        folder = path.rsplit('/', 1)[0]
        if Path(name).suffix in TEXT_EXTENSIONS:
            value = scripts_out[name] if name in scripts_out else text(data)
            resources[folder + '/' + renamed] = value
            queue.extend((path, ref) for ref in sorted(references(value)))
        else:
            resources[folder + '/' + renamed] = data
    if set(omissions) - set(name_map):
        raise RecipeError('Reviewed original omission was not used')

    def rename(value):
        return FILE_REF.sub(lambda m: name_map.get(m.group(1).lower(), m.group(1)), value)

    for path, value in list(resources.items()):
        if isinstance(value, str):
            resources[path] = rename(value)

    # --- The world. Rename authored references before any native row exists.
    world = rename(body)
    surface_colour = colour.surface_lights(world)
    corner_rgb = target == 'jkweb' and JKWEB_CORNER_RGB
    world, light_report = reduce_surface_lighting(world, light, keep_rgb=corner_rgb)

    # --- Colour: which indexed materials may carry a tinted 16-bit copy.
    master = records(world, 'colormaps')[0].split(':', 1)[1].split()[0].lower()
    cmp_path = next(path for path in resources if Path(path).name == master)
    palette, levels = colour.parse_cmp(resources[cmp_path])
    bright = colour.fullbright(palette, levels)
    material_rows = [row.split(':', 1)[1].split() for row in records(world, 'materials')]
    material_kind = {}

    def material_bytes(name):
        local = [path for path in resources if Path(path).name == name and Path(path).suffix == '.mat']
        if local:
            return resources[sorted(local, key=lambda item: item.count('/'))[0]]
        raise RecipeError('Material missing from the output: ' + name)

    def tintable(name):
        """Decoded cels, or None with the reason recorded."""
        if name not in material_kind:
            cels = colour.parse_mat(material_bytes(name))
            if cels is None:
                material_kind[name] = ('not_indexed_texture', None)
            elif colour.fullbright_share(cels, bright) >= colour.FULLBRIGHT_LIMIT:
                material_kind[name] = ('fullbright', None)
            else:
                material_kind[name] = ('tinted', cels)
        return material_kind[name]

    tint_uses = {}; surface_tints = {}; colour_report = Counter()
    for index, (material, flags, geometry, samples) in enumerate(surface_colour):
        if corner_rgb:
            break   # JKWeb draws the corners' own colour; no tinted copies.
        if material < 0 or geometry == 0 or flags & colour.SKY:
            continue
        steps = colour.chroma(samples)
        if steps is None:
            continue
        name = material_rows[material][0].lower()
        kind, _ = tintable(name)
        if kind != 'tinted':
            colour_report['coloured_surfaces_kept_indexed_' + kind] += 1
            continue
        tint_uses.setdefault(name, Counter())[steps] += 1
        surface_tints[index] = (name, steps)

    def clean(params):
        removed = []

        def visit(match):
            field, value = match.group(1), match.group(2)
            lowered = field.lower()
            if lowered in MOTS_ONLY_PARAMS:
                removed.append(lowered)
                return ''
            if lowered == 'type' and value.lower() not in bridge.VALID_THING_TYPES:
                raise RecipeError('Invalid template type enum: ' + value)
            if lowered == 'move' and value.lower() not in bridge.VALID_MOVE_TYPES:
                raise RecipeError('Invalid template move enum: ' + value)
            if lowered in TEMPLATE_VALUE_FIELDS:
                return field + '=' + bind(value, 'template')
            return match.group(0)
        return ' '.join(TEMPLATE_PARAM.sub(visit, params).split()), removed

    removed_params = Counter()
    renamed_templates = template_rows(world)
    new_templates = []
    for name in mots:
        if name not in kept:
            continue
        parent, params, _ = renamed_templates[name]
        params, removed = clean(params)
        removed_params.update(removed)
        row = [kept[name], 'none' if parent == 'none' else bind(parent, name)]
        new_templates.append(' '.join(row + ([params] if params else [])))
    if any(len(name) > NAME_LIMIT for name in kept.values()):
        raise RecipeError('Namespaced template exceeds 31 characters')
    if pending:
        raise RecipeError('Template rows reached a template outside the reviewed closure')
    output_templates = {**{name: natives[name][:2] for name in natives}}
    for row in new_templates:
        words = row.split(None, 2)
        output_templates[words[0]] = (words[1], words[2] if len(words) > 2 else '')

    def effective(name, field):
        seen = set()
        while name != 'none' and name not in seen:
            seen.add(name)
            parent, params = output_templates[name]
            found = [value for key, value in TEMPLATE_PARAM.findall(params) if key.lower() == field]
            if found:
                return found[-1]
            name = parent
        return None

    # --- Things: template binding, ARCH handling, MotS-only parameters.
    models = {}
    def model_text(name):
        """Model as the converted world will load it, with its provider."""
        if name not in models:
            if name.startswith(PREFIX) and ('3do/' + name) in resources:
                models[name] = (resources['3do/' + name], 'mots')
            else:
                _, path, archive = native.get(name)
                models[name] = (text(archive.read(path)), 'jk')
        return models[name]

    baked = {}; lit_templates = {}; lit_rows = []
    arch_report = Counter(); pickup_report = Counter(); new_things = []
    for tokens in things:
        source_template = tokens[1].lower()
        template = bind(source_template, world_path)
        if source_template in PICKUPS:
            pickup_report[source_template + ' -> ' + template] += 1
        index = int(tokens[10])
        params = []
        for token in tokens[11:]:
            field = token.split('=', 1)[0].lower()
            if '=' not in token:
                raise RecipeError('Unsupported thing parameter: ' + token)
            if field in MOTS_ONLY_PARAMS:
                removed_params[field] += 1
                continue
            params.append(token)
        keep_index = -1
        if index >= 0:
            arch_report['source_records_addressed'] += 1
            flags = next((token.split('=', 1)[1] for token in params
                          if token.lower().startswith('thingflags=')), None) or effective(template, 'thingflags') or '0'
            model = effective(template, 'model3d')
            record = arch_objects[index]
            reason = None
            if model is None:
                reason = 'no_model'
            else:
                value, provider = model_text(model.lower())
                _, geosets = model_vertices(value)
                if not arch_fits(geosets, record):
                    reason = 'record_does_not_fit_model'
                elif provider == 'jk':
                    authored = inherited(mots, source_template, 'model3d')
                    _, path, archive = resolve(source, authored.lower())
                    if not same_geometry(text(archive.read(path)), value):
                        reason = 'native_pickup_geometry_differs'
            if reason:
                arch_report['dropped_' + reason] += 1
            else:
                if target == 'jkweb':
                    # JKWeb draws this record in colour; other engines ignore it.
                    keep_index = index
                    arch_report['retained_indices'] += 1
                if not int(flags, 16) & LEVELGEO:
                    arch_report['not_baked_not_level_geometry'] += 1
                else:
                    # Level-geometry Things are what the engines light from ARCH.
                    # Store the same light in a model variant every engine reads.
                    value, provider = model_text(model.lower())
                    signature = (model.lower(), digest(json.dumps(
                        [[scalar_light(*sample, light) for sample in mesh] for mesh in record]).encode()))
                    if signature not in baked:
                        name = f'{PREFIX}{tag}_a{len(baked):03d}.3do'
                        if len(name) > NAME_LIMIT:
                            raise RecipeError('Baked model name exceeds 31 bytes: ' + name)
                        resources['3do/' + name] = bake_model(value, record, light)
                        baked[signature] = name
                    derived = (template, baked[signature])
                    if derived not in lit_templates:
                        name = f'{PREFIX}lit{len(lit_templates):03d}'
                        lit_templates[derived] = name
                        lit_rows.append(f'{name} {template} model3d={baked[signature]}')
                        output_templates[name] = (template, 'model3d=' + baked[signature])
                    template = lit_templates[derived]
                    arch_report['baked_placements'] += 1
        row = tokens[:1] + [template] + tokens[2:10]
        if target == 'jkweb':
            row.append(str(keep_index))
        new_things.append(rename(' '.join(row + params)))
    arch_report['baked_models'] = len(baked)

    # --- Colour: fold each material's tints, write the 16-bit copies, retarget.
    kept_tint = {name: colour.merge_tints(uses) for name, uses in tint_uses.items()}
    neutral = (colour.QUANT,) * 3
    variant_keys = sorted({(name, final) for name, table in kept_tint.items()
                           for final in table.values() if final != neutral})
    variants = {}; variant_rows = []
    authored_tiles = {row[0].lower(): row[1:] for row in material_rows}
    for number, (name, final) in enumerate(variant_keys):
        renamed = f'{PREFIX}{tag}_t{number:03d}.mat'
        if len(renamed) > NAME_LIMIT or number > 999:
            raise RecipeError('Tinted material name exceeds 31 bytes: ' + renamed)
        resources['mat/' + renamed] = colour.tint_mat(tintable(name)[1], palette, colour.factors(final))
        variants[(name, final)] = renamed
        variant_rows.append(' '.join([renamed] + authored_tiles.get(name, ['1', '1'])))
    first_variant = len(material_rows)
    variant_index = {key: first_variant + position for position, key in enumerate(variant_keys)}
    retarget = {}
    for index, (name, steps) in surface_tints.items():
        final = kept_tint[name][steps]
        if final != neutral:
            retarget[index] = variant_index[(name, final)]
    if retarget:
        world = colour.retarget_surfaces(world, retarget)
    shift = max([0.0] + [sum((a - b) ** 2 for a, b in zip(steps, final)) ** 0.5 / colour.QUANT
                         for table in kept_tint.values() for steps, final in table.items()])
    colour_report['tinted_surfaces'] = len(retarget)
    colour_report['tinted_materials'] = len(variants)
    arch_report['derived_templates'] = len(lit_templates)

    world = replace_block(world, 'things', new_things, int(block(world, 'things').group(2)))
    world = replace_block(world, 'templates', native_rows + new_templates + lit_rows)

    # --- World script rows: template arguments, then the instance budget.
    new_cogs = []
    for tokens, renamed_row in zip(cog_rows, records(world, 'cogs')):
        out = renamed_row.split()
        code = read_cog(tokens[1].lower())
        if code is not None:
            exposed = [item for item in cog_symbols(code) if not item[3]]
            for position, ((kind, _, _, _), value) in enumerate(zip(exposed, tokens[2:])):
                if kind == 'template' and value != '-1':
                    out[position + 2] = bind(value, tokens[1])
        new_cogs.append(' '.join(out))
    source_capacity = int(block(original, 'cogs').group(2))

    def bindings(rows):
        return sum(len(re.findall(r'\bcog\s*=', row, re.I)) for row in rows)
    required = len(new_cogs) + bindings(native_rows + new_templates + lit_rows) + bindings(new_things)
    cog_capacity = max(source_capacity + bindings(native_rows), required)
    world = replace_block(world, 'cogs', new_cogs, cog_capacity)

    # --- Native Jedi Knight dependencies of the native rows and inventory.
    native_queue = deque(sorted(references('\n'.join(native_rows)) |
                                references(text(archives['jkres'].read('misc/items.dat')))))
    native_seen = set(); native_imports = []
    while native_queue:
        name = native_queue.popleft()
        if name in native_seen:
            continue
        native_seen.add(name)
        label, path, archive = native.get(name)
        data = archive.read(path)
        if label == 'jkmp':
            resources[path] = data
            native_imports.append({'source_path': path, 'sha256': digest(data)})
        if Path(name).suffix in TEXT_EXTENSIONS:
            native_queue.extend(sorted(references(text(data)) - native_seen))

    # --- Tables. Materials keep every authored row because surfaces index it.
    carried_names = {Path(path).name for path in resources}
    omitted_names = {item['output_name'] for item in accepted}
    table_counts = {}
    for label in TABLES:
        extension = TABLE_EXTENSIONS[label]
        authored = records(world, label)
        declared = int(block(world, label).group(2))
        indexed = label != 'sounds'
        rows = []; listed = set()
        for row in authored:
            content = row.split(':', 1)[1].strip() if indexed else row
            name = content.split()[0].lower()
            if label != 'materials' and name not in carried_names and name not in omitted_names:
                continue
            if label == 'materials' and name not in carried_names:
                raise RecipeError('Authored material did not resolve: ' + name)
            rows.append(content); listed.add(name)
        if label == 'materials':
            # Tinted copies directly follow the authored rows that surfaces index.
            if len(rows) != first_variant:
                raise RecipeError('Material table changed before tinted rows')
            rows += variant_rows; listed |= {row.split()[0] for row in variant_rows}
        slack = max(0, declared - len(authored))
        extra = sorted(name for name in carried_names
                       if Path(name).suffix == extension and name not in listed)
        rows += [name + (' 1 1' if label == 'materials' else '') for name in extra]
        rows += [name + (' 1 1' if label == 'materials' else '')
                 for name in sorted(native_seen) if Path(name).suffix == extension]
        if indexed:
            rows = [f'{index}: {row}' for index, row in enumerate(rows)]
        world = replace_block(world, label, rows, len(rows) + slack)
        table_counts[label] = len(rows) + slack

    if re.search(r'^Section:\s*ARCHLIGHTING', world, re.I | re.M):
        raise RecipeError('Unexpected ARCH section in converted body')
    if target == 'jkweb':
        world = world.rstrip('\n') + '\n' + arch_text
    output_world = PREFIX + tag
    resources['jkl/' + output_world + '.jkl'] = world
    resources['episode.jk'] = episode(spec['title'], output_world, target)
    strings = [(output_world.upper(), spec['title'] + ' (MotS bridge prototype)')]
    mots_strings = text(archives['motssnd'].read('ui/jkstrings.uni'))
    for name in sorted(carried):
        if name in COG_STRINGS:
            key, value = COG_STRINGS[name]
            if not re.search(r'^\s*"' + key + r'"\s+0\s+"' + re.escape(value) + r'"\s*$', mots_strings, re.M):
                raise RecipeError('MotS string table no longer has ' + key)
            strings.append((key, value))
    resources['misc/cogstrings.uni'] = (f'MSGS {len(strings)}\n' + ''.join(
        f'"{key}" 0 "{value}"\n' for key, value in strings) + 'END\n')
    emitted = {path: crlf(value) if isinstance(value, str) else value for path, value in resources.items()}

    # --- Output closure against exactly what Jedi Knight will mount.
    output = Gob(build_gob(emitted))
    available = Catalog([('output', output)] + [(name, archives[name]) for name in NATIVE_ARCHIVES])
    resolved = {item['output_name'] for item in accepted} & available.by_name.keys()
    if resolved:
        raise RecipeError('Reviewed original omissions unexpectedly resolved: ' + ', '.join(sorted(resolved)))
    missing = []; unexpected = []
    for path in sorted(emitted):
        if Path(path).suffix in TEXT_EXTENSIONS:
            for ref in sorted(references(text(emitted[path]))):
                if ref in available.by_name:
                    available.get(ref)
                    continue
                item = {'source': path, 'reference': ref}
                if any(rule['output_name'] == ref for rule in accepted):
                    item['reviewed_original_omission'] = True
                else:
                    unexpected.append(item)
                missing.append(item)
    if unexpected:
        raise RecipeError('Output unresolved literal references: ' + json.dumps(unexpected))
    shadowed = sorted(path for path in emitted
                      if path not in ('episode.jk', 'misc/cogstrings.uni')
                      and (path in archives['jkres'].entries or path in archives['jksnd'].entries))
    if shadowed:
        raise RecipeError('Output would replace native Jedi Knight resources: ' + ', '.join(shadowed))

    manifest = {
        'recipe': 'mots-retail-' + tag + '-v1', 'revision': REVISION,
        'status': 'structurally-built-gameplay-unverified',
        'source_game': 'mots', 'target_game': 'jk', 'target': target,
        'inputs': {name: {'sha256': archive.sha256} for name, archive in archives.items()},
        'stock_world': world_path, 'episode_type': 2,
        'scene': {'surfaces': light_report['surfaces'], 'placed_things': len(new_things),
                  'native_templates': len(native_rows),
                  'namespaced_mots_templates': len(new_templates),
                  'baked_light_templates': len(lit_rows),
                  'source_templates_not_carried': len(mots) - len(kept)},
        'colour': {'method': ('MotS per-corner red, green and blue after the scalar, drawn by JKWeb'
                              if corner_rgb else 'tinted RGB565 material copies; indexed where fullbright or grey-lit'),
                   'chroma_steps': colour.QUANT, 'tints_per_material': colour.CAP,
                   'fullbright_share_limit': colour.FULLBRIGHT_LIMIT,
                   'largest_tint_shift': round(shift, 4),
                   **dict(sorted(colour_report.items())),
                   'copies': [{'output_name': variants[key], 'source': key[0],
                               'tint': [step / colour.QUANT for step in key[1]]} for key in variant_keys]},
        'lighting': {'profile': light, 'world_vertices': light_report['vertices'],
                     'world_vertices_differing_from_mono': light_report['differs_from_mono'],
                     'source_arch_records': len(arch_objects),
                     'arch_section': 'retained' if target == 'jkweb' else 'removed',
                     'arch': dict(sorted(arch_report.items()))},
        'pickups': dict(sorted(pickup_report.items())),
        'native_templates_bound': dict(sorted(used_natives.items())),
        'supplemental_native_templates': list(SUPPLEMENTAL_TEMPLATES),
        'removed_mots_only_parameters': dict(sorted(removed_params.items())),
        'tables': table_counts,
        'cog_instance_budget': {'source_capacity': source_capacity,
                                'added_native_bindings': bindings(native_rows),
                                'required_placed_instances': required,
                                'output_capacity': cog_capacity},
        'carried_scripts': cog_report,
        'explicit_behavior_omissions': [],
        'behavior_notes': {name: note for name, note in BEHAVIOR_NOTES.items() if name in carried},
        'native_runtime_dependency_count': len(native_seen),
        'native_episode_resource_imports': native_imports,
        'source_resource_graph': sorted(inventory, key=lambda item: item['source_path']),
        'literal_dependencies_unresolved': missing,
        'reviewed_source_omissions': accepted,
        'limitations': [
            'Jedi Knight gameplay and network behavior require runtime validation.',
            'Literal filename scanner cannot certify computed COG or template dependencies.',
            'Native Jedi Knight pickup, weapon and Force semantics apply.',
            'Retail JK.EXE has not loaded these outputs; engine limits are unverified.',
            'Only the selected hash-pinned map and archive revisions are accepted.',
        ] + ([] if corner_rgb else
             ['Tinted 16-bit materials are made for hardware-accelerated play; the 8-bit software renderer was not tested.']) + (
            ['Retains MotS ARCHLIGHTING and positional ARCH indices for JKWeb. Non-retail.']
             if target == 'jkweb' else []) + (
            ['Surface rows keep four values per corner (scalar, red, green, blue). JKWeb draws them in colour '
             'with its JK-level coloured surface light change; other JK-mode engines that read four-channel rows '
             'show the scalar. Retail JK.EXE reads one value per corner and at most 128 values per line, so these '
             'rows light it wrongly and the longest overrun it: never load this episode in retail JK.EXE.']
             if corner_rgb else []),
        'output': output.inventory(),
    }
    return output.data, manifest


def episode(title, world, target):
    label = 'MotS ' + title + (' - JKWeb bridge prototype' if target == 'jkweb' else ' - JK bridge prototype')
    return f'"{label}"\nTYPE 2\nSEQ 1\n10: 1 1 LEVEL {world}.jkl 0 0 10 10\nend\n'


_register()


# --- Independent structural verification -------------------------------------

def verify(archives, data, key, *, target='retail'):
    """Re-read a generated episode without trusting the recipe's own reports."""
    spec = STOCK_MAPS[stock_selector(key)]
    output = Gob(data)
    world_path = 'jkl/' + PREFIX + spec['tag'] + '.jkl'
    checks = {}

    def require(condition, message):
        if not condition:
            raise RecipeError('Verification: ' + message)

    require(set(path for path in output.entries if not path.startswith(('3do/', 'mat/', 'cog/', 'sound/', 'misc/', 'voice/')))
            == {world_path, 'episode.jk'}, 'unexpected top-level members')
    world = text(output.read(world_path))
    require(re.search(r'^Version\s+1\s*$', world, re.I | re.M), 'world version')
    # Every surface row holds exactly one scalar per corner.
    start = re.search(r'^World surfaces\s+(\d+)\s*$', world, re.M | re.I)
    rows = [line.split('#', 1)[0].split() for line in world[start.end():].splitlines()]
    rows = [row for row in rows if row and re.fullmatch(r'\d+:', row[0])][:int(start.group(1))]
    corner_rgb = target == 'jkweb' and JKWEB_CORNER_RGB
    per_corner = 4 if corner_rgb else 1
    require(len(rows) == int(start.group(1)) and all(len(row) == 10 + (1 + per_corner) * int(row[9]) for row in rows),
            'surfaces are not ' + ('four-channel' if corner_rgb else 'scalar') + ' Jedi Knight rows')
    checks['scalar_surfaces' if not corner_rgb else 'corner_rgb_surfaces'] = len(rows)
    # Thing rows: no positional ARCH index for retail; one integer for JKWeb.
    arch = re.search(r'^Section:\s*ARCHLIGHTING', world, re.I | re.M)
    things = [row.split() for row in records(world, 'things')]
    if target == 'retail':
        require(arch is None, 'retail output keeps an ARCHLIGHTING section')
        require(all(len(row) == 10 or '=' in row[10] for row in things), 'retail output keeps ARCH indices')
    else:
        require(arch is not None, 'JKWeb output lost ARCHLIGHTING')
        require(all(len(row) > 10 and re.fullmatch(r'-?\d+', row[10]) for row in things), 'JKWeb thing layout')
    params = Counter(field.lower() for row in things for field, _ in TEMPLATE_PARAM.findall(' '.join(row[10:])))
    templates = template_rows(world)
    params.update(field.lower() for _, item, _ in templates.values() for field, _ in TEMPLATE_PARAM.findall(item))
    require(not set(params) & MOTS_ONLY_PARAMS, 'MotS-only parameters remain')
    # Templates: every parent and template-valued field is defined.
    for name, (parent, item, _) in templates.items():
        require(parent == 'none' or parent in templates, 'undefined parent ' + parent)
        for field, value in TEMPLATE_PARAM.findall(item):
            if field.lower() in TEMPLATE_VALUE_FIELDS:
                require(value.lower() in templates or value.lower() in ('none', '-1'), 'undefined template value ' + value)
    require(all(row[1].lower() in templates for row in things), 'undefined placed template')
    checks['templates'] = len(templates)
    checks['placed_things'] = len(things)
    # Pickups and the player are Jedi Knight's own rows.
    natives = native_templates(archives)[1]
    for name in set(PICKUPS.values()):
        if name in templates:
            require(templates[name][:2] == natives[name][:2], 'pickup row differs from Jedi Knight: ' + name)
    require(not any(row[1].lower() in PICKUPS and PICKUPS[row[1].lower()] != row[1].lower() for row in things),
            'a MotS-only pickup is still placed')
    # Scripts: nothing MotS-only, and every literal reference resolves.
    available = Catalog([('output', output)] + [(name, archives[name]) for name in NATIVE_ARCHIVES])
    omitted = {PREFIX + name for name in [rule['name'] for rule in spec['source_omissions']]}
    omitted |= {PREFIX + name for name, rule in SCRIPT_OMISSIONS.items()
                if 'cog/' + PREFIX + rule['referrer'] in output.entries}
    unresolved = set()
    for path in sorted(output.entries):
        if Path(path).suffix in TEXT_EXTENSIONS:
            value = text(output.read(path))
            if path.endswith('.cog'):
                require(not uses_mots_only(value), 'MotS-only symbol in ' + path)
            for ref in references(value):
                if ref not in available.by_name:
                    unresolved.add(ref)
    require(unresolved <= omitted, 'unresolved references: ' + ', '.join(sorted(unresolved - omitted)))
    checks['reviewed_omissions_unresolved'] = sorted(unresolved)
    shadow = sorted(path for path in output.entries
                    if path not in ('episode.jk', 'misc/cogstrings.uni')
                    and any(path in archives[name].entries for name in NATIVE_ARCHIVES))
    require(not shadow, 'output replaces native Jedi Knight paths: ' + ', '.join(shadow))
    # Colour: tinted copies are 16-bit MATs that surfaces use; every surface's material exists.
    material_names = [row.split(':', 1)[1].split()[0].lower() for row in records(world, 'materials')]
    copies = [name for name in material_names if re.fullmatch(re.escape(PREFIX + spec['tag']) + r'_t\d{3}\.mat', name)]
    for name in copies:
        head = output.read('mat/' + name)[:28]
        require(head[:4] == b'MAT ' and int.from_bytes(head[24:28], 'little') == 16, 'tinted copy is not 16-bit: ' + name)
    used = Counter(int(row[1]) for row in rows)
    require(all(-1 <= index < len(material_names) for index in used), 'surface material out of range')
    require(all(used[material_names.index(name)] for name in copies), 'tinted copy no surface uses')
    checks['tinted_copies'] = len(copies)
    require(len({Path(path).name for path in output.entries}) == len(output.entries), 'duplicate basenames')
    require(all(len(Path(path).name.encode('cp1252')) <= NAME_LIMIT for path in output.entries
                if path not in ('episode.jk',)), 'resource name over 31 bytes')
    episode_text = text(output.read('episode.jk'))
    require(re.search(r'^TYPE\s+2\s*$', episode_text, re.M) and (PREFIX + spec['tag'] + '.jkl') in episode_text,
            'episode does not name the converted world')
    checks['members'] = len(output.entries)
    checks['status'] = 'structure-verified'
    return checks


# --- WBW workbench adapter --------------------------------------------------

def recipe_ids():
    return [key + suffix for key in STOCK_MAPS for suffix in ('', '-jkweb')]


def split_id(recipe_id):
    if recipe_id.endswith('-jkweb'):
        return recipe_id[:-len('-jkweb')], 'jkweb'
    return recipe_id, 'retail'


HOST_TEST = {
    'scope': ('OpenJKDF2-MotS-Fixes 855798b in JK mode, headless multiplayer host, 30 seconds: '
              'every world parsed through Things with no failed section.'),
    'status': 'host-tested',
    'full_gameplay': False,
    'note': ('Not run in retail JK.EXE. Host survival is separate from authored mechanics and two-peer play. '
             'The carbon freeze was played in singleplayer (freeze, frozen controls, lethal hit, thaw).'),
}
JKWEB_TEST = {
    'scope': ('JKWeb web-mp cdc4ee6 with 38a034f, "Draw a JK level\'s own colored surface light" (native Linux '
              'build, Mesa software GL), JK mode, singleplayer: all 16 worlds loaded; the spawn views of six '
              'matched the original MotS maps in JKWeb\'s MotS mode pixel for pixel, apart from swapped pickups.'),
    'status': 'loaded-with-pending-jkweb-change',
    'full_gameplay': False,
    'note': ('JKWeb without that change (a pull request to tristamus/OpenJKDF2 web-mp) draws these walls grey. '
             'JKWeb multiplayer between peers and the WebAssembly build are not tested.'),
}


def catalog_entries():
    rows = []
    for recipe_id in recipe_ids():
        key, target = split_id(recipe_id)
        spec = STOCK_MAPS[key]
        rows.append(dict(
            id=recipe_id, kind='reverse', source_game='mots', target_game='jk',
            title=spec['title'] + (' (JKWeb enhanced)' if target == 'jkweb' else ''),
            author='LucasArts', source_url='', archive_hint='', requires_archive=False,
            status='prototype' if target == 'jkweb' else 'supported',
            gameplay=['mp', 'jkweb'] if target == 'jkweb' else ['mp'],
            legacy_filenames=[output_name(key, target)], startup_overlay=None,
            summary=(('For JKWeb: keeps MotS\'s own per-corner wall colour and its coloured ARCH lighting. JKWeb '
                      'draws the walls in colour once it has its coloured surface light for JK levels. '
                      'Not for retail JK.EXE.') if target == 'jkweb' else
                     'Converts this original MotS multiplayer map to a Jedi Knight episode with Jedi Knight pickups, '
                     'baked MotS lighting and its coloured rooms, from your own JK and MotS installations.'),
            runtime_test=dict(HOST_TEST) if target == 'retail' else dict(JKWEB_TEST)))
    return rows


def recipe_details(recipe_id):
    key, target = split_id(recipe_id)
    spec = STOCK_MAPS[key]
    return dict(
        mode='mots-to-jk-v1', revision=REVISION, source_game='mots', target_game='jk', target=target,
        world=spec['world'], world_sha256=spec['sha256'], scripts_sha256=spec['scripts_sha256'],
        carried_scripts=spec['environment'].split(), source_omissions=spec['source_omissions'],
        script_omissions={name: rule for name, rule in SCRIPT_OMISSIONS.items()
                          if rule['referrer'] in spec['environment'].split()},
        cog_edits={name: rule for name, rule in COG_EDITS.items() if name in spec['environment'].split()},
        cog_strings={name: value for name, value in COG_STRINGS.items() if name in spec['environment'].split()},
        pickups=PICKUPS, supplemental_native_templates=list(SUPPLEMENTAL_TEMPLATES),
        native_template_worlds=NATIVE_WORLD_SHA256, removed_parameters=sorted(MOTS_ONLY_PARAMS),
        light_profile=DEFAULT_LIGHT,
        lighting=('World corners take the brightest clamped MotS RGB channel (peak). Level-geometry ARCH records are stored as per-placement '
                  'model copies. ' + ('ARCHLIGHTING and positional indices are kept for JKWeb colour.'
                                      if target == 'jkweb' else 'ARCHLIGHTING is removed.')),
        colour=(dict(method='MotS per-corner red, green and blue kept after the scalar in each surface row, '
                            'drawn by JKWeb with its coloured surface light for JK levels; no tinted materials',
                     retail_jk_exe='never: retail reads one value per corner and at most 128 values per line')
                if target == 'jkweb' and JKWEB_CORNER_RGB else
                dict(method='Tinted RGB565 copies of indexed world materials, by surface light chroma',
                     chroma_steps=colour.QUANT, tints_per_material=colour.CAP,
                     fullbright_share_limit=colour.FULLBRIGHT_LIMIT,
                     kept_indexed='fullbright lamps and panels, grey-lit surfaces, sky, unlit modes')),
        behavior_notes={name: note for name, note in BEHAVIOR_NOTES.items() if name in spec['environment'].split()})


def original_hashes(recipe_id):
    return set()


def readme(spec, target, filename):
    if target == 'jkweb' and JKWEB_CORNER_RGB:
        place = [f'Copy {filename} into the Episode folder of the Jedi Knight folder you open in JKWeb,',
                 f'or of OpenJKDF2 in JK mode, and choose "MotS {spec["title"]}" in multiplayer.',
                 'Every peer needs the same file. Keep one copy per folder.']
    else:
        place = [f'Copy {filename} into the Episode folder of Jedi Knight (or OpenJKDF2 in JK mode) and choose',
                 f'"MotS {spec["title"]}" in multiplayer. Every peer needs the same file. Keep one copy per folder.']
    lines = [f'{spec["title"]} - Mysteries of the Sith multiplayer map converted for Jedi Knight',
             '',
             *place,
             '',
             'Pickups and the player are Jedi Knight natives. MotS-only weapons became their nearest Jedi Knight',
             'equivalents; the manifest lists every placement and edit.']
    if target == 'jkweb' and JKWEB_CORNER_RGB:
        lines += ['',
                  'JKWeb enhanced: the walls keep MotS\'s own red, green and blue light at every corner, and placed',
                  'models keep MotS\'s coloured ARCH lighting. JKWeb draws both in colour once it has its coloured',
                  'surface light for JK levels; other OpenJKDF2 builds show the same light in grey.',
                  'For JKWeb and OpenJKDF2 only: retail JK.EXE cannot read these light rows. Use the retail recipe there.']
    else:
        lines += ['', 'Light keeps the brightness of MotS\'s coloured light (its brightest channel). Coloured rooms keep',
                  'their colour through tinted 16-bit copies of their textures, so play with 3D acceleration on; lamps,',
                  'panels and grey-lit walls keep their original textures.']
        if target == 'jkweb':
            lines += ['', 'JKWeb enhanced: this episode also carries MotS coloured ARCH lighting, which JKWeb draws in',
                      'colour on placed models. Other engines should ignore it and show the baked light.']
    lines += ['', 'The carbon-freeze chamber freezes players with a script written for Jedi Knight.',
              '', 'Generated locally by World Between Worlds from your own game files. Do not redistribute.']
    return '\n'.join(lines) + '\n'


def build_to_directory(archives, original_path, stage, recipe_id):
    key, target = split_id(recipe_id)
    spec = STOCK_MAPS[key]
    data, manifest = recipe(archives, stock_map=key, light=DEFAULT_LIGHT, target=target)
    checks = verify(archives, data, key, target=target)
    filename = output_name(key, target)
    path = Path(stage) / filename
    with path.open('xb') as out:
        out.write(data)
    if Gob.open(path).data != data:
        raise ArchiveError('Post-write archive verification failed')
    manifest_name = Path(filename).with_suffix('.manifest.json').name
    with (Path(stage) / manifest_name).open('x', encoding='utf-8') as out:
        json.dump(manifest, out, indent=2)
    (Path(stage) / 'README.txt').write_text(readme(spec, target, filename), encoding='utf-8')
    return dict(filename=filename, manifest_filename=manifest_name, verification=checks, startup_overlay=None)


# --- Command line -----------------------------------------------------------

def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest='command', required=True)
    sub.add_parser('list', help='List the reviewed MotS multiplayer maps')
    convert = sub.add_parser('convert-mots-stock', help='Convert stock MotS multiplayer maps to Jedi Knight episodes')
    convert.add_argument('--baselines', type=Path, help='Optional legacy lab layout')
    convert.add_argument('--jk-root', type=Path, help='Owned Jedi Knight installation directory')
    convert.add_argument('--mots-root', type=Path, help='Owned Mysteries of the Sith installation directory')
    selection = convert.add_mutually_exclusive_group(required=True)
    selection.add_argument('--map', type=stock_selector, help='Recipe key, tag, title or source JKL')
    selection.add_argument('--all', action='store_true', help='Every map; --output names a directory')
    convert.add_argument('--light', choices=LIGHT_PROFILES, default=DEFAULT_LIGHT,
                         help='peak: brightest clamped RGB channel (default); luma: luminance of the RGB look; mono: MotS white channel')
    convert.add_argument('--jkweb', action='store_true',
                         help="Keep MotS's per-corner colour and coloured ARCH lighting for JKWeb (non-retail; "
                              "JKWeb draws the walls in colour with its coloured surface light for JK levels)")
    convert.add_argument('--output', type=Path, required=True)
    args = parser.parse_args(argv)
    if args.command == 'list':
        print(json.dumps([{'key': key, 'tag': spec['tag'], 'title': spec['title'], 'world': spec['world']}
                          for key, spec in STOCK_MAPS.items()], indent=2))
        return
    target = 'jkweb' if args.jkweb else 'retail'
    selected = list(STOCK_MAPS) if args.all else [args.map]
    paths = [args.output / output_name(key, target) if args.all else args.output for key in selected]
    for path in paths:
        bridge.check_output_path(path)
    archives = bridge.pinned_archives(args.baselines, jk_root=args.jk_root, mots_root=args.mots_root)
    candidates = []
    for key in selected:
        data, manifest = recipe(archives, stock_map=key, light=args.light, target=target)
        manifest['verification'] = verify(archives, data, key, target=target)
        candidates.append((data, manifest))
    results = [bridge.write_candidate(path, data, manifest) for path, (data, manifest) in zip(paths, candidates)]
    print(json.dumps(results if args.all else results[0], indent=2))


if __name__ == '__main__':
    try:
        main()
    except (RecipeError, ArchiveError, OSError, ValueError) as exc:
        import sys
        print(f'error: {exc}', file=sys.stderr)
        raise SystemExit(1)
