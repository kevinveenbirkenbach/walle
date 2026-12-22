# 004 - Old games on the projector

A household owns old games and its own safety copies of them, and a projector that is free in the evening. Somebody picks up a gamepad, tells walle "games", and a menu with big pictures shows their own games. At the end of the evening walle knows who won.

> Draft. The comparison is being tested; open cells say so.

## What was compared

| Candidate | Debian 13 arm64 on a Pi 5 | Updates | Install | What breaks |
| --- | --- | --- | --- | --- |
| [RetroPie](https://github.com/RetroPie/RetroPie-Setup) | The script accepts Debian 13. A maintainer wrote on 2026-10-19: ["Trixie support is still beta"](https://github.com/RetroPie/RetroPie-Setup/issues/4241). | Its own menu, one package at a time | Ready-made packages exist up to Debian 12 only ([system.sh](https://github.com/RetroPie/RetroPie-Setup/blob/master/scriptmodules/system.sh)); on Debian 13 everything is compiled. Build time: in test. | In test |
| [ES-DE 3.5.0](https://gitlab.com/es-de/emulationstation-de) with [RetroArch](https://packages.debian.org/trixie/retroarch) | Official arm64 AppImage; RetroArch 1.20.0 and the cores are Debian packages for arm64. | `apt` for RetroArch and cores, a new pinned version for ES-DE | No compile. Time: in test. | ES-DE needs `MESA_GL_VERSION_OVERRIDE=3.3` on a Pi ([user guide](https://gitlab.com/es-de/emulationstation-de/-/blob/v3.5.0/USERGUIDE.md)) |
| [Batocera](https://github.com/batocera-linux/batocera.linux), [Lakka](https://github.com/libretro/Lakka-LibreELEC), Recalbox | Whole systems. They would replace walle. | n/a | n/a | Out |

## Facts that were checked

- Issue 4241 of RetroPie-Setup is about one emulator, Dolphin, that does not compile on Debian 13. It is closed. The sentence about beta support stands in its comments.
- The ES-DE arm64 AppImage of 3.5.0 is 132 MB. Its md5 matches the [release manifest](https://gitlab.com/es-de/emulationstation-de/-/blob/master/latest_release.json).
- `devices.hotplug` of the role `svc-virt-incus` exists on the branch `feature/walle` of the owner's fork of core, not yet in core itself.
