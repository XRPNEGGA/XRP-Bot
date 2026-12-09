FROM python:3.11-slim
WORKDIR /app
RUN pip install --no-cache-dir requests cryptography
COPY kalshi_demo/check.py kalshi_demo/orders.py /app/kalshi_demo/
ENTRYPOINT ["python", "-B", "-m", "kalshi_demo.check"]
