FROM python:3.12-slim
WORKDIR /lab
COPY service.py investigate.py test_lab.py workbench.py workbench.html test_workbench.py ./
RUN useradd --create-home labuser && mkdir -p /evidence && chown -R labuser:labuser /lab /evidence
USER labuser
CMD ["python","investigate.py","--output","/evidence/evidence.json"]
