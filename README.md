# Nebula Commander for Linux

Native GTK4 / libadwaita desktop app for Nebula Commander. It is a front end for the
`ncclient` service (repo: `nebula-commander-service`) and talks to it over the system
D-Bus service `org.beardedtek.NebulaCommander1`; every change is authorized per call by
polkit. It never reads the service's token or config files.

- Source: `nebula_commander_app/` (plain Python; run from a checkout with
  `python -m nebula_commander_app.desktop`)
- Packages: `.deb` (`packaging/deb/build.py`), `.rpm` (`packaging/rpm/build.py`),
  Flatpak (`packaging/flatpak/`), Nix (`flake.nix`, `nix/`)
- Needs the `nebula-commander-service` package (or NixOS module) installed on the same machine.
- Releases are tagged `vX.Y.Z` in this repo, independent of the service and server versions.
- Design spec, icons and strings: `nebula-commander-app-shared`.

History before the split lives under `client/linux/` in `nebula-commander` (tags up to v0.9.2);
this repo's `baseline/v0.9.2` tag marks the split point.

Licensed GPL-3.0-or-later, see `LICENSE`.
