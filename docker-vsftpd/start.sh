#!/bin/bash

CONF_FILE="/etc/vsftp/vsftp.conf"

if [ "$1" = "ftp" ]; then
 echo "Launching vsftp on ftp protocol"
fi

if [ "$1" = "ftps" ]; then
 echo "Launching vsftp on ftps protocol"
 CONF_FILE="/etc/vsftp/vsftp_ftps.conf"
fi

if [ "$1" = "ftps_implicit" ]; then
 echo "Launching vsftp on ftps protocol in implicit mode"
 CONF_FILE="/etc/vsftp/vsftp_ftps_implicit.conf"
fi

if [ "$1" = "ftps_tls" ]; then
 echo "Launching vsftp on ftps with TLS only protocol"
 CONF_FILE="/etc/vsftp/vsftp_ftps_tls.conf"
fi

if [ -n "$PASV_ADDRESS" ]; then
  echo "Activating passv on $PASV_ADDRESS"
  echo "pasv_address=$PASV_ADDRESS" >> $CONF_FILE
 fi

# If TLS flag is set and no certificate exists, generate it
if [ ! -e /etc/vsftpd/private/vsftpd.pem ] && [[ "$CONF_FILE" == *"ftps"* ]]
then
    echo "Generating self-signed certificate"
    mkdir -p /etc/vsftpd/private

    openssl req -x509 -nodes -days 7300 \
        -newkey rsa:2048 -keyout /etc/vsftpd/private/vsftpd.pem -out /etc/vsftpd/private/vsftpd.pem \
        -subj "/C=FR/O=My company/CN=example.org"
    openssl pkcs12 -export -out /etc/vsftpd/private/vsftpd.pkcs12 -in /etc/vsftpd/private/vsftpd.pem -passout pass:

    chmod 600 /etc/vsftpd/private/vsftpd.pem
    chmod 600 /etc/vsftpd/private/vsftpd.pkcs12
fi

/usr/sbin/vsftpd "$CONF_FILE" &
VSFTPD_PID=$!
mkdir -p /var/run/vsftpd
echo "$VSFTPD_PID" > /var/run/vsftpd/vsftpd.pid
trap 'kill "$VSFTPD_PID" 2>/dev/null; rm -f /var/run/vsftpd/vsftpd.pid' TERM INT

while :; do sleep 3600; /usr/sbin/logrotate -s /var/log/vsftpd/logrotate-vsftpd.status /etc/logrotate.d/vsftpd; done &
LOGROTATE_PID=$!

tail -n 0 -F /var/log/vsftpd/vsftpd.log &
TAIL_PID=$!

tail -n 0 -F /var/log/vsftpd/vsftpd-connection.log &
TAIL_CONN_PID=$!

wait "$VSFTPD_PID"
