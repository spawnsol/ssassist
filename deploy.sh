#!/bin/bash
# Spawn Assistant Deployment Script
set -e

echo "🚀 Deploying Spawn Assistant..."

# Ensure we have required environment variables
if [ -z "$TELEGRAM_BOT_TOKEN" ] || [ -z "$TELEGRAM_WEBHOOK_SECRET" ]; then
    echo "❌ Missing required environment variables. Check .env file."
    exit 1
fi

# Pull latest changes
echo "📥 Pulling latest changes..."
git pull origin main

# Build and restart services
echo "🏗️ Building and restarting services..."
docker-compose build --no-cache api scheduler
docker-compose up -d

# Wait for services to be healthy
echo "⏳ Waiting for services to be healthy..."
timeout=300  # 5 minutes
elapsed=0
while [ $elapsed -lt $timeout ]; do
    if docker-compose ps | grep -q "unhealthy\|starting"; then
        echo "Services still starting... ($elapsed/$timeout seconds)"
        sleep 10
        elapsed=$((elapsed + 10))
    else
        echo "✅ Services are healthy"
        break
    fi
done

if [ $elapsed -ge $timeout ]; then
    echo "❌ Services failed to start within timeout"
    docker-compose logs --tail=20
    exit 1
fi

# Run database migrations
echo "📄 Running database migrations..."
docker-compose exec -T api alembic upgrade head

# Seed memory profile
echo "🧠 Seeding memory profile..."
docker-compose exec -T api python -m memory.seed

# Register Telegram webhook
echo "🔗 Registering Telegram webhook..."
WEBHOOK_URL="https://assistant.spawnconsulting.com/webhook"

webhook_response=$(curl -s -X POST "https://api.telegram.org/bot${TELEGRAM_BOT_TOKEN}/setWebhook" \
    -H "Content-Type: application/json" \
    -d "{\"url\": \"${WEBHOOK_URL}\", \"secret_token\": \"${TELEGRAM_WEBHOOK_SECRET}\"}")

if echo "$webhook_response" | grep -q '"ok":true'; then
    echo "✅ Webhook registered successfully"
else
    echo "❌ Webhook registration failed: $webhook_response"
    exit 1
fi

# Final status check
echo "🔍 Final status check..."
sleep 5
health_response=$(curl -s -f "http://localhost:8000/health" || echo "health check failed")
if echo "$health_response" | grep -q '"status":"healthy"'; then
    echo "✅ Health check passed"
else
    echo "⚠️ Health check issues: $health_response"
fi

echo "✅ Deployment complete!"
echo ""
echo "📊 Service status:"
docker-compose ps

echo ""
echo "🚀 Spawn Assistant is now running!"
echo "📍 Webhook: $WEBHOOK_URL"
echo "🏥 Health: https://assistant.spawnconsulting.com/health"
echo ""
echo "📝 Useful commands:"
echo "  docker-compose logs -f api      # View API logs"
echo "  docker-compose logs -f scheduler # View scheduler logs"
echo "  docker-compose exec api bash    # Enter API container"
echo "  docker-compose restart api      # Restart API service"