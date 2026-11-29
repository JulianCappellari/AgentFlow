# Workflow lifecycle

Draft with optimistic revision -> immutable published version -> queued run -> active attempts -> optional review -> final result. Failed recoverable steps remain pending until their retry time. Cancellation and ambiguous effects use separate terminal states. See ../../docs/ARCHITECTURE.md for transitions.
