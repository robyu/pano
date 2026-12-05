#!/bin/sh

#
# still needed?
chmod a+w /dev/pts/0

ln -svf /var/FTP     /var/www/localhost/htdocs/FTP
ln -svf /var/derived /var/www/localhost/htdocs/derived

lighttpd -D -f /etc/lighttpd/lighttpd.conf &
LIGHTTPD_PID=$!
trap 'kill "$LIGHTTPD_PID" 2>/dev/null' TERM INT

logrotate -s /var/log/logrotate-lighttpd.status /etc/logrotate.d/lighttpd
while :; do sleep 3600; logrotate -s /var/log/logrotate-lighttpd.status /etc/logrotate.d/lighttpd; done &

tail -n 0 -F /var/log/lighttpd-access.log &
tail -n 0 -F /var/log/lighttpd-error.log &

wait "$LIGHTTPD_PID"
