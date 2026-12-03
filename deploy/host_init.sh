#!/bin/bash
set -euo pipefail
# Amazon Linux 2023. Run only on the template's dual-interface host.
# Supply a reviewed Compose release tag and independently verified SHA-256.
: "${COMPOSE_VERSION:?}" "${COMPOSE_SHA256:?}"
[[ $COMPOSE_VERSION =~ ^v[0-9]+\.[0-9]+\.[0-9]+$ && $COMPOSE_SHA256 =~ ^[a-f0-9]{64}$ ]]
script_dir=$(cd "$(dirname "$0")" && pwd)
install -m 0755 "$script_dir/egress-route.sh" /usr/local/sbin/dcr-egress-route
cat > /etc/systemd/system/dcr-egress-route.service <<'UNIT'
[Unit]
Description=Route outbound traffic through the pilot egress interface
Wants=network-online.target
After=network-online.target systemd-networkd.service
[Service]
Type=oneshot
ExecStart=/usr/local/sbin/dcr-egress-route
RemainAfterExit=yes
[Install]
WantedBy=multi-user.target
UNIT
systemctl daemon-reload
systemctl enable --now dcr-egress-route.service
dnf install -y docker python3.12
aws --version
install -d -m 0755 /usr/local/lib/docker/cli-plugins
curl --fail --silent --show-error --location "https://github.com/docker/compose/releases/download/$COMPOSE_VERSION/docker-compose-linux-x86_64" -o /tmp/docker-compose
printf '%s  %s\n' "$COMPOSE_SHA256" /tmp/docker-compose | sha256sum -c -
install -m 0755 /tmp/docker-compose /usr/local/lib/docker/cli-plugins/docker-compose
rm /tmp/docker-compose
systemctl enable --now docker
install -d -m 0700 /opt/dcr-pilot
systemctl enable --now amazon-ssm-agent
