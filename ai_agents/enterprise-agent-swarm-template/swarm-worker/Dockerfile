FROM python:3.12-slim

WORKDIR /workspace

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    SANDBOX_WORKER_RUNTIME=aca

# Install document processing and execution utilities (poppler for PDF rendering, tesseract for OCR)
RUN apt-get update && apt-get install -y --no-install-recommends \
    bash \
    curl \
    git \
    poppler-utils \
    tesseract-ocr \
    ca-certificates \
    && rm -rf /var/lib/apt/lists/*

COPY requirements.txt /app/requirements.txt
RUN pip install --no-cache-dir -r /app/requirements.txt

COPY . /app/
WORKDIR /app

EXPOSE 8080

CMD ["uvicorn", "worker_service:app", "--host", "0.0.0.0", "--port", "8080"]
