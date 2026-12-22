#!/bin/bash
# Runs once, as root, right after the v77 update installs (woodradio-admin post-update).
# Puts in the safety net for updates that install themselves from GitHub:
# if a new version hasn't confirmed it's running 10 minutes after it was
# installed, the previous version goes back and the bad one is noted.
RADIO_USER=${RADIO_USER:-juge88}

cat > /usr/local/bin/woodradio-update-guard <<SH
#!/bin/bash
U=$RADIO_USER
H=/home/\$U
P=\$H/woodradio-update-pending
B=\$H/woodradio-before-update.tar.gz
[ -f "\$P" ] || exit 0
read ts ver < "\$P"
now=\$(date +%s)
[ \$((now - \${ts:-now})) -ge 600 ] || exit 0
if [ -f "\$B" ]; then
    runuser -u "\$U" -- tar xzf "\$B" -C "\$H" --exclude='woodradio/config.py' --exclude='woodradio/settings'
    echo "\$ver" >> "\$H/woodradio-update-rolledback"
    chown "\$U": "\$H/woodradio-update-rolledback"
    logger -t woodradio-update-guard "v\$ver didn't start - put the previous version back"
fi
rm -f "\$P"
systemctl restart woodradio.service
SH
chmod 755 /usr/local/bin/woodradio-update-guard

printf '[Unit]\nDescription=Put the previous wood radio version back if a new one will not start\n\n[Service]\nType=oneshot\nExecStart=/usr/local/bin/woodradio-update-guard\n' \
    > /etc/systemd/system/woodradio-update-guard.service
printf '[Unit]\nDescription=Check on wood radio updates every 2 minutes\n\n[Timer]\nOnBootSec=4min\nOnUnitActiveSec=2min\n\n[Install]\nWantedBy=timers.target\n' \
    > /etc/systemd/system/woodradio-update-guard.timer
systemctl daemon-reload
systemctl enable --now woodradio-update-guard.timer >/dev/null 2>&1
echo "update guard: $(systemctl is-active woodradio-update-guard.timer)"
