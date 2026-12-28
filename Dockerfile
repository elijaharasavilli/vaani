FROM python:3.13-slim
WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt "psycopg[binary]"
COPY vaani vaani
RUN useradd --create-home vaani && mkdir /data && chown vaani /data
USER vaani
ENV VAANI_DATA=/data
VOLUME /data
EXPOSE 8000
HEALTHCHECK CMD python -c "import urllib.request as u; u.urlopen('http://127.0.0.1:8000/healthz')"
# One worker on purpose: the live screens and the reminders live in this one process.
CMD ["uvicorn", "vaani.main:app", "--host", "0.0.0.0", "--port", "8000", "--proxy-headers", "--forwarded-allow-ips", "*"]
