FROM python:3.13-slim-trixie
RUN groupadd -g 10981 relay && useradd -m -u 10981 -g relay relay
WORKDIR /opt/relay
COPY requirements.lock .
RUN pip install --only-binary=:all: --no-cache-dir -r requirements.lock
COPY *.py ./
COPY web web
COPY native native
COPY tests tests
COPY LICENSE NOTICE ./
COPY legal legal
RUN install -d -o relay -g relay -m 0700 /var/lib/relay
ENV RELAY_DATA=/var/lib/relay PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1
USER relay
ENTRYPOINT ["python","main.py"]
