# Film winder host app

This is the scanner host app. It installs the published `pyopticfilm` package
from PyPI instead of importing library source from this repository. Python
dependencies are declared in the repository-root `pyproject.toml`; PlatformIO
firmware is built separately from `FilmWinder3000/`.

## Setup

Install [uv](https://docs.astral.sh/uv/) and Python 3.11 or newer, then:

```powershell
cd <repository-root>
uv sync --upgrade
uv run python FilmWinder3000\host\scan.py --help
```

`uv sync --upgrade` installs the newest versions allowed by `pyproject.toml`
for `pyopticfilm`, `pyserial` and `tifffile`. Run it again whenever you want to
refresh dependencies. The `uv.lock` file is ignored and not included in the
published repository.

## Scan with preview

Put the film at its starting frame, then run:

```powershell
uv run python FilmWinder3000\host\scan.py --preview --preview-resolution 900 --motor-distance 38 --motor-direction forward --count 36 --resolution 3600 --motor-port COM7 --out .\frames
```

The preview displays two consecutive low-resolution scans. Accepting returns
the film to the first frame and begins the requested scan; rejecting returns
the film and exits. Dot-prefixed preview TIFFs stay in the output folder and
are ignored by NegPy's folder import.

## Winder commands

The firmware accepts `PING`, `STATUS`, `SET_DISTANCE <mm>`,
`SET_DIRECTION FORWARD|REVERSE`, and `ADVANCE`. Standalone examples:

```powershell
uv run python FilmWinder3000\host\scan.py --motor-command ping --motor-port COM7
uv run python FilmWinder3000\host\scan.py --motor-command status --motor-port COM7
uv run python FilmWinder3000\host\scan.py --motor-command configure --motor-distance 39.5 --motor-direction reverse --motor-port COM7
uv run python FilmWinder3000\host\scan.py --motor-command advance --motor-distance 39.5 --motor-direction reverse --motor-port COM7
```

`ADVANCE` moves in the selected direction and distance. Keep distance within
the firmware's 1–100 mm limit. Build/upload firmware independently from the
repository root:

```powershell
pio run -d FilmWinder3000
pio run -d FilmWinder3000 -t upload
```
