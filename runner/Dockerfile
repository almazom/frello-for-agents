FROM debian:bookworm-slim
RUN apt-get update && apt-get install -y --no-install-recommends python3 python3-seccomp && rm -rf /var/lib/apt/lists/*
COPY plugins/cassettes/*.py /source/
COPY runner/runner.py runner/check.py /opt/
ARG BASE
ENV BASE=$BASE
USER 65532
RUN python3 -IB /opt/runner.py --self-test
CMD ["python3","-IB","/opt/runner.py"]
