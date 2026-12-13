###########################################
## Setup Environment
###########################################

FROM ghcr.io/astral-sh/uv:python3.11-trixie-slim@sha256:70d1035b5e89c347a38af5a3d5dbc3fd4cb343743c4815511542d1cf29d718c8 AS builder

WORKDIR /app

ENV PYTHONUNBUFFERED=1 \
    UV_COMPILE_BYTECODE=1 \
    UV_LINK_MODE=copy \
    UV_NO_DEV=1

RUN --mount=type=cache,target=/root/.cache/uv \
    --mount=type=bind,source=pyproject.toml,target=pyproject.toml \
    # --mount=type=bind,source=uv.lock,target=uv.lock \
    uv sync --no-install-project --all-extras # --frozen

COPY . /app

RUN --mount=type=cache,target=/root/.cache/uv \
    uv sync --all-extras --no-editable # --frozen

###########################################
## Simplify Runtime Image
###########################################

FROM ghcr.io/astral-sh/uv:python3.11-trixie-slim@sha256:70d1035b5e89c347a38af5a3d5dbc3fd4cb343743c4815511542d1cf29d718c8

RUN groupadd --system --gid 999 nonroot \
    && useradd --system --gid 999 --uid 999 --create-home nonroot

WORKDIR /app

ENV PYTHONUNBUFFERED=1 \
    PATH="/app/.venv/bin:$PATH"

COPY --from=builder --chown=nonroot:nonroot /app/.venv /app/.venv

# pyproject.toml floors certifi at 2026.10.19 (eMudhra/emSign CA incident)
# assert version complies, so a bad resolve fails the image build instead of shipping.
RUN python -c 'import certifi; assert [int(p) for p in certifi.__version__.split(".")] >= [2026, 10, 19], certifi.__version__'

###########################################
## Startup ##
###########################################

ENTRYPOINT []

USER nonroot

CMD ["python3"]
