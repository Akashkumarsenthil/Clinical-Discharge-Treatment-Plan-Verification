# Python environment for machines where Python cannot be installed (e.g. a managed lab PC with Docker Desktop).
# The repository is mounted at /work at run time; MIMIC data is mounted read-only and never copied into the image.
#
#   docker build -f docker/local.Dockerfile -t clinverify-py .
#   docker run --rm -v "${PWD}:/work" clinverify-py python -m pytest tests -q
#
# Ollama runs in its own container (clinverify-ollama) on 127.0.0.1:11434; from this container it is
# http://host.docker.internal:11434, which model_a.local_ollama_host accepts as local.
FROM python:3.12.10-slim
WORKDIR /work
COPY requirements.txt /tmp/requirements.txt
RUN pip install --no-cache-dir -r /tmp/requirements.txt
ENV PYTHONPATH=/work/src PYTHONDONTWRITEBYTECODE=1
