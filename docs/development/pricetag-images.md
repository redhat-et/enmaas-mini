# Standalone PriceTag metering image

The installer uses `quay.io/redhat-et/pricetag-metering` at the digest in
`scripts/pricetag/install.py`, matching enmaas-helm `2475993`. Its source revision
is `2157fba166947ebbb786a01060a222b8dab554e1`; standalone management PR #149
is merged there. `DEPLOYMENT_MODE=standalone` enables mini-specific behavior.

The optional source-build [image workflow](../../.github/workflows/pricetag-images.yml) builds one
`linux/amd64` image for the single-server gateway:

| Image repository | Source |
| --- | --- |
| `quay.io/redhat-et/secure-single-server-pricetag-metering` | [Canonical PriceTag source revision](https://github.com/redhat-et/pricetag-metering/commit/2157fba166947ebbb786a01060a222b8dab554e1) |

PriceTag includes the management demo, scoped dashboards and the reviewed key, budget and pricing fixes.
The optional provider/model adapter follow-up is excluded. The canonical
published image includes the merged standalone management implementation; the
source-build workflow is a separate candidate qualification path.

MaaS is no longer built by this repository: the installer pins the published
`quay.io/redhat-et/enmaas-api` image (built from the private
`redhat-et/enmaas-api` source), and the workflow's component test exercises
the locally built metering image against that published MaaS pin.

PriceTag uses the repository's packaging-only Containerfile. Application commits
are fixed in the workflow and checked against image labels. Base image tags
remain upstream-defined and mutable, so a source revision alone does not imply
a byte-for-byte reproducible image.

## Registry setup

Retain the existing public `secure-single-server-pricetag-metering` repository
until a replacement image has been published and qualified. Grant
the existing publishing account **Write** on it. The workflow uses the same
`QUAY_USERNAME` and `QUAY_TOKEN` GitHub secrets as the bootc image publisher.
These are stored in the `bootc-image-main` GitHub environment; only upstream
`main` publication runs select it. Other runs select `bootc-image-pr`.
No registry credentials are required by clients pulling these public images.
Configure the environment in **enmaas-mini**; GitHub secrets are not copied
with repository files. Before enabling publication here, disable publication
from the old repository so there is one release owner. Never put publishing
secrets in `bootc-image-pr`.

If image repositories are renamed later, first publish and verify the new
digests, then update installer, manual instructions and workflow together.

## Build, test and publish

Pull requests build the metering image and run isolated PostgreSQL-backed
checks against the published MaaS image: standalone startup without
Kubernetes, schema migrations, and rejection of unauthenticated metering
events. Tests use ephemeral containers and synthetic credentials, with ports
bound only to loopback. This is a component smoke test; full gateway
authentication, quotas and performance require deployment tests.

Only runs on `redhat-et/enmaas-mini` `main` publish, after the image passes.
Manual dispatch on `main` can publish the initial image:

```console
gh workflow run pricetag-images.yml --repo redhat-et/enmaas-mini --ref main
gh run list --repo redhat-et/enmaas-mini --workflow pricetag-images.yml --limit 5
```

The image gets `sha-<full enMAAS Mini commit>` as its tag. The run summary
prints the exact `repository@sha256:digest` reference; use it in deployments.
A rerun can replace a tag because upstream base tags may move; installed digest
references remain fixed. There is no `latest` tag or automatic deployment update.

## Test new source versions

Update the source SHA in the workflow and the corresponding build-helper defaults
when qualifying a release. Keep the deployment's expected source revisions in
sync.

To run the component smoke test against a locally built metering image:

```console
maas=$(python3 -c "import sys; sys.path.insert(0, 'scripts/pricetag'); import install; print(install.PUBLISHED_MAAS_IMAGE)")
sudo podman pull "$maas"
sudo python3 tests/pricetag/component-images.py \
  --maas-image "$maas" \
  --metering-image localhost/pricetag-metering:demo-ce9c6c5
```

ARM64 publication, image signatures and SBOM/provenance publication are not
implemented by this workflow. PostgreSQL and Praxis continue to use their
existing external image repositories.

## Verify the released installer references

The amd64 validation job checks anonymous pulls, image architecture and application
source labels against the installer defaults (Praxis, MaaS and PriceTag), independently
of source-build CI:

```console
python3 tests/pricetag/published-images.py --engine podman
```

This pulls images using an empty registry credential file; it does not run the
applications or replace deployment qualification. The manual image references,
installer defaults and publisher source/repository settings are also checked by
the offline suite.
