FROM python:3.12-slim
WORKDIR /app
ENV PYTHONUNBUFFERED=1 DATA_DIR=/data
ARG INSTALL_EXTRAS=false
COPY requirements.txt requirements-scale.txt ./
RUN if [ "$INSTALL_EXTRAS" = "true" ]; then pip install --no-cache-dir -r requirements-scale.txt; else pip install --no-cache-dir -r requirements.txt; fi
COPY backend backend
COPY frontend frontend
RUN useradd --create-home appuser && mkdir /data && chown appuser:appuser /data
USER appuser
EXPOSE 8000
CMD ["python","-m","uvicorn","backend.krikbuzz.main:app","--host","0.0.0.0","--port","8000"]
