# Optional voice models

Turan AI's voice layer is optional. Large speech-recognition model files are intentionally **not stored in Git history**.

For Turkish offline speech recognition, install a compatible Vosk Turkish model and point `features.voice.model_path` (or the corresponding setting in `config/settings.json`) to the extracted model directory.

Recommended workflow:

1. Install optional dependencies from `requirements-optional.txt`.
2. Download a Turkish Vosk model from the official Vosk model catalog.
3. Extract it outside Git-tracked source, for example under `models/local/`.
4. Configure Turan AI to use that local path.

`models/local/` is ignored by Git.
