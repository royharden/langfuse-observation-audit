# Synthetic observation snapshot audit

An independent offline Python 3.11+ CLI for a user-defined three-field projection
of a **complete, fixed, synthetic** observation snapshot. This is not a full
Langfuse API validator or an upstream feature-gap claim. No dependencies required.

```sh
python -I -S -B audit.py explicit-synthetic-snapshot.json
python -I -S -B run_tests.py
```

Supply an explicit local UTF-8 JSON file containing an array, for example:

```json
[
  {"id":"root-a","traceId":"trace-a","parentObservationId":null},
  {"id":"child-a","traceId":"trace-a","parentObservationId":"root-a"},
  {"id":"root-b","traceId":"trace-b","parentObservationId":null},
  {"id":"child-b","traceId":"trace-b","parentObservationId":"root-b"}
]
```

All three keys are required. `id` must be a string; `traceId` must be a string
for this audit. A null trace ID is valid upstream but unsupported here:
`unsupported_null_trace_id` is an audit limitation, not malformed upstream data.
`parentObservationId` must be a string or explicit null (no physical edge).
Absence yields `missing_parent_observation_id`; other types yield
`invalid_parent_observation_id`. Missing and wrong-type IDs/trace IDs also have
distinct `missing_*` and `invalid_*` codes. Empty strings are accepted as strings.
Unknown fields are ignored and never emitted; supply synthetic fixtures only.

The compact JSON report sorts keys, diagnostics and cycle members; array order
does not affect output. It reports `duplicate_observation_id`, `orphan_parent`,
`cross_trace_parent`, and `parent_cycle`. Exit 0 means success, 1 means input or
graph failure, 2 means CLI usage error. JSON/file errors have static diagnostics,
without file contents or paths. Duplicate JSON keys and non-JSON constants fail.
Only IDs and structural diagnostics/counts appear, never prompt/output payloads.

All records undergo field validation before graph analysis. Any invalid or
unsupported record, or duplicate ID, sets `graph_complete:false` and withholds
all graph diagnostics to avoid misleading claims about excluded or ambiguous
parents. Fix those inputs and rerun. Otherwise `graph_complete:true` means the
graph analysis executed, not that the graph passed or a snapshot is complete.
The user supplies completeness; this tool cannot establish it. Cycles are found
iteratively, including self-cycles, without recursive traversal.

## Schema and consistency boundary

Verified upstream commit: `71ddcb9094f53d19176a262f107871d8b2950fb0`.
[Fern `ObservationV2`, lines 22–47](https://github.com/langfuse/langfuse/blob/71ddcb9094f53d19176a262f107871d8b2950fb0/fern/apis/server/definition/commons.yml#L22-L47)
defines `id` as string and both link fields as nullable strings.
[OpenAPI `components.schemas.ObservationV2`](https://github.com/langfuse/langfuse/blob/71ddcb9094f53d19176a262f107871d8b2950fb0/web/public/generated/api/openapi.yml#L8549-L8772)
also requires all three keys and additional fields deliberately outside this
projection. The [v2 endpoint definition](https://github.com/langfuse/langfuse/blob/71ddcb9094f53d19176a262f107871d8b2950fb0/fern/apis/server/definition/observations.yml)
describes cursor-paginated exports; see also the [public API documentation](https://langfuse.com/docs/api-and-data-platform/features/public-api).
This tool neither fetches nor merges pages. A response envelope is not an array.

Missing parents in partial, filtered or live exports can be eventual-consistency
false positives: the pinned [contributor guide](https://github.com/langfuse/langfuse/blob/71ddcb9094f53d19176a262f107871d8b2950fb0/CONTRIBUTING.md)
explains unordered ingestion. These checks are demo snapshot constraints, not
Langfuse ingestion requirements. Logical app roots can still have physical
parents; `isRootObservation` is ignored, never used to erase a physical link.

The test runner clears inherited environment variables, uses temporary user/data
directories and explicit temporary synthetic files, and blocks socket creation,
connections, DNS and urllib access before loading the CLI. It starts no server
or listener. Tests exercise the real command entry point in-process. Use the
runner command above, not direct test discovery, to enforce these guards.
The CLI has no networking, credential discovery, default input or config loading.

No upstream code was copied. Upstream's [license](https://github.com/langfuse/langfuse/blob/71ddcb9094f53d19176a262f107871d8b2950fb0/LICENSE)
is MIT outside its listed enterprise directories. The October 2026 OSI study cites Langfuse as the schema reference. The CLI runs on Python 3.11+ using only the standard library.
