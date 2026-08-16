FROM python:3.11-slim

# Встановлюємо робочу директорію
WORKDIR /app

# Системні залежності для PostgreSQL
RUN apt-get update && apt-get install -y \
    build-essential \
    libpq-dev \
    && rm -rf /var/lib/apt/lists/*

# Копіюємо та встановлюємо Python залежності
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
RUN pip install gunicorn

# Копіюємо код
COPY . .

# Продакшн запуск
CMD ["gunicorn", "--bind", "0.0.0.0:8000", "config.wsgi:application"]