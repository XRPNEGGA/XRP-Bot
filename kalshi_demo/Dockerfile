FROM python:3.11-slim
WORKDIR /app
RUN pip install --no-cache-dir requests cryptography
COPY kalshi_demo/check.py /app/check.py
ENTRYPOINT ["python", "-B", "/app/check.py"]
