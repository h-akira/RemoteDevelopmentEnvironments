FROM ubuntu:24.04

RUN apt-get update \
    && DEBIAN_FRONTEND=noninteractive apt-get install -y --no-install-recommends \
      bash ca-certificates curl git gzip libc6 libstdc++6 openssh-server sudo tar \
    && apt-get clean \
    && useradd --create-home --uid 10001 --user-group --shell /bin/bash developer \
    && printf '%s\n' 'developer ALL=(root) NOPASSWD: ALL' > /etc/sudoers.d/developer \
    && chmod 0440 /etc/sudoers.d/developer \
    && visudo -cf /etc/sudoers \
    && install -d -m 0755 /run/sshd /run/dev-ssh /workspace

COPY container-entrypoint.sh /usr/local/bin/container-entrypoint
RUN chmod 0755 /usr/local/bin/container-entrypoint
WORKDIR /workspace
EXPOSE 22
ENTRYPOINT ["/usr/local/bin/container-entrypoint"]
