FROM python:3.12-slim
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 DB_PATH=/data/bot.db
WORKDIR /app
COPY requirements.txt .
RUN python -m pip install --no-cache-dir -r requirements.txt \
    && groupadd --system mohseni \
    && useradd --system --gid mohseni --home /app mohseni \
    && install -d -o mohseni -g mohseni /data
COPY bot.py .
COPY mohseni/ mohseni/
USER mohseni
CMD ["python", "bot.py"]
