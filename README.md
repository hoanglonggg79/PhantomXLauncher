# PhantomX Minecraft Launcher 1.3.0

PhantomX is a Windows desktop launcher for Minecraft: Java Edition. Each instance has its own game files, worlds, settings and mods. Use an offline profile or sign in with Ely.by. Multiplayer access depends on the server's authentication policy.

[Downloads](https://github.com/hoanglonggg79/PhantomXLauncher/releases) · [Changelog](changelog.md) · [Report a bug](https://github.com/hoanglonggg79/PhantomXLauncher/issues) · [Discord](https://discord.gg/PECavu2q4w)

## Run on Windows

1. Extract the entire Windows x64 archive. Keep `PhantomX.exe`, `binaries/sidecar/` and `backgrounds/` together. The build includes the Python backend; wallpaper images in `backgrounds/` are served by the sidecar at runtime, so they can be added or replaced without rebuilding.
2. Start `PhantomX.exe`, choose an account and create an instance. Select Vanilla, Fabric, Quilt, Forge or NeoForge.
3. Install a compatible Java runtime in Settings if needed. Launch from the library or use Quick Play for a recent instance.

| Minecraft version | Java selected by PhantomX |
| --- | --- |
| Before 1.17 | 8 |
| 1.17 through 1.20.4 | 17 |
| 1.20.5 through 1.21.x | 21 |
| 26.x | 25 |

Select a modded instance to browse Modrinth or CurseForge. The marketplace checks the loader and game version before installing. You can also import `.mrpack` and CurseForge `.zip` packs.

### Changes since 1.2.2

Version 1.2.2 added instance-aware marketplace filters, cached project details, pinned Fabric builds, cancellation details and more reliable GPU detection. Version 1.3.0 adds Quick Play, background and blur controls, a low-effects mode and automatic file recovery.

## Repair and diagnostics

PhantomX checks files before launch and restores missing downloads. **Repair** also checks SHA-1 hashes where available, so it can detect damage even when file sizes match. After a crash, open the instance diagnostics to inspect the newest crash report or `logs/latest.log`. The analyzer looks for memory errors, Java incompatibilities and missing or conflicting mods.

The default Windows data directory is `%LOCALAPPDATA%\PhantomXTeam\PhantomX`. Set `PHANTOMX_DATA_DIR` before starting the launcher to use a different location. Back up `instances/` and `config.json` before moving your data.

## Develop

Use Python 3.12 and Node.js 22 as in [Windows CI](.github/workflows/release.yml). Install the [Tauri Windows prerequisites](https://v2.tauri.app/start/prerequisites/), including Rust, MSVC build tools and WebView2. From the repository root in PowerShell:

```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install -r requirements.txt -r sidecar/requirements.txt
python -m unittest discover -s tests
cd app
npm ci
npm run tauri dev
```

The Rust shell starts the sidecar. A bundled executable takes priority over `python -m sidecar.main`; check `app/src-tauri/src/sidecar.rs` if Python edits do not appear. `npm run build` in `app/` type-checks and bundles the frontend only.

| Path | Responsibility |
| --- | --- |
| `app/src/` | React UI, Zustand stores, HTTP client and SSE task updates |
| `app/src-tauri/` | Desktop window, sidecar startup and shutdown |
| `sidecar/api/`, `sidecar/services/` | FastAPI routes, tasks, instance operations and diagnostics |
| `scr/` | Minecraft downloads, Java, loaders, profiles and launch commands. `core.py` keeps the compatibility imports. |

## Release

Run `python bump-version.py X.Y.Z` from the root with the new version, then update `changelog.md`. The `vX.Y.Z` tag workflow builds the Nuitka sidecar and Tauri executable and uploads a Windows archive to Actions. For a local sidecar build, install `nuitka ordered-set zstandard` and follow [the PowerShell commands](lenh_builnuitka.txt).

Licensed under [GPLv3](LICENSE).
