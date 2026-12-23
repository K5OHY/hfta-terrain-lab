# HFTA Terrain Lab for Linux hosting (Google Cloud Run, Render, or any Docker host).
#
# Stage 1 builds the OpenHFTA core from the same upstream commit as the Windows
# library (BASELINE.md), with the upstream Makefile's flags unchanged.
# Stage 2 runs the app and, before the image is accepted, checks that this Linux
# build reproduces the recorded engine fixtures bin for bin.

ARG PY=python:3.14-slim-trixie

FROM ${PY} AS core
ARG OPENHFTA_COMMIT=7d62e863f1d27372c97df3ac6ef53092fb58bd50
RUN apt-get update && apt-get install -y --no-install-recommends gfortran make git ca-certificates \
    && rm -rf /var/lib/apt/lists/*
RUN git clone https://github.com/RioDXGroup/openhfta /openhfta \
    && cd /openhfta && git checkout --quiet ${OPENHFTA_COMMIT} \
    && make libopenytwcore.so
# A second, patched copy for imported antenna patterns (tools/userpat). The stock
# library above stays exactly as upstream builds it and serves every built-in antenna.
COPY tools/userpat/ /userpat/
RUN sh /userpat/build.sh /openhfta /openhfta
# Faster copies of both cores (tools/fastcore), about three times quicker with the same
# output. The build stops here if a single bit differs from the stock cores.
COPY tools/ /tools/
RUN sh /tools/fastcore/build.sh /openhfta /openhfta \
    && python3 /tools/fastcore/check.py /openhfta/libopenytwcore.so /openhfta/libopenytwcore_fast.so /openhfta/test/pro 8 \
    && python3 /tools/fastcore/check.py /openhfta/libopenytwcore_pat.so /openhfta/libopenytwcore_pat_fast.so /openhfta/test/pro 8

FROM ${PY}
# gfortran runtime for the core (same Debian release as the build stage); nec2c models MMANA .maa imports
RUN apt-get update && apt-get install -y --no-install-recommends libgfortran5 nec2c \
    && rm -rf /var/lib/apt/lists/*
RUN useradd --create-home app
WORKDIR /app
COPY requirements-deploy.txt .
RUN pip install --no-cache-dir -r requirements-deploy.txt
COPY --from=core /openhfta/*.so /app/openhfta/
COPY server.py ./
COPY terrain_lab/ terrain_lab/
COPY static/ static/
COPY fixtures/ fixtures/
COPY test_fixtures.py test_profile_tools.py test_patterns.py ./

# Fail the build if the Linux core doesn't match the recorded Windows outputs.
RUN python -m unittest test_fixtures.EngineFixtures test_fixtures.AnalyzeFixtures.test_flat \
    test_fixtures.AnalyzeFixtures.test_two_ridges test_profile_tools test_patterns

# Compile the modules the server loads. The app user can't save compiled copies itself,
# so without this every wake-up from sleep would compile them again.
RUN python -c "import server"

USER app
ENV HOST=0.0.0.0 PORT=10000 PYTHONUNBUFFERED=1
EXPOSE 10000
CMD ["python", "server.py"]
