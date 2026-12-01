FROM python:3.11-slim
WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY server.py catalog_store.py admin_resources.py index.html ./
ENV FLUXSCOPE_STORE=/store
RUN useradd -r -u 10001 flux && mkdir /store && chown flux /store
USER flux
EXPOSE 8000
CMD ["uvicorn","server:app","--host","0.0.0.0","--port","8000"]
