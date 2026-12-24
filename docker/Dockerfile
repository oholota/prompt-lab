# Course image: Python 3.11, the pinned packages, git. Jupyter on 8888, Streamlit on 8501.
# Built once by the trainer and handed out ready to run (docker load), so nothing is
# downloaded on a participant's machine. The repository is mounted at /workspace at run time.
FROM python:3.11-slim

# Corporate TLS inspection: *.crt files in docker/certs/ are added to the system trust store,
# which the openai SDK uses. At build time (for the trainer's build behind TLS inspection)
# and again at every start by the entrypoint (for participants: no rebuild needed).
COPY docker/certs/ /usr/local/share/ca-certificates/course/
RUN update-ca-certificates \
 && apt-get update \
 && apt-get install -y --no-install-recommends git \
 && rm -rf /var/lib/apt/lists/*

ENV PIP_CERT=/etc/ssl/certs/ca-certificates.crt \
    PIP_NO_CACHE_DIR=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1
COPY requirements.txt constraints.txt /tmp/
RUN pip install -r /tmp/requirements.txt

# The mounted repository belongs to another user id; let git work in it anyway.
RUN git config --system --add safe.directory /workspace

ENV PYTHONPATH=/workspace \
    PYTHONUNBUFFERED=1
WORKDIR /workspace
COPY docker/entrypoint.sh /usr/local/bin/entrypoint.sh
RUN chmod +x /usr/local/bin/entrypoint.sh
ENTRYPOINT ["/usr/local/bin/entrypoint.sh"]
EXPOSE 8888 8501
# No token, so participants just open http://localhost:8888. Two things keep that safe:
# the port is published on 127.0.0.1 only (docker-compose.yml), and allow_remote_access=False
# keeps Jupyter's Host header check on, so a web page cannot reach it by DNS rebinding
# (requests must say Host: localhost or a loopback address, anything else gets 403).
CMD ["jupyter", "lab", "--ip=0.0.0.0", "--port=8888", "--no-browser", "--allow-root", \
     "--IdentityProvider.token=", "--ServerApp.password=", "--ServerApp.root_dir=/workspace", \
     "--ServerApp.allow_remote_access=False", "--ServerApp.local_hostnames=localhost"]
