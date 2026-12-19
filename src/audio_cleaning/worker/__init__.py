"""Kafka worker: cleans every stored take and announces the cleaned copy.

`python -m audio_cleaning.worker` reads `TakeStored` events from
`recording.contributions`, cleans the original take from the `recordings` bucket,
writes the result to the `cleaned` bucket and publishes `TakeCleaned` to
`audio.cleaned`. A take that cannot be cleaned goes to `audio.cleaned.dlq`.
"""
