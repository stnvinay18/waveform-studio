FROM python:3.11-slim
RUN apt-get update && apt-get install -y --no-install-recommends ffmpeg && rm -rf /var/lib/apt/lists/*
WORKDIR /app
COPY requirements.txt requirements-ai.txt ./
RUN pip install --no-cache-dir -r requirements.txt
# Build with: docker build --build-arg WITH_AI=1 -t waveform .
ARG WITH_AI=0
RUN if [ "$WITH_AI" = "1" ]; then pip install --no-cache-dir -r requirements-ai.txt; fi
COPY backend backend
COPY frontend frontend
WORKDIR /app/backend
ENV PORT=8000
EXPOSE 8000
CMD sh -c "exec uvicorn main:app --host 0.0.0.0 --port ${PORT}"
