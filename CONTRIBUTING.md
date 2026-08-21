# Contributing to Turan AI

Thanks for helping improve Turan AI.

## Development rules

1. Keep changes focused and small enough to review.
2. Do not weaken security gates to make a test pass.
3. Never commit API keys, tokens, credentials, runtime memory, logs, screenshots containing private data, or local machine paths that identify a user.
4. Add or update regression tests for behavior changes.
5. Run the complete automated test suite before proposing a change.
6. Windows UI behavior must include a note describing the physical acceptance test used.

## Local checks

```powershell
python -m compileall -q turan tests run.py
python -m pytest -q
```

## Pull requests

A pull request should include:

- Problem being solved
- Files/modules changed
- Safety impact
- Automated tests run
- Physical Windows acceptance test, when UI/hardware behavior changed
