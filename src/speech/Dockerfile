# Speech sidecar: faster-whisper + Silero VAD + pronunciada, CPU only.
# 3.12 rather than the app's 3.14: CTranslate2 and onnxruntime publish wheels for it.
FROM python:3.12-slim
WORKDIR /srv
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

# The models are baked into the image so the service works offline. Changing the Whisper model
# means rebuilding: `docker compose build --build-arg WHISPER_MODEL=medium speech`.
ARG WHISPER_MODEL=small
ENV WHISPER_MODEL=${WHISPER_MODEL} \
    WHISPER_COMPUTE=int8 \
    WHISPER_CACHE=/models/whisper \
    PRONUNCIADA_CACHE=/models/pronunciada \
    HF_HUB_DISABLE_TELEMETRY=1
RUN python -c "from faster_whisper import WhisperModel; WhisperModel('${WHISPER_MODEL}', device='cpu', compute_type='int8', download_root='/models/whisper')" \
    && python -c "import pronunciada; pronunciada.Scorer('es')"
ENV HF_HUB_OFFLINE=1

COPY app.py engine.py metrics.py ./
# The model caches stay writable for the service user: pronunciada may cache a prepared model there.
RUN useradd --system --uid 10002 speech && chown -R speech /models
USER speech

EXPOSE 8020
HEALTHCHECK --interval=30s --timeout=5s --start-period=60s --retries=3 \
    CMD python -c "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8020/healthz', timeout=4)"
CMD ["uvicorn", "app:app", "--host", "0.0.0.0", "--port", "8020"]
