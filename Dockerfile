FROM python:3.12-slim

# --- system deps (for pandas / openpyxl) ---
RUN apt-get update && apt-get install -y \
    build-essential \
    && rm -rf /var/lib/apt/lists/*

# --- workdir ---
WORKDIR /app

# --- install python deps ---
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

# --- copy app ---
COPY bot.py db.py webapp.py ./
COPY web ./web

# --- create runtime dirs (db + exports) ---
RUN mkdir -p /data/db /data/exports

# --- env ---
ENV PYTHONUNBUFFERED=1

EXPOSE 8080

# --- run ---
CMD ["python", "bot.py"]
