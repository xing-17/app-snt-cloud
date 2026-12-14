#!/bin/bash
# Provision and update the Fortress node; safe to run again. Run as root by SSM.
# Usage: [EXTRAS="uv extras"] [SETTING_URIS="s3 uris of the settings files"] \
#        deploy.sh <s3 uri of the code tarball> <release label>
set -euo pipefail

CODE_URI="$1"
RELEASE="$2"

RUN_AS=fortress
HOME_DIR=/opt/fortress
PYTHON=3.11

EXTRA_FLAGS=()
for _extra in ${EXTRAS:-}; do
  EXTRA_FLAGS+=(--extra "$_extra")
done

as_fortress() {
  runuser -u "$RUN_AS" -- env HOME="$HOME_DIR" PATH="$HOME_DIR/.local/bin:/usr/local/bin:/usr/bin:/bin" "$@"
}

id "$RUN_AS" &>/dev/null || useradd --system --create-home --home-dir "$HOME_DIR" --shell /bin/bash "$RUN_AS"
install -d -o "$RUN_AS" -g "$RUN_AS" -m 755 "$HOME_DIR"

[ -x "$HOME_DIR/.local/bin/uv" ] || as_fortress bash -c 'curl -LsSf https://astral.sh/uv/install.sh | sh'

TMP="$(mktemp -d)"
trap 'rm -rf "$TMP"' EXIT
aws s3 cp "$CODE_URI" "$TMP/code.tar.gz" --only-show-errors
# Fetch every settings file before touching the node, so a failed download changes nothing
mkdir "$TMP/setting"
for _uri in ${SETTING_URIS:-}; do
  aws s3 cp "$_uri" "$TMP/setting/$(basename "$_uri")" --only-show-errors
done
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

cd "$HOME_DIR"
as_fortress uv sync --frozen --python "$PYTHON" "${EXTRA_FLAGS[@]}"

cat > /etc/systemd/system/fortress.service <<EOF
[Unit]
Description=Fortress
After=network-online.target
Wants=network-online.target

[Service]
User=$RUN_AS
WorkingDirectory=$HOME_DIR
ExecStart=$HOME_DIR/.venv/bin/fortress start --setting-path $HOME_DIR/settings
Restart=always
RestartSec=5

[Install]
WantedBy=multi-user.target
EOF
systemctl daemon-reload
systemctl enable fortress >/dev/null 2>&1

echo "$RELEASE" > "$HOME_DIR/.release"

if [ -f "$HOME_DIR/settings/system.yaml" ] && [ -f "$HOME_DIR/settings/services.yaml" ]; then
  systemctl restart fortress
  sleep 5
  systemctl is-active --quiet fortress || { journalctl -u fortress -n 30 --no-pager; exit 1; }
  echo "fortress $RELEASE is running"
else
  echo "fortress $RELEASE installed; $HOME_DIR/settings has no system.yaml and services.yaml, so it is not started"
fi
