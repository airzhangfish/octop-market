# syntax=docker/dockerfile:1
FROM python:3.13-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1 \
    MARKET_DATA_DIR=/data \
    MARKET_HOST=0.0.0.0 \
    MARKET_PORT=9000

WORKDIR /app

# 预装 vim，便于进入容器修改配置或文件
RUN apt-get update \
    && apt-get install -y --no-install-recommends vim \
    && rm -rf /var/lib/apt/lists/*

# 依赖单独一层，代码改动时可复用缓存
COPY requirements.txt ./
RUN pip install -r requirements.txt

# 非 root 用户运行；/data 为持久化数据目录（SQLite + 安装包 + 会话密钥）
RUN groupadd --system --gid 1000 market \
    && useradd --system --uid 1000 --gid market --home-dir /app --shell /usr/sbin/nologin market \
    && mkdir -p /data/packages \
    && chown -R market:market /data /app

COPY --chown=market:market app.py config.py db.py utils.py seed.py market_api.py admin_api.py ./
COPY --chown=market:market templates ./templates
COPY --chown=market:market static ./static

USER market

VOLUME ["/data"]
EXPOSE 9000

HEALTHCHECK --interval=30s --timeout=5s --start-period=10s --retries=3 \
    CMD python -c "import urllib.request; urllib.request.urlopen('http://127.0.0.1:9000/healthz', timeout=3)" || exit 1

# 单进程多线程：避免 SQLite 多进程写入争锁，同时满足并发请求
CMD ["gunicorn", \
     "--bind", "0.0.0.0:9000", \
     "--workers", "1", \
     "--threads", "8", \
     "--timeout", "120", \
     "--access-logfile", "-", \
     "--error-logfile", "-", \
     "app:app"]
