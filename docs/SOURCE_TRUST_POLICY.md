# Vantage Source Trust Policy — fail closed

## Purpose

This policy prevents a caller-controlled source label from being treated as
proof of identity, partner status, or provenance.

## Accepted untrusted inputs

The prototype accepts only these input classes:

- `user_upload`
- `public_web`
- `anonymous_tool`

All three receive the same conservative base risk. The label does not grant
a trust discount and does not authenticate the source.

## Rejected labels

Unknown labels and privileged claims such as `verified_api` and
`known_partner` are rejected with `BLOCK`. A caller cannot turn a source
into a trusted source by choosing a string.

## Decision and execution boundary

`ALLOW` is a policy verdict inside this prototype only. It does not execute
code, invoke tools, transfer funds, call payment APIs, or authorize any
external side effect. A separate authenticated, action-bound authorization
and execution boundary is required before such operations can be considered.

## Limitations

This change is not an identity provider, an attestation verifier, a durable
reputation system, or a production sandbox. Source identity must be supplied
by a separate trust boundary and independently verified before any future
privileged source category is introduced.
