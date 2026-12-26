# Etape 1 : les dependances
FROM python:3.12-slim AS base
ENV PYTHONUNBUFFERED=1 PYTHONDONTWRITEBYTECODE=1
WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY main.py .

# Etape 2 : les tests
FROM base AS test
RUN pip install --no-cache-dir pytest==9.2.0
COPY conftest.py test_main.py ./
RUN pytest && touch /tests-ok

# Etape 3 : l'image finale
FROM base AS final
COPY --from=test /tests-ok /tests-ok
RUN useradd --uid 1000 --no-create-home appuser
USER 1000
EXPOSE 8000
CMD ["uvicorn", "main:app", "--host", "0.0.0.0", "--port", "8000"]
