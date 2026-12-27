1.3.2
+ Removed the Supporter system entirely: key activation, avatar badge, exclusive Cyberpunk Neon/Synthwave themes, Discord RPC supporter badge and the Cloudflare Worker/D1 backend
+ PhantomX is now completely free and open source with no paid tiers or locked features; donations are handled manually outside the launcher and grant no privileges in the app

1.3.1
+ Fixed download and newest sorting on CurseForge and ranked Modrinth popularity by followers
+ Kept snapshots hidden when refreshing the release list fails
+ Kept the latest completed tasks by finish order so long-running game sessions retain their logs
+ Isolated Mod Manager uploads, drag state and pending file actions between instances
+ Added new wallpapers and made rotation wait for slow images to decode before starting the next interval
+ Removed the sidebar status footer and the launcher version from the sidebar; restored the current and latest version numbers in the update dialog and the up-to-date notification
+ Added Shader search on Modrinth and CurseForge with direct links to project download pages, including BSL Shaders
+ Fixed wide mod galleries, long descriptions and filenames overflowing the Marketplace detail dialog
+ Prevented late mod lists and completed changes from overwriting the current instance's Mod Manager
+ Replayed completed tasks for two minutes after SSE disconnects and fixed reconnect attempts postponing timeouts indefinitely
+ Prevented stale polls from undoing instance creation or removal, preserved Quick Play selection on rename and kept edit drafts during refresh
+ Reset permanent deletion on every dialog opening and clarified which files are kept or removed
+ Fixed snapshot filters changing during version downloads and cleared unavailable version selections
+ Limited completed task history to 20 entries while preserving active tasks and the focused console
+ Fixed wallpaper fallback, rotation order during slow decoding and WebP response types
+ Localized launcher controls and notifications into Vietnamese while keeping technical terms and diagnostic logs in English
+ Added regression tests for task reconnection, mod management, instance state, snapshots and shader queries; run frontend tests before packaging

1.3.0
+ Kept interrupted instance deletions visible for retry and rejected stale jobs after an instance was replaced or its loader changed
+ Fixed copied instances editing the original folder and rejected reserved Windows names and trailing dots
+ Ignored Java version text in startup warnings and retried alternate sources for damaged or unsupported Java ZIP entries
+ Split Java management into runtime discovery, version probing, selection and a staged installation pipeline
+ Avoided duplicate Java probes during scans and checked configured and managed runtimes before selecting them
+ Verified Java archive sizes, available SHA-256 checksums and runtime versions before replacing existing installations
+ Added Java installation rollback, blocked duplicate installs of the same version and enabled Microsoft fallback when Adoptium metadata is unavailable
+ Split instance management into a service package with a shared registry for game processes and busy folders
+ Protected clone and rename destinations, rechecked queued installs and launches, and fixed process cleanup after monitoring errors
+ Split the app store into Zustand slices and moved task streams, polling and launcher window handling into a shared runtime
+ Split Marketplace into Modrinth and CurseForge providers with shared HTTP, bounded project cache, compatibility checks and installation
+ Fixed stale searches, mod versions and instance polls overwriting newer results, and late cancellation errors replacing completed task status
+ Preserved selected mod compatibility metadata during installation and prevented mod replacement while an instance is busy
+ Limited CurseForge searches to mods and corrected fallback download links for file IDs and filenames with spaces
+ Added regression tests for task events, Marketplace requests, provider behavior and mod installation
+ Split the core into Minecraft, Java, downloads, loaders, launch commands, mods, instances and legacy workers
+ Shared Java and loader profile selection between the sidecar and legacy launcher
+ Fixed NeoForge retries losing the selected Java and Fabric installs accepting the wrong profile
+ Fixed Java diagnostics reporting a different runtime's version for an invalid executable
+ Protected existing mods and metadata when downloads or file replacements fail
+ Fixed invalid instance metadata preventing the rest of the library from loading
+ Restored the last Mojang manifest fallback and rejected mismatched version metadata
+ Replaced the legacy launcher icons with the new app.png artwork across the desktop builds
+ Redesigned the launcher with a glass-style interface
+ Added Quick Play and a full instance library view
+ Added custom backgrounds, blur controls and a low-effects mode
+ Added automatic recovery of missing Minecraft files before launch
+ Improved Repair for Fabric, Quilt, Forge and NeoForge libraries
+ Improved crash analysis for Java, memory and mod compatibility issues
+ Fixed incorrect Java selection for modded instances
+ Fixed false crash alerts after manually stopping Minecraft
+ Fixed modpack installs reporting success when required mods failed to download
+ Improved error reporting and protected settings and downloads from failed writes
+ Fixed cleanup removing unrelated files and world locks
+ Replaced launcher emoji with Lucide icons and removed emoji from console output, copied crash reports and marketplace text
+ Preserved the cause in large crash reports and recognized wrapped Java errors and versioned Fabric dependencies
+ Aligned the Java status API with the configured runtime shown in diagnostics
+ Protected busy instances during rename, deletion and cloning, and rolled back failed renames
+ Hid unfinished modpack staging folders from the instance library
+ Fixed stale Supporter status in bug reports
+ Updated setup instructions and made local Nuitka builds read version.txt
+ Added regression tests and run them before packaging Windows releases
