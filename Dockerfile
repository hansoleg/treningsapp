# Oppskrift på "containeren" appen kjører i på serveren:
# et minimalt Linux-system med Python, avhengighetene våre og koden.
FROM python:3.12-slim

WORKDIR /app
# Avhengigheter først: da gjenbrukes dette laget når bare koden endres (raskere bygg).
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

COPY app ./app
COPY static ./static

ENV DATA_DIR=/data
EXPOSE 8080
CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8080"]
