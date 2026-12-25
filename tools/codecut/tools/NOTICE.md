# FFmpeg in this folder

`ffmpeg.exe` (Windows) and `ffmpeg` (in Lumen's Linux packages and in the Mac app) are **FFmpeg**, a program of its own that CodeCut, CodeFilm and CodeTools start from the command line. It is not part of Lumen's code and is not linked into it.

- Copyright (c) 2000-2026 the FFmpeg developers. Website: https://ffmpeg.org
- **Licence: GNU General Public License, version 3 or later** (the Windows and Linux builds are made with `--enable-gpl --enable-version3`; the Mac build, made with `--enable-gpl`, is under version 2 or later, and version 3 is the one it is passed on under here). The full text is in [COPYING.GPLv3.txt](COPYING.GPLv3.txt), next to the program. There is no warranty.
- It was not changed by us. In the Mac app it only carries the app's own signature.

| | Windows | Linux | Mac |
|---|---|---|---|
| Version | 7.1 essentials build by Gyan Doshi (www.gyan.dev) | 9.0.2 build by BtbN (github.com/BtbN/FFmpeg-Builds, autobuild-2026-09-30-13-08) | 9.0 build for Apple's chips by OSXExperts.NET (www.osxexperts.net) |
| Came in | the `imageio-ffmpeg` wheel (its own wrapper is BSD 2-Clause: `IMAGEIO_FFMPEG_LICENSE.txt`) | the same (0.8.2) | the same (0.8.2) |
| Parts inside | x264, x265, xvid, vid.stab (GPL), libaom, libvpx, libmp3lame, libass, FreeType, HarfBuzz, zimg and others, each under a licence that may be combined with GPL v3. `ffmpeg -version` lists them | the same kind | the same kind; also SVT-AV1, VVenC, Kvazaar, VMAF |

## The source code

GPL v3, section 6, asks whoever passes the program on to say where its complete source can be had:

- FFmpeg 7.1: https://ffmpeg.org/releases/ffmpeg-7.1.tar.xz — and 9.0.2: https://ffmpeg.org/releases/ffmpeg-9.0.2.tar.xz (the Linux build also has the next 17 changes of that branch: https://github.com/FFmpeg/FFmpeg/commit/2a571b6068) — and 9.0: https://ffmpeg.org/releases/ffmpeg-9.0.tar.xz
- The Windows build, its settings and the versions of every library in it: https://www.gyan.dev/ffmpeg/builds/ and https://github.com/GyanD/codexffmpeg/releases/tag/7.1
- The Linux build, its settings and the versions of every library in it: https://github.com/BtbN/FFmpeg-Builds/tree/autobuild-2026-09-30-13-08
- The Mac build: https://www.osxexperts.net/ (`ffmpeg -version` shows its settings)

**When you publish a package that contains this program**, keep this file and `COPYING.GPLv3.txt` in it, and keep the source reachable for as long as the package can be downloaded. The simplest sure way is to attach the three `ffmpeg-*.tar.xz` files to the same release page.

## Without it

Delete the program and set `CODECUT_FFMPEG` to another FFmpeg (for example an LGPL build), or have one on PATH.

## Films made with it

The GPL covers the program, not what it makes: your films are yours. H.264 and AAC are covered by patents in some countries. Making and showing your own films needs nothing; a business that charges viewers for H.264 video on a large scale should look at Via LA's terms.
