# RHEL bootc images

This directory holds the `Containerfile` definitions, systemd units and tests
for the Praxis and vLLM RHEL bootc images.

The user-facing guides are published with the rest of the deployment
documentation:

- [RHEL bootc images](https://redhat-et.github.io/enmaas-docs/deploy/bootc/)
- [vLLM bootc image](https://redhat-et.github.io/enmaas-docs/deploy/bootc-vllm/)

Build and test entry points stay here: `bootc/build`, `bootc/ci` and
`bootc/tests`. Image refresh automation is described in
[Image refresh](../docs/development/image-refresh.md).
