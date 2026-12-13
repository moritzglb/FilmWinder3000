# Plustek Film Winder

Standalone film-winder firmware and scanner host tools. The Python host app
uses the published `pyopticfilm` package from PyPI; the library source is not
vendored in this repository.

- [Host app setup and commands](./FilmWinder3000/host/README.md)
- Firmware project: `FilmWinder3000/`.

## Host setup

Requires Python 3.11+ and [uv](https://docs.astral.sh/uv/). Run these commands
from the repository root:

```powershell
uv sync --upgrade
uv run python FilmWinder3000\host\scan.py --help
```

Run `uv sync --upgrade` again to refresh dependencies to the newest versions
allowed by the root `pyproject.toml`.

## Firmware

Build from the repository root with PlatformIO:

```powershell
pio run -d FilmWinder3000
```
