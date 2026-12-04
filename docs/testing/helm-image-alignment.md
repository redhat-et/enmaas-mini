# Helm image alignment: PriceTag qualification

This is the first image in a sequential migration. Do not qualify MaaS or
change another component until the PriceTag release gate passes. The proposed
PriceTag pin is **blocked for release** by the browser regressions below.

## Immutable inputs

| Input | Revision |
| --- | --- |
| enmaas-mini baseline | `ef48c9b83dce8ab82357ed85de532b86788aeab3` |
| enmaas-helm inventory | `24759932ddb4ef99e0b5cbb58e87ec59333c69d4` |
| Previous metering source label | `ce9c6c51b8dff178637003945b517255c54fc853` |
| Proposed metering source label | `2157fba166947ebbb786a01060a222b8dab554e1` |

Previous image:

```text
quay.io/redhat-et/secure-single-server-pricetag-metering@sha256:dabb2f35f54c30c2c387b3bf298b66f3b84a4110ddf3a78a204c7d59c5de2f1a
```

Helm image under qualification:

```text
quay.io/redhat-et/pricetag-metering@sha256:e3984676f7596a75d25dad4b1c1514d9836ae9017920007e0b9fdea01765457e
```

Praxis, MaaS and PostgreSQL stay at their baseline image digests. Validation
uses a dedicated AWS RHEL 9.8 x86_64 host, m7i.2xlarge, encrypted 150 GiB gp3
root disk, rootless Podman/Quadlets, SELinux, and synthetic providers. No real
inference-provider credentials are configured. SSH and gateway HTTPS are
restricted to the operator's workstation.

## Baseline and upgrade evidence

The baseline published installer completed on a fresh host. Anonymous image
pulls and source labels passed. The short benchmark completed 720/720 streamed
requests at concurrency 1/5/10/20, with exact per-user accounting and passing
resource checks. Its older UI does not serve `/account`; the newer account
acceptance test fails there before the image swap.

Before changing the image, the test run stopped gateway and metering, saved
private configuration/Quadlets/credentials and a PostgreSQL dump, renamed the
baseline metering database, and cloned it back to the normal database name.
Only the metering Quadlet image changed for the upgrade experiment. The
baseline database remains available independently of candidate migrations.

The Helm image pulls anonymously as linux/amd64 and its OCI revision matches
the proposed source pin. It boots with the existing
`DEPLOYMENT_MODE=standalone` and `GATEWAY_MODELS_FILE` settings. API validation
passes for demotion, public boundaries, native OpenAI/Anthropic routing, exact
request/token/USD accounting, documented CLI/API operations and pricing.

The full suite finished with 13 passing checks and four failures. Browser
relationships, pricing, discounts, team isolation, fixtures and quota-matrix
checks pass. The browser run exposes failures in management, key lifecycle,
offboarding and session-boundary scenarios. `account.html` in the Helm image
has lost all 28 standalone mode blocks present in source revision `e4ba826`.
The missing controls include key search/status/page size, refresh, pagination,
the standalone impersonation banner and the personal monthly USD budget KPI.
The canonical image separately passes the same 720-request benchmark, including
exact per-user ledger and resource checks. Existing tests are retained; removing
their assertions would conceal the regression.

Offline validation passes all 26 commands (445 unittest cases), including
release-reference consistency. Canonical image publication remains owned by
`redhat-et/pricetag-metering`; mini's optional source publisher retains its
separate image namespace. A separate demo-CI job follows the source revision being qualified.
The original demo job retains its baseline source and runtime unchanged.
Released installer, manual, source-build and publishing defaults remain
unchanged; the candidate is selected explicitly from
`configs/pricetag/helm-metering-candidate.json`.

## Upstream repair

[PriceTag PR #172](https://github.com/redhat-et/pricetag-metering/pull/172)
restores account key controls and the personal USD budget behind standalone
MODE blocks. Source commit `28cbf2cdf36d95010e9dadbd00c4bd03f50dcfe2`
passes all 17 live RHEL suite checks using local test image
`sha256:c706f858363ebdb4e8e79a8edc316f1962be01558ae7803749f3fe621bfa4daa`.
The running container's image ID and source label were checked against that
commit; this is a local repair build, not a canonical registry publication.

Go tests/vet, unchanged cluster golden hashes, the isolated PostgreSQL-backed
Go suite, 11 key/table JavaScript unit tests, 17 account/admin fixture browser
scenarios, eight confirmation scenarios and the allowance-race fixture pass.
CodeRabbit reports no actionable comments on the repair. The published Helm
digest above remains unqualified until the repair is merged, published and
the replacement digest is verified through this same sequence.

## Release gate and limits

Restore standalone account controls upstream while preserving current
cluster-mode rendered bytes, publish a new canonical image, align the Helm
and mini digests, and rerun complete browser/API/quota and accounting checks.
A local source-image pass does not qualify the currently pinned Helm digest.
Keep the image-swap PR in draft until that gate passes.

The baseline Praxis image's inherited container health probe returns 404;
successful inference and service checks do not resolve that pre-existing
health-reporting mismatch. Real providers, production data, Kubernetes
deployments and external PostgreSQL are outside this experiment's coverage.
