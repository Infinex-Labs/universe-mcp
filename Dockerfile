FROM python:3.12-slim
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1 MPLCONFIGDIR=/tmp/matplotlib UNIVERSE_DATA_DIR=/var/lib/universe
WORKDIR /srv/universe
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt && useradd --system --create-home science && mkdir -p /var/lib/universe && chown science:science /var/lib/universe
COPY *.py *.json registry.tsv LICENSE ./
COPY third_party ./third_party
USER science
# Binds to loopback. Do not expose this unauthenticated local prototype to the internet.
ENTRYPOINT ["python","server.py"]
CMD ["--transport","stdio"]
