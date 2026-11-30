"""Preview or freeze a PRIVATE working-state transfer with .40 or .41 playback.

Use --edition 3080-41 with a separate working-state package folder. The narrow
scripts.private_handoff exporter remains available for approved 136-story
playback/editing only. Neither command merges receiver installations,
starts models, calls providers, invokes Git, or publishes to GitHub.
"""
from home_podcast.working_handoff import main

if __name__ == "__main__":
    raise SystemExit(main())
