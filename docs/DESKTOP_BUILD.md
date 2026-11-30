# Building the Native macOS Desktop App (`.app` / `.dmg`)

Fin can run as a standalone local macOS desktop application powered by [`backend/app/desktop.py`](../backend/app/desktop.py) (`fin-desktop`), bundling the static React SPA and SQLCipher-encrypted FastAPI backend into a single `.app` and `.dmg`.

## Prerequisites

- macOS with Xcode Command Line Tools (`hdiutil` included)
- `uv` and `pnpm`
- `pyinstaller` (and optionally `pywebview` for an embedded native window instead of opening the system browser):

```bash
cd backend
uv pip install pyinstaller pywebview
```

## Build `.app` and `.dmg`

```bash
./scripts/build_macos_app.sh
```

Outputs:
- `dist/Fin - Personal Wealth.app`
- `dist/Fin-Personal-Wealth-macOS.dmg`

## Run Directly Without Bundling

```bash
cd backend
uv run fin-desktop
```
