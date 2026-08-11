# OCS (ocs-blender)

Blender **extension** client for [ogc-server](../ogc-server): send **Body** + **Clothes** meshes to a Newton / OGC contact solver and play back the cloth result.

| Item | Value |
|------|--------|
| Extension id | `ocs` |
| Name | **OCS** |
| Version | 0.1.1 |
| Blender | 5.2+ |
| License | GPL-3.0-or-later |
| Server | `ogc-server` TCP (default `127.0.0.1:9090`) |

## Features

- N-panel **OCS**: host/port, Body / Clothes object pickers
- Frame range sampling for kinematic **body animation**
- `load_body` → `load_cloth` → `set_params` → `run` → `get_result`
- Result applied as `OCS_####` **shape keys** + value keyframes on Clothes

## Requirements

1. Running **ogc-server** (`python -m server.main -v` in the `ogc-server` repo)
2. Blender 5.2+ (this project builds with the local Windows build)

## Install (from DIST zip)

```text
Edit → Preferences → Extensions → Install from Disk…
→ DIST/ocs-0.1.1-windows_x64.zip  (or latest ocs-*.zip)
```

Enable **OCS**. Open the 3D View **N** sidebar → tab **OCS**.

## Usage

1. Start ogc-server on the same machine (or set Host/Port).
2. Assign **Body** and **Clothes** mesh objects.
3. Set frame Start/End (or **Use Scene Range**).
4. Click **Ping Server**, then **Run OCS Simulation**.
5. Scrub the timeline — clothes follow `OCS_*` shape keys.

### Notes

- Body topology must be **stable** across the frame range (same vertex count).
- Clothes vertex count after simulation must match the rest mesh (no remesh).
- Coordinates are world-space on the wire; shape keys store object-local positions.
- JSON-over-TCP can be heavy for high-res meshes / long clips (v0.1).

## Build DIST zip

Uses the local Blender binary:

```powershell
.\tools\build_dist.ps1
```

Defaults:

- Blender: `C:\Users\azoo\git\build_windows_Release_x64_vc17_Release\bin\blender.exe`
- Output: `DIST\ocs-<version>-windows_x64.zip`

Manual:

```powershell
& "C:\Users\azoo\git\build_windows_Release_x64_vc17_Release\bin\blender.exe" `
  --command extension build `
  --source-dir . `
  --output-dir DIST `
  --split-platforms `
  --verbose
```

## Layout

```text
ocs-blender/
├── blender_manifest.toml
├── __init__.py      # properties + operators
├── client.py        # ogc-server TCP client
├── mesh_io.py       # mesh export / shape-key import
├── ui.py            # N-panel
├── tools/build_dist.ps1
├── DIST/            # built zips
├── LICENSE
└── README.md
```

## Protocol

See `ogc-server` README. Commands used: `ping`, `reset`, `load_body`, `load_cloth`, `set_params`, `run`, `get_result`.
