# Tests

    pip install pytest
    python -m pytest tests

They cover sign-in and roles, the response loop, the evidence log and the Review page. Each run uses its own empty data folder.
How well the AI detects things is measured separately, on clips it never saw: see `training/README.md` and `tools/score_clips.py`.
