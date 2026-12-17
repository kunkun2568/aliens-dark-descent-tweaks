# {{TITLE_EN}}

A pack of 12 small gameplay tweaks for *Aliens: Dark Descent*. Each mod is one folder with three files; install any number of them.

Fan-made and free. Not official, not affiliated with Focus Entertainment or Tindalos Interactive.

## What you need

- Aliens: Dark Descent on Steam (App ID 1150440), build **21779086** (shown as "Build 125579" at the bottom of the main menu).
- Windows 10 or 11.

After a game patch the mods may stop working. Check the build number before you report a problem.

## Install

Close the game first.

1. Unpack this archive.
2. In Steam: Library, right-click the game, Manage, Browse local files. The folder that opens holds `ASF`, `Engine` and the game's exe.
3. Copy the `ASF` folder from this package into it and let Windows merge the folders. If Steam lives in `Program Files`, Windows asks for permission.

That is all. The mods are the `zMod...` folders that end up in `ASF\Content\Paks\`. Start the game and load a save made on the Otago (the base between missions).

## Uninstall

Delete the `zMod...` folders inside `<game folder>\ASF\Content\Paks\`. The original game files are never changed.

## The mods

| Folder | What it changes | Vanilla, then with the mod |
| --- | --- | --- |
| zModCarryX2 | Carrying capacity | Ammo clips per marine 1, then 2. Pouches upgrade gives +1, then +2 medkits and tools |
| zModPerksX2 | Perks and upgrades | Additive bonuses at 3x vanilla (see below) |
| zModLevelFast | Leveling | XP needed for levels 2 to 15: 6 to 19, then 3 to 10 |
| zModKillRewards | Kill rewards | Command points per kill: Drone 0.1, then 0.25; Runner 0.15, then 0.3; Facehugger 0.05, then 0.1; Crusher and Praetorian 1, then 2; Queen 2, then 4. XP: Crusher and Praetorian 1, then 2; Queen 2, then 4 |
| zModFastActions | Interactions | 63 interactions take half the time: hacking a terminal 30, then 15 s; searching a crate 7.5, then 3.75 s; welding a door 5, then 2.5 s; first aid 8, then 4 s |
| zModResearchFast | Research | Every research project takes 2 days instead of 4 |
| zModTechX2 | Xenotech | Chitin Kevlar plates armour +1, then +2; XenoZip health +1, then +2; pheromone mines 6, then 12; stasis grenade duration 5, then 10 s; extraction device 1, then 2; advanced sample extractor drop bonus 5, then 10 and gathering bonus 0.5, then 1 |
| zModShowHiddenTech | Xenotech | Shows the hidden research "Aerial Xeno Toxin". Its unlock condition (infestation level above 1) is unchanged |
| zModDroneSentryUp20 | Tactical drone and sentry guns | Life, speed, magazine, range, critical and dismember chance raised by 20%. Sentry gun damage is unchanged |
| zModSniperFast | M42A3 sniper rifle | Precision Shot delay 1 s, then 0.2 s; damage 5 to 15, then 10 to 30; reload 3 s, then 1.5 s |
| zModTrackerRange | Deployable motion tracker | Detection range 6000, then 9000 |
| zModView | Camera and flashlight | Camera zooms out 1.5x (indoor 2000, then 3000; outdoor 3000, then 4500); flashlight angle 55, then 359 degrees |

Perks in zModPerksX2, vanilla then with the mod:

| Perk or upgrade | Vanilla | With the mod |
| --- | --- | --- |
| Hardened armour, levels 1 / 2 / 3 | +1 / +2 / +3 | +3 / +6 / +9 |
| Bold bravery, levels 2 / 3 | +10 / +15 | +30 / +45 |
| Dead Eye critical chance, levels 1 / 3 | +12.5% / +37.5% | +37.5% / +87.5% |
| Sharp Shooter accuracy, levels 1 / 3 | +5 / +15 | +15 / +45 |
| Strong carrying capacity, levels 2 / 3 | +2 / +3 | +6 / +9 |
| Avenger retribution, levels 1 / 2 / 3 | 5 / 10 / 15 | 15 / 30 / 45 |
| Looter materials, levels 1 / 2 / 3 | +10% / +20% / +30% | +30% / +60% / +90% |
| Charismatic bravery | +10 | +30 |
| Radio Backpack, squad max command points | +1 | +3 |
| Aiming Sight accuracy | +5 | +15 |
| BoneBreaker | +1 | +3 |
| Honour Ribbons bravery | +5 | +15 |
| Tracking System accuracy | +10 | +30 |

Each folder is one independent mod. They do not need each other, and no two of them edit the same game file. `CHANGES.md` lists every changed value next to its original.

## Good to know

- The author played two days with all twelve mods installed: no crashes, no bugs.
- After installing or removing mods, load a save made on the Otago (the base between missions), and keep a backup of your saves.
- **zModLevelFast**: start a new campaign with it. In a campaign that began without it, a marine can jump several levels at once without the promotion screens, and ends up without a class.
- Another mod that edits the same game file as one of these will conflict with that one.
- When the game gets a patch, the mods may stop working. Check the game build before you report a problem.
- **zModPerksX2**: the folder name says X2, the values are 3x vanilla.
- **zModDroneSentryUp20** leaves sentry gun damage alone, because the enemy sentry guns use the same damage data.

## What is in this package

| Path | What it is |
| --- | --- |
| `ASF\Content\Paks\zMod...\` | the 12 mods, 3 files each |
| `CHANGES.md` | every changed value, with its original |
| `README.md`, `README_zh-CN.md` | this text in English and Chinese |

## Credit and disclosure

Made by Tianzhu. The values were chosen by the author. The tools that patch the game data, and this text, were written with the help of an AI coding assistant.
{{GITHUB_LINE}}
