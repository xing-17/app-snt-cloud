#!/bin/bash
# Deliver a release to the Fortress node and have the app set itself up; safe to run again.
# Run as root by SSM. This only brings the code and settings in place: installing and running
# the service is the app's own `make setup` and `make restart`.
# Usage: [EXTRAS="uv extras"] [SETTING_URIS="s3 uris of the settings files"] [TOKEN_URI="s3 uri of the tunnel token"] \
#        [ENV_PARAMETER="SSM SecureString written to settings/.env"] \
#        deploy.sh <s3 uri of the code tarball> <release label>
set -euo pipefail

CODE_URI="$1"
RELEASE="$2"

RUN_AS=fortress
HOME_DIR=/opt/fortress

as_fortress() {
  runuser -u "$RUN_AS" -- env HOME="$HOME_DIR" PATH="$HOME_DIR/.local/bin:/usr/local/bin:/usr/bin:/bin" "$@"
}

command -v make >/dev/null 2>&1 || dnf install -y make

# The files below belong to the service user, so it exists before the code does
id "$RUN_AS" &>/dev/null || useradd --system --create-home --home-dir "$HOME_DIR" --shell /bin/bash "$RUN_AS"
install -d -o "$RUN_AS" -g "$RUN_AS" -m 755 "$HOME_DIR"
TMP="$(mktemp -d)"
trap 'rm -rf "$TMP"' EXIT
aws s3 cp "$CODE_URI" "$TMP/code.tar.gz" --only-show-errors

# Fetch every settings file before touching the node, so a failed download changes nothing
mkdir "$TMP/setting"
for _uri in ${SETTING_URIS:-}; do
  aws s3 cp "$_uri" "$TMP/setting/$(basename "$_uri")" --only-show-errors
done
if [ -n "${TOKEN_URI:-}" ]; then
  aws s3 cp "$TOKEN_URI" "$TMP/cloudflared.token" --only-show-errors
fi
if [ -n "${ENV_PARAMETER:-}" ]; then
  aws ssm get-parameter --name "$ENV_PARAMETER" --with-decryption \
    --query Parameter.Value --output text > "$TMP/env"
fi
chown -R "$RUN_AS": "$TMP"

# Overlay the release, dropping files the previous one had and this one does not.
# Settings, logs and the venv are not in the tarball, so they stay.
as_fortress bash -euo pipefail -c '
  home="$1"; tmp="$2"
  cd "$home"
  tar -tzf "$tmp/code.tar.gz" | grep -v "/$" | sort > "$tmp/new.list"
  if [ -f .release.list ]; then
    comm -23 .release.list "$tmp/new.list" | xargs -r -d "\n" rm -f --
  fi
  # -m: files get the extraction time, so no stale .pyc is trusted
  tar -xzmf "$tmp/code.tar.gz"
  mv "$tmp/new.list" .release.list
' _ "$HOME_DIR" "$TMP"

# This node's settings are exactly the files given; none given leaves the ones on the node
if [ -n "${SETTING_URIS:-}" ]; then
  install -d -o "$RUN_AS" -g "$RUN_AS" -m 700 "$HOME_DIR/settings"
  rm -f "$HOME_DIR"/settings/*.yaml "$HOME_DIR"/settings/*.yml
  install -o "$RUN_AS" -g "$RUN_AS" -m 600 "$TMP"/setting/* "$HOME_DIR/settings/"
fi
# The app reads settings/.env at start, which fills the ${NAME} of the settings
if [ -s "$TMP/env" ]; then
  install -d -o "$RUN_AS" -g "$RUN_AS" -m 700 "$HOME_DIR/settings"
  install -o "$RUN_AS" -g "$RUN_AS" -m 600 "$TMP/env" "$HOME_DIR/settings/.env"
fi

# The app installs itself: dependencies, service unit and, with a token, the tunnel connector
if [ -f "$TMP/cloudflared.token" ]; then
  CLOUDFLARED_TOKEN="$(cat "$TMP/cloudflared.token")"
  export CLOUDFLARED_TOKEN
fi
make -C "$HOME_DIR" setup
echo "$RELEASE" > "$HOME_DIR/.release"

if [ -f "$HOME_DIR/settings/system.yaml" ] && [ -f "$HOME_DIR/settings/services.yaml" ]; then
  make -C "$HOME_DIR" restart
  echo "fortress $RELEASE is running"
else
  echo "fortress $RELEASE installed; $HOME_DIR/settings has no system.yaml and services.yaml, so it is not started"
fi
