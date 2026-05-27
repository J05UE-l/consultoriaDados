FROM debian:bookworm-slim

RUN apt-get update && apt-get install -y --no-install-recommends \
    ca-certificates \
    curl \
    unzip \
    && rm -rf /var/lib/apt/lists/*

# Download latest Obscura release
RUN curl -L -o /tmp/obscura.zip \
    "https://github.com/tomp2p/obscura/releases/download/v0.3.0/obscura-x86_64-unknown-linux-gnu.zip" \
    && unzip /tmp/obscura.zip -d /usr/local/bin \
    && chmod +x /usr/local/bin/obscura \
    && rm /tmp/obscura.zip

EXPOSE 9222

CMD ["obscura", "serve", "--port", "9222", "--stealth"]
