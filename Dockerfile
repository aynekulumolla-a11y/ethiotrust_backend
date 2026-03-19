# 1. Base Image
FROM python:3.11-slim

# 2. Set environment variables
ENV PYTHONDONTWRITEBYTECODE=1
ENV PYTHONUNBUFFERED=1
ENV PYTHONPATH=/app

# 3. Set working directory
WORKDIR /app

# 4. Install system dependencies
RUN apt-get update && apt-get install -y \
    libpq-dev \
    gcc \
    netcat-openbsd \  
    curl \             
    libjpeg-dev \
    zlib1g-dev \
    tesseract-ocr \
    tesseract-ocr-amh \
    libtesseract-dev \
    libleptonica-dev \
    poppler-utils \
    pkg-config \
    && apt-get clean && rm -rf /var/lib/apt/lists/*

RUN useradd -m ethiotrustuser
# 5. Install Python dependencies
COPY requirements.txt .
RUN pip install --no-cache-dir --upgrade pip && \
    pip install --no-cache-dir -r requirements.txt

# 6. Copy project files
COPY . .
RUN mkdir -p /app/staticfiles && \
    touch /app/error.log && \
    chown -R ethiotrustuser:ethiotrustuser /app && \
    chmod -R 775 /app/staticfiles /app/error.log

# 7. Make the entrypoint script executable
RUN chmod +x /app/entrypoint.sh
USER ethiotrustuser

# 8. Use the entrypoint script to prepare the environment
ENTRYPOINT ["/app/entrypoint.sh"]

# 9. Default command to run the server
CMD ["gunicorn", "api_gateway.wsgi:application", "--bind", "0.0.0.0:8000", "--workers", "3", "--timeout", "120"]