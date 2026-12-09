FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1

WORKDIR /app

COPY requirements.txt .
RUN pip install -r requirements.txt

COPY . .

RUN useradd --create-home --uid 1000 app && chown -R app /app
USER app

ENV PORT=8000
EXPOSE 8000

# migrate, then serve. SEED_DEMO=true also loads the demo login + sample data.
CMD ["sh", "-c", "python scripts/migrate.py && if [ \"$SEED_DEMO\" = \"true\" ]; then python seed.py --with-data; fi && exec uvicorn app.main:app --host 0.0.0.0 --port ${PORT} --proxy-headers --forwarded-allow-ips='*'"]
