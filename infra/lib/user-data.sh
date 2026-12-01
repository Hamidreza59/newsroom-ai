set -euxo pipefail

COMPOSE_VERSION=v5.6.1
COMPOSE_SHA256=42cfa75f51ad0ccf290bad37899e0038a8c10a0069e85233ecc1d53e3ff1347d

dnf install -y docker awscli
mkdir -p /etc/docker
cat > /etc/docker/daemon.json <<'JSON'
{ "log-driver": "json-file", "log-opts": { "max-size": "10m", "max-file": "3" } }
JSON
systemctl enable --now docker

plugin_dir=/usr/local/lib/docker/cli-plugins
if [ ! -x "$plugin_dir/docker-compose" ]; then
  mkdir -p "$plugin_dir"
  curl -fsSL -o /tmp/docker-compose "https://github.com/docker/compose/releases/download/${COMPOSE_VERSION}/docker-compose-linux-aarch64"
  echo "${COMPOSE_SHA256}  /tmp/docker-compose" | sha256sum -c -
  install -m 0755 /tmp/docker-compose "$plugin_dir/docker-compose"
  rm -f /tmp/docker-compose
fi

if [ ! -f /swapfile ]; then
  fallocate -l 2G /swapfile
  chmod 600 /swapfile
  mkswap /swapfile
fi
swapon --show=NAME | grep -qx /swapfile || swapon /swapfile
grep -q '^/swapfile' /etc/fstab || echo '/swapfile none swap sw 0 0' >> /etc/fstab

mkdir -p /srv/newsroom/out /srv/newsroom/data /etc/newsroom
chmod 755 /srv/newsroom /srv/newsroom/out /srv/newsroom/data

cat > /etc/newsroom/config <<CONF
BUCKET=${BUCKET}
AWS_REGION=${REGION}
AWS_DEFAULT_REGION=${REGION}
ECR_REGISTRY=${ECR_REGISTRY}
CONF

cat > /usr/local/bin/newsroom-up <<'SCRIPT'
#!/bin/bash
set -euo pipefail
. /etc/newsroom/config
export AWS_REGION AWS_DEFAULT_REGION
cd /srv/newsroom

aws ecr get-login-password | docker login --username AWS --password-stdin "$ECR_REGISTRY"
aws s3 cp "s3://$BUCKET/deploy/compose.prod.yml" /srv/newsroom/compose.prod.yml

tag=latest
[ -s /etc/newsroom/image-tag ] && tag=$(tr -d '[:space:]' < /etc/newsroom/image-tag)

umask 077
{
  aws ssm get-parameter --name /newsroom/env --with-decryption --query Parameter.Value --output text
  echo
  echo "ECR_REGISTRY=$ECR_REGISTRY"
  echo "IMAGE_TAG=$tag"
} > /etc/newsroom/compose.env

docker compose -p newsroom --env-file /etc/newsroom/compose.env -f compose.prod.yml pull
docker compose -p newsroom --env-file /etc/newsroom/compose.env -f compose.prod.yml up -d --remove-orphans
docker image prune -f
SCRIPT
chmod 755 /usr/local/bin/newsroom-up

cat > /etc/systemd/system/newsroom-compose.service <<'UNIT'
[Unit]
Description=Newsroom docker compose stack
After=docker.service network-online.target
Requires=docker.service
Wants=network-online.target
StartLimitIntervalSec=0

[Service]
Type=oneshot
RemainAfterExit=yes
ExecStart=/usr/local/bin/newsroom-up
Restart=on-failure
RestartSec=60
TimeoutStartSec=900

[Install]
WantedBy=multi-user.target
UNIT

cat > /etc/systemd/system/newsroom-sync.service <<'UNIT'
[Unit]
Description=Sync published newsroom content from S3
After=network-online.target
Wants=network-online.target

[Service]
Type=oneshot
EnvironmentFile=/etc/newsroom/config
ExecStart=/usr/bin/aws s3 sync s3://${BUCKET}/out /srv/newsroom/out --delete --only-show-errors
UNIT

cat > /etc/systemd/system/newsroom-sync.timer <<'UNIT'
[Unit]
Description=Sync published newsroom content every 10 minutes

[Timer]
OnBootSec=1min
OnUnitActiveSec=10min

[Install]
WantedBy=timers.target
UNIT

systemctl daemon-reload
systemctl enable --now newsroom-sync.timer
systemctl enable newsroom-compose.service
systemctl start --no-block newsroom-compose.service
