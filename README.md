# WarEra Assistant

Unofficial, read-only WarEra intelligence assistant. Includes a Discord slash-command bot, SQLite-backed player monitoring and alerts, and a local FastAPI dashboard.

See [README_AR.md](README_AR.md) for installation and usage instructions in Arabic, and [SOURCE_NOTES_AR.md](SOURCE_NOTES_AR.md) for source/license notes.

## Quick start

```bash
python -m venv .venv
# Windows: .venv\\Scripts\\activate
# Linux/macOS: source .venv/bin/activate
pip install -r requirements.txt
cp .env.example .env  # Windows PowerShell: Copy-Item .env.example .env
```

Set `DISCORD_BOT_TOKEN` in `.env` to run the Discord bot. `WARERA_API_KEY` is optional.

```bash
python run_bot.py
python run_dashboard.py
```

The dashboard listens on `127.0.0.1:8000` by default. Do not expose it publicly without authentication and HTTPS.

## License

The original code in this project is MIT-licensed. Third-party dependencies remain under their own licenses. See `SOURCE_NOTES_AR.md`.


## Strategic map

Run `python run_dashboard.py`, then open `http://127.0.0.1:8000/map`. The map is rendered locally as SVG from the public WarEra `map.getMapData` response. It includes region/country layers, labels, attack vectors, overseas links, search, pan and zoom. The first map load needs internet access; the server caches the large response for 15 minutes.
