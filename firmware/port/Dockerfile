# x86-64 Linux build box for the FM-1 (JieLi ships Linux x86-64 binaries only).
# On Apple silicon this runs under Rosetta via Docker Desktop / OrbStack / colima.
FROM --platform=linux/amd64 debian:bookworm-slim
ARG PWSH_VERSION=7.4.6
RUN apt-get update && apt-get install -y --no-install-recommends \
        ca-certificates curl git python3 xz-utils libicu72 libssl3 \
    && rm -rf /var/lib/apt/lists/* \
    && mkdir -p /opt/pwsh \
    && curl -fsSL "https://github.com/PowerShell/PowerShell/releases/download/v${PWSH_VERSION}/powershell-${PWSH_VERSION}-linux-x64.tar.gz" \
       | tar -xz -C /opt/pwsh && chmod +x /opt/pwsh/pwsh && ln -s /opt/pwsh/pwsh /usr/local/bin/pwsh
ENV POWERSHELL_TELEMETRY_OPTOUT=1
