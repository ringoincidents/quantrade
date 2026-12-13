FROM python:3.12-slim
WORKDIR /app
ENV PYTHONPATH=/app PYTHONUNBUFFERED=1 PYTHONDONTWRITEBYTECODE=1
COPY quantrade/capabilities/dart_fundamental_provider.py quantrade/capabilities/fundamental_evidence.py quantrade/capabilities/thesis_contract.py /app/quantrade/capabilities/
COPY verification/private-office/link_transport.py verification/private-office/research_link.py verification/private-office/work_lifecycle.py /app/
COPY quantrade/workbench/session_calendar.py quantrade/workbench/provider_probe.py /app/quantrade/workbench/
COPY research/market_data_vault/indicators.py verification/fundamental-case/price_reference.py verification/fundamental-case/macro_reference.py verification/private-office/price_packet.py /app/
COPY verification/fundamental-case/case_pilot.py verification/fundamental-case/worker.py verification/fundamental-case/test_research_handoff.py /app/
RUN python case_pilot.py --test && python -m unittest -v test_research_handoff
RUN python -B /app/price_reference.py --test
RUN python -B /app/price_packet.py && python -B /app/macro_reference.py
# A checkout can have umask 077. Keep the copied public code root-owned and readable.
RUN chmod -R u=rwX,go=rX /app
USER 65534:65534
CMD ["python", "-B", "/app/worker.py"]
