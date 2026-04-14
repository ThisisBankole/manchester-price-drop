FROM python:3.12-slim

# Install Node.js 20
RUN apt-get update && apt-get install -y \
    curl \
    git \
    bash \
    && curl -fsSL https://deb.nodesource.com/setup_20.x | bash - \
    && apt-get install -y nodejs \
    && apt-get clean \
    && rm -rf /var/lib/apt/lists/*

# Install uv
RUN curl -LsSf https://astral.sh/uv/install.sh | sh
ENV PATH="/root/.local/bin:$PATH"

# Install wrangler globally
RUN npm install -g wrangler

# Install pywrangler
RUN uv tool install workers-py
ENV PATH="/root/.local/bin:$PATH"

WORKDIR /app

CMD ["bash"]
