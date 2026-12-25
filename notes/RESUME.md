# Where things stand

Updated 25 December 2026, night.

- Step 1 of the build plan (repository and environment) is done, except that nobody has run
  `uv run python -m thereabouts.check` with a real key yet. The Sarvam code has only been tested
  against fake servers.
- Next: step 2 (street network and landmark kinds), step 3 (map engine) and step 4 (live map page).
- The shared format is in `src/thereabouts/steps.py`. Change its tests in the same commit.
- Commit every day between 5:30 AM and midnight IST. Final submission is the night of 29 December.
