# A fresh Ubuntu 24.04 "computer" with systemd (user services, linger) for timing `mcp-gateway setup`.
# Nothing of mcp-gateway is in the image: it comes from the one-line installer at test time.
FROM ubuntu:24.04
ENV DEBIAN_FRONTEND=noninteractive
RUN apt-get update && apt-get install -y --no-install-recommends \
      systemd systemd-sysv dbus dbus-user-session python3 python3-pip python3-venv curl ca-certificates \
      procps iproute2 xz-utils openssh-client \
    && apt-get clean && rm -rf /var/lib/apt/lists/*
# One ordinary user, lingering (its services start at boot, like `loginctl enable-linger`).
RUN useradd -m -s /bin/bash -u 1001 tester && mkdir -p /var/lib/systemd/linger && touch /var/lib/systemd/linger/tester \
    && systemctl mask systemd-firstboot.service getty.target console-getty.service 2>/dev/null || true
STOPSIGNAL SIGRTMIN+3
CMD ["/sbin/init"]
