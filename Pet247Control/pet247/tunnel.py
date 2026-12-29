"""Link to a small rented server, for homes that share their internet address (CGNAT).

    tracker -> server port 5247 -> encrypted SSH link that this laptop opened -> Pet247

The laptop calls out, so no router rule is needed. Uses the ssh program that is part of Windows. The key in data/
may only open this one port on the server: no commands, no files, no other connections.
"""
import asyncio
import logging
import re
import shutil
import subprocess
import time

log = logging.getLogger("tunnel")
HOST = re.compile(r"[A-Za-z0-9](?:[A-Za-z0-9.-]{0,98}[A-Za-z0-9])?")
HIDE = getattr(subprocess, "CREATE_NO_WINDOW", 0)
TROUBLE = (("permission denied", "The server does not know this laptop yet. Paste the setup command on the server again."),
           ("remote port forwarding failed", "The server refused the port. Paste the setup command on the server again, or wait 2 minutes if the link just dropped."),
           ("host key verification failed", "The server's identity changed. If you reinstalled it, press Forget server and connect again. If not, do not continue."),
           ("could not resolve", "That server address does not exist. Check the spelling."),
           ("connection refused", "The server is on, but does not accept SSH."),
           ("timed out", "The server does not answer. Check that it is on and allows SSH (port 22)."),
           ("unprotected private key", "Windows lets other accounts read the key file, so SSH refuses it. Move Pet247 to a folder of your own."))

SETUP = r"""sudo bash <<'PET247'
set -e
id pet247 >/dev/null 2>&1 || useradd --create-home --shell /usr/sbin/nologin pet247
install -d -m 700 -o pet247 -g pet247 /home/pet247/.ssh
echo 'restrict,port-forwarding,permitlisten="0.0.0.0:@PORT@" @KEY@' > /home/pet247/.ssh/authorized_keys
chown pet247:pet247 /home/pet247/.ssh/authorized_keys
chmod 600 /home/pet247/.ssh/authorized_keys
cat > /etc/ssh/sshd_config.d/10-pet247.conf <<'CONF'
Match User pet247
  GatewayPorts clientspecified
  AllowTcpForwarding remote
  PasswordAuthentication no
  ClientAliveInterval 30
  ClientAliveCountMax 3
CONF
# Newer Ubuntu starts SSH only at the first login: its folder may be missing, and there may be nothing to reload yet.
mkdir -p /run/sshd
sshd -t
systemctl try-reload-or-restart ssh 2>/dev/null || systemctl try-reload-or-restart sshd
if ufw status 2>/dev/null | grep -q 'Status: active'; then ufw allow @PORT@/tcp; fi
if iptables -S INPUT 2>/dev/null | grep -qE 'REJECT|DROP'; then
  iptables -C INPUT -p tcp --dport @PORT@ -j ACCEPT 2>/dev/null || iptables -I INPUT -p tcp --dport @PORT@ -j ACCEPT
  command -v netfilter-persistent >/dev/null && netfilter-persistent save || true
fi
echo 'Pet247 server is ready.'
PET247"""


def explain(text):
    low = text.lower()
    return next((say for key, say in TROUBLE if key in low), None)


class Tunnel:
    def __init__(self, folder, local_port, ssh_port=22, user="pet247", port=5247):
        self.folder, self.local_port, self.ssh_port, self.user, self.port = folder, local_port, ssh_port, user, port
        self.key, self.known = folder / "server_key", folder / "server_known"
        self.host, self.state, self.text, self.since = "", "off", "", None      # off / connecting / on / trouble
        self.proc, self.task = None, None

    def public_key(self):
        """Makes the key on first use. The private half never leaves this folder."""
        if not self.key.exists():
            self.folder.mkdir(parents=True, exist_ok=True)
            tool = shutil.which("ssh-keygen")
            if not tool:
                raise ValueError("Windows' OpenSSH client is missing. Add it under Settings, System, Optional features.")
            subprocess.run([tool, "-q", "-t", "ed25519", "-N", "", "-C", "pet247", "-f", str(self.key)], check=True, capture_output=True,
                           stdin=subprocess.DEVNULL, timeout=30, creationflags=HIDE)
        return " ".join(self.key.with_suffix(".pub").read_text().split()[:2])

    def setup_command(self):
        return SETUP.replace("@KEY@", self.public_key()).replace("@PORT@", str(self.port))

    def start(self, host):
        if not HOST.fullmatch(host):
            raise ValueError("Type only the server's address, such as 203.0.113.10")
        self.stop()
        self.host = host
        self.task = asyncio.create_task(self.run())

    def stop(self):
        if self.task:
            self.task.cancel()
        self.end()
        self.task, self.state, self.text, self.since = None, "off", "", None

    def end(self):
        if self.proc and self.proc.returncode is None:
            try:
                self.proc.kill()
            except ProcessLookupError:
                pass

    def forget(self):
        self.stop()
        self.known.unlink(missing_ok=True)

    async def run(self):
        wait = 3
        while True:
            self.state = "connecting" if self.state != "trouble" else "trouble"
            t0, reason = time.time(), ""
            try:
                await asyncio.to_thread(self.public_key)
                self.proc = await asyncio.create_subprocess_exec(
                    shutil.which("ssh") or "ssh", "-v", "-N", "-T", "-F", "none", "-i", str(self.key), "-p", str(self.ssh_port),
                    *(x for o in ("IdentitiesOnly=yes", "BatchMode=yes", "ExitOnForwardFailure=yes", "ServerAliveInterval=30", "ServerAliveCountMax=3",
                                  "ConnectTimeout=15", "StrictHostKeyChecking=accept-new", f'UserKnownHostsFile="{self.known.as_posix()}"') for x in ("-o", o)),
                    "-R", f"0.0.0.0:{self.port}:127.0.0.1:{self.local_port}", "-l", self.user, "--", self.host,
                    stdin=asyncio.subprocess.DEVNULL, stdout=asyncio.subprocess.DEVNULL, stderr=asyncio.subprocess.PIPE, creationflags=HIDE)
                while line := await self.proc.stderr.readline():
                    line = line.decode("utf8", "replace").strip()
                    if "remote forward success" in line:
                        self.state, self.text, self.since, wait = "on", "", time.time(), 3
                        log.info("linked to %s", self.host)
                    elif not line.startswith("debug"):
                        reason = explain(line) or reason
                await self.proc.wait()
            except (OSError, ValueError, subprocess.SubprocessError) as e:
                reason = str(e)
            finally:
                self.end()
            self.state, self.since = "trouble", None
            self.text = reason or ("The link dropped. Pet247 is trying again." if time.time() - t0 > 20 else "The server closed the link.")
            log.info("%s: %s", self.host, self.text)
            await asyncio.sleep(wait)
            wait = min(60, wait * 2)
