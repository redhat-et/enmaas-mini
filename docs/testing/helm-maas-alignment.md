# Helm MaaS image qualification

This is the second component experiment, after the PriceTag work tracked in
[enmaas-mini PR #81](https://github.com/redhat-et/enmaas-mini/pull/81) and
[PriceTag PR #172](https://github.com/redhat-et/pricetag-metering/pull/172).
Released image defaults remain unchanged. The Go candidate is explicitly
unqualified in `configs/pricetag/helm-maas-candidate.json`.

## Immutable inputs

| Input | Revision |
| --- | --- |
| Mini baseline | `ef48c9b83dce8ab82357ed85de532b86788aeab3` |
| Helm inventory | `24759932ddb4ef99e0b5cbb58e87ec59333c69d4` |
| Released Python MaaS source | `aea9c56749117e78dc1a715f7d548b2d569b24d5` |
| Canonical Go MaaS source | `4ac13efb74c2b7a40796335287f7448ed1286ba2` |
| Fixed PriceTag test baseline | `28cbf2cdf36d95010e9dadbd00c4bd03f50dcfe2` |
| MaaS source repair | `36f4b13e1ba230aa66cb8b59e822169333cfe9c7` |

Canonical candidate:

```text
quay.io/modden/enmaas-maas-api@sha256:fc4cec4e0f7737242f3a9f158dfe1c8d7576190b52eaa50d004e7877e0f19c83
```

The AWS test host is RHEL 9.8 x86_64, m7i.2xlarge with an encrypted 150 GiB
root disk, rootless Quadlets and SELinux. All inference is synthetic. PriceTag
stays at local image `sha256:c706f858363ebdb4e8e79a8edc316f1962be01558ae7803749f3fe621bfa4daa`
from the already qualified source above. Praxis and PostgreSQL stay at their
previous Helm-matching digests. Only MaaS changes during the valid experiment.

## Reset and migration evidence

Prior PriceTag experiment databases, configuration, Quadlets, keys and reports
were archived privately. Clean synthetic databases and fixture keys were
created before MaaS qualification. The Python MaaS database was then retained
independently and cloned for the Go migration test. Existing finite keys remain
valid after Go applies its embedded migrations.

An initial MaaS attempt was discarded: resetting fixtures reapplied the old
prepared PriceTag Quadlet. Prepared and installed definitions were corrected,
the baseline was recreated, and image IDs were checked before the valid rerun.
Its results are not attributed to MaaS.

The Go image boots without Kubernetes using its existing
`MAAS_DEPLOYMENT_PROFILE=enmaas` and `MAAS_SUBSCRIPTION_MODE=standalone`
settings. Tenant, trusted-admin username, private HTTP address and insecure
private metrics settings are explicit. No new upstream flags are needed.

Mini adds `--maas-runtime maas-api` as an explicit image/revision opt-in;
`enmaas-api` remains the released default. Preparation records this selection.
Legacy deployments without that record retain the Python migration path.
The Go path leaves active migrations running while waiting for readiness and
verifies the concurrent index afterward. Missing or invalid indexes fail the
gate; `CREATE INDEX ... IF NOT EXISTS` cannot repair an invalid index.

## Failure and repair

The original Go image finishes **14 of 17** live checks successfully. Three
checks fail: native-routing cleanup, documented CLI/API acceptance, and browser
key lifecycle's administrator revoke-all. Protocol routing and exact accounting
within the native-routing check pass before cleanup fails.

All three failures reach the same missing endpoint:
`POST /v1/api-keys/bulk-revoke` returns 404 in the EnMaaS profile. PriceTag's
existing client turns that failure into HTTP 502. The handler is already
implemented and registered in the upstream profile.

[MaaS PR #3](https://github.com/redhat-et/maas-api/pull/3) registers that existing
handler under the EnMaaS profile's strict identity middleware. Eight route
regression cases first fail with 404 and then pass, covering dry-run,
revocation scope, trusted administrators, denied cross-user/subscription
requests, required headers and tenant isolation. Default-profile behavior,
handler logic, permissions and storage code remain unchanged.

The repaired local image
`sha256:ad2ccb73c096658bcaf7b2aeb717b8f2287f3e6da496d337893042b9bec4b237`
at source `36f4b13` passes **17/17** live checks and **720/720** streamed
benchmark requests at concurrency 1/5/10/20. Exact per-user accounting and
resource checks pass with zero new service restarts. The PostgreSQL-backed
upstream Go suite also passes, and its test containers/network are removed.
CodeRabbit reports no actionable comments on MaaS PR #3.
A local build does not qualify the currently published canonical digest.

## Validation boundaries

Fresh disposable component tests pass for both released Python and opt-in Go
images against PostgreSQL, including startup migrations, a valid concurrent
index and metering authentication. New runtime/profile, active-migration and
schema-gate tests pass; legacy migration/layout tests remain. Shell checks and
the offline regression suite pass. The Go startup and schema gate also run
successfully on the RHEL host.

A separate qualification CI job selects the explicit Go candidate while retaining
its existing metering source baseline `e4ba826`. The released-runtime demo job
is preserved unchanged alongside it, including its Python image pin and default
runtime invocation. The released publisher workflow and all
released image pins remain unchanged. CI is expected to expose the original
candidate's bulk-route failure until a repaired canonical image is published.

General in-place upgrades, live Kubernetes, production data, FIPS certification,
real providers and external PostgreSQL runtime qualification are not established
by this experiment. External schema verification reuses the existing
credential-isolated PostgreSQL client and is covered by focused tests.
