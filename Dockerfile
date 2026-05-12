FROM ubuntu:26.04

ENV HOME=/home/zoomrec \
    TZ=Europe/Berlin \
    TERM=xfce4-terminal \
    START_DIR=/start \
    DEBIAN_FRONTEND=noninteractive \
    VNC_RESOLUTION=1024x576 \
    VNC_COL_DEPTH=24 \
    VNC_PW=zoomrec \
    VNC_PORT=5901 \
    DISPLAY=:1

# TigerVNC version -- pass --build-arg TIGERVNC_SHA256=<hash> to verify
ARG TIGERVNC_VERSION=1.16.0
ARG TIGERVNC_SHA256=""

# Add user
RUN useradd -ms /bin/bash zoomrec -d ${HOME}
WORKDIR ${HOME}

COPY res/requirements.txt ${HOME}/res/requirements.txt

# Install system packages, TigerVNC, Xfce, Zoom, FFmpeg, Python
RUN apt-get update && \
    apt-get install --no-install-recommends -y \
        ca-certificates \
        libnss3 \
        openssl \
        wget \
        locales \
        bzip2 \
        tzdata && \
# Generate locales for en_US.UTF-8
    locale-gen en_US.UTF-8 && \
# Install TigerVNC
    wget -q -O tigervnc.tar.gz \
        "https://sourceforge.net/projects/tigervnc/files/stable/${TIGERVNC_VERSION}/tigervnc-${TIGERVNC_VERSION}.x86_64.tar.gz" && \
    if [ -n "$TIGERVNC_SHA256" ]; then \
        echo "$TIGERVNC_SHA256  tigervnc.tar.gz" | sha256sum -c -; \
    fi && \
    tar xz -f tigervnc.tar.gz --strip 1 -C / && \
    rm -f tigervnc.tar.gz && \
# Install Xfce UI
    apt-get install --no-install-recommends -y \
        supervisor \
        xfce4 \
        xfce4-goodies \
        xfce4-pulseaudio-plugin \
        xfce4-terminal \
        xubuntu-icon-theme && \
# Install PulseAudio
    apt-get install --no-install-recommends -y \
        pulseaudio \
        pavucontrol && \
# Install necessary packages
    apt-get install --no-install-recommends -y \
        ibus \
        dbus-user-session \
        dbus-x11 \
        dbus \
        at-spi2-core \
        xauth \
        x11-xserver-utils \
        libxkbcommon-x11-0 && \
# Install Zoom dependencies
    apt-get install --no-install-recommends -y \
        libxcb-xinerama0 \
        libglib2.0-0 \
        libxcb-shape0 \
        libxcb-shm0 \
        libxcb-xfixes0 \
        libxcb-randr0 \
        libxcb-image0 \
        libfontconfig1 \
        libgl1 \
        libegl1 \
        libxi6 \
        libsm6 \
        libxrender1 \
        libpulse0 \
        libxcomposite1 \
        libxslt1.1 \
        libsqlite3-0 \
        libxcb-keysyms1 \
        libxcb-xtest0 && \
# Install Zoom (uses /latest/ URL; Zoom deprecates old versions quickly)
    wget -q -O zoom_amd64.deb https://zoom.us/client/latest/zoom_amd64.deb && \
    dpkg -i zoom_amd64.deb && \
    apt-get -f install -y && \
    rm -f zoom_amd64.deb && \
# Install FFmpeg
    apt-get install --no-install-recommends -y \
        ffmpeg \
        libavcodec-extra && \
# Install Python dependencies
    apt-get install --no-install-recommends -y \
        python3 \
        python3-pip \
        python3-tk \
        python3-dev \
        python3-setuptools \
        scrot && \
    pip3 install --upgrade --no-cache-dir -r ${HOME}/res/requirements.txt && \
# Install VLC (optional)
    apt-get install --no-install-recommends -y vlc && \
# Clean up
    apt-get autoremove --purge -y && \
    apt-get autoclean -y && \
    apt-get clean -y && \
    rm -rf /var/lib/apt/lists/*

# Allow access to PulseAudio
RUN adduser zoomrec pulse-access

USER zoomrec

# Add home resources
COPY res/home/ ${HOME}/

# Add startup scripts
COPY res/entrypoint.sh ${START_DIR}/entrypoint.sh
COPY res/xfce.sh ${START_DIR}/xfce.sh

# Add application files
COPY zoomrec.py ${HOME}/
COPY ui_app.py ${HOME}/
COPY ui_backend.py ${HOME}/
COPY templates ${HOME}/templates
COPY static ${HOME}/static
COPY res/img ${HOME}/img

# Set permissions
USER 0
RUN sed -i 's/\r$//' ${START_DIR}/entrypoint.sh ${START_DIR}/xfce.sh && \
    chmod a+x ${START_DIR}/entrypoint.sh && \
    chmod -R u+rw ${START_DIR} && \
    chown -R zoomrec:zoomrec ${HOME} && \
    find ${HOME}/ -name '*.sh' -exec chmod -v a+x {} + && \
    find ${HOME}/ -name '*.desktop' -exec chmod -v a+x {} +

EXPOSE ${VNC_PORT}
EXPOSE 8080

HEALTHCHECK --interval=60s --timeout=5s --start-period=30s --retries=3 \
    CMD wget -q --spider http://localhost:${ZOOMREC_UI_PORT:-8080}/ || exit 1

USER zoomrec
CMD ["/start/entrypoint.sh"]
