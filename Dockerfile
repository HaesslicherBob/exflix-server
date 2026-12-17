FROM python:3.12-slim

WORKDIR /app
COPY recommender/requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

COPY recommender/ ./recommender/
COPY web/ ./web/

ENV REC_PORT=8090
ENV REC_DATA=/data
ENV REC_INDEX=/data/index_raw.json

EXPOSE 8090

CMD ["uvicorn", "--factory", "recommender.main:app", "--host", "0.0.0.0", "--port", "8090"]
