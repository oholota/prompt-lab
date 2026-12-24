If your network inspects TLS traffic, put the corporate root certificate here as a `.crt`
file (PEM format, "Base-64 encoded X.509"). The setup guide, step 8, explains how to export it.

No rebuild is needed: at every start the container adds each `.crt` file from this folder to
its trust store. Restart it with `docker compose up -d --force-recreate`.
Files without the `.crt` extension are ignored, and `.crt` files are not committed (.gitignore).
