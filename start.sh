#!/bin/bash
set -e

echo "Installing api-worker dependencies..."
cd /app/api-worker && npm install

echo "Installing frontend dependencies..."
cd /app/frontend && npm install

echo "Starting API worker on :8787..."
cd /app/api-worker && npx wrangler dev --ip 0.0.0.0 &

echo "Starting frontend on :5173..."
cd /app/frontend && npm run dev &

wait
