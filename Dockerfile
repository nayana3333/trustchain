FROM python:3.12-slim

# Runs as an ordinary user (uid 1000); works on Render, Hugging Face Spaces or any Docker host.
RUN useradd -m -u 1000 app
WORKDIR /home/app/trustchain
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 OMP_NUM_THREADS=1 \
    LLM_CACHE_WRITE=0 MAX_SESSIONS=40 HEAVY_CONCURRENCY=2
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY --chown=app:app . .
USER app
# Results (traces, ledger, learned state) are committed, so the demo starts instantly.
# To regenerate them inside the image instead: RUN python scripts/run_eval.py
# Optional secret GROQ_API_KEY switches the AI reader and auditor from replaying recorded runs to live calls.
EXPOSE 7860
HEALTHCHECK --interval=60s --timeout=5s CMD python -c "import urllib.request; urllib.request.urlopen('http://127.0.0.1:' + __import__('os').environ.get('PORT', '7860') + '/api/health')"
CMD ["sh", "-c", "uvicorn trustchain.api:app --host 0.0.0.0 --port ${PORT:-7860}"]
