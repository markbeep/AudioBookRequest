# ---- CSS ----
FROM alpine:3.23@sha256:469c9ea410b9215eaee7976ba6c0639039b444be8e5d638f7abbada189971eb2 AS css
WORKDIR /app

RUN apk add --no-cache curl build-base && \
    ARCH=$(uname -m) && \
    if [ "$ARCH" = "x86_64" ]; then \
    TAILWIND_ARCH="x64"; \
    TAILWIND_SHA256="23ccf6c95db9161e4dbff19b5a2d4bb3be12d40067e2d0463ba794b0d9d1bd66"; \
    elif [ "$ARCH" = "aarch64" ]; then \
    TAILWIND_ARCH="arm64"; \
    TAILWIND_SHA256="d91db14d9fd70292cc4b924e26242499219d998c2e8ee57aaafbd75edb0602f7"; \
    else \
    echo "Unsupported architecture: $ARCH" && exit 1; \
    fi && \
    curl -L "https://github.com/tailwindlabs/tailwindcss/releases/download/v4.1.18/tailwindcss-linux-${TAILWIND_ARCH}-musl" \
    -o /bin/tailwindcss && \
    echo "${TAILWIND_SHA256}  /bin/tailwindcss" | sha256sum -c - && \
    chmod +x /bin/tailwindcss

RUN mkdir -p static && \
    curl -Lo static/daisyui.mjs https://github.com/saadeghi/daisyui/releases/download/v5.8.3/daisyui.mjs && \
    curl -Lo static/daisyui-theme.mjs https://github.com/saadeghi/daisyui/releases/download/v5.8.3/daisyui-theme.mjs && \
    printf '%s  %s\n' \
    b1e758e7a719ca213ec51b2ebcc58678dd5b79a845b2853cb8a7426b53680762 static/daisyui.mjs \
    e3dc6a029c5e98dadb1eb108aa7559dfc6dbe35b0334677093ce044f93e3197c static/daisyui-theme.mjs \
    | sha256sum -c -

COPY templates/ templates/
COPY static/tw.css static/tw.css
RUN /bin/tailwindcss -i static/tw.css -o static/globals.css -m

# ---- Python deps ----
FROM astral/uv:python3.14-alpine@sha256:1c27a79f3dc2ff69be3df0ebc56ece6a417f6ff4b8af0235af081761a7015cd6 AS python-deps
WORKDIR /app
COPY uv.lock pyproject.toml ./
RUN uv sync --frozen --no-cache --no-dev
COPY app/util/fetch_js.py app/util/fetch_js.py
RUN mkdir -p static && /app/.venv/bin/python app/util/fetch_js.py

# ---- Final ----
FROM python:3.14-alpine@sha256:9d944bbbe74e157fd2489f44c5217fdf29c5edde90a11f1a99626570ae0ce193 AS final
WORKDIR /app

COPY --from=css /app/static/globals.css static/globals.css
COPY --from=python-deps /app/.venv /app/.venv
COPY --from=python-deps /app/static static/

COPY static/ static/
COPY alembic/ alembic/
COPY alembic.ini alembic.ini
COPY templates/ templates/
COPY app/ app/
COPY CHANGELOG.md CHANGELOG.md

ENV ABR_APP__PORT=8000
ARG VERSION
ENV ABR_APP__VERSION=$VERSION

CMD /app/.venv/bin/alembic upgrade heads && /app/.venv/bin/fastapi run --port $ABR_APP__PORT --root-path "${ABR_APP__BASE_URL%/}" --proxy-headers --forwarded-allow-ips="${ABR_APP__FORWARDED_ALLOW_IPS:-127.0.0.1}"
