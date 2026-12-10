"""The heart of the service: the clip, the denoiser port, metrics and the
cleaning use case.

Nothing here imports FastAPI or an adapter; `numpy` is only used for the sample arrays
and the arithmetic on them.
"""
