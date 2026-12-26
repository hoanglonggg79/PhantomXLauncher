1.3.0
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
