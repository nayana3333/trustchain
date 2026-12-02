FROM python:3.12-slim

WORKDIR /app
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 OMP_NUM_THREADS=1
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY . .
# Results (traces, ledger, learned state) are committed, so the demo starts instantly.
# To regenerate them inside the image instead: RUN python scripts/run_eval.py
EXPOSE 7860
CMD ["sh", "-c", "uvicorn trustchain.api:app --host 0.0.0.0 --port ${PORT:-7860}"]
