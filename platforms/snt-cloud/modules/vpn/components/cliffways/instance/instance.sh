#!/bin/sh
# Lightsail puts its own commands before this script, 
# so the shebang is not honoured and the
# script runs under sh (dash): 
# keep it POSIX, e.g. no `set -o pipefail`
set -eu

cat > /etc/sysctl.d/99-bbr.conf <<'EOF'
net.core.default_qdisc=fq
net.ipv4.tcp_congestion_control=bbr
EOF
sysctl --system

# Install Xray using the official install script
bash -c "$(curl -fsSL https://github.com/XTLS/Xray-install/raw/main/install-release.sh)" @ install

# Write the Xray configuration to the config file
cat > /usr/local/etc/xray/config.json <<'EOF'
__XRAY_CONFIG__
EOF

systemctl enable xray
systemctl restart xray
