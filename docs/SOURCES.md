# Source and dependency notes

## Blood components

- [Blood](https://github.com/anomalyco/blood) compiler 0.0.28 built the native library for x86-64 Linux with Clang 19. Compiler release archive SHA-256 is `6722f48ec0407017595c0539682077132385607710f1657e3766884a6483365b`. Blood is pre-alpha. Rebuild and run the tests before changing versions.
- [Blood P2P](https://github.com/anomalyco/blood-p2p/tree/42208d502f3561cc0ec2c1cce0a30532cef41590) provides the vendored `pkg/p2p_core/types.blood` from commit `42208d502f3561cc0ec2c1cce0a30532cef41590`. The local package manifest builds just that self-contained file. The engine calls `mc_demux` and `mc_seq16_lt`. The full peer relay, pairing, TURN and data-channel stack are not bundled. Browser voice uses aiortc.
- [Blood Browser](https://github.com/context-dot-dev/blood-browser) 0.1.14 was used for the unauthenticated rendered-page check. To repeat it, install `@context-dot-dev/blood-browser@0.1.14` from npm, ensure its executable is on PATH, and run the provided test. It is a test tool and not a runtime dependency.

## Other dependencies

Python versions are locked in requirements.lock. The delivery build used Debian 13, CPython 3.13, PyInstaller 6.22.3, aiohttp, aiortc and PyAV. The source also runs with CPython 3.12. Python 3.13 uses audioop-lts. The compiled distribution includes software from those projects and their dependencies. The runtime's shared libraries are dynamically loaded and can be replaced when rebuilding. Retain the attribution material under legal/. Frontend assets use a subset of Lucide 1.98.0 icons and Inter from @fontsource-variable/inter 6.0.2. The deployed sample panel contains its own copies of the frontend license files.

- [aiortc](https://github.com/aiortc/aiortc), [aiohttp](https://github.com/aio-libs/aiohttp), [PyAV](https://github.com/PyAV-Org/PyAV), [PyAV wheel builds](https://github.com/PyAV-Org/pyav-ffmpeg), [FFmpeg](https://ffmpeg.org/download.html), [PyInstaller](https://github.com/pyinstaller/pyinstaller), [CPython](https://github.com/python/cpython)
- [RFC 3261](https://www.rfc-editor.org/rfc/rfc3261), [RFC 8760](https://www.rfc-editor.org/rfc/rfc8760), [RTP audio profile](https://www.rfc-editor.org/rfc/rfc3551)
- [OpenAI Realtime Translation](https://developers.openai.com/api/docs/guides/realtime-translation)

The binary is provided for private evaluation. Review and retain upstream notices and source obligations before any redistribution. The source package contains the project, frontend assets and the small native module without a frozen Python runtime.
