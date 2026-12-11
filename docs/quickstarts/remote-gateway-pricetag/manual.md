# Manual installation

Use these steps **instead of** the installer, on a fresh RHEL host after
[copying the checkout](README.md#2-copy-the-checkout). Run all blocks in the same
SSH session. From the workstation installation shell, connect first.
Stop at any failed command.

```console
ssh -t "${SSH_OPTS[@]}" "$RHEL_HOST" \
  'cd ~/secure-single-server && exec bash'
```

## 1. Prepare RHEL and images

Run on each RHEL host after copying the source:

```console
sudo dnf install -y podman git python3 python3-pyyaml openssl curl sudo \
  policycoreutils-python-utils shadow-utils
cd ~/secure-single-server
sudo scripts/common/install --prepare
```

Pull the same digest-pinned images as the installer:

```console
PRAXIS_REF=quay.io/redhat-et/praxis-ai@sha256:240bcdaa73f4ca81a670dc0451db3072aa5190eca71f2af13c5ddfb75e49abdc
MAAS_REF=quay.io/redhat-et/enmaas-api@sha256:cadfb155250de3db167888f82eb532122aa7b4e0ad55f9c22a849b61eb295878
METERING_REF=quay.io/redhat-et/pricetag-metering@sha256:e3984676f7596a75d25dad4b1c1514d9836ae9017920007e0b9fdea01765457e
(
  for image in "$PRAXIS_REF" "$MAAS_REF" "$METERING_REF"; do
    sudo podman pull "$image" || exit 1
  done
)
```

Import into the service account and capture immutable local IDs:

```console
set -o pipefail
PRICETAG_UID=$(id -u praxis-svc)
svc() {
  (cd /tmp && sudo -u praxis-svc env \
    XDG_RUNTIME_DIR="/run/user/$PRICETAG_UID" \
    DBUS_SESSION_BUS_ADDRESS="unix:path=/run/user/$PRICETAG_UID/bus" "$@")
}
(
  for image in "$PRAXIS_REF" "$MAAS_REF" "$METERING_REF"; do
    sudo podman save "$image" | svc podman load || exit 1
  done
)
```

After a successful import, capture the IDs in the same SSH session:

```console
PRAXIS_ID=$(sudo podman image inspect "$PRAXIS_REF" --format '{{.Id}}')
MAAS_ID=$(sudo podman image inspect "$MAAS_REF" --format '{{.Id}}')
METERING_ID=$(sudo podman image inspect "$METERING_REF" --format '{{.Id}}')
PRAXIS_IMAGE=$(svc podman image inspect "$PRAXIS_ID" --format '{{.Id}}')
MAAS_IMAGE=$(svc podman image inspect "$MAAS_ID" --format '{{.Id}}')
METERING_IMAGE=$(svc podman image inspect "$METERING_ID" --format '{{.Id}}')
PRAXIS_IMAGE="sha256:${PRAXIS_IMAGE#sha256:}"
MAAS_IMAGE="sha256:${MAAS_IMAGE#sha256:}"
METERING_IMAGE="sha256:${METERING_IMAGE#sha256:}"
```

Stop on any import failure. [Image options](images.md) explains the reviewed
source build; it is optional, not required for this deployment.

The pinned PriceTag revision refuses unverified private HTTP MaaS validation, so
a dedicated MaaS server bundle is a **prerequisite** of this deployment. Generate
one now, or supply your own as described in
[Private MaaS HTTPS](#private-maas-https):

```console
sudo ./scripts/remote-gateway/credentials lab-tls --directory /root/maas-tls \
  --hostname pricetag-maas --alt-hostname localhost --alt-hostname 127.0.0.1
sudo mv /root/maas-tls/server-key.pem /root/maas-tls/server.key
sudo chmod 0600 /root/maas-tls/server.key
```

Keep the CA signing key outside the deployment; only the public `ca.pem` is
mounted into PriceTag and Praxis.

## 2. Configure providers

Run on the real-provider host. The helper asks for credentials using hidden
prompts, performs HTTPS model discovery, and stores provider secrets separately
from the MaaS user keys. Choose one or both provider types:

**Direct OpenAI** (optional if using only an external provider):

```console
sudo python3 scripts/pricetag/providers openai
```

**External provider** (optional if using only direct OpenAI):

```console
sudo python3 scripts/pricetag/providers external --api both
```

After configuring your chosen provider(s):

```console
sudo python3 scripts/pricetag/providers export
```

For the external provider, use `--api openai`, `--api anthropic`, or `--api both`.
Enter only the selected API endpoint(s), then the credential. HTTPS and `/v1`
normalization are automatic. At least one provider and a matching model preset
are required. Review the printed aliases, limits and price mappings.

See [provider setup and replacement](providers.md) for separate API
endpoints, discovery diagnostics, protected-file automation and replacement.


## 3. Start services

On the real host, export the provider configuration. Set `GATEWAY_HOST` to the
DNS name clients will use, or the VM public IP for the initial IP-bound test.
The TLS certificate includes that name and localhost.

```console
GATEWAY_HOST='gateway.example.invalid'
sudo python3 scripts/pricetag/prepare.py \
  --hostname "$GATEWAY_HOST" --praxis-image "$PRAXIS_IMAGE" \
  --maas-image "$MAAS_IMAGE" --metering-image "$METERING_IMAGE" \
  --maas-tls-bundle /root/maas-tls \
  --providers /root/pricetag-provider-inputs/providers.json \
  --models /root/pricetag-provider-inputs/models.json \
  --provider-unit /root/pricetag-provider-inputs/provider-secrets.container \
  --price-sources /root/pricetag-provider-inputs/prices.json \
  --monthly-usd 5 --no-sample-users
sudo scripts/pricetag/start
```

This creates the administrator only. [Create an inference user](users.md#create-a-user)
next, or omit `--no-sample-users` during preparation to create Alice and Bob.

To use an external PostgreSQL server, first review the required `maas` and
`metering` databases in [external PostgreSQL databases](external-database.md),
then add `--maas-database-url-file` and `--metering-database-url-file` to the
`prepare.py` command. Both URLs must use the same server address and port.
Preparation omits the local PostgreSQL container in that mode.

Missing prices do not block startup; PriceTag uses [fallback estimates](pricing.md#missing-price-fallback).
Inspect the rates before real-provider inference.

Preparation refuses existing directories. Startup installs persistent systemd
Quadlets for the application containers and, in the default mode, PostgreSQL.
Do not rerun preparation over an existing deployment; upgrades require separate
qualification.

<details markdown="1">
<summary>Private network and trusted services</summary>

The three application containers hold fixed `/32` addresses on
`pricetag-private` (PostgreSQL joins dynamically); unrelated containers are
excluded from the address selection, though static addresses do not
authenticate peers. MaaS identity headers (`X-MaaS-Username` and friends)
are trusted from host loopback and from any peer on `pricetag-private`, so
the private network itself is the trust boundary: it is unreachable from
outside the host — the gateway's HTTPS listener is the only externally
exposed service, and MaaS and the metering answer on host loopback only.
Network membership is an operator responsibility, not an enforced
guarantee: the deployment attaches only its own containers (PostgreSQL,
MaaS, the PriceTag metering, the Praxis gateway and the short-lived
migration and verification one-shots), and any container attached to
`pricetag-private` may present any identity header — including the admin
identity. Compromising a peer container can therefore threaten this
boundary without compromising the host service account; stronger
service-to-service authentication is separate hardening work.

</details>

## Private MaaS HTTPS

Verified HTTPS between PriceTag, Praxis and the private MaaS listener is
**required**, not optional. The pinned PriceTag revision includes the auth/TLS
hardening from
[pricetag-metering PR #170](https://github.com/redhat-et/pricetag-metering/pull/170)
and refuses unverified private HTTP MaaS validation, so `--maas-tls-bundle
/root/maas-tls` must be passed to the [installer](README.md) or to the
`prepare.py` command above. Without it the deployment fails to start and
`prepare.py` would emit a plaintext `MAAS_VALIDATE_URL`.

The pinned revision is
`20fa70499a0b02e49d0d54abae99854c77760e7c`, which supports `MAAS_API_CA_FILE`.
Source mode defaults to this revision; select it with `--image-mode source` and
add `--maas-tls-bundle`. The installer refuses `--maas-tls-bundle` for any
revision not verified to support the `MAAS_API_CA_FILE` contract.

Supply a dedicated MaaS server bundle in a protected, root-owned directory.

- `server.pem` contains the server leaf followed by any intermediate certificates.
  The leaf needs serverAuth and SANs for `pricetag-maas`, `localhost` and
  `127.0.0.1`.
- `server.key` contains the matching private key, mode 0600 or 0400.
- `ca.pem` contains public PEM certificates only. Mini rejects private keys and
  other PEM material. PriceTag and Praxis each mount only the validated CA
  file. Keep the CA signing key outside the deployment.

The installer validates the chain, names, key and remaining lifetime before
preparing services. This bundle is separate from the gateway’s `--tls-bundle`.
PriceTag and both Praxis authentication chains use
`https://pricetag-maas:8080`. Host readiness and key tools use
`https://127.0.0.1:18086` and the prepared MaaS CA. Operators using the tools
through the standard local commands need no new arguments. For a direct
health check on the host:

```bash
sudo curl --noproxy '*' --fail --cacert /etc/praxis-pricetag/maas-ca/ca.pem \
  https://127.0.0.1:18086/health
```

TLS verifies the MaaS server and encrypts the connection. Trusted caller
headers and authorization continue to rely on the private service boundary.
A normal repeat start uses the saved transport and retains keys and database
state. Use the existing install guards for an already prepared directory.
For same-CA renewal, schedule downtime. With MaaS stopped, back up and replace
the managed leaf/key under
`/etc/praxis-pricetag/maas-tls/`, preserving ownership, mode and SELinux
labels. The normal start command verifies the managed certificate, key, CA and
required names before making service changes. Verify the host and private
callers after startup, and retain the protected backup until the new pair is accepted.
A CA change requires distributing the new trust bundle to callers and
restarting them before the old CA can be retired. Plan any migration of an
existing HTTP installation as a separate backup and cutover operation.

The standalone PriceTag validator and Mini's host tools refuse redirects for
these requests. The pinned Praxis key-validation filter retains its upstream
redirect behavior. Mini uses
the direct MaaS validation route, which returns a terminal response. Strict
redirect rejection in Praxis is separate from this deployment configuration.

## 4. Verify services

```console
svc systemctl --user status pricetag-maas.service \
  pricetag-metering.service pricetag-gateway.service --no-pager
loginctl show-user praxis-svc -p Linger
sudo curl --fail --cacert /etc/praxis-pricetag/ca.pem https://localhost:8443/login >/dev/null
```

Return to [dashboard and client setup](README.md#4-open-the-dashboards).
