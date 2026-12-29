FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1

WORKDIR /app

COPY requirements-dashboard.txt ./requirements-dashboard.txt
RUN python -m pip install --upgrade pip \
    && python -m pip install -r requirements-dashboard.txt

# Copy only the FastAPI dashboard files; legacy Streamlit application files are excluded.
RUN mkdir -p app/services
COPY app/__init__.py ./app/__init__.py
COPY app/web_api.py ./app/web_api.py
COPY app/web_schemas.py ./app/web_schemas.py
COPY app/services/__init__.py ./app/services/__init__.py
COPY app/services/optimizer_adapter.py ./app/services/optimizer_adapter.py
COPY app/static ./app/static

# Existing, version-locked Phase 14G/14H optimizer source and demo dataset.
COPY src ./src
COPY data/samples/phase14_bekasi_pilot/phase14g_inputs ./data/samples/phase14_bekasi_pilot/phase14g_inputs

EXPOSE 8000
CMD ["sh", "-c", "uvicorn app.web_api:app --host 0.0.0.0 --port ${PORT:-8000} --proxy-headers"]
