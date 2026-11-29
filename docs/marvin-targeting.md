# Marvin targeting

Use `find_tools` to discover a capability, then `find_targets` to preview where it
will run. Pass the same structured `selector` to execution. To require exactly one
executor, set `expected_target_count: 1`; use a returned Marvin ID when you need
one specific agent.

## Metadata and labels are separate

Select registered host metadata:

```json
{"hostname": ["kill9eu"]}
```

Select a deployer-provided label:

```json
{"labels": {"team": "platform", "environment": ["staging", "production"]}}
```

Select one specific Marvin:

```json
{"marvin_ids": ["<Marvin UUID from find_targets>"]}
```

`{"labels": {"hostname": "kill9eu"}}` requires a literal `hostname:kill9eu`
label. It does **not** match the hostname metadata field automatically. The two
may coexist and are never silently substituted for each other.

Constraints across keys are ANDed; lists allow any listed value. Session target
scope is also ANDed with the requested selector and cannot be overridden. Empty
lists match nothing. A null label value checks that the key exists. Unknown
selector fields are errors, not ignored restrictions.

## Deployment labels

Deployers may choose arbitrary label keys, such as `team`, `service`, or
`example.com/rack`. Send them as `key:value` strings in every registration;
registration is a complete snapshot, so an empty list clears previous labels.
Bare labels represent presence-only tags. Keys must be unique. Whitespace around
keys and values is normalized; malformed or oversized labels are rejected.
Each registration allows at most 128 labels and 16 KiB of normalized UTF-8 label
data; keys allow 128 characters and values 1,024 characters.

Designs can describe what your deployment labels mean. Tool discovery reports
available label information, but bounded inventories may be truncated. Preview
the actual targets rather than assuming a Design reflects current registration.
Labels are routing attributes, not authorization grants.

## Legacy selectors and safety

The legacy `labels` string accepts `team:platform,environment:production`.
Prefer structured selectors, particularly for values containing punctuation.
Do not supply both `labels` and `selector`. With MCP, use either a resolved
`target_set_id` or selector inputs, not both.

If nothing matches, inspect the effective selector and diagnostics. Check the
organization, advertised capability, online status, registration labels, and
session scope. Do not remove restrictions or broaden execution just to obtain a
match. Hostnames are not guaranteed unique: preview and pin a Marvin UUID when
selecting a specific executor.
