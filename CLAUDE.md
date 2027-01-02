# Stock Report Card

A Streamlit app that grades stocks and funds from A to F. See README.md for how it works.

## Checks

Run both before every commit:

```bash
ruff check .
```

```bash
pytest -q
```

## Docstrings and comments

- Keep docstrings to a line or two. Say what the function does, or why it does something surprising.
- Skip the docstring when the name already says it all.
- Never use a note to excuse a quick fix. Fix the code instead.
- When the code changes, update its note in the same commit. Delete notes that are no longer true.
- Leave out history, like old bugs and before-and-after numbers. That belongs in the commit message.
- Don't trust a note over the code. If they disagree, check the code and its tests, then fix the wrong one.
- Before adding a function, look for one that already does the job.
