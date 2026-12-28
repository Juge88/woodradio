# Wood Radio

The program inside a homemade Raspberry Pi wood radio, and where it gets its updates.

The radio reads `version.json` here every 6 hours. When `version` is higher
than the one it's running, it downloads the file at `url`, checks its size and
MD5, and installs it between 3 and 5 AM while nothing is playing. If the new
version doesn't start, the radio goes back to the previous one.

- `main.py`, `radio/`, `themes/`: the program
- `tools/`: setup scripts that run on the radio
- `fallback/`: the old single-file emergency version
- `release/build.py`: builds an update; the steps are at the top of the file
- `updates` branch: the current update file

`config.py` (API keys, location, birthdays) and `settings/` live only on the
radio and must never be committed.

## Credits

- Race track outlines (`release/race_art/maps.json`, and the pictures and
  `track.json` files made from them in `themes/race_assets/`):
  © OpenStreetMap contributors, under the
  [Open Database License](https://www.openstreetmap.org/copyright).
- Car numbers: Barlow, by the Barlow Project Authors, SIL Open Font License 1.1.
- The race day lettering (`themes/race_assets/race_font.ttf`): Goldman, by the
  Goldman Project Authors, SIL Open Font License 1.1 (leaned over, and only its
  capitals and figures: `release/race_art/font.py`).
