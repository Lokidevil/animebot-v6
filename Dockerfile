FROM python:3.11-slim

# System deps: ffmpeg + build tools
RUN apt-get update && apt-get install -y --no-install-recommends \
    ffmpeg \
    curl \
    && rm -rf /var/lib/apt/lists/*

WORKDIR /app

# Install Python dependencies
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

# Copy source
COPY . .

# Create download directory
RUN mkdir -p /tmp/animebot

# Environment defaults (override via Railway env vars)
ENV PYTHONUNBUFFERED=1 \
    DOWNLOAD_DIR=/tmp/animebot \
    FFMPEG_PATH=ffmpeg

CMD ["python", "main.py"]
