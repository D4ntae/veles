FROM python:3.11-slim-bookworm

# Crystal Palace is available through its bundled `cpl` wrapper.
# build-essential, curl, and gnupg are needed only while installing xwin and
# configuring the LLVM repository; removing them keeps the runtime toolchain
# limited to the programs used by Veles builds.
RUN apt-get update \
    && DEBIAN_FRONTEND=noninteractive apt-get install -y --no-install-recommends \
        build-essential curl gnupg ca-certificates \
    && curl -sSf https://apt.llvm.org/llvm-snapshot.gpg.key \
       | gpg --dearmor -o /usr/share/keyrings/llvm-archive-keyring.gpg \
    && echo "deb [signed-by=/usr/share/keyrings/llvm-archive-keyring.gpg] http://apt.llvm.org/bookworm/ llvm-toolchain-bookworm-22 main" \
       > /etc/apt/sources.list.d/llvm.list \
    && apt-get update \
    && DEBIAN_FRONTEND=noninteractive apt-get install -y --no-install-recommends \
        make clang-22 llvm-22 lld-22 \
        gcc-mingw-w64-x86-64-win32 binutils-mingw-w64-x86-64 mingw-w64-x86-64-dev \
        default-jre-headless openssl osslsigncode p7zip-full \
    && curl --proto '=https' --tlsv1.2 -sSf https://sh.rustup.rs \
       | sh -s -- -y --profile minimal \
    && /root/.cargo/bin/cargo install xwin \
    && /root/.cargo/bin/xwin --accept-license --temp splat \
       --output /opt/xwin \
    && apt-get purge -y --auto-remove build-essential curl gnupg \
    && rm -rf /var/lib/apt/lists/* /.xwin-cache \
        /root/.cargo /root/.rustup

COPY deployment/tools/crystal-palace /opt/crystal-palace
RUN ln -s /opt/crystal-palace/cpl /usr/local/bin/cpl \
    && cpl >/dev/null

# Keep the source template and SDK immutable at runtime. The unprivileged
# entrypoint copies the template into the bounded, disposable /work mount.
WORKDIR /opt/veles
COPY . /opt/veles
COPY deployment/presets/ /app/presets/
RUN python -m pip install --no-cache-dir -r requirements.txt -r deployment/requirements.txt \
    && groupadd --gid 10001 veles \
    && useradd --uid 10001 --gid veles --create-home veles \
    && mkdir -p /data/artifacts /app/presets /app/payloads /work \
    && chown -R veles:veles /data /work \
    && chmod 0700 /data /work \
    && chmod -R a+rX,go-w /opt/veles /opt/xwin /app/presets \
    && install -m 0755 deployment/entrypoint.sh /usr/local/bin/veles-entrypoint

# apt.llvm.org installs the complete toolchain under this versioned prefix;
# expose tools such as llvm-rc that do not receive an unversioned /usr/bin link.
ENV PATH="/usr/lib/llvm-22/bin:${PATH}" \
    HOME=/home/veles \
    XWIN_DIR=/opt/xwin \
    PYTHONDONTWRITEBYTECODE=1 \
    VELES_DATA_DIR=/data \
    VELES_PRESET_DIR=/app/presets \
    VELES_PAYLOAD_DIR=/app/payloads \
    VELES_BUILD_WORKSPACE=/work/veles \
    VELES_BUILD_TIMEOUT=900

USER 10001:10001
ENTRYPOINT ["/usr/local/bin/veles-entrypoint"]
EXPOSE 8000
CMD ["uvicorn", "deployment.app.main:app", "--host", "0.0.0.0", "--port", "8000", "--workers", "1"]
