#!/bin/sh
# One-time setup so the udi-lotuslantern-ble plugin can manage the eisy's
# Bluetooth adapter. Plugins run as a normal user, not root, but switching LE
# on, scanning and cancelling a stuck connection need root.
#
# Run it from the plugin's folder while the plugin is running, so it can see
# which user runs it. That is "admin" under PG3; eisy-ui plugins live under
# /var/eisyui/ns/ and may run as another user.
#
#   cd /var/eisyui/ns/<slot folder>      (eisy-ui; or ~/nodeservers/... under PG3)
#   sudo sh tools/install_privileges.sh            # user running the plugin, else admin
#   sudo sh tools/install_privileges.sh someuser   # a user you name
#   sudo sh tools/install_privileges.sh --check    # show the plugin's user and the rule
#   sudo sh tools/install_privileges.sh --remove   # undo
#
# It allows exactly two programs, both root-owned and outside the plugin's
# folder, to run as root without a password:
#   /usr/sbin/hccontrol                         (FreeBSD's Bluetooth tool)
#   /usr/local/libexec/lotuslantern-hci-cancel  (copy of tools/hci_cancel.py)
# Nothing from the plugin's own (user-writable) folder runs as root.

set -eu

HELPER=/usr/local/libexec/lotuslantern-hci-cancel
RULE=/usr/local/etc/sudoers.d/lotuslantern-ble
VISUDO=/usr/local/sbin/visudo
HERE=$(cd "$(dirname "$0")" && pwd)

if [ "$(id -u)" -ne 0 ]; then
    echo "Run with sudo: sudo sh tools/install_privileges.sh" >&2
    exit 1
fi

# The user the running plugin belongs to, if it is running. ps prints the
# numeric uid so long user names are not cut short.
plugin_user() {
    # Only a Python process running the plugin, not a shell or grep that merely
    # mentions its name, e.g. "/usr/local/bin/python3 udi-lotuslantern-ble.py".
    uid=$(ps -axo uid=,command= | awk '$2 ~ /python[0-9.]*$/ && $3 ~ /udi-lotuslantern-ble\.py$/ {print $1; exit}')
    [ -n "$uid" ] && id -nu "$uid" 2>/dev/null
}

if [ "${1:-}" = "--check" ]; then
    running=$(plugin_user || true)
    if [ -n "$running" ]; then
        echo "Plugin is running as: $running"
    else
        echo "Plugin is not running (start it in eisy-ui, then check again)."
    fi
    if [ -f "$RULE" ]; then
        echo "Installed rule ($RULE):"
        grep -v '^#' "$RULE"
        if [ -n "$running" ] && [ "$running" != root ] && ! grep -q "^$running " "$RULE"; then
            echo "MISMATCH: the rule is not for $running. Run: sudo sh tools/install_privileges.sh $running"
        fi
    else
        echo "No rule installed yet."
    fi
    [ -x "$HELPER" ] && echo "Cancel helper: $HELPER" || echo "Cancel helper: not installed"
    exit 0
fi

if [ "${1:-}" = "--remove" ]; then
    rm -f "$RULE" "$HELPER"
    echo "Removed $RULE and $HELPER."
    exit 0
fi

if [ -n "${1:-}" ]; then
    USER_NAME=$1
else
    USER_NAME=$(plugin_user || true)
    if [ -n "$USER_NAME" ]; then
        echo "The plugin is running as $USER_NAME."
    else
        USER_NAME=admin
        echo "The plugin is not running; assuming user admin (PG3). Under eisy-ui, start the"
        echo "plugin first and run this again, or name the user: sudo sh $0 <user>"
    fi
fi
if [ "$USER_NAME" = root ]; then
    echo "The plugin runs as root, so it needs no sudo rule. Installing only the cancel helper."
    mkdir -p /usr/local/libexec
    install -o root -g wheel -m 0755 "$HERE/hci_cancel.py" "$HELPER"
    exit 0
fi
if ! id "$USER_NAME" >/dev/null 2>&1; then
    echo "No such user: $USER_NAME" >&2
    exit 1
fi

# 1. Root-owned copy of the cancel helper.
mkdir -p /usr/local/libexec
install -o root -g wheel -m 0755 "$HERE/hci_cancel.py" "$HELPER"

# 2. Scoped sudo rule, validated before it goes live.
mkdir -p /usr/local/etc/sudoers.d
TMP=$(mktemp /tmp/lotuslantern-sudoers.XXXXXX)
cat > "$TMP" <<EOF
# Installed by udi-lotuslantern-ble tools/install_privileges.sh
$USER_NAME ALL=(root) NOPASSWD: /usr/sbin/hccontrol, $HELPER
EOF
if [ -x "$VISUDO" ] && ! "$VISUDO" -cf "$TMP" >/dev/null; then
    rm -f "$TMP"
    echo "sudo rule failed validation; nothing changed." >&2
    exit 1
fi
install -o root -g wheel -m 0440 "$TMP" "$RULE"
rm -f "$TMP"

# 3. Make sure sudo reads sudoers.d (FreeBSD's default sudoers does).
if ! grep -Eq '^[@#]includedir[[:space:]]+/usr/local/etc/sudoers.d' /usr/local/etc/sudoers 2>/dev/null; then
    echo "WARNING: /usr/local/etc/sudoers has no '@includedir /usr/local/etc/sudoers.d' line;"
    echo "         the rule in $RULE will not take effect until it does."
fi

# 4. Check it works as that user, and switch LE on now.
if su -m "$USER_NAME" -c "/usr/local/bin/sudo -n /usr/sbin/hccontrol -n ubt0hci read_le_host_support" >/dev/null 2>&1; then
    echo "OK: $USER_NAME can now run hccontrol and the cancel helper without a password."
else
    echo "WARNING: test as $USER_NAME failed; check 'sudo -l -U $USER_NAME'."
fi
/usr/sbin/hccontrol -n ubt0hci write_le_host_support 1 0 >/dev/null 2>&1 || true
/usr/sbin/hccontrol -n ubt0hci le_enable enable >/dev/null 2>&1 || true
echo "Done. Restart the plugin (eisy-ui: Plugins; or PG3)."
