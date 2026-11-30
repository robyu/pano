# TODO

- [ ] vsftpd: passive-mode FTP listing failed from the Mac with
      `500 OOPS: vsf_sysutil_bind, maximum number of attempts to find a
      listening port exceeded`; active mode worked. Check the vsftpd PASV
      port range / exhaustion in `docker-vsftpd/vsftp*.conf`.
      Observed 2026-11-29 while verifying camera FTP uploads; cameras were
      still uploading normally at the time.
- [ ] vsftpd: add log rotation (Docker log size/count or logrotate) so
      vsftpd logs don't grow unbounded.

- [ ] investigate possibility of using SMB instead of FTP
