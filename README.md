# Gameplay Tweaks Pack for Aliens: Dark Descent

Source of a pack of 12 gameplay tweaks for *Aliens: Dark Descent* (Steam). Each mod changes a handful of numbers in the game's data. The tools in this repository read the data from **your own** installation, change only those bytes and pack the result the way the game packs its own files.

**Players: you do not need this repository.** Nothing downloadable lives here. Take the ready-made package from [the mod's Nexus Mods page](https://www.nexusmods.com/aliensdarkdescent/mods/98) (in the Aliens: Dark Descent section you can also search for "Qianghua" or "Gameplay Tweaks Pack"; Nexus search looks at mod names only and has no Chinese), unpack it and copy the `ASF` folder into the game folder. Step by step: `installer/README.md`.

中文：玩家不用下载这个仓库。到 N 网（Nexus Mods）的《异形：黑暗之门》分区，直接打开 [强化包页面](https://www.nexusmods.com/aliensdarkdescent/mods/98)，或在搜索框里搜 `Qianghua` / `Gameplay Tweaks Pack`（N 网搜索只匹配模组名，只认英文和拼音，中文搜不到），下载压缩包，解压后把 `ASF` 文件夹复制进游戏目录。图文步骤见 `installer/README_zh-CN.md`。

## The mods

| Folder | What it changes |
| --- | --- |
| zModCarryX2 | Ammo clips per marine 1 to 2; Pouches upgrade +1 to +2 |
| zModPerksX2 | Perk and upgrade bonuses at 3x vanilla (the folder name kept its old X2) |
| zModLevelFast | About half the XP needed per level |
| zModKillRewards | More command points and XP per kill |
| zModFastActions | 63 interactions take half the time |
| zModResearchFast | Research takes 2 days instead of 4 |
| zModTechX2 | Xenotech effects doubled |
| zModShowHiddenTech | Shows the hidden "Aerial Xeno Toxin" research |
| zModDroneSentryUp20 | Tactical drone and sentry gun stats +20%, damage unchanged |
| zModSniperFast | Sniper rifle: faster Precision Shot, more damage, faster reload |
| zModTrackerRange | Deployable motion tracker range 6000 to 9000 |
| zModView | Camera zooms out further; 359-degree flashlight |

Every value with its original is in the package's `CHANGES.md`; `installer/README.md` also lists the perks one by one.

## How it works

- `specs/*.json`: one file per mod, listing the asset, the property and the new value.
- `tools/build_mod.py`: for each asset it takes the game's own data chunk, replaces only the bytes of the changed values, writes the container header the way the game writes its own, and runs five offline checks (read-back, `retoc verify`, store entries equal to the game's, conversion back to an asset, different from vanilla).
- `tools/verify_mod.py`: compares a built package with the game's files byte by byte.
- No game data is stored in this repository.

Packages made with `retoc to-zen` are not loaded by this game. The reason is written at the top of `tools/native_store.py`.

## Build it yourself

You need Windows 10 or 11, Python 3.10 or newer, [retoc](https://github.com/trumank/retoc/releases) 0.1.5, and the game (Steam build 21779086). In a command prompt:

```bat
git clone <this repository> zmods
cd zmods
set ADD_GAME_DIR=C:\Program Files (x86)\Steam\steamapps\common\AliensDarkDescent
set RETOC=C:\Tools\retoc\retoc.exe

rem 1. Read the game data (retoc takes one filter at a time, so two runs)
%RETOC% to-legacy "%ADD_GAME_DIR%\ASF\Content\Paks" runtime\extract\data -f "Blueprint/Data/" --version UE4_27 --no-shaders --no-script-objects
%RETOC% to-legacy "%ADD_GAME_DIR%\ASF\Content\Paks" runtime\extract\data -f "Blueprint/Effect/" --version UE4_27 --no-shaders --no-script-objects

rem 2. Build every mod into dist\
python tools\build_mod.py specs

rem 3. Check them against the game
python tools\verify_mod.py
python tools\native_store_selftest.py

rem 4. Put them into your game: adds Paks\zMod...\ folders, touches nothing else
python tools\install_mod.py install --all

rem 5. Make the zip for other people (goes to release\)
python tools\build_release.py
```

`ADD_GAME_DIR` and `RETOC` can also go into the one-line text files `tools\local.gamepath` and `tools\local.retoc` (git ignores them). If your game build is not 21779086, expect differences: the tools read the game as it is on your disk.

## Change numbers yourself

- `python tools\uasset_probe.py values runtime\extract\data > runtime\editable-values.tsv` lists every value in the extracted data that can be changed in place: asset, property, type, current value.
- `python tools\uasset_probe.py dump <file.uasset> --all` shows one asset with all of its properties.
- Write a spec in the style of `specs\zModTrackerRange.json`, build it, verify it, then test it in the game.
- Only same-type, same-size replacements work: a new field, a new asset or a longer text needs the real editor route (see below).
- Two mods that change the same game file cannot be installed together.
- If you change `uasset_probe.py`, run `python tools\regress.py`. It compares against a baseline that you create once with `--update`.

## Test in the game

A package that mounts is not necessarily loaded. Packages that mount fine have made saves unusable and hung new games at 0%. After building, load a save made on the Otago with the package installed and look at the number you changed. One known trap: the XP table mod misbehaves in a campaign that was started without it (marines jump levels without the promotion screens), so start a new campaign.

## Another route

The community's usual way is ZenTools-UE4, uAssetGUI and Unreal Engine 4.27.2's own packer with a reference project. It can add fields and assets, which these tools cannot. Guide: [How to Actually Mod Aliens: Dark Descent](https://forums.nexusmods.com/topic/13496923-how-to-actually-mod-aliens-dark-descent/).

## Layout

| Path | What it is |
| --- | --- |
| `specs\` | one spec per mod |
| `tools\` | build, verify, install, export tools and the asset parser |
| `installer\` | the two readmes that go into the package |
| `release.json` | version, order and titles used by `tools\build_release.py` |
| `dist\`, `runtime\`, `release\` | build output, not in the repository |

## License

The tools and specs in this repository are under the MIT license (see `LICENSE`). The package built from them contains modified game data, which belongs to the game's publisher and is not covered by this license.

## Credit and disclosure

Made by Tianzhu. The values were chosen by the author. The tools and these texts were written with the help of an AI coding assistant.

## Disclaimer

This is an unofficial fan project and is not affiliated with or endorsed by the game's developer or publisher. The tools and specifications are provided "as is", without warranty of any kind, express or implied. Use them at your own risk: back up your game files and saves before use. Game updates may break the tools or mods.
